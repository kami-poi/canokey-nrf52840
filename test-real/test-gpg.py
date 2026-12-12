# SPDX-License-Identifier: Apache-2.0
import os
from pathlib import Path
import re
from tempfile import TemporaryDirectory

from common import card_io, entry, executable, program_files, reader_parser, reader_target, require, run


SELECT_OPENPGP = bytes.fromhex("00 A4 04 00 06 D2 76 00 01 24 01")
ALGORITHMS = (
    ("nistp256", "nistp256"),
    ("nistp384", "nistp384"),
    ("secp256k1", "secp256k1"),
    ("ed25519", "cv25519"),
    ("rsa2048", "rsa2048"),
    ("rsa3072", "rsa3072"),
    ("rsa4096", "rsa4096"),
)
GPG_EDIT = ("--command-fd", "0", "--yes", "--expert")
GPG_CREATE = ("--batch", "--pinentry-mode", "loopback", "--passphrase", "")


class GpgSuite:
    def __init__(self, bash, directory, reader, serial):
        self.bash = bash
        self.directory = directory
        self.serial = serial
        self.env = {**os.environ, "LC_ALL": "C"}
        home = self.command("Convert Git Bash path", "cygpath", "-au", directory).decode().strip()
        self.env["GNUPGHOME"] = home

        pinentry = Path(__file__).with_name("pinentry-mock").read_text(encoding="ascii")
        (directory / "pinentry-mock").write_text(pinentry, encoding="ascii", newline="\n")
        self.command("Prepare Git Bash pinentry", "chmod", "700", home, f"{home}/pinentry-mock")
        (directory / "gpg-agent.conf").write_text(
            f"pinentry-program {home}/pinentry-mock\nenable-ssh-support\n", encoding="utf-8", newline="\n")
        (directory / "scdaemon.conf").write_text(
            f"disable-ccid\npcsc-driver winscard.dll\nreader-port {reader}\n", encoding="utf-8", newline="\n")

    def bash_run(self, operation, script, *args, data=b""):
        return run(operation, [self.bash, "--noprofile", "--norc", "-c", "export PATH=/usr/bin:$PATH\n" + script,
                               "canokey-test", *args], env=self.env, data=data)

    def command(self, operation, *args, data=b""):
        return self.bash_run(operation, 'exec "$@"', *args, data=data)

    def gpg(self, operation, *args, data=b""):
        return self.command(operation, "gpg", "--no-tty", *args, data=data)

    def scd(self, operation, command):
        output = self.command(operation, "gpg-connect-agent", command, "/bye")
        require(not re.search(rb"(?m)^ERR ", output) and re.search(rb"(?m)^OK(?:\s|$)", output),
                f"{operation}: {output.decode(errors='replace').strip()}")
        return output

    def check_card(self):
        status = self.scd("Identify OpenPGP card in Git Bash", "SCD SERIALNO openpgp")
        require(re.search(rb"(?m)^S SERIALNO " + self.serial.encode() + rb"(?:\s|$)", status),
                "GnuPG did not select the OpenPGP card in the requested reader.")

    def card_fingerprints(self):
        status = self.scd("Read OpenPGP slot fingerprints", "SCD GETATTR KEY-FPR")
        return {int(slot): fpr.decode() for slot, fpr in re.findall(rb"(?m)^S KEY-FPR ([123]) ([A-F0-9]{40})", status)
                if fpr != b"0" * 40}

    def reset(self):
        self.check_card()
        self.gpg("Reset OpenPGP applet", *GPG_EDIT, "--edit-card", data=b"admin\nfactory-reset\ny\nyes\nquit\n")
        self.check_card()
        require(not self.card_fingerprints(), "OpenPGP reset left keys in the card slots.")

    def local_keys(self, selector):
        listing = self.gpg("List OpenPGP test keys", "--with-colons", "--with-keygrip", "--list-secret-keys", selector)
        keys = []
        fingerprint = None
        for line in listing.decode().splitlines():
            fields = line.split(":")
            if fields[0] == "fpr":
                fingerprint = fields[9]
            elif fields[0] == "grp" and fingerprint is not None:
                keys.append((fingerprint, fields[9]))
                fingerprint = None
        return keys

    def import_subkey(self, primary, index, algorithm, usage):
        self.gpg(f"Generate local {algorithm} {usage} subkey", *GPG_CREATE, "--quick-add-key", primary, algorithm, usage, "0")
        self.gpg(f"Move OpenPGP key to slot {index}", *GPG_EDIT, "--edit-key", primary,
                 data=f"key {index}\nkeytocard\n{index}\nsave\n".encode())

    def generate_subkey(self, primary, index, algorithm):
        if algorithm.startswith("rsa"):
            algo_id = 1
        elif index == 2:
            algo_id = 18  # ECDH
        else:
            algo_id = 22 if algorithm == "ed25519" else 19  # EdDSA or ECDSA
        self.scd(f"Set OpenPGP slot {index} algorithm", f"SCD SETATTR KEY-ATTR --force {index} {algo_id} {algorithm}")
        self.gpg(f"Generate {algorithm} on OpenPGP slot {index}", *GPG_EDIT, "--edit-key", primary,
                 data=f"addcardkey\n{index}\n0\nsave\n".encode())

    def check_signing_and_encryption(self, signing, encryption):
        message = b"CanoKey OpenPGP round trip\n" + os.urandom(32)
        signed = self.gpg("Sign with the OpenPGP card", "--batch", "--local-user", signing + "!", "--sign", data=message)
        verified = self.gpg("Verify the OpenPGP signature", "--batch", "--decrypt", data=signed)
        require(verified == message, "The verified OpenPGP message differs from the original.")
        encrypted = self.gpg("Encrypt to the OpenPGP card", "--batch", "--trust-model", "always",
                             "--recipient", encryption + "!", "--encrypt", data=message)
        decrypted = self.gpg("Decrypt with the OpenPGP card", "--batch", "--decrypt", data=encrypted)
        require(decrypted == message, "The decrypted OpenPGP message differs from the original.")

    def check_ssh(self, fingerprint, grip):
        (self.directory / "sshcontrol").write_text(f"{grip} 0\n", encoding="ascii", newline="\n")
        public = self.directory / "auth.pub"
        public_key = self.gpg("Export SSH authentication public key", "--export-ssh-key", fingerprint + "!").strip()
        public.write_bytes(public_key + b"\n")
        allowed = self.directory / "allowed-signers"
        allowed.write_bytes(b"canokey-test " + public_key + b"\n")
        message = os.urandom(32)
        signature = self.directory / "auth.sig"
        # ssh-add -T asks the agent to sign 1024 raw bytes. SSHSIG sends a
        # small structure containing the hash, which fits the card's AUTH APDU.
        signature.write_bytes(self.bash_run(
            "Sign an SSH challenge with the card",
            'export SSH_AUTH_SOCK="$(gpgconf --list-dirs agent-ssh-socket)"\n'
            'exec ssh-keygen -Y sign -O hashalg=sha256 -n canokey-test -f "$(cygpath -au "$1")"',
            public, data=message))
        self.bash_run("Verify the SSH challenge signature",
                      'exec ssh-keygen -Y verify -n canokey-test -I canokey-test '
                      '-f "$(cygpath -au "$1")" -s "$(cygpath -au "$2")"',
                      allowed, signature, data=message)

    def exercise(self, label, signature_algo, encryption_algo, *, on_card=False, sanity=False):
        print(f"OpenPGP {label}: {signature_algo}/{encryption_algo}", flush=True)
        uid = f"CanoKey {label} <{label}@canokey.invalid>"
        self.gpg("Create isolated OpenPGP certification key", *GPG_CREATE, "--quick-generate-key", uid, "rsa2048", "cert", "0")
        primary_keys = self.local_keys(uid)
        require(len(primary_keys) == 1, "Expected one primary key in the isolated test keyring.")
        primary = primary_keys[0][0]
        slots = ((signature_algo, "sign"), (encryption_algo, "encr"), (signature_algo, "auth"))
        if sanity:
            slots = slots[:2]
        for index, (algorithm, usage) in enumerate(slots, 1):
            if on_card:
                self.generate_subkey(primary, index, algorithm)
            else:
                self.import_subkey(primary, index, algorithm, usage)
        keys = self.local_keys(primary)[1:]
        require(len(keys) == len(slots), "GnuPG did not create all requested subkeys.")
        actual = self.card_fingerprints()
        require(actual == {index: fpr for index, (fpr, _) in enumerate(keys, 1)},
                "The OpenPGP card fingerprints do not match the expected subkeys.")
        self.check_signing_and_encryption(keys[0][0], keys[1][0])
        if not sanity and signature_algo != "secp256k1":
            self.check_ssh(*keys[2])
        self.reset()

    def test(self):
        self.reset()
        self.exercise("sanity", "nistp256", "nistp256", sanity=True)
        for mode, on_card in (("import", False), ("generate", True)):
            for signature, encryption in ALGORITHMS:
                self.exercise(f"{mode}-{signature}", signature, encryption, on_card=on_card)


