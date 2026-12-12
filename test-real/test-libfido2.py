# SPDX-License-Identifier: Apache-2.0
import argparse
from base64 import b64decode, b64encode
from binascii import Error as Base64Error
from dataclasses import dataclass
import os
from pathlib import Path
import random
import re
import sys
from tempfile import TemporaryDirectory

from common import entry, executable, require, run


NUMBER_OF_KEYS = 8


@dataclass(frozen=True)
class Credential:
    rp: str
    user_id: str
    credential_id: str
    blob_key: bytes


def indexed_rows(output):
    for line in output.decode("utf-8").splitlines():
        if re.match(r"^\d+: ", line):
            yield line.split()


class FidoSuite:
    def __init__(self, token, device, directory):
        self.token = token
        self.cred = executable("fido2-cred.exe", token.with_name("fido2-cred.exe"))
        self.assertion = executable("fido2-assert.exe", token.with_name("fido2-assert.exe"))
        self.device = device
        self.directory = directory

    def command(self, operation, *args):
        # The Windows CLI reads PINs directly from the console using _getch().
        return run(operation, [self.token, *args, self.device])

    def reset(self):
        input("Unplug and reconnect the test device, then press Enter immediately (10-second reset window): ")
        print("Confirm the FIDO2 reset on the device when prompted.", flush=True)
        self.command("Reset FIDO2", "-R")
        print("Set a test-only FIDO2 PIN and retain it for subsequent prompts.", flush=True)
        self.command("Set test PIN", "-S")

    def relying_parties(self):
        metadata = self.command("Read resident credential count", "-I", "-c")
        match = re.search(rb"(?m)^existing rk\(s\): (\d+)\r?$", metadata)
        require(match, "libfido2 did not report the resident credential count.")
        count = int(match.group(1))
        if count == 0:
            return 0, []
        rows = list(indexed_rows(self.command("Enumerate relying parties", "-L", "-r")))
        require(rows and all(len(row) == 3 for row in rows), "Unexpected libfido2 relying-party output.")
        return count, [row[2] for row in rows]

    def resident_keys(self, rp):
        rows = list(indexed_rows(self.command(f"List keys for {rp}", "-L", "-k", rp)))
        require(rows and all(len(row) == 6 for row in rows), f"Unexpected libfido2 key output for {rp}.")
        return rows

    def make_credential(self, index):
        rp = f"RPID_aaaaaaaaaaaaabbbbbbbbbbbb{index:02x}"
        name = f"USERNAME_aaaaaaaaaaaabbbbbbbbbbbb_ccccccccccccccdddddddddddddd{index:02x}"
        user_id = b64encode(os.urandom(64))
        params = self.directory / "credential-input.txt"
        params.write_bytes(b"\n".join((b64encode(os.urandom(32)), rp.encode(), name.encode(), user_id, b"")))
        print(f"Register credential {index}/{NUMBER_OF_KEYS} and confirm user presence when prompted.", flush=True)
        registration = run("Make resident ES256 credential", [self.cred, "-M", "-r", "-b", "-i", params, self.device])
        lines = registration.splitlines()
        require(lines, "libfido2 returned an empty registration.")
        try:
            blob_key = b64decode(lines[-1], validate=True)
        except Base64Error:
            blob_key = b""
        require(len(blob_key) == 32, "Registration omitted its largeBlobKey.")
        verified = run("Verify FIDO2 attestation", [self.cred, "-V"], data=b"\n".join(lines[:-1]) + b"\n")
        verified_lines = verified.splitlines()
        require(verified_lines and verified_lines[0], "Credential verification omitted the credential ID.")
        return Credential(rp, user_id.decode(), verified_lines[0].decode(), lines[-1])

    def update_names(self, credentials):
        for index in random.sample(range(len(credentials)), len(credentials)):
            cred = credentials[index]
            name = f"new_username{index + 1}"
            display = f"DisplayName_AAAAAAAAAAAAAAAAA_XXXXXXXXXX_YYYYYYYYYYYYYYYYYYYYY{index + 1:02x}"
            self.command(f"Update resident user for {cred.rp}", "-Sc", "-i", cred.credential_id,
                         "-k", cred.user_id, "-n", name, "-p", display)
            rows = self.resident_keys(cred.rp)
            require(len(rows) == 1 and rows[0][1:5] == [cred.credential_id, display, cred.user_id, "es256"],
                    f"Updated resident credential does not match for {cred.rp}.")

    def assertion_blob_key(self, cred):
        params = self.directory / "assertion-input.txt"
        params.write_bytes(b"\n".join((b64encode(os.urandom(32)), cred.rp.encode(), cred.credential_id.encode(), b"")))
        print(f"Confirm user presence for {cred.rp} when prompted.", flush=True)
        assertion = run("Get assertion with largeBlobKey", [self.assertion, "-G", "-b", "-i", params, self.device])
        lines = assertion.splitlines()
        require(lines and lines[-1] == cred.blob_key, f"Assertion largeBlobKey does not match for {cred.rp}.")
        return lines[-1]

    def large_blobs(self, credentials):
        self.command("List initial large blob array", "-L", "-b")
        key_path = self.directory / "blob-key.txt"
        blob_path = self.directory / "blob.txt"
        readback = self.directory / "blob-readback.txt"
        blobs = {
            cred.rp: f"LargeBlob_aaaaaaaaaaaabbbbbbbbbbb_ccccccccccccccdddddddddddddd{index:02x}".encode()
            for index, cred in enumerate(credentials, 1)
        }
        for cred in random.sample(credentials, len(credentials)):
            key_path.write_bytes(self.assertion_blob_key(cred) + b"\n")
            blob_path.write_bytes(blobs[cred.rp])
            self.command(f"Store large blob for {cred.rp}", "-Sb", "-k", key_path, blob_path)
        for cred in random.sample(credentials, len(credentials)):
            readback.write_bytes(b"")  # libfido2 output files are not opened with O_TRUNC
            target = ("-n", cred.rp, "-i", cred.credential_id)
            self.command(f"Read large blob for {cred.rp}", "-Gb", *target, readback)
            require(readback.read_bytes() == blobs[cred.rp], f"Large blob mismatch for {cred.rp}.")
            self.command(f"Delete large blob for {cred.rp}", "-Db", *target)

    def delete_keys(self, credentials):
        remaining = {cred.rp: (cred.user_id, cred.credential_id) for cred in credentials}
        order = random.sample(credentials, len(credentials))
        for deleted, cred in enumerate(order, 1):
            self.command(f"Delete resident credential for {cred.rp}", "-D", "-i", cred.credential_id)
            del remaining[cred.rp]
            if deleted in (1, 2, len(order)):
                count, rps = self.relying_parties()
                actual = {(rp, row[3], row[1]) for rp in rps for row in self.resident_keys(rp)}
                require(count == len(remaining) and actual == {(rp, *pair) for rp, pair in remaining.items()},
                        "Resident credentials do not match after deletion.")

    def test(self):
        self.reset()
        require(self.relying_parties() == (0, []), "The reset left resident credentials on the device.")
        credentials = [self.make_credential(index) for index in range(1, NUMBER_OF_KEYS + 1)]
        count, rps = self.relying_parties()
        require(count == NUMBER_OF_KEYS and rps == [cred.rp for cred in credentials],
                "Unexpected resident credential count or relying party order.")
        self.update_names(credentials)
        self.large_blobs(credentials)
        self.delete_keys(credentials)


