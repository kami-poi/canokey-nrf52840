#
# canokey-nrf52840 nRF5_SDK.cmake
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

# 检查 SDK 是否安装
set(nrf_sdk "${CMAKE_CURRENT_LIST_DIR}")
if (NOT EXISTS ${nrf_sdk}/license.txt)
    message("Please download nRF5 SDK from https://www.nordicsemi.com/Products/Development-software/nRF5-SDK/Download")
    message("  and extract it to ${nrf_sdk}")

    message(FATAL_ERROR "nRF5 SDK not found")
endif ()

file(STRINGS "${nrf_sdk}/documentation/release_notes.txt" NRF_SDK_VERSION LIMIT_COUNT 1)
message(STATUS "${NRF_SDK_VERSION}")

find_library(CC310
        NAMES nrf_cc310_0.9.13 nrf_cc310
        HINTS "${nrf_sdk}/external/nrf_cc310/lib/cortex-m4/hard-float/no-interrupts"
        REQUIRED NO_DEFAULT_PATH
)

set(nrf_crypto "${nrf_sdk}/components/libraries/crypto")
set(cc310_backend "${nrf_crypto}/backend/cc310")

add_library(nrf5-sdk OBJECT
        "${nrf_sdk}/modules/nrfx/mdk/gcc_startup_nrf52840.S"
        "${nrf_sdk}/modules/nrfx/mdk/system_nrf52840.c"
        "${nrf_sdk}/modules/nrfx/drivers/src/nrfx_usbd.c"
        "${nrf_sdk}/modules/nrfx/soc/nrfx_atomic.c"
        "${nrf_sdk}/components/libraries/atomic/nrf_atomic.c"
        "${nrf_sdk}/components/libraries/util/app_util_platform.c"
        "${nrf_crypto}/nrf_crypto_init.c"
        "${nrf_crypto}/nrf_crypto_shared.c"
        "${nrf_crypto}/nrf_crypto_rng.c"
        "${nrf_crypto}/nrf_crypto_hash.c"
        "${nrf_crypto}/nrf_crypto_aes.c"
        "${nrf_crypto}/nrf_crypto_aes_shared.c"
        "${nrf_crypto}/nrf_crypto_ecc.c"
        "${nrf_crypto}/nrf_crypto_ecdh.c"
        "${nrf_crypto}/nrf_crypto_ecdsa.c"
        "${nrf_crypto}/nrf_crypto_eddsa.c"
        "${cc310_backend}/cc310_backend_init.c"
        "${cc310_backend}/cc310_backend_mutex.c"
        "${cc310_backend}/cc310_backend_shared.c"
        "${cc310_backend}/cc310_backend_rng.c"
        "${cc310_backend}/cc310_backend_hash.c"
        "${cc310_backend}/cc310_backend_aes.c"
        "${cc310_backend}/cc310_backend_ecc.c"
        "${cc310_backend}/cc310_backend_ecdh.c"
        "${cc310_backend}/cc310_backend_ecdsa.c"
        "${cc310_backend}/cc310_backend_eddsa.c"
)

set_target_properties(nrf5-sdk PROPERTIES C_STANDARD 11)
target_compile_definitions(nrf5-sdk PRIVATE __STARTUP_CLEAR_BSS __START=main)

add_library(nrf5-sdk-headers INTERFACE)
target_compile_definitions(nrf5-sdk-headers INTERFACE NRF52840_XXAA)
target_link_libraries(nrf5-sdk PUBLIC nrf5-sdk-headers "${CC310}")

target_include_directories(nrf5-sdk-headers INTERFACE "${BOARD_DIR}")
target_include_directories(nrf5-sdk-headers SYSTEM INTERFACE
        "${nrf_crypto}"
        "${cc310_backend}"
        # The SDK's dispatcher headers include every backend's declarations.
        "${nrf_crypto}/backend/cc310_bl"
        "${nrf_crypto}/backend/cifra"
        "${nrf_crypto}/backend/mbedtls"
        "${nrf_crypto}/backend/micro_ecc"
        "${nrf_crypto}/backend/nrf_hw"
        "${nrf_crypto}/backend/nrf_sw"
        "${nrf_crypto}/backend/oberon"
        "${nrf_crypto}/backend/optiga"
        "${nrf_sdk}/components/boards"
        "${nrf_sdk}/components/drivers_nrf/nrf_soc_nosd"
        "${nrf_sdk}/components/libraries/atomic"
        "${nrf_sdk}/components/libraries/delay"
        "${nrf_sdk}/components/libraries/experimental_section_vars"
        "${nrf_sdk}/components/libraries/log"
        "${nrf_sdk}/components/libraries/log/src"
        "${nrf_sdk}/components/libraries/mutex"
        "${nrf_sdk}/components/libraries/stack_info"
        "${nrf_sdk}/components/libraries/strerror"
        "${nrf_sdk}/components/libraries/util"
        "${nrf_sdk}/components/toolchain/cmsis/include"
        "${nrf_sdk}/external/nrf_cc310/include"
        "${nrf_sdk}/integration/nrfx"
        "${nrf_sdk}/modules/nrfx"
        "${nrf_sdk}/modules/nrfx/drivers/include"
        "${nrf_sdk}/modules/nrfx/hal"
        "${nrf_sdk}/modules/nrfx/mdk"
        "${nrf_sdk}/modules/nrfx/soc"
)
