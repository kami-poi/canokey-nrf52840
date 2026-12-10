#
# canokey-nrf52840 toolchain.cmake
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

set(CMAKE_SYSTEM_NAME Generic)
set(CMAKE_TRY_COMPILE_TARGET_TYPE STATIC_LIBRARY)

set(target_triple arm-none-eabi)
set(target_cpu_flags "-mcpu=cortex-m4 -mthumb -mabi=aapcs -mfloat-abi=hard -mfpu=fpv4-sp-d16")

set(CMAKE_C_COMPILER_TARGET "${target_triple}")
set(CMAKE_CXX_COMPILER_TARGET "${target_triple}")
set(CMAKE_ASM_COMPILER_TARGET "${target_triple}")

set(CMAKE_C_FLAGS_INIT "${target_cpu_flags}")
set(CMAKE_CXX_FLAGS_INIT "${target_cpu_flags}")
set(CMAKE_ASM_FLAGS_INIT "${target_cpu_flags}")
