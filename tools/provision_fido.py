#  canokey-nrf52840 provision_fido.py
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

# SPDX-License-Identifier: SPDX-License-Identifier: LGPL-3.0-or-later
import argparse
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

from cryptography import x509
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID

if __package__:
    from . import card_io
else:
    import card_io

ProvisionError = card_io.CardToolError

KEY_FILE = "attestation-key.pem"
CERT_FILE = "attestation-cert.der"
CA_FILE = "attestation-ca.pem"
MAX_CERT_SIZE = 1152  # CanoKey Core CTAP certificate limit.


def generate(args):
    if args.output.exists():
        raise ProvisionError(f"Output directory already exists: {args.output}")
    if len(args.country) != 2 or not args.country.isascii() or not args.country.isalpha():
        raise ProvisionError("Use a two-letter ISO 3166-1 country code.")
    if not args.organization.strip():
        raise ProvisionError("The organization name cannot be empty.")
    attributes = [
        x509.NameAttribute(NameOID.COUNTRY_NAME, args.country.upper()),
        x509.NameAttribute(NameOID.ORGANIZATION_NAME, args.organization),
    ]
    ca_name = x509.Name(attributes + [x509.NameAttribute(NameOID.COMMON_NAME, "Local FIDO Attestation CA")])
    device_name = x509.Name(
        attributes + [
            x509.NameAttribute(NameOID.ORGANIZATIONAL_UNIT_NAME, "Authenticator Attestation"),
            x509.NameAttribute(NameOID.COMMON_NAME, "nRF52840 FIDO Authenticator"),
        ]
    )
    password = card_io.prompt_secret("Passphrase for the encrypted attestation key: ")
    if not password or password != card_io.prompt_secret("Confirm passphrase: "):
        raise ProvisionError("Enter a nonempty, matching passphrase.")

    ca_key = ec.generate_private_key(ec.SECP256R1())
    device_key = ec.generate_private_key(ec.SECP256R1())
    now = datetime.now(timezone.utc)
    issuer = (
        x509.CertificateBuilder()
        .issuer_name(ca_name)
        .not_valid_before(now - timedelta(days=1))
        .not_valid_after(now + timedelta(days=3650))
    )
    ca = (
        issuer.subject_name(ca_name)
        .public_key(ca_key.public_key())
        .serial_number(x509.random_serial_number())
        .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
        .add_extension(
            x509.KeyUsage(
                digital_signature=False,
                content_commitment=False,
                key_encipherment=False,
                data_encipherment=False,
                key_agreement=False,
                key_cert_sign=True,
                crl_sign=False,
                encipher_only=False,
                decipher_only=False,
            ),
            critical=True,
        )
        .sign(ca_key, hashes.SHA256())
    )
    # Each CA signs one device certificate, so the optional packed AAGUID extension is unnecessary.
    device_cert = (
        issuer.subject_name(device_name)
        .public_key(device_key.public_key())
        .serial_number(x509.random_serial_number())
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .sign(ca_key, hashes.SHA256())
        .public_bytes(serialization.Encoding.DER)
    )
    if len(device_cert) > MAX_CERT_SIZE:
        raise ProvisionError("The generated certificate exceeds the firmware's 1152-byte limit.")
    encrypted_key = device_key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.BestAvailableEncryption(password),
    )
    args.output.mkdir(mode=0o700, parents=True)
    (args.output / KEY_FILE).write_bytes(encrypted_key)
    (args.output / CERT_FILE).write_bytes(device_cert)
    (args.output / CA_FILE).write_bytes(ca.public_bytes(serialization.Encoding.PEM))
    print(f"Created FIDO provisioning material in {args.output}")


