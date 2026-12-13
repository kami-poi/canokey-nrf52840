# SPDX-License-Identifier: LGPL-3.0-or-later
import argparse
from pathlib import Path
import secrets
import sys

from cryptography.exceptions import UnsupportedAlgorithm
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

if __package__:
    from . import card_io, certificate_bundle as bundle
else:
    import card_io
    import certificate_bundle as bundle

SELECT_OPENPGP = bytes.fromhex("00 A4 04 00 06 D2 76 00 01 24 01")
SELECT_PIV = bytes.fromhex("00 A4 04 00 0B A0 00 00 03 08 00 00 10 00 01 00 00")
READ_SERIAL = bytes.fromhex("00 32 00 00 04")
PIV_CERT_TAG_LIST = bytes.fromhex("5C 03 5F FF 01")
PIV_FACTORY_KEY = bytes(range(1, 9)) * 3


def short_write(ins, p1, p2, data, *, more=False, le=None):
    if not 1 <= len(data) <= card_io.SHORT_APDU_LIMIT:
        raise ValueError("Short APDU data must contain 1 to 255 bytes.")
    command = bytes([0x10 if more else 0x00, ins, p1, p2, len(data)]) + data
    return command if le is None else command + bytes([le])


def write_chained(connection, ins, p1, p2, data, operation):
    limit = card_io.SHORT_APDU_LIMIT
    for offset in range(0, len(data), limit):
        part = data[offset:offset + limit]
        command = short_write(ins, p1, p2, part, more=offset + len(part) < len(data))
        card_io.send(connection, command, f"{operation} (offset {offset})")


def read_chained(connection, command, operation, maximum, *, missing=None):
    response = bytearray()
    while True:
        part, status = card_io.transmit(connection, command, operation)
        if not response and not part and missing is not None and status == missing:
            return None
        response.extend(part)
        if len(response) > maximum:
            raise card_io.CardToolError(f"{operation}: response exceeds {maximum} bytes.")
        if status == 0x9000:
            return bytes(response)
        if status >> 8 != 0x61 or not part:
            raise card_io.CardToolError(f"{operation}: invalid continuation or device status {status:04X}.")
        command = bytes([0x00, 0xC0, 0x00, 0x00, status & 0xFF])


