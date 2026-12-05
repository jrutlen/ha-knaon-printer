"""Send bytes to the printer over its BLE serial service."""

from __future__ import annotations

import asyncio
import logging
from contextlib import suppress
from typing import Any

from bleak.backends.characteristic import BleakGATTCharacteristic
from bleak.exc import BleakError
from bleak_retry_connector import BleakClientWithServiceCache, establish_connection
from homeassistant.components import bluetooth
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError

from .const import WRITE_UUID

_LOGGER = logging.getLogger(__name__)

MAX_PACKET = 180


async def _connect(
    hass: HomeAssistant, address: str, write_uuid: str
) -> tuple[BleakClientWithServiceCache, BleakGATTCharacteristic]:
    """Connect and find the write characteristic.

    Bleak's service cache is not used: after a dropped first connection it held
    an incomplete table, and every later connection reused it.
    """
    seen: list[str] = []
    for _ in range(3):
        device = bluetooth.async_ble_device_from_address(
            hass, address, connectable=True
        )
        if device is None:
            raise HomeAssistantError(
                f"Printer {address} is not visible over Bluetooth. Is it on, and is "
                "the phone app disconnected from it?"
            )
        client = await establish_connection(
            BleakClientWithServiceCache,
            device,
            device.name or address,
            max_attempts=4,
            use_services_cache=False,
        )
        write = client.services.get_characteristic(write_uuid)
        if write is not None:
            return client, write
        seen = [s.uuid for s in client.services]
        _LOGGER.debug("No %s, clearing cache. Services: %s", write_uuid, seen)
        with suppress(BleakError, TimeoutError, OSError):
            await client.clear_cache()
        with suppress(BleakError, TimeoutError, OSError):
            await client.disconnect()
        await asyncio.sleep(1)
    raise HomeAssistantError(f"Printer has no {write_uuid}. Services found: {seen}")


def pace(delay: float, length: int) -> float:
    """Seconds to wait after a packet: `delay` for every 20 bytes sent."""
    return delay * length / 20


async def exchange(
    hass: HomeAssistant,
    address: str,
    payloads: list[bytes],
    *,
    delay: float,
    listen: float = 2.0,
    write_uuid: str = WRITE_UUID,
) -> dict[str, Any]:
    """Connect, send the payloads, and return what the printer said."""
    replies: list[bytes] = []
    client = None
    try:
        client, write = await _connect(hass, address, write_uuid)
        service = client.services.get_service(write.service_handle)
        for char in service.characteristics if service else []:
            if {"notify", "indicate"} & set(char.properties):
                await client.start_notify(char, lambda _c, d: replies.append(bytes(d)))

        no_response = "write-without-response" in write.properties
        # Usually 20, but some adapters negotiate up to MAX_PACKET.
        size = min(MAX_PACKET, write.max_write_without_response_size)
        for payload in payloads:
            for i in range(0, len(payload), size):
                chunk = payload[i : i + size]
                await client.write_gatt_char(write, chunk, response=not no_response)
                if no_response:
                    # The delay is per 20 bytes. Pacing by packet let big packets
                    # outrun the printer's buffer, which dropped the end of one job
                    # and merged it with the next label.
                    await asyncio.sleep(pace(delay, len(chunk)))
        # Also lets queued packets leave before the disconnect.
        await asyncio.sleep(listen)

        return {
            "bytes_sent": sum(map(len, payloads)),
            "packet_size": size,
            "replies_hex": [r.hex() for r in replies],
            "replies_text": [r.decode("ascii", "replace") for r in replies],
            "gatt": {
                s.uuid: {c.uuid: list(c.properties) for c in s.characteristics}
                for s in client.services
            },
        }
    except (BleakError, TimeoutError, OSError) as err:
        raise HomeAssistantError(
            f"Bluetooth error talking to the printer: {err}"
        ) from err
    finally:
        if client is not None:
            with suppress(BleakError, TimeoutError, OSError):
                await client.disconnect()