def load_bundle(directory):
    cert_der = (directory / CERT_FILE).read_bytes()
    if not 1 <= len(cert_der) <= MAX_CERT_SIZE:
        raise ProvisionError("The device certificate must be between 1 and 1152 bytes.")
    leaf = x509.load_der_x509_certificate(cert_der)
    ca = x509.load_pem_x509_certificate((directory / CA_FILE).read_bytes())
    try:
        leaf.verify_directly_issued_by(ca)
    except (InvalidSignature, ValueError) as error:
        raise ProvisionError("The device certificate does not match the provisioning CA.") from error
    key_pem = (directory / KEY_FILE).read_bytes()
    try:
        key = serialization.load_pem_private_key(key_pem, card_io.prompt_secret("Attestation key passphrase: "))
    except (TypeError, ValueError) as error:
        raise ProvisionError("Could not unlock the encrypted attestation key.") from error
    if not isinstance(key, ec.EllipticCurvePrivateKey) or not isinstance(key.curve, ec.SECP256R1):
        raise ProvisionError("CanoKey requires a P-256 attestation key.")
    public_key = leaf.public_key()
    if not isinstance(public_key, ec.EllipticCurvePublicKey) or (
            key.public_key().public_numbers() != public_key.public_numbers()
    ):
        raise ProvisionError("The attestation private key does not match the device certificate.")
    return cert_der, key.private_numbers().private_value.to_bytes(32, "big")


def write_attestation(connection, cert_der, scalar):
    # Write the key last. On a blank device, an interrupted certificate write
    # alone cannot satisfy CTAP's boot-time check for a key and certificate.
    for offset in range(0, len(cert_der), card_io.SHORT_APDU_LIMIT):
        part = cert_der[offset:offset + card_io.SHORT_APDU_LIMIT]
        cla = 0x10 if offset + len(part) < len(cert_der) else 0x00
        card_io.send(connection, bytes([cla, 0x02, 0, 0, len(part)]) + part, f"Write certificate at offset {offset}")
    card_io.send(connection, b"\x00\x01\x00\x00\x20" + scalar, "Write P-256 private key")


def provision(args):
    reader = card_io.find_reader(args.reader)
    cert_der, scalar = load_bundle(args.bundle)
    with card_io.connect(reader) as connection:
        variant, hardware_id = card_io.identify_device(connection)
        print(f"Selected {variant}, hardware ID {hardware_id}.")
        pin = card_io.prompt_secret("Admin PIN for this device (FIDO attestation will be overwritten): ")
        if not 6 <= len(pin) <= 64:
            raise ProvisionError("The Admin PIN must be between 6 and 64 bytes.")
        card_io.send(connection, bytes([0, 0x20, 0, 0, len(pin)]) + pin, "Verify Admin PIN")
        try:
            write_attestation(connection, cert_der, scalar)
        except ProvisionError as error:
            raise ProvisionError(
                f"{error} Unplug and reconnect the device before retrying with the same bundle."
            ) from error
    print("The device accepted all FIDO attestation writes.")


def main():
    parser = argparse.ArgumentParser(description="Generate and provision FIDO attestation for a CanoKey nRF52840.")
    subparsers = parser.add_subparsers(required=True)
    generate_parser = subparsers.add_parser("generate", help="create a new encrypted bundle for one device")
    generate_parser.add_argument("output", type=Path, help="new directory for the bundle")
    generate_parser.add_argument("--country", required=True, help="ISO 3166-1 alpha-2 subject country")
    generate_parser.add_argument("--organization", required=True, help="organization name for the local certificates")
    generate_parser.set_defaults(run=generate)
    subparsers.add_parser("list", help="list PC/SC reader names").set_defaults(run=card_io.list_readers)
    provision_parser = subparsers.add_parser(
        "provision",
        help="write a bundle to an initialized nRF52840",
        description="Initialize FIDO attestation over CCID. Use firmware built with ENABLE_DEBUG_OUTPUT=OFF.",
        epilog="This command overwrites existing attestation material and resets the CTAP SM2 identifiers.",
    )
    provision_parser.add_argument("bundle", type=Path, help="directory created by generate")
    provision_parser.add_argument("--reader", required=True, help="exact PC/SC reader name from list")
    provision_parser.set_defaults(run=provision)

    args = parser.parse_args()
    try:
        args.run(args)
    except (OSError, ValueError, ProvisionError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("\nCancelled. If writing had started, reconnect before retrying with the same bundle.", file=sys.stderr)
        return 130
    return 0


if __name__ == "__main__":
    sys.exit(main())
