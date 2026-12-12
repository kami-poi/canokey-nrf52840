# SPDX-License-Identifier: Apache-2.0
from common import card_io, entry, expect_status, reader_parser, reader_target


def main():
    parser = reader_parser("Run the CanoKey Admin factory-reset sequence over Windows PC/SC.")
    reader = reader_target(parser.parse_args(), "This erases the device's stored credentials and settings.")
    if reader is None:
        return
    with card_io.connect(reader) as connection:
        card_io.send(connection, card_io.SELECT_ADMIN, "Select CanoKey Admin applet")
        query = bytes.fromhex("00 20 00 00 00")
        _, status = card_io.transmit(connection, query, "Query Admin PIN retries")
        if status not in (0x63C0, 0x63C1, 0x63C2, 0x63C3):
            raise card_io.CardToolError(f"Unexpected Admin PIN query status {status:04X}.")
        wrong_pin = bytes.fromhex("00 20 00 00 06 FF FF FF FF FF FF")
        for retries in range((status & 0xF) - 1, -1, -1):
            expected = 0x63C0 + retries if retries else 0x6983
            expect_status(connection, wrong_pin, expected, "Block Admin PIN")
        print("Confirm the reset on the device now (strong user presence).", flush=True)
        card_io.send(connection, bytes.fromhex("00 50 00 00 05 52 45 53 45 54"), "Factory reset")
        card_io.send(connection, card_io.SELECT_ADMIN, "Select Admin after reset")
        expect_status(connection, query, 0x63C3, "Read restored Admin PIN retry counter")
    print("PASS: Admin factory reset")


if __name__ == "__main__":
    entry(main)