def main():
    parser = reader_parser("Run OpenPGP tests using Git for Windows GnuPG in a temporary keyring.")
    parser.add_argument("--git-bash", type=Path, default=program_files() / "Git" / "bin" / "bash.exe",
                        help="path to Git for Windows bash.exe")
    args = parser.parse_args()
    reader = reader_target(args, "This repeatedly resets the OpenPGP applet and destroys OpenPGP keys.")
    if reader is None:
        return
    require(args.git_bash.is_file(), "Install Git for Windows or pass its bash.exe via --git-bash.")
    with card_io.connect(reader) as connection:
        card_io.send(connection, SELECT_OPENPGP, "Select OpenPGP applet")
        serial = card_io.send(connection, bytes.fromhex("00 CA 00 4F 00"), "Read OpenPGP application ID")
        require(len(serial) == 16 and serial.startswith(SELECT_OPENPGP[5:]), "Unexpected OpenPGP application ID.")
    with TemporaryDirectory(prefix="canokey-gpg-") as directory:
        suite = GpgSuite(args.git_bash.resolve(), Path(directory), str(reader), serial.hex().upper())
        try:
            suite.test()
        finally:
            suite.command("Stop isolated GnuPG agent", "gpgconf", "--kill", "gpg-agent")
    print("PASS: OpenPGP import, generation, signing, encryption and SSH authentication")


if __name__ == "__main__":
    entry(main)
