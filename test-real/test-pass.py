# SPDX-License-Identifier: Apache-2.0
import sys

from common import card_io, entry, reader_parser, reader_target, require


PASSWORDS = (
    ('019azZA-= _+{}/|":<>~`!@#$%^&*Uu', "BCDbcdxXYy?'\\;([])345678,.poO"),
    (" ", "qazwsx edc rfv tgb yhn ujm ikl ."),
)


def program_slots(reader, pin, passwords):
    with card_io.connect(reader) as connection:
        card_io.send(connection, card_io.SELECT_ADMIN, "Select CanoKey Admin applet")
        config = card_io.send(connection, bytes.fromhex("00 42 00 00 06"), "Read Admin feature flags")
        require(len(config) == 6 and config[5] & 1, "Enable PASS on the test device before writing the slots.")
        verify = bytes([0, 0x20, 0, 0, len(pin)]) + pin
        card_io.send(connection, verify, "Verify Admin PIN")
        for slot, password in enumerate(passwords, 1):
            password = password.encode("ascii")
            payload = bytes([2, len(password)]) + password + b"\x01"  # static password, append Enter
            command = bytes([0, 0x44, slot, 0, len(payload)]) + payload
            card_io.send(connection, command, f"Write PASS slot {slot}")


def main():
    parser = reader_parser("Test both CanoKey PASS keyboard slots with short and long touches.")
    reader = reader_target(parser.parse_args(), "This overwrites both PASS slots.")
    if reader is None:
        return
    require(sys.stdin.isatty(), "Use an interactive Windows terminal to receive the keyboard reports.")
    pin = card_io.prompt_secret("CanoKey Admin PIN (factory default 123456): ")
    require(6 <= len(pin) <= 64, "Admin PIN must be 6 to 64 bytes.")
    for passwords in PASSWORDS:
        program_slots(reader, pin, passwords)
        for gesture, expected in zip(("short", "long"), passwords):
            actual = input(f"Focus this terminal and make a {gesture} touch: ")
            require(actual == expected, f"{gesture} touch: expected {expected!r}, received {actual!r}.")
    print("PASS: static passwords for both touch gestures")


if __name__ == "__main__":
    entry(main)