def main():
    parser = argparse.ArgumentParser(description="Run the native Windows libfido2 resident credential and large blob suite.")
    target = parser.add_mutually_exclusive_group(required=True)
    target.add_argument("--list-devices", action="store_true", help="list paths reported by fido2-token -L")
    target.add_argument("--device", help="exact device path reported by --list-devices")
    parser.add_argument("--destructive", action="store_true", help="allow FIDO2 reset and test PIN changes")
    args = parser.parse_args()
    if not args.list_devices:
        require(args.destructive, "This resets FIDO2. Use --destructive on a dedicated test device.")
        require(not args.device.lower().startswith("windows://"), "Select the physical CanoKey, not Windows Hello.")
        require(sys.stdin.isatty(), "Run in an interactive Windows terminal for PIN and touch prompts.")
    token = executable("fido2-token.exe")
    devices = run("List FIDO2 devices", [token, "-L"]).decode("utf-8", errors="replace")
    if args.list_devices:
        print(devices.strip() or "No FIDO2 devices found.")
        return
    paths = [line.partition(": vendor=")[0] for line in devices.splitlines()]
    require(args.device in paths, "Device not found. Use --list-devices in the same Windows terminal.")
    with TemporaryDirectory(prefix="canokey-fido2-") as directory:
        FidoSuite(token, args.device, Path(directory)).test()
    print("PASS: FIDO2 resident credentials and large blobs")


if __name__ == "__main__":
    entry(main)
