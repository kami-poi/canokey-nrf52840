#
# canokey-nrf52840 CMakeLists.txt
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

target_sources(canokey-nrf52840 PRIVATE gpio.c)

set(linker_script "${CMAKE_CURRENT_SOURCE_DIR}/nrf52840.ld")
set_property(TARGET canokey-nrf52840 APPEND PROPERTY LINK_DEPENDS "${linker_script}")
target_link_options(canokey-nrf52840 PRIVATE "LINKER:-T,${linker_script}")
