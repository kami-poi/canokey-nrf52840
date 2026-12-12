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

cmake_minimum_required(VERSION 4.4)

set(CANOKEY_VERSIONS_FILE "${CMAKE_CURRENT_SOURCE_DIR}/cmake/versions.cmake")
include("${CANOKEY_VERSIONS_FILE}")

project(canokey-nrf52840 VERSION "${CANOKEY_ADMIN_FIRMWARE_VERSION}" LANGUAGES C ASM)
set(CMAKE_C_STANDARD 23)

set(CACHE{CANOKEY_CORE_DIR}
        TYPE INTERNAL
        HELP "CanoKey Core checkout"
        VALUE "${CMAKE_CURRENT_SOURCE_DIR}/deps/canokey-core"
)
if (NOT EXISTS "${CANOKEY_CORE_DIR}/canokey-crypto/CMakeLists.txt"
        OR NOT EXISTS "${CANOKEY_CORE_DIR}/littlefs/lfs.c"
        OR NOT EXISTS "${CANOKEY_CORE_DIR}/tinycbor/src/cbor.h")
    message(FATAL_ERROR "CanoKey Core dependencies are missing. Run git submodule update --init --recursive.")
endif ()

# User Configs
set(CACHE{BOARD}
        TYPE STRING
        HELP "Building target board"
        VALUE "pca10059"
)
set(BOARD_DIR "${CMAKE_CURRENT_SOURCE_DIR}/boards/${BOARD}" CACHE INTERNAL "") # This is not user config.

set(CACHE{TF_PSA_CRYPTO_CONFIG_FILE}
        TYPE FILEPATH
        HELP "TF-PSA-Crypto board configuration"
        VALUE "${BOARD_DIR}/crypto_config.h"
)

option(ENABLE_NFC "Enable NFC support" OFF)

option(ENABLE_DEBUG_OUTPUT "Enable debug output" OFF)
# End of User Configs

set(PRODUCT_NAME "CanoKey nRF52840")
set(GEN_FILES ON CACHE BOOL "Generate TF-PSA-Crypto sources")

add_compile_options(-Wall -ffunction-sections -fdata-sections $<$<AND:$<CONFIG:Debug>,$<COMPILE_LANGUAGE:C>>:-Og>)

add_subdirectory("${CANOKEY_CORE_DIR}" canokey-core EXCLUDE_FROM_ALL)
include(deps/nrf5_sdk/nRF5_SDK.cmake)

add_executable(canokey-nrf52840
        src/crypto/aes.c
        src/crypto/cryptocell.c
        src/crypto/ecc.c
        src/crypto/hash.c
        src/crypto/rand.c
        src/admin.c
        src/device.c
        src/main.c
        src/storage.c
        src/usb.c
)

target_compile_definitions(canokey-nrf52840 PRIVATE
        "CANOKEY_ADMIN_FIRMWARE_VERSION=\"${CANOKEY_ADMIN_FIRMWARE_VERSION}\""
        "CANOKEY_ADMIN_HW_VARIANT=\"${PRODUCT_NAME} (${BOARD})\""
)

target_include_directories(canokey-nrf52840 PRIVATE "${CMAKE_CURRENT_SOURCE_DIR}/src")

set_target_properties(canokey-nrf52840 PROPERTIES SUFFIX ".elf")
target_link_options(canokey-nrf52840 PRIVATE
        -nostartfiles
        "LINKER:--gc-sections,-Map,${CMAKE_CURRENT_BINARY_DIR}/canokey-nrf52840.map"
)

# Provide inline CryptoCell SHA-1 and SHA-256 state to canokey-crypto and its callers.
# Upstream sha.c still supplies the PSA SHA-512 implementation.
target_include_directories(canokey-crypto BEFORE PUBLIC "${CMAKE_CURRENT_SOURCE_DIR}/src/crypto/sha-api")
target_link_libraries(canokey-crypto nrf5-sdk-headers)
set_property(SOURCE "${CANOKEY_CORE_DIR}/canokey-crypto/src/sha.c"
        TARGET_DIRECTORY canokey-crypto APPEND PROPERTY COMPILE_DEFINITIONS CANOKEY_USE_PSA_SHA_API)

# These protocol callers encode only X. The public ecdh() API still returns
# both coordinates for short Weierstrass curves.
set_property(SOURCE
        "${CANOKEY_CORE_DIR}/applets/ctap/secret.c"
        "${CANOKEY_CORE_DIR}/applets/openpgp/openpgp.c"
        "${CANOKEY_CORE_DIR}/applets/piv/piv.c"
        TARGET_DIRECTORY canokey-core APPEND PROPERTY COMPILE_DEFINITIONS ecdh=cc310_ecdh_x)

foreach (primitive IN ITEMS aes_crypt K__short_weierstrass_generate K__short_weierstrass_sign ecc_sign)
    target_link_options(canokey-nrf52840 PRIVATE "LINKER:--wrap=${primitive}")
endforeach ()

target_link_libraries(canokey-nrf52840 PRIVATE canokey-core nrf5-sdk dummyhost)

add_subdirectory("${BOARD_DIR}")

set(firmware_hex "${CMAKE_CURRENT_BINARY_DIR}/canokey-nrf52840.hex")
add_custom_command(TARGET canokey-nrf52840 POST_BUILD
        COMMAND "${CMAKE_OBJCOPY}" -O ihex "$<TARGET_FILE:canokey-nrf52840>" "${firmware_hex}"
        BYPRODUCTS "${firmware_hex}"
        VERBATIM
)

if (BOARD STREQUAL "pca10059")
    find_program(NRFUTIL_EXECUTABLE NAMES nrfutil
            PATHS "$ENV{NRFUTIL_HOME}" "$ENV{HOME}/.nrfutil" "$ENV{USERPROFILE}/.nrfutil"
            PATH_SUFFIXES bin
            NO_CMAKE_FIND_ROOT_PATH
            DOC "Path to the Nordic nRF Util executable"
    )

    if (NRFUTIL_EXECUTABLE)
        # Both legacy nRF Util and the nrf5sdk-tools module provide the pkg command.
        execute_process(
                COMMAND "${NRFUTIL_EXECUTABLE}" pkg generate --help
                RESULT_VARIABLE nrfutil_pkg_result
                OUTPUT_QUIET
                ERROR_VARIABLE nrfutil_pkg_error
        )
        if (nrfutil_pkg_result STREQUAL "0")
            set(dfu_package "${CMAKE_CURRENT_BINARY_DIR}/canokey-nrf52840-dfu.zip")
            add_custom_command(TARGET canokey-nrf52840 POST_BUILD
                    COMMAND "${NRFUTIL_EXECUTABLE}" pkg generate
                    --hw-version 52 --sd-req 0x00 --application-version "${NRF5_DFU_APPLICATION_VERSION}"
                    --application "${firmware_hex}" "${dfu_package}"
                    BYPRODUCTS "${dfu_package}"
                    COMMENT "Generating PCA10059 DFU package"
                    VERBATIM
            )
        else ()
            string(STRIP "${nrfutil_pkg_error}" nrfutil_pkg_error)
            message(STATUS "Skipping PCA10059 DFU package: nrfutil pkg generate is unavailable. "
                    "For nRF Util 7 or later, install it with 'nrfutil install nrf5sdk-tools'.\n"
                    "${nrfutil_pkg_error}")
        endif ()
    else ()
        message(STATUS "Skipping PCA10059 DFU package: nrfutil not found. "
                "Add it to PATH or set NRFUTIL_EXECUTABLE.")
    endif ()
endif ()
