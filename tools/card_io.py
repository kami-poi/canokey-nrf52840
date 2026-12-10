#  canokey-nrf52840 card_io.py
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
from contextlib import contextmanager
import getpass
import warnings

SHORT_APDU_LIMIT = 255
SELECT_ADMIN = bytes.fromhex("00 A4 04 00 05 F0 00 00 00 00")


class CardToolError(Exception):
    pass


def prompt_secret(prompt):
    with warnings.catch_warnings():
        warnings.simplefilter("error", getpass.GetPassWarning)
        try:
            return getpass.getpass(prompt).encode("utf-8")
        except (getpass.GetPassWarning, EOFError) as error:
            raise CardToolError("Run this command in an interactive terminal with hidden input.") from error


def get_readers():
    try:
        from smartcard.System import readers
        from smartcard.pcsc.PCSCExceptions import BaseSCardException
    except ImportError as error:
        raise CardToolError("Install PC/SC support with: python -m pip install -r tools/requirements.txt") from error
    try:
        return readers()
    except BaseSCardException as error:
        raise CardToolError(f"Could not enumerate PC/SC readers: {error}") from error


def list_readers(_args):
    readers = get_readers()
    if not readers:
        print("No PC/SC readers found.")
    for reader in readers:
        print(reader)


def find_reader(name):
    for reader in get_readers():
        if str(reader) == name:
            return reader
    raise CardToolError("Reader not found. Run the list command and copy the full reader name.")


@contextmanager
def connect(reader):
    from smartcard.Exceptions import SmartcardException
    from smartcard.pcsc.PCSCExceptions import BaseSCardException
    from smartcard.scard import SCARD_E_SHARING_VIOLATION, SCARD_SHARE_EXCLUSIVE, SCARD_UNPOWER_CARD

    try:
        with reader.createConnection() as connection:
            connection.connect(mode=SCARD_SHARE_EXCLUSIVE, disposition=SCARD_UNPOWER_CARD)
            yield connection
    except (SmartcardException, BaseSCardException) as error:
        if error.hresult == SCARD_E_SHARING_VIOLATION:
            raise CardToolError(
                "The PC/SC reader is in use. Close any other application using the device and retry.") from error
        raise CardToolError(f"PC/SC could not open or close the exclusive reader session: {error}") from error


def transmit(connection, command, operation):
    from smartcard.Exceptions import SmartcardException
    from smartcard.pcsc.PCSCExceptions import BaseSCardException

    try:
        response, sw1, sw2 = connection.transmit(list(command))
    except (SmartcardException, BaseSCardException) as error:
        raise CardToolError(f"{operation}: PC/SC transfer failed ({type(error).__name__}).") from error
    return bytes(response), (sw1 << 8) | sw2


def send(connection, command, operation):
    response, status = transmit(connection, command, operation)
    if status != 0x9000:
        raise CardToolError(f"{operation}: device returned {status:04X}.")
    return response


def identify_device(connection):
    send(connection, SELECT_ADMIN, "Select CanoKey Admin applet")
    variant = send(connection, bytes.fromhex("00 31 01 00 00"), "Read hardware variant")
    hardware_id = send(connection, bytes.fromhex("00 32 01 00 00"), "Read hardware serial number")
    if not variant.startswith((b"CanoKey nRF52840(", b"CanoKey nRF52840 (")) or len(hardware_id) != 8:
        raise CardToolError("The reader does not contain this project's nRF52840 firmware.")
    return variant.decode("ascii", errors="replace"), hardware_id.hex().upper()