def tlv(tag, value):
    size = len(value)
    length = bytes([size]) if size < 128 else size.to_bytes((size.bit_length() + 7) // 8, "big")
    if size >= 128:
        length = bytes([0x80 | len(length)]) + length
    return tag.to_bytes(1 if tag <= 0xFF else 2, "big") + length + value


def parse_tlvs(data):
    fields = {}
    pos = 0
    while pos < len(data):
        tag = data[pos]
        pos += 1
        if tag & 0x1F == 0x1F:
            if pos >= len(data) or data[pos] & 0x80:
                raise card_io.CardToolError("Invalid TLV tag in device response.")
            tag = (tag << 8) | data[pos]
            pos += 1
        if pos >= len(data):
            raise card_io.CardToolError("Missing TLV length in device response.")
        length = data[pos]
        pos += 1
        if length >= 0x80:
            octets = length & 0x7F
            if octets not in (1, 2) or pos + octets > len(data):
                raise card_io.CardToolError("Invalid TLV length in device response.")
            length = int.from_bytes(data[pos:pos + octets], "big")
            pos += octets
        if tag in fields or pos + length > len(data):
            raise card_io.CardToolError("Duplicate or truncated TLV in device response.")
        fields[tag] = data[pos:pos + length]
        pos += length
    return fields


def required_tlv(data, tag):
    fields = parse_tlvs(data)
    if tag not in fields:
        raise card_io.CardToolError(f"Device response is missing TLV {tag:02X}.")
    return fields[tag]


def read_serial(connection):
    serial = card_io.send(connection, READ_SERIAL, "Read Admin serial")
    if len(serial) != 4:
        raise card_io.CardToolError("The device returned an invalid Admin serial.")
    return serial


def verify_pin(connection, pin, reference, label):
    card_io.send(connection, short_write(0x20, 0, reference, pin), f"Verify {label}")


def read_credentials(factory):
    if factory:
        return b"123456", b"12345678", PIV_FACTORY_KEY
    admin_pin = card_io.prompt_secret("CanoKey Admin PIN: ")
    pw3 = card_io.prompt_secret("OpenPGP Admin PIN (PW3): ")
    key_input = card_io.prompt_secret("PIV AES-192 management key (48 hex digits): ")
    if not 6 <= len(admin_pin) <= 64 or not 8 <= len(pw3) <= 64:
        raise ValueError("Admin PIN requires 6 to 64 bytes and OpenPGP PW3 requires 8 to 64 bytes.")
    try:
        management_key = bytes.fromhex(key_input.decode("ascii"))
    except ValueError as error:
        raise ValueError("Enter a 24-byte AES-192 PIV management key in hexadecimal.") from error
    if len(management_key) != 24:
        raise ValueError("Enter a 24-byte AES-192 PIV management key in hexadecimal.")
    return admin_pin, pw3, management_key


def authenticate_piv(connection, key):
    cipher = Cipher(algorithms.AES(key), modes.ECB())
    command = short_write(0x87, 0x0A, 0x9B, bytes.fromhex("7C 02 80 00"), le=0)
    response = card_io.send(connection, command, "Request PIV management witness")
    witness = required_tlv(required_tlv(response, 0x7C), 0x80)
    if len(witness) != 16:
        raise card_io.CardToolError("Unexpected PIV AES-192 witness size.")
    decryptor = cipher.decryptor()
    plain_witness = decryptor.update(witness) + decryptor.finalize()
    challenge = secrets.token_bytes(16)
    payload = tlv(0x7C, tlv(0x80, plain_witness) + tlv(0x81, challenge))
    response = card_io.send(connection, short_write(0x87, 0x0A, 0x9B, payload, le=0), "Authenticate PIV management key")
    card_response = required_tlv(required_tlv(response, 0x7C), 0x82)
    encryptor = cipher.encryptor()
    if not secrets.compare_digest(card_response, encryptor.update(challenge) + encryptor.finalize()):
        raise card_io.CardToolError("PIV card failed management-key mutual authentication.")


def select_pgp_certificate(connection, slot):
    command = short_write(0xA5, bundle.PGP_SLOTS[slot], 0x04, bytes.fromhex("60 04 5C 02 7F 21"), le=0)
    card_io.send(connection, command, f"Select OpenPGP {slot.upper()} certificate")


def read_pgp_certificate(connection, slot):
    select_pgp_certificate(connection, slot)
    return read_chained(connection, bytes.fromhex("00 CA 7F 21 00"), "Read OpenPGP certificate", bundle.MAX_PGP_CERT)


def read_cardholder(connection):
    raw = card_io.send(connection, bytes.fromhex("00 CA 00 65 00"), "Read OpenPGP cardholder fields")
    fields = parse_tlvs(required_tlv(raw, 0x65))
    if any(tag not in fields for tag in (0x5B, 0x5F2D, 0x5F35)):
        raise card_io.CardToolError("OpenPGP cardholder data is incomplete.")
    return {tag: fields[tag] for tag in (0x5B, 0x5F2D, 0x5F35)}


def read_piv_certificate(connection, *, replace_invalid=False):
    command = short_write(0xCB, 0x3F, 0xFF, PIV_CERT_TAG_LIST, le=0)
    raw = read_chained(connection, command, "Read PIV F9 certificate", bundle.MAX_PIV_OBJECT, missing=0x6A82)
    if raw is None:
        return b""
    try:
        return required_tlv(required_tlv(raw, 0x53), 0x70)
    except card_io.CardToolError as error:
        if replace_invalid:
            # A disconnected PUT DATA chain can leave a truncated object header.
            return None
        raise card_io.CardToolError("PIV F9 certificate object is incomplete. Use --replace to overwrite it.") from error


def read_piv_public_point(connection):
    raw = read_chained(connection, bytes.fromhex("00 F7 00 F9 00"), "Read PIV F9 public key", 640, missing=0x6A88)
    if raw is None:
        return b""
    metadata = parse_tlvs(raw)
    if metadata.get(0x01) != b"\x11" or 0x04 not in metadata:
        raise card_io.CardToolError("PIV slot F9 contains an unexpected key type.")
    point = required_tlv(metadata[0x04], 0x86)
    if len(point) != 65 or point[0] != 0x04:
        raise card_io.CardToolError("PIV F9 public key is not an uncompressed P-256 point.")
    return point


def provision(connection, material, factory, replace):
    variant, hardware_id = card_io.identify_device(connection)
    current_serial = read_serial(connection)
    if current_serial not in (bytes(4), material.serial):
        raise card_io.CardToolError(f"Serial {current_serial.hex().upper()} is already set to a different value.")
    print(f"Selected {variant}, hardware ID {hardware_id}, bundle serial {material.serial.hex().upper()}.")

    desired_fields = material.cardholder.data_objects()
    slot = material.cardholder.slot
    piv_object = tlv(0x53, tlv(0x70, material.piv_cert) + tlv(0x71, b"\x00") + tlv(0xFE, b""))
    if len(piv_object) > bundle.MAX_PIV_OBJECT:
        raise ValueError("The encoded PIV certificate object exceeds the firmware's size limit.")

    admin_pin, pw3, management_key = read_credentials(factory)
    verify_pin(connection, admin_pin, 0, "CanoKey Admin PIN")
    card_io.send(connection, SELECT_OPENPGP, "Select OpenPGP applet")
    old_pgp_cert = read_pgp_certificate(connection, slot)
    old_fields = read_cardholder(connection)
    changed_fields = {tag: value for tag, value in desired_fields.items() if old_fields[tag] != value}
    if not replace and (old_pgp_cert not in (b"", material.pgp_cert)
                        or any(old_fields[tag] != (b"9" if tag == 0x5F35 else b"") for tag in changed_fields)):
        raise card_io.CardToolError("OpenPGP already has different data. Use --replace to overwrite it.")
    verify_pin(connection, pw3, 0x83, "OpenPGP PW3")

    card_io.send(connection, SELECT_PIV, "Select PIV applet")
    old_piv_cert = read_piv_certificate(connection, replace_invalid=replace)
    old_piv_point = read_piv_public_point(connection)
    if not replace and (old_piv_cert not in (b"", material.piv_cert)
                        or old_piv_point not in (b"", material.piv_public_point)):
        raise card_io.CardToolError("PIV F9 already contains different material. Use --replace to overwrite it.")
    authenticate_piv(connection, management_key)

    if old_piv_cert != material.piv_cert:
        write_chained(connection, 0xDB, 0x3F, 0xFF, PIV_CERT_TAG_LIST + piv_object, "Write PIV F9 certificate")
    if old_piv_point != material.piv_public_point:
        command = short_write(0xFE, 0x11, 0xF9, tlv(0x06, material.piv_scalar))
        card_io.send(connection, command, "Write PIV F9 P-256 key")
    if read_piv_certificate(connection) != material.piv_cert or read_piv_public_point(connection) != material.piv_public_point:
        raise card_io.CardToolError("PIV F9 read-back differs from the input bundle.")
    print("PIV F9 certificate and public key verified.")

    if old_pgp_cert != material.pgp_cert or changed_fields:
        card_io.send(connection, SELECT_OPENPGP, "Select OpenPGP applet")
        verify_pin(connection, pw3, 0x83, "OpenPGP PW3")
        if old_pgp_cert != material.pgp_cert:
            select_pgp_certificate(connection, slot)
            write_chained(connection, 0xDA, 0x7F, 0x21, material.pgp_cert, "Write OpenPGP certificate")
        for tag, value in changed_fields.items():
            command = short_write(0xDA, tag >> 8, tag & 0xFF, value)
            card_io.send(connection, command, f"Write OpenPGP field {tag:04X}")
        if read_pgp_certificate(connection, slot) != material.pgp_cert or read_cardholder(connection) != desired_fields:
            raise card_io.CardToolError("OpenPGP read-back differs from the input bundle.")
    print(f"OpenPGP {slot.upper()} certificate and cardholder data verified.")

    card_io.send(connection, card_io.SELECT_ADMIN, "Select CanoKey Admin applet")
    verify_pin(connection, admin_pin, 0, "CanoKey Admin PIN")
    write_chained(connection, 0x02, 0, 0, material.fido_cert, "Write FIDO attestation certificate")
    card_io.send(connection, short_write(0x01, 0, 0, material.fido_scalar), "Write FIDO attestation P-256 key")
    print("The device accepted the FIDO attestation certificate and private key.")
    if current_serial != material.serial:
        card_io.send(connection, short_write(0x30, 0, 0, material.serial), "Set the write-once Admin serial")
    if read_serial(connection) != material.serial:
        raise card_io.CardToolError("Admin serial read-back differs from the input bundle.")
    print(f"Verified Admin serial {material.serial.hex().upper()}.")


def main():
    parser = argparse.ArgumentParser(description="Validate and import a CanoKey nRF52840 provisioning bundle.")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("list", help="list exact PC/SC reader names")
    check = commands.add_parser("check", help="validate a bundle offline")
    check.add_argument("bundle", type=Path)
    write = commands.add_parser("provision", help="write a bundle and set the device serial")
    write.add_argument("bundle", type=Path)
    write.add_argument("--reader", required=True, help="exact PC/SC reader name from list")
    write.add_argument("--factory-credentials", action="store_true", help="use unchanged factory PINs and PIV key")
    write.add_argument("--replace", action="store_true", help="overwrite different OpenPGP and PIV data")
    write.epilog = "Provisioning always writes FIDO attestation and may set the Admin serial once."
    args = parser.parse_args()

    try:
        if args.command == "list":
            card_io.list_readers(args)
            return 0
        password = card_io.prompt_secret("Bundle passphrase: ")
        if not password:
            raise ValueError("Enter the bundle passphrase.")
        material = bundle.load_bundle(args.bundle, password)
        if args.command == "check":
            print(f"Bundle validated for serial {material.serial.hex().upper()}.")
            return 0
        reader = card_io.find_reader(args.reader)
        with card_io.connect(reader) as connection:
            provision(connection, material, args.factory_credentials, args.replace)
    except (OSError, ValueError, UnsupportedAlgorithm, card_io.CardToolError) as error:
        print(f"Error: {error}", file=sys.stderr)
        if args.command == "provision":
            print("If any write started, reconnect the device before retrying with the same bundle.", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("\nCancelled. If any write started, reconnect before retrying.", file=sys.stderr)
        return 130
    return 0


if __name__ == "__main__":
    sys.exit(main())
