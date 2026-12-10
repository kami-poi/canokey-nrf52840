/*
 * canokey-nrf52840 usb.c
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

#include <device.h>
#include <nrfx_usbd.h>
#include <usb_device.h>
#include <usbd_core.h>

static bool usb_requested, usb_powered, usb_started;
static const uint8_t* ep0_in_data;
static uint8_t* ep0_out_data;
static uint16_t ep0_in_size, ep0_out_size;
static uint16_t out_lengths[8];

static void usb_setup(USBD_HandleTypeDef* device)
{
    nrfx_usbd_setup_t setup;
    nrfx_usbd_setup_get(&setup);
    uint8_t bytes[8] = {
        setup.bmRequestType, setup.bRequest,
        (uint8_t)setup.wValue, (uint8_t)(setup.wValue >> 8),
        (uint8_t)setup.wIndex, (uint8_t)(setup.wIndex >> 8),
        (uint8_t)setup.wLength, (uint8_t)(setup.wLength >> 8),
    };
    USBD_LL_SetupStage(device, bytes);
}

static void usb_transfer_complete(const nrfx_usbd_evt_t* event)
{
    const nrfx_usbd_ep_t address = event->data.eptransfer.ep;
    const uint8_t endpoint = NRF_USBD_EP_NR_GET(address);
    if (event->data.eptransfer.status != NRFX_USBD_EP_OK || endpoint >= 8)
        return;

    if (NRF_USBD_EPIN_CHECK(address))
    {
        uint8_t* next = nullptr;

        if (endpoint == 0 && ep0_in_data)
            next = (uint8_t*)(ep0_in_data + ep0_in_size);

        USBD_LL_DataInStage(&usb_device, endpoint, next);
    }
    else
    {
        size_t received = 0;
        nrfx_usbd_ep_status_get(address, &received);
        out_lengths[endpoint] = (uint16_t)received;

        if (endpoint == 0 && received != ep0_out_size)
        {
            nrfx_usbd_setup_stall();
            return;
        }

        uint8_t* next = endpoint == 0 && ep0_out_data ? ep0_out_data + received : nullptr;
        USBD_LL_DataOutStage(&usb_device, endpoint, next);
    }
}

static void usb_event(const nrfx_usbd_evt_t* event)
{
    switch (event->type)
    {
    case NRFX_USBD_EVT_RESET:
        USBD_LL_SetSpeed(&usb_device, USBD_SPEED_FULL);
        USBD_LL_Reset(&usb_device);
        break;
    case NRFX_USBD_EVT_SETUP:
        usb_setup(&usb_device);
        break;
    case NRFX_USBD_EVT_EPTRANSFER:
        usb_transfer_complete(event);
        break;
    default:
        break;
    }
}

void platform_usb_poll(void)
{
    if (!usb_requested)
        return;

    const uint32_t power = NRF_POWER->USBREGSTATUS;
    if ((power & POWER_USBREGSTATUS_VBUSDETECT_Msk) == 0)
    {
        if (usb_powered)
        {
            nrfx_usbd_disable();
            NRF_CLOCK->TASKS_HFCLKSTOP = 1;
            usb_powered = false;
            usb_started = false;
            USBD_LL_DevDisconnected(&usb_device);
        }

        return;
    }

    if (!usb_powered)
    {
        NRF_CLOCK->TASKS_HFCLKSTART = 1;
        nrfx_usbd_enable();
        usb_powered = true;
    }

    const uint32_t clock = NRF_CLOCK->HFCLKSTAT;
    const bool crystal_running = (clock & CLOCK_HFCLKSTAT_STATE_Msk) && (clock & CLOCK_HFCLKSTAT_SRC_Msk);

    if (!usb_started && crystal_running && (power & POWER_USBREGSTATUS_OUTPUTRDY_Msk))
    {
        nrfx_usbd_start(false);
        usb_started = true;
    }
}

USBD_StatusTypeDef USBD_LL_Init(USBD_HandleTypeDef* device)
{
    UNUSED(device);
    return nrfx_usbd_init(usb_event) == NRFX_SUCCESS ? USBD_OK : USBD_FAIL;
}

USBD_StatusTypeDef USBD_LL_DeInit(USBD_HandleTypeDef* device)
{
    USBD_LL_Stop(device);
    nrfx_usbd_uninit();
    return USBD_OK;
}

USBD_StatusTypeDef USBD_LL_Start(USBD_HandleTypeDef* device)
{
    UNUSED(device);
    usb_requested = true;
    return USBD_OK;
}

USBD_StatusTypeDef USBD_LL_Stop(USBD_HandleTypeDef* device)
{
    UNUSED(device);
    usb_requested = false;
    if (usb_powered)
        nrfx_usbd_disable();
    usb_powered = false;
    usb_started = false;
    return USBD_OK;
}

USBD_StatusTypeDef USBD_LL_OpenEP(USBD_HandleTypeDef* device, uint8_t address, uint8_t type, uint16_t max_packet)
{
    UNUSED(device);
    UNUSED(type);
    nrfx_usbd_ep_max_packet_size_set((nrfx_usbd_ep_t)address, max_packet);
    nrfx_usbd_ep_enable((nrfx_usbd_ep_t)address);
    return USBD_OK;
}

USBD_StatusTypeDef USBD_LL_CloseEP(USBD_HandleTypeDef* device, uint8_t address)
{
    UNUSED(device);
    nrfx_usbd_ep_disable((nrfx_usbd_ep_t)address);
    return USBD_OK;
}

USBD_StatusTypeDef USBD_LL_FlushEP(USBD_HandleTypeDef* device, uint8_t address)
{
    UNUSED(device);
    nrfx_usbd_ep_abort((nrfx_usbd_ep_t)address);
    return USBD_OK;
}

USBD_StatusTypeDef USBD_LL_StallEP(USBD_HandleTypeDef* device, uint8_t address)
{
    UNUSED(device);

    if (NRF_USBD_EP_NR_GET(address) == 0)
    {
        nrfx_usbd_setup_stall();
    }
    else
    {
        nrfx_usbd_ep_stall((nrfx_usbd_ep_t)address);
    }

    return USBD_OK;
}

USBD_StatusTypeDef USBD_LL_ClearStallEP(USBD_HandleTypeDef* device, uint8_t address)
{
    UNUSED(device);

    if (NRF_USBD_EP_NR_GET(address))
    {
        nrfx_usbd_ep_stall_clear((nrfx_usbd_ep_t)address);
        nrfx_usbd_ep_dtoggle_clear((nrfx_usbd_ep_t)address);
    }

    return USBD_OK;
}

uint8_t USBD_LL_IsStallEP(USBD_HandleTypeDef* device, uint8_t address)
{
    UNUSED(device);
    return NRF_USBD_EP_NR_GET(address) != 0 && nrfx_usbd_ep_stall_check((nrfx_usbd_ep_t)address);
}

USBD_StatusTypeDef USBD_LL_SetUSBAddress(USBD_HandleTypeDef* device, uint8_t address)
{
    UNUSED(device);
    UNUSED(address);
    /* The nRF52840 USBD peripheral handles SET_ADDRESS in hardware. */
    return USBD_OK;
}

