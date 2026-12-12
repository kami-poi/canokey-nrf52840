/*
 * canokey-nrf52840 nrf52840.ld
 * Copyright (C)  2026  kami-poi
 *
 * This program is free software: you can redistribute it and/or modify
 * it under the terms of the GNU Lesser General Public License as published by
 * the Free Software Foundation, either version 3 of the License, or
 * (at your option) any later version.
 *
 * This program is distributed in the hope that it will be useful,
 * but WITHOUT ANY WARRANTY; without even the implied warranty of
 * MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
 * GNU General Public License for more details.
 *
 * You should have received a copy of the GNU Lesser General Public License
 * along with this program.  If not, see <https://www.gnu.org/licenses/>.
 */

/* SPDX-License-Identifier: LGPL-3.0-or-later */
ENTRY(Reset_Handler)

MEMORY
{
    /* PCA10059 with the Nordic MBR and bootloader. */
    FLASH (rx) : ORIGIN = 0x00001000, LENGTH = 0x0009f000
    STORAGE (r) : ORIGIN = 0x000a0000, LENGTH = 0x00040000
    RAM (rwx) : ORIGIN = 0x20000008, LENGTH = 0x0003fff8
}

PHDRS
{
    flash PT_LOAD FLAGS(5);
    data PT_LOAD FLAGS(6);
    bss PT_LOAD FLAGS(6);
    tls PT_TLS;
}

__flash_page_size = 0x1000;
__lfs_begin = ORIGIN(STORAGE);
__config_begin = ORIGIN(STORAGE) + LENGTH(STORAGE) - 2 * __flash_page_size;
__lfs_end = __config_begin;
__StackTop = ORIGIN(RAM) + LENGTH(RAM);
__StackLimit = __StackTop - 0x4000;

SECTIONS
{
    .text :
    {
        KEEP(*(.isr_vector))
        *(.text .text.*)
        *(.rodata .rodata.*)
        . = ALIGN(4);
        __start_crypto_data = .;
        KEEP(*(.crypto_data))
        __stop_crypto_data = .;
    } > FLASH :flash
    ASSERT(__stop_crypto_data > __start_crypto_data, "nrf_crypto backend registration is missing")

    .ARM.extab : { *(.ARM.extab*) } > FLASH :flash
    .ARM.exidx :
    {
        __exidx_start = .;
        *(.ARM.exidx*)
        __exidx_end = .;
    } > FLASH :flash

    .data : ALIGN(8)
    {
        __data_start__ = .;
        *(.data .data.*)
        . = ALIGN(4);
    } > RAM AT > FLASH :data
    __etext = LOADADDR(.data);

    .tdata : ALIGN(8)
    {
        *(.tdata .tdata.*)
        . = ALIGN(4);
        __data_end__ = .;
    } > RAM AT > FLASH :data :tls

    .tbss (NOLOAD) :
    {
        *(.tbss .tbss.* .tcommon)
    } > RAM :bss :tls

    __bss_start__ = ADDR(.tbss);
    __tls_start = SIZEOF(.tdata) ? ADDR(.tdata) : ADDR(.tbss);
    __arm32_tls_tcb_offset = MAX(8, MAX(ALIGNOF(.tdata), ALIGNOF(.tbss)));
    ASSERT(SIZEOF(.tdata) == 0 || LOADADDR(.tdata) - LOADADDR(.data) == ADDR(.tdata) - ADDR(.data),
           "TLS data must be included in the startup copy")

    .bss (NOLOAD) : ALIGN(8)
    {
        *(.bss .bss.* COMMON)
        . = ALIGN(8);
        __bss_end__ = .;
    } > RAM :bss

    __heap_start = __bss_end__;
    __heap_end = __StackLimit;
    ASSERT(__heap_start <= __heap_end, "Application RAM overlaps the reserved stack")

    /DISCARD/ : { *(.stack .heap) }
}
