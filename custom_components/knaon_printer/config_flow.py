"""Config flow: the printer is found over Bluetooth, options describe the paper."""

from __future__ import annotations

from typing import Any

import voluptuous as vol
from homeassistant.components.bluetooth import (
    BluetoothServiceInfoBleak,
    async_discovered_service_info,
)
from homeassistant.config_entries import ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.const import CONF_ADDRESS
from homeassistant.core import callback

from .const import (
    CONF_DELAY,
    CONF_DENSITY,
    CONF_DIRECTION,
    CONF_GAP,
    CONF_HEIGHT,
    CONF_INVERT,
    CONF_OFFSET_X,
    CONF_OFFSET_Y,
    CONF_WIDTH,
    DEFAULTS,
    DOMAIN,
    SERVICE_UUID,
)


class KnaonConfigFlow(ConfigFlow, domain=DOMAIN):
    """Add a printer."""

    VERSION = 1

    def __init__(self) -> None:
        self._info: BluetoothServiceInfoBleak | None = None

    async def async_step_bluetooth(
        self, discovery_info: BluetoothServiceInfoBleak
    ) -> ConfigFlowResult:
        await self.async_set_unique_id(discovery_info.address)
        self._abort_if_unique_id_configured()
        self._info = discovery_info
        self.context["title_placeholders"] = {"name": discovery_info.name}
        return await self.async_step_confirm()

    async def async_step_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        assert self._info is not None
        if user_input is not None:
            return self.async_create_entry(
                title=self._info.name, data={CONF_ADDRESS: self._info.address}
            )
        self._set_confirm_only()
        return self.async_show_form(
            step_id="confirm", description_placeholders={"name": self._info.name}
        )

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        found = {
            i.address: i.name
            for i in async_discovered_service_info(self.hass, connectable=True)
            if i.name.startswith("Y813BT") or SERVICE_UUID in i.service_uuids
        }
        if user_input is not None:
            address = user_input[CONF_ADDRESS]
            await self.async_set_unique_id(address, raise_on_progress=False)
            self._abort_if_unique_id_configured()
            return self.async_create_entry(
                title=found.get(address, address), data={CONF_ADDRESS: address}
            )
        if not found:
            return self.async_abort(reason="no_devices_found")
        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema({vol.Required(CONF_ADDRESS): vol.In(found)}),
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry) -> OptionsFlow:
        return KnaonOptionsFlow()


class KnaonOptionsFlow(OptionsFlow):
    """Paper and print settings."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        if user_input is not None:
            return self.async_create_entry(data=user_input)
        now = {**DEFAULTS, **self.config_entry.options}
        number = vol.Coerce(float)
        schema = {
            vol.Required(CONF_WIDTH, default=now[CONF_WIDTH]): vol.All(
                number, vol.Range(min=25, max=108)
            ),
            vol.Required(CONF_HEIGHT, default=now[CONF_HEIGHT]): vol.All(
                number, vol.Range(min=40, max=300)
            ),
            vol.Required(CONF_GAP, default=now[CONF_GAP]): vol.All(
                number, vol.Range(min=0, max=10)
            ),
            vol.Required(CONF_OFFSET_X, default=now[CONF_OFFSET_X]): vol.All(
                number, vol.Range(min=-10, max=10)
            ),
            vol.Required(CONF_OFFSET_Y, default=now[CONF_OFFSET_Y]): vol.All(
                number, vol.Range(min=-10, max=10)
            ),
            vol.Required(CONF_DENSITY, default=now[CONF_DENSITY]): vol.All(
                vol.Coerce(int), vol.Range(min=0, max=15)
            ),
            vol.Required(CONF_DIRECTION, default=now[CONF_DIRECTION]): vol.In([0, 1]),
            vol.Required(CONF_DELAY, default=now[CONF_DELAY]): vol.All(
                vol.Coerce(int), vol.Range(min=0, max=200)
            ),
            vol.Required(CONF_INVERT, default=now[CONF_INVERT]): bool,
        }
        return self.async_show_form(step_id="init", data_schema=vol.Schema(schema))
