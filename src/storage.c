/*
 * canokey-nrf52840 storage.c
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
#include "platform.h"

#include <fs.h>
#include <nrf.h>
#include <platform-config.h>
#include <string.h>

enum { FLASH_PAGE_SIZE = 0x1000 }; // 4 KB

extern uint8_t __lfs_begin[], __lfs_end[], __config_begin[];

static void flash_mode(uint32_t mode)
{
    NRF_NVMC->CONFIG = mode;

    while (NRF_NVMC->READY == 0)
    {
    }
}

static void flash_erase(uintptr_t address)
{
    flash_mode(NVMC_CONFIG_WEN_Een);
    NRF_NVMC->ERASEPAGE = address;

    while (NRF_NVMC->READY == 0)
    {
    }

    flash_mode(NVMC_CONFIG_WEN_Ren);
}

static void flash_program(uintptr_t address, const void* data, const size_t len)
{
    const uint8_t* bytes = data;

    flash_mode(NVMC_CONFIG_WEN_Wen);

    for (size_t offset = 0; offset < len; offset += sizeof(uint32_t))
    {
        uint32_t word;

        memcpy(&word, bytes + offset, sizeof(word));
        *(volatile uint32_t*)(address + offset) = word;

        while (NRF_NVMC->READY == 0)
        {
        }
    }

    flash_mode(NVMC_CONFIG_WEN_Ren);
}

static bool flash_is_erased(uintptr_t begin, uintptr_t end)
{
    for (uintptr_t address = begin; address < end; address += sizeof(uint32_t))
    {
        if (*(const uint32_t*)address != UINT32_MAX) return false;
    }

    return true;
}

static int lfs_flash_read(const struct lfs_config* cfg, lfs_block_t block, const lfs_off_t off, void* buf,
                          const lfs_size_t len)
{
    if (block >= cfg->block_count || off > cfg->block_size || len > cfg->block_size - off)
        return LFS_ERR_INVAL;
    memcpy(buf, __lfs_begin + block * cfg->block_size + off, len);
    return 0;
}

static int lfs_flash_program(const struct lfs_config* cfg, lfs_block_t block, const lfs_off_t off,
                             const void* buf, const lfs_size_t len)
{
    if (block >= cfg->block_count || off > cfg->block_size || len > cfg->block_size - off || (off | len) % 4)
        return LFS_ERR_INVAL;
    flash_program((uintptr_t)__lfs_begin + block * cfg->block_size + off, buf, len);
    return 0;
}

static int lfs_flash_erase(const struct lfs_config* cfg, lfs_block_t block)
{
    if (block >= cfg->block_count)
        return LFS_ERR_INVAL;
    flash_erase((uintptr_t)__lfs_begin + block * cfg->block_size);
    return 0;
}

static int lfs_flash_sync(const struct lfs_config* cfg)
{
    (void)cfg;
    return 0;
}

static uint8_t read_cache[LFS_CACHE_SIZE], program_cache[LFS_CACHE_SIZE], lookahead[16];
static struct lfs_config lfs_config = {
    .read = lfs_flash_read,
    .prog = lfs_flash_program,
    .erase = lfs_flash_erase,
    .sync = lfs_flash_sync,
    .read_size = 4,
    .prog_size = 4,
    .block_size = FLASH_PAGE_SIZE,
    .block_cycles = 500,
    .cache_size = LFS_CACHE_SIZE,
    .lookahead_size = sizeof(lookahead),
    .read_buffer = read_cache,
    .prog_buffer = program_cache,
    .lookahead_buffer = lookahead,
};

int platform_storage_init(void)
{
    const uintptr_t begin = (uintptr_t)__lfs_begin;
    const uintptr_t end = (uintptr_t)__lfs_end;
    if (NRF_FICR->CODEPAGESIZE != FLASH_PAGE_SIZE)
        return LFS_ERR_INVAL;
    lfs_config.block_count = (end - begin) / FLASH_PAGE_SIZE;

    int result = fs_mount(&lfs_config);
    if (result == LFS_ERR_CORRUPT && flash_is_erased(begin, end))
    {
        result = fs_format(&lfs_config);
        if (result == 0)
            result = fs_mount(&lfs_config);
    }
    return result;
}

#define CONFIG_MAGIC UINT32_C(0x434b5043)

typedef struct
{
    uint32_t magic;
    uint32_t generation;
    uint8_t data[PLATFORM_CONFIG_PAGE_SIZE];
} config_record_t;

static const config_record_t* config_slot(unsigned index)
{
    return (const config_record_t*)((uintptr_t)__config_begin + index * FLASH_PAGE_SIZE);
}

static const config_record_t* latest_config(void)
{
    const config_record_t* first = config_slot(0);
    const config_record_t* second = config_slot(1);

    if (first->magic != CONFIG_MAGIC)
        return second->magic == CONFIG_MAGIC ? second : nullptr;
    if (second->magic != CONFIG_MAGIC)
        return first;

    return (int32_t)(second->generation - first->generation) > 0 ? second : first;
}

int platform_config_page_read(size_t off, void* buf, size_t len)
{
    if (!buf || off > PLATFORM_CONFIG_PAGE_SIZE || len > PLATFORM_CONFIG_PAGE_SIZE - off)
        return -1;

    const config_record_t* record = latest_config();
    if (!record)
    {
        memset(buf, 0xff, len);
    }
    else
    {
        memcpy(buf, record->data + off, len);
    }
    return 0;
}

int platform_config_page_write(const void* page, size_t len)
{
    if (!page || len != PLATFORM_CONFIG_PAGE_SIZE)
        return -1;

    const config_record_t* previous = latest_config();
    const config_record_t* slot = config_slot(previous == config_slot(0) ? 1 : 0);
    const uint32_t generation = previous ? previous->generation + 1 : 0;
    const uint32_t magic = CONFIG_MAGIC;

    flash_erase((uintptr_t)slot);
    flash_program((uintptr_t)&slot->generation, &generation, sizeof(generation));
    flash_program((uintptr_t)slot->data, page, len);
    if (slot->generation != generation || memcmp(slot->data, page, len) != 0)
        return -1;

    /* Publish the new copy after it is complete. The previous slot is still readable. */
    flash_program((uintptr_t)&slot->magic, &magic, sizeof(magic));
    return slot->magic == magic ? 0 : -1;
}
