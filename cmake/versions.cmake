#
# canokey-nrf52840 versions.cmake
# Copyright (C)  2026  kami-poi
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU Lesser General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU Lesser General Public License
# along with this program.  If not, see <https://www.gnu.org/licenses/>.
#
# SPDX-License-Identifier: LGPL-3.0-or-later

set(CANOKEY_ADMIN_FIRMWARE_VERSION "3.1.0")
set(CANOKEY_CTAPHID_DEVICE_VERSION "${CANOKEY_ADMIN_FIRMWARE_VERSION}")
set(CANOKEY_FIDO_FIRMWARE_VERSION 310)
set(CANOKEY_USB_BCD_DEVICE 0x0310)

# Applet versions drive host-side protocol compatibility independently.
set(CANOKEY_PIV_VERSION "6.0.0")
set(CANOKEY_OATH_VERSION "6.0.0")

# Nordic bootloader application version used by the DFU package.
set(NRF5_DFU_APPLICATION_VERSION 1)
