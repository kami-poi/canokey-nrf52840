# SPDX-License-Identifier: Apache-2.0
import os
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from time import monotonic

from common import TestError, card_io, entry, executable, program_files, reader_parser, reader_target, require, run


SLOTS = ("9a", "9c", "9d", "9e")
RSA = ("RSA2048", "RSA3072", "RSA4096")
EC = {
    "ECCP256": ("EC", "-pkeyopt", "ec_paramgen_curve:prime256v1"),
    "ECCP384": ("EC", "-pkeyopt", "ec_paramgen_curve:secp384r1"),
    "ED25519": ("ED25519",),
    "X25519": ("X25519",),
}
PIN = "654321"
DEFAULT_PUK = "12345678"
NEW_PUK = "87654321"
DEFAULT_KEY = "0102030405060708" * 3
TEST_KEY = "F1F2F3F4F5F6F7F8" * 3
SELECT_PIV = bytes.fromhex("00 A4 04 00 05 A0 00 00 03 08")


class PivSuite:
    def __init__(self, reader, directory, module, rsa_keygen_timeout):
        self.reader = reader
        self.directory = directory
        self.module = module
        self.rsa_keygen_timeout = rsa_keygen_timeout
        install = program_files()
        opensc = install / "OpenSC Project" / "OpenSC" / "tools"
        self.ypt_bin = executable("yubico-piv-tool.exe", install / "Yubico" / "Yubico PIV Tool" / "bin" / "yubico-piv-tool.exe")
        self.openssl_bin = executable("openssl.exe", install / "OpenSSL-Win64" / "bin" / "openssl.exe",
                                     install / "Git" / "ucrt64" / "bin" / "openssl.exe")
        self.pkcs15_bin = executable("pkcs15-tool.exe", opensc / "pkcs15-tool.exe")
        self.pkcs11_bin = executable("pkcs11-tool.exe", opensc / "pkcs11-tool.exe")

    def ypt(self, action, *args, failure=None, timeout=240):
        return run(f"PIV {action}", [self.ypt_bin, "-r", str(self.reader), "-a", action, *args],
                   failure=failure, timeout=timeout)

    def openssl(self, action, *args, data=b""):
        return run(f"OpenSSL {action}", [self.openssl_bin, action, *args], data=data)

    def pkcs15(self, action, *args):
        return run(f"PKCS#15 {action}", [self.pkcs15_bin, "--reader", str(self.reader), action, *args])

    def pub(self, slot):
        return self.directory / f"public-{slot}.pem"

    def cert(self, slot):
        return self.directory / f"cert-{slot}.pem"

    def info(self):
        self.ypt("set-ccc", "-a", "set-chuid", "-a", "status")
        with card_io.connect(self.reader) as connection:
            card_io.send(connection, SELECT_PIV, "Select PIV")
            for ins, length, label in ((0xF8, 4, "serial"), (0xFD, 3, "version")):
                data = card_io.send(connection, bytes([0, ins, 0, 0, length]), f"Read PIV {label}")
                require(len(data) == length, f"Incorrect PIV {label} length.")
        self.pkcs15("--dump")

    def wrong_pin(self, pin, retries):
        expected = f"{retries} tries left" if retries else "pin code blocked"
        self.ypt("verify-pin", "-P", pin, failure=expected)

    def change_pin(self):
        self.ypt("verify-pin", "-P", "123456")
        self.ypt("change-pin", "-P", "123456", "-N", PIN)
        self.ypt("verify-pin", "-P", PIN)
        for retries in (2, 1):
            self.wrong_pin("123456", retries)
        self.ypt("verify-pin", "-P", PIN)
        for current, new in ((DEFAULT_KEY, TEST_KEY), (TEST_KEY, DEFAULT_KEY)):
            self.ypt("set-mgm-key", "--new-key-algo=AES192", f"--key={current}", "-n", new)

    def generate(self, slot, algorithm):
        timeout = self.rsa_keygen_timeout if algorithm in RSA else 240
        print(f"Generating {algorithm} in PIV slot {slot} (timeout {timeout}s)", flush=True)
        started = monotonic()
        self.ypt("generate", "-s", slot, "-A", algorithm, "-o", self.pub(slot), timeout=timeout)
        print(f"Generated PIV slot {slot} in {monotonic() - started:.1f}s", flush=True)
        if algorithm == "X25519":
            return
        self.ypt("verify-pin", "-P", PIN, "-a", "selfsign-certificate", "-s", slot, "-A", algorithm,
                 "-S", f"/CN=CertAtSlot{slot}/", "-i", self.pub(slot), "-o", self.cert(slot))
        self.ypt("import-certificate", "-s", slot, "-i", self.cert(slot))

    def verify_25519(self, slot, algorithm):
        from cryptography.exceptions import InvalidSignature
        from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey
        from cryptography.hazmat.primitives.serialization import load_pem_public_key

        public = load_pem_public_key(self.pub(slot).read_bytes())
        if algorithm == "X25519":
            peer = X25519PrivateKey.generate()
            data, tag, alg_id, response_size = peer.public_key().public_bytes_raw(), 0x85, 0xE1, 32
        else:
            data, tag, alg_id, response_size = os.urandom(32), 0x81, 0xE0, 64
        inner = bytes([0x82, 0, tag, len(data)]) + data
        payload = bytes([0x7C, len(inner)]) + inner
        verify = bytes.fromhex("00 20 00 80 08") + PIN.encode("ascii").ljust(8, b"\xff")
        with card_io.connect(self.reader) as connection:
            card_io.send(connection, SELECT_PIV, "Select PIV")
            card_io.send(connection, verify, "Verify PIV PIN")
            response = card_io.send(connection, bytes([0, 0x87, alg_id, int(slot, 16), len(payload)]) + payload + b"\0",
                                    f"PIV {algorithm} GENERAL AUTHENTICATE")
        prefix = bytes([0x7C, response_size + 2, 0x82, response_size])
        require(len(response) == response_size + len(prefix) and response.startswith(prefix),
                f"Invalid {algorithm} response template in slot {slot}.")
        if algorithm == "X25519":
            require(response[4:] == peer.exchange(public), f"X25519 shared secret mismatch in slot {slot}.")
        else:
            try:
                public.verify(response[4:], data)
            except InvalidSignature as error:
                raise card_io.CardToolError(f"Ed25519 signature mismatch in slot {slot}.") from error

    def sign_and_decipher(self, algorithm):
        for slot in SLOTS:
            if algorithm in ("ED25519", "X25519"):
                self.verify_25519(slot, algorithm)
                continue
            for action in ("test-signature", "test-decipher"):
                options = ("-s", slot, "-A", algorithm, "-i", self.cert(slot))
                if slot == "9e" and algorithm in RSA:
                    self.ypt(action, *options)
                else:
                    self.ypt("verify-pin", "-P", PIN, "-a", action, *options)

    def check_certificate(self, object_id, slot):
        certificate = self.pkcs15("--read-certificate", object_id)
        subject = self.openssl("x509", "-noout", "-subject", "-nameopt", "RFC2253", data=certificate)
        require(re.search(rb"CN=CertAtSlot" + slot.encode() + rb"(?:\s|$)", subject),
                f"Unexpected PKCS#15 certificate subject in slot {slot}: {subject!r}.")

    def pkcs11_sign(self):
        message = self.directory / "message.txt"
        signature = self.directory / "signature.bin"
        message.write_bytes(b"hello")
        run("PKCS#11 RSA signature", [self.pkcs11_bin, "--module", self.module, "--slot-description", str(self.reader),
                                     "--id", "04", "--sign", "--mechanism", "SHA256-RSA-PKCS", "--pin", PIN,
                                     "--input-file", message, "--output-file", signature])
        self.openssl("dgst", "-sha256", "-verify", self.pub("9e"), "-signature", signature, message)

    def pin_block(self):
        for retries in (2, 1, 0):
            self.wrong_pin("222222", retries)
        self.wrong_pin(PIN, 0)
        self.ypt("unblock-pin", "-P", DEFAULT_PUK, "-N", "999999")
        self.ypt("verify-pin", "-P", "999999")
        self.ypt("change-puk", "-P", DEFAULT_PUK, "-N", NEW_PUK)
        self.ypt("unblock-pin", "-P", NEW_PUK, "-N", PIN)
        self.ypt("verify-pin", "-P", PIN)

    def import_key(self, slot, key, certificate=None):
        self.ypt("import-key", "-s", slot, "-i", key)
        if certificate is not None:
            self.cert(slot).write_bytes(certificate.read_bytes())
            self.ypt("import-certificate", "-s", slot, "-i", self.cert(slot))
        self.openssl("pkey", "-in", key, "-pubout", "-out", self.pub(slot))

    def import_ec(self, algorithm):
        key = self.directory / "key.pem"
        certificate = self.directory / "import.pem"
        for slot in SLOTS:
            self.openssl("genpkey", "-algorithm", *EC[algorithm], "-out", key)
            if algorithm == "X25519":
                self.import_key(slot, key)
            else:
                self.openssl("req", "-x509", "-key", key, "-out", certificate, "-days", "365",
                             "-subj", "/CN=www.example.com")
                self.import_key(slot, key, certificate)
        self.ypt("status")
        self.sign_and_decipher(algorithm)

    def import_rsa(self, bits, slots):
        key = self.directory / "key.pem"
        certificate = self.directory / "import.pem"
        self.openssl("req", "-x509", "-newkey", f"rsa:{bits}", "-keyout", key, "-out", certificate,
                     "-days", "365", "-nodes", "-subj", "/CN=www.example.com")
        for slot in slots:
            self.import_key(slot, key, certificate)
        self.ypt("status")

    def factory_reset(self):
        for puk, failure in ((DEFAULT_PUK, "2 tries left"), (DEFAULT_PUK, "1 tries left"),
                             (DEFAULT_PUK, "puk code is blocked"), (NEW_PUK, "puk code is blocked")):
            self.ypt("change-puk", "-P", puk, "-N", "11111111", failure=failure)
        for retries in (2, 1, 0):
            self.wrong_pin("222222", retries)
        self.ypt("reset")
        self.ypt("unblock-pin", "-P", DEFAULT_PUK, "-N", PIN)
        self.ypt("verify-pin", "-P", PIN)

    def fill_data(self):
        source = self.directory / "object.b64"
        self.openssl("rand", "-base64", "-out", source, "242")
        readback = self.directory / "readback.b64"
        for object_id in ("0x5fc109", "0x5fc108", "0x5fc103"):
            self.ypt("write-object", "--id", object_id, "-i", source, "-f", "base64")
            self.ypt("read-object", "--id", object_id, "-o", readback, "-f", "base64")
            require(b"".join(source.read_bytes().split()) == b"".join(readback.read_bytes().split()),
                    f"PIV object {object_id} did not round-trip.")
        self.import_rsa(4096, (*SLOTS, "82", "83"))

    def test(self):
        self.info()
        self.change_pin()
        for algorithm in (*RSA, *EC):
            print(f"PIV generate/use {algorithm}", flush=True)
            for slot in SLOTS:
                self.generate(slot, algorithm)
            self.ypt("status")
            self.sign_and_decipher(algorithm)
            if algorithm in ("RSA3072", "RSA4096"):
                self.check_certificate("04", "9e")
                self.pkcs11_sign()
            elif algorithm in ("ECCP256", "ECCP384"):
                self.check_certificate("01", "9a")
                self.check_certificate("02", "9c")
        self.pin_block()
        for algorithm in EC:
            print(f"PIV import/use {algorithm}", flush=True)
            self.import_ec(algorithm)
        self.import_rsa(2048, SLOTS)
        self.sign_and_decipher("RSA2048")
        self.factory_reset()
        self.fill_data()


