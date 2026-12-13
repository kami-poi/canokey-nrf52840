# SPDX-License-Identifier: LGPL-3.0-or-later
import argparse
from dataclasses import asdict
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import re
import sys

from cryptography import x509
from cryptography.exceptions import UnsupportedAlgorithm
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID

if __package__:
    from . import card_io, certificate_bundle as bundle
else:
    import card_io
    import certificate_bundle as bundle


def issue_certificate(subject, public_key, issuer, issuer_key, starts, *, ca_depth=None, aaguid=False):
    is_ca = ca_depth is not None
    builder = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(issuer)
        .public_key(public_key)
        .serial_number(x509.random_serial_number())
        .not_valid_before(starts)
        .not_valid_after(bundle.EXPIRES)
        .add_extension(x509.BasicConstraints(ca=is_ca, path_length=ca_depth), critical=True)
        .add_extension(x509.SubjectKeyIdentifier.from_public_key(public_key), critical=False)
        .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(issuer_key.public_key()), critical=False)
    )
    if is_ca:
        builder = builder.add_extension(
            x509.KeyUsage(digital_signature=True, content_commitment=False, key_encipherment=False,
                          data_encipherment=False, key_agreement=False, key_cert_sign=True, crl_sign=False,
                          encipher_only=False, decipher_only=False),
            critical=True,
        )
    if aaguid:
        builder = builder.add_extension(x509.UnrecognizedExtension(bundle.AAGUID_OID, bundle.AAGUID_EXTENSION), False)
    return builder.sign(issuer_key, hashes.SHA256())


def generate(args, password):
    serial = bundle.parse_serial(args.serial)
    holder = bundle.Cardholder(args.name, args.languages, args.sex, args.openpgp_slot)
    if not args.organization.strip() or not re.fullmatch(r"[A-Za-z]{2}", args.country):
        raise ValueError("Supply an organization name and a two-letter country code.")
    if args.output.exists():
        raise ValueError(f"Output directory already exists: {args.output}")

    base = [x509.NameAttribute(NameOID.COUNTRY_NAME, args.country.upper()),
            x509.NameAttribute(NameOID.ORGANIZATION_NAME, args.organization)]
    ca_name = x509.Name(base + [x509.NameAttribute(NameOID.COMMON_NAME, "Local CanoKey Provisioning CA")])
    fido_name = x509.Name(base + [x509.NameAttribute(NameOID.ORGANIZATIONAL_UNIT_NAME, bundle.FIDO_OU),
                                 x509.NameAttribute(NameOID.COMMON_NAME, "CanoKey nRF52840 FIDO Attestation")])
    piv_name = x509.Name(base + [x509.NameAttribute(NameOID.COMMON_NAME, f"CanoKey PIV Attestation {serial.hex().upper()}")])
    holder_common_name = " ".join(holder.name.replace("<", " ").split())
    if not holder_common_name:
        raise ValueError("OpenPGP name must contain a name outside the '<' delimiters.")
    pgp_name = x509.Name(base + [x509.NameAttribute(NameOID.COMMON_NAME, holder_common_name)])

    root_key = ec.generate_private_key(ec.SECP256R1())
    fido_key = ec.generate_private_key(ec.SECP256R1())
    piv_key = ec.generate_private_key(ec.SECP256R1())
    pgp_key = None
    if args.openpgp_public_key:
        pgp_public = serialization.load_pem_public_key(args.openpgp_public_key.read_bytes())
    else:
        pgp_key = ec.generate_private_key(ec.SECP256R1())
        pgp_public = pgp_key.public_key()

    starts = datetime.now(timezone.utc) - timedelta(days=1)
    root = issue_certificate(ca_name, root_key.public_key(), ca_name, root_key, starts, ca_depth=1)
    fido = issue_certificate(fido_name, fido_key.public_key(), ca_name, root_key, starts, aaguid=True)
    piv = issue_certificate(piv_name, piv_key.public_key(), ca_name, root_key, starts, ca_depth=0)
    pgp = issue_certificate(pgp_name, pgp_public, ca_name, root_key, starts)
    fido_der = fido.public_bytes(serialization.Encoding.DER)
    pgp_der = pgp.public_bytes(serialization.Encoding.DER)
    piv_der = piv.public_bytes(serialization.Encoding.DER)
    if len(fido_der) > bundle.MAX_FIDO_CERT or len(pgp_der) > bundle.MAX_PGP_CERT:
        raise ValueError("Generated FIDO or OpenPGP certificate exceeds the firmware's 1152-byte limit.")

    encryption = serialization.BestAvailableEncryption(password)
    private_keys = {bundle.FIDO_KEY: fido_key, bundle.PIV_KEY: piv_key}
    if pgp_key is not None:
        private_keys[bundle.PGP_KEY] = pgp_key
    files = {
        bundle.CA_FILE: root.public_bytes(serialization.Encoding.PEM),
        bundle.FIDO_CERT: fido_der,
        bundle.PGP_CERT: pgp_der,
        bundle.PIV_CERT: piv_der,
    }
    for filename, key in private_keys.items():
        files[filename] = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, encryption)
    manifest = {"version": 1, "serial": serial.hex().upper(), "openpgp": asdict(holder)}
    files[bundle.MANIFEST] = (json.dumps(manifest, ensure_ascii=False, indent=2) + "\n").encode("utf-8")

    args.output.mkdir(mode=0o700, parents=True)
    for filename, contents in files.items():
        with (args.output / filename).open("xb") as stream:
            stream.write(contents)
    print(f"Generated a bundle for serial {manifest['serial']} in {args.output}")


def main():
    parser = argparse.ArgumentParser(description="Generate a local CA and CanoKey device certificates.")
    parser.add_argument("output", type=Path, help="new directory for one device's certificate bundle")
    parser.add_argument("--serial", required=True, help="four-byte device serial, as eight hexadecimal digits")
    parser.add_argument("--name", required=True, help="OpenPGP name, e.g. 'Family<<Given', at most 39 UTF-8 bytes")
    parser.add_argument("--languages", required=True, help="OpenPGP two-letter language codes concatenated, e.g. enzh")
    parser.add_argument("--sex", choices=("0", "1", "2", "9"), default="9", help="OpenPGP sex code, default 9")
    parser.add_argument("--openpgp-slot", choices=bundle.PGP_SLOTS, default="aut", help="OpenPGP certificate slot")
    parser.add_argument("--openpgp-public-key", type=Path, help="existing PEM public key for the cardholder certificate")
    parser.add_argument("--country", required=True, help="two-letter country code for X.509 subjects")
    parser.add_argument("--organization", required=True, help="organization name for X.509 subjects")
    args = parser.parse_args()

    try:
        password = card_io.prompt_secret("Bundle passphrase: ")
        if not password or password != card_io.prompt_secret("Confirm bundle passphrase: "):
            raise ValueError("Enter a nonempty, matching passphrase.")
        generate(args, password)
    except (OSError, ValueError, UnsupportedAlgorithm, card_io.CardToolError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("\nCancelled.", file=sys.stderr)
        return 130
    return 0


if __name__ == "__main__":
    sys.exit(main())
