# SPDX-License-Identifier: LGPL-3.0-or-later
from dataclasses import dataclass
from datetime import datetime, timezone
import json
import re
from uuid import UUID

from cryptography import x509
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec

EXPIRES = datetime(2099, 12, 31, 23, 59, 59, tzinfo=timezone.utc)
AAGUID_OID = x509.ObjectIdentifier("1.3.6.1.4.1.45724.1.1.4")
AAGUID_EXTENSION = b"\x04\x10" + UUID("244eb29e-e090-4e49-81fe-1f20f8d3b8f4").bytes
FIDO_OU = "Authenticator Attestation"
MANIFEST = "device.json"
CA_FILE = "local-ca.pem"
FIDO_CERT = "fido-attestation.der"
FIDO_KEY = "fido-attestation-key.pem"
PIV_CERT = "piv-attestation.der"
PIV_KEY = "piv-attestation-key.pem"
PGP_CERT = "openpgp-cardholder.der"
PGP_KEY = "openpgp-cardholder-key.pem"
MAX_FIDO_CERT = MAX_PGP_CERT = 1152
MAX_PIV_OBJECT = 6568
PGP_SLOTS = {"sig": 0, "dec": 1, "aut": 2}


@dataclass(frozen=True)
class Cardholder:
    name: str
    languages: str
    sex: str
    slot: str

    def __post_init__(self):
        if not isinstance(self.name, str) or not 1 <= len(self.name.encode("utf-8")) <= 39:
            raise ValueError("OpenPGP name must contain 1 to 39 UTF-8 bytes.")
        if not self.name.strip() or any(not character.isprintable() for character in self.name):
            raise ValueError("OpenPGP name must be nonblank, printable text.")
        if not isinstance(self.languages, str) or not re.fullmatch(r"(?:[a-z]{2}){1,4}", self.languages):
            raise ValueError("Use one to four lowercase two-letter language codes, such as enzh.")
        if self.sex not in ("0", "1", "2", "9"):
            raise ValueError("OpenPGP sex must be 0, 1, 2, or 9.")
        if self.slot not in tuple(PGP_SLOTS):
            raise ValueError("OpenPGP certificate slot must be sig, dec, or aut.")

    def data_objects(self):
        return {0x5B: self.name.encode("utf-8"), 0x5F2D: self.languages.encode("ascii"), 0x5F35: self.sex.encode("ascii")}


@dataclass(frozen=True)
class Bundle:
    serial: bytes
    cardholder: Cardholder
    fido_cert: bytes
    fido_scalar: bytes
    pgp_cert: bytes
    piv_cert: bytes
    piv_scalar: bytes
    piv_public_point: bytes


def parse_serial(value):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9a-fA-F]{8}", value) or value == "00000000":
        raise ValueError("Serial must be eight hexadecimal digits. 00000000 is reserved for an unset serial.")
    return bytes.fromhex(value)


def load_certificate(directory, filename, maximum):
    der = (directory / filename).read_bytes()
    if not 1 <= len(der) <= maximum:
        raise ValueError(f"{filename} must contain at most {maximum} DER bytes.")
    certificate = x509.load_der_x509_certificate(der)
    if certificate.public_bytes(serialization.Encoding.DER) != der:
        raise ValueError(f"{filename} must contain exactly one DER certificate.")
    return der, certificate


def load_scalar(directory, filename, certificate, password):
    try:
        key = serialization.load_pem_private_key((directory / filename).read_bytes(), password)
    except (TypeError, ValueError) as error:
        raise ValueError(f"Could not unlock {filename}.") from error
    if not isinstance(key, ec.EllipticCurvePrivateKey) or not isinstance(key.curve, ec.SECP256R1):
        raise ValueError(f"{filename} requires a P-256 private key.")
    public_key = certificate.public_key()
    if (not isinstance(public_key, ec.EllipticCurvePublicKey)
            or public_key.public_numbers() != key.public_key().public_numbers()):
        raise ValueError(f"{filename} does not match the certificate.")
    return key.private_numbers().private_value.to_bytes(32, "big")


def verify_certificate(certificate, issuer, label, *, ca):
    try:
        certificate.verify_directly_issued_by(issuer)
        basic = certificate.extensions.get_extension_for_class(x509.BasicConstraints).value
    except (InvalidSignature, ValueError, x509.ExtensionNotFound) as error:
        raise ValueError(f"{label} failed local CA validation.") from error
    if hasattr(certificate, "not_valid_after_utc"):
        expires = certificate.not_valid_after_utc
        begins = certificate.not_valid_before_utc
    else:
        expires = certificate.not_valid_after.replace(tzinfo=timezone.utc)
        begins = certificate.not_valid_before.replace(tzinfo=timezone.utc)
    if basic.ca != ca or expires != EXPIRES or not begins <= datetime.now(timezone.utc) <= expires:
        raise ValueError(f"{label} has an unexpected certificate purpose or validity period.")


def load_bundle(directory, password):
    manifest = json.loads((directory / MANIFEST).read_text(encoding="utf-8"))
    if not isinstance(manifest, dict) or manifest.get("version") != 1:
        raise ValueError("Unsupported certificate bundle format.")
    serial = parse_serial(manifest.get("serial"))
    holder = manifest.get("openpgp")
    if not isinstance(holder, dict) or set(holder) != {"name", "languages", "sex", "slot"}:
        raise ValueError("Bundle is missing OpenPGP cardholder information.")
    cardholder = Cardholder(**holder)

    root = x509.load_pem_x509_certificate((directory / CA_FILE).read_bytes())
    fido_der, fido = load_certificate(directory, FIDO_CERT, MAX_FIDO_CERT)
    pgp_der, pgp = load_certificate(directory, PGP_CERT, MAX_PGP_CERT)
    # The larger on-card PIV limit includes the BER-TLV framing, checked when written.
    piv_der, piv = load_certificate(directory, PIV_CERT, MAX_PIV_OBJECT)
    verify_certificate(root, root, CA_FILE, ca=True)
    verify_certificate(fido, root, FIDO_CERT, ca=False)
    verify_certificate(pgp, root, PGP_CERT, ca=False)
    verify_certificate(piv, root, PIV_CERT, ca=True)
    try:
        extension = fido.extensions.get_extension_for_oid(AAGUID_OID)
    except x509.ExtensionNotFound as error:
        raise ValueError("FIDO certificate is missing the AAGUID extension.") from error
    if extension.critical or extension.value.value != AAGUID_EXTENSION:
        raise ValueError("FIDO certificate AAGUID differs from that of the firmware.")

    fido_scalar = load_scalar(directory, FIDO_KEY, fido, password)
    piv_scalar = load_scalar(directory, PIV_KEY, piv, password)
    piv_point = piv.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    return Bundle(serial, cardholder, fido_der, fido_scalar, pgp_der, piv_der, piv_scalar, piv_point)