def main():
    parser = reader_parser("Run the CanoKey PIV suite on Windows with Yubico PIV Tool and OpenSC.")
    parser.add_argument("--pkcs11-module", type=Path, default=program_files() / "OpenSC Project" / "OpenSC" /
                        "pkcs11" / "opensc-pkcs11.dll", help="path to the OpenSC PKCS#11 DLL")
    parser.add_argument("--rsa-keygen-timeout", type=int, default=1800, metavar="SECONDS",
                        help="timeout for each on-card RSA key generation (default: %(default)s)")
    args = parser.parse_args()
    if args.rsa_keygen_timeout <= 0:
        parser.error("--rsa-keygen-timeout must be positive")
    reader = reader_target(args, "This changes PIV PIN, PUK and management settings and erases PIV data.")
    if reader is None:
        return
    require(args.pkcs11_module.is_file(), "Install OpenSC or specify its DLL with --pkcs11-module.")
    try:
        from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PublicKey
    except ImportError as error:
        raise TestError("Install tools/requirements.txt before testing PIV.") from error
    require(hasattr(X25519PublicKey, "public_bytes_raw"), "Install tools/requirements.txt before testing PIV.")
    with TemporaryDirectory(prefix="canokey-piv-") as directory:
        PivSuite(reader, Path(directory), args.pkcs11_module.resolve(), args.rsa_keygen_timeout).test()
    print("PASS: PIV")


if __name__ == "__main__":
    entry(main)