static USBD_StatusTypeDef transfer_status(nrfx_err_t status)
{
    if (status == NRFX_SUCCESS)
        return USBD_OK;

    return status == NRFX_ERROR_BUSY ? USBD_BUSY : USBD_FAIL;
}

USBD_StatusTypeDef USBD_LL_Transmit(USBD_HandleTypeDef* device, uint8_t endpoint, const uint8_t* data, uint16_t size)
{
    static const uint8_t zero;
    endpoint = NRF_USBD_EP_NR_GET(endpoint);

    if (endpoint == 0)
    {
        if (device->ep0_state == USBD_EP0_STATUS_IN)
        {
            nrfx_usbd_setup_clear();
            return USBD_OK;
        }
        ep0_in_data = data;
        ep0_in_size = MIN(size, USB_MAX_EP0_SIZE);
        size = ep0_in_size;
    }

    const nrfx_usbd_transfer_t transfer = {.p_data.tx = data ? data : &zero, .size = size};
    return transfer_status(nrfx_usbd_ep_transfer(NRFX_USBD_EPIN(endpoint), &transfer));
}

USBD_StatusTypeDef USBD_LL_PrepareReceive(USBD_HandleTypeDef* device, uint8_t endpoint, uint8_t* data, uint16_t size)
{
    endpoint = NRF_USBD_EP_NR_GET(endpoint);

    if (endpoint == 0)
    {
        if (size == 0)
        {
            /* The controller handles the status stage. The core also passes a zero
             * length while a multi-packet IN data stage is still in progress. */
            if (device->ep0_state == USBD_EP0_STATUS_OUT)
                nrfx_usbd_setup_clear();
            return USBD_OK;
        }

        ep0_out_data = data;
        ep0_out_size = MIN(size, USB_MAX_EP0_SIZE);
        size = ep0_out_size;
    }

    const nrfx_usbd_transfer_t transfer = {.p_data.rx = data, .size = size};
    const nrfx_err_t status = nrfx_usbd_ep_transfer(NRFX_USBD_EPOUT(endpoint), &transfer);
    if (endpoint == 0 && status == NRFX_SUCCESS)
        nrfx_usbd_setup_data_clear();
    return transfer_status(status);
}

uint32_t USBD_LL_GetRxDataSize(USBD_HandleTypeDef* device, uint8_t address)
{
    UNUSED(device);
    const uint8_t endpoint = NRF_USBD_EP_NR_GET(address);
    return endpoint < 8 ? out_lengths[endpoint] : 0;
}

void USBD_LL_Delay(uint32_t delay)
{
    device_delay((int)delay);
}

void USBD_LL_Init_Done(void)
{
}
