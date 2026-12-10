#  canokey-nrf52840 import_openpgp_cert.py
#  Copyright (C)  2026  kami-poi
#
#  This program is free software: you can redistribute it and/or modify
#  it under the terms of the GNU Lesser General Public License as published by
#  the Free Software Foundation, either version 3 of the License, or
#  (at your option) any later version.
#
#  This program is distributed in the hope that it will be useful,
#  but WITHOUT ANY WARRANTY; without even the implied warranty of
#  MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
#  GNU General Public License for more details.
#
#  You should have received a copy of the GNU Lesser General Public License
#  along with this program.  If not, see <https://www.gnu.org/licenses/>.

# SPDX-License-Identifier: LGPL-3.0-or-later
import argparse
from pathlib import Path
import sys

from cryptography import x509
from cryptography.hazmat.primitives.serialization import Encoding

if __package__:
    from . import card_io
else:
    import card_io

# CanoKey Core indexes 7F21 as SIG, DEC, AUT.
SLOTS = {"sig": 0, "dec": 1, "aut": 2}
MAX_CERT_SIZE = 1152
SELECT_OPENPGP = bytes.fromhex("00 A4 04 00 06 D2 76 00 01 24 01")
SELECT_CERTIFICATE = bytes.fromhex("04 06 60 04 5C 02 7F 21 00")
GET_CERTIFICATE = bytes.fromhex("00 CA 7F 21 00")


def load_certificate(path):
    raw = path.read_bytes()
    pem = raw.strip()
    is_pem = pem.startswith(b"-----BEGIN CERTIFICATE-----")
    if is_pem and (pem.count(b"-----BEGIN ") != 1 or not pem.endswith(b"-----END CERTIFICATE-----")):
        raise card_io.CardToolError("Supply one X.509 certificate per slot.")
    try:
        certificate = x509.load_pem_x509_certificate(pem) if is_pem else x509.load_der_x509_certificate(raw)
    except ValueError as error:
        raise card_io.CardToolError(
            "Supply a single X.509 certificate in PEM or DER format for OpenPGP 7F21.") from error
    der = certificate.public_bytes(Encoding.DER)
    if not is_pem and raw != der:
        raise card_io.CardToolError("The DER file must contain exactly one certificate.")
    if len(der) > MAX_CERT_SIZE:
        raise card_io.CardToolError(
            f"The certificate is {len(der)} DER bytes. CanoKey Core allows up to {MAX_CERT_SIZE}.")
    return der


def select_slot(connection, slot):
    command = bytes([0x00, 0xA5, SLOTS[slot]]) + SELECT_CERTIFICATE
    card_io.send(connection, command, f"Select {slot.upper()} certificate")


def read_certificate(connection, slot):
    select_slot(connection, slot)
    command = GET_CERTIFICATE
    certificate = bytearray()
    while True:
        data, status = card_io.transmit(connection, command, f"Read {slot.upper()} certificate")
        certificate.extend(data)
        if len(certificate) > MAX_CERT_SIZE:
            raise card_io.CardToolError("The certificate response exceeds CanoKey Core's length limit.")
        if status == 0x9000:
            return bytes(certificate)
        if status >> 8 != 0x61:
            raise card_io.CardToolError(f"Read {slot.upper()} certificate: device returned {status:04X}.")
        if not data:
            raise card_io.CardToolError("The device returned an empty certificate continuation.")
        command = bytes([0x00, 0xC0, 0x00, 0x00, status & 0xFF])


def write_certificate(connection, slot, der):
    select_slot(connection, slot)
    for offset in range(0, len(der), card_io.SHORT_APDU_LIMIT):
        part = der[offset:offset + card_io.SHORT_APDU_LIMIT]
        cla = 0x10 if offset + len(part) < len(der) else 0x00
        command = bytes([cla, 0xDA, 0x7F, 0x21, len(part)]) + part
        card_io.send(connection, command, f"Write certificate at offset {offset}")


def import_certificate(args):
    der = load_certificate(args.certificate)
    reader = card_io.find_reader(args.reader)
    with card_io.connect(reader) as connection:
        variant, hardware_id = card_io.identify_device(connection)
        slot_label = args.slot.upper()
        print(f"Selected {variant}, hardware ID {hardware_id}, OpenPGP {slot_label} slot.")
        card_io.send(connection, SELECT_OPENPGP, "Select OpenPGP applet")
        existing = read_certificate(connection, args.slot)
        if existing == der:
            print(f"The {slot_label} slot already holds this certificate.")
            return
        if existing and not args.replace:
            raise card_io.CardToolError(
                f"The {slot_label} slot already has a certificate. Use --replace to overwrite it.")

        pin = card_io.prompt_secret("OpenPGP Admin PIN (PW3): ")
        if not 8 <= len(pin) <= 64:
            raise card_io.CardToolError("The OpenPGP Admin PIN must be between 8 and 64 bytes.")
        card_io.send(connection, bytes([0x00, 0x20, 0x00, 0x83, len(pin)]) + pin, "Verify OpenPGP Admin PIN")
        try:
            write_certificate(connection, args.slot, der)
            if read_certificate(connection, args.slot) != der:
                raise card_io.CardToolError("The certificate read back from the device differs from the input.")
        except card_io.CardToolError as error:
            raise card_io.CardToolError(
                f"{error} The slot may now contain a partial certificate. "
                "Reconnect the device and retry with the same file and --replace."
            ) from error
    print(f"Imported and verified the {slot_label} certificate ({len(der)} bytes).")


def main():
    parser = argparse.ArgumentParser(description="Import an X.509 cardholder certificate into CanoKey OpenPGP.")
    commands = parser.add_subparsers(required=True)
    commands.add_parser("list", help="list PC/SC reader names").set_defaults(run=card_io.list_readers)
    importer = commands.add_parser(
        "import",
        help="import one certificate and verify it by reading it back",
        epilog="Use firmware built with ENABLE_DEBUG_OUTPUT=OFF to keep the OpenPGP Admin PIN out of APDU logs.",
    )
    importer.add_argument("certificate", type=Path, help="single X.509 certificate in PEM or DER format")
    importer.add_argument("--reader", required=True, help="exact PC/SC reader name from list")
    importer.add_argument("--slot", choices=SLOTS, required=True, help="OpenPGP key slot")
    importer.add_argument("--replace", action="store_true", help="overwrite a different certificate in this slot")
    importer.set_defaults(run=import_certificate)

    args = parser.parse_args()
    try:
        args.run(args)
    except (OSError, ValueError, card_io.CardToolError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("\nCancelled. If writing had started, reconnect and retry with the same file and --replace.",
              file=sys.stderr)
        return 130
    return 0


if __name__ == "__main__":
    sys.exit(main())
