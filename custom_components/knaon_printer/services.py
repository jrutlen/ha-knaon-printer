"""The print actions."""

from __future__ import annotations

import asyncio
import base64
from collections.abc import Callable
from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import Any

import aiohttp
import voluptuous as vol
from homeassistant.config_entries import ConfigEntry, ConfigEntryState
from homeassistant.const import ATTR_DEVICE_ID, CONF_ADDRESS
from homeassistant.core import (
    HomeAssistant,
    ServiceCall,
    ServiceResponse,
    SupportsResponse,
    callback,
)
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.util import dt as dt_util
from imagespec import RenderContext, RenderError, render
from PIL import Image

from . import templates
from .ble import exchange
from .const import (
    CONF_DELAY,
    CONF_DENSITY,
    CONF_HEIGHT,
    CONF_WIDTH,
    DEFAULTS,
    DOMAIN,
    WRITE_UUID,
)
from .render import FONTS, checklist, encode, fit_image, label_size, on_label, png
from .templates import Event, Forecast, Weather, clean

# Countries that usually write 3 PM rather than 15:00
TWELVE_HOUR = {"AU", "CA", "EG", "IN", "MX", "MY", "NZ", "PH", "PK", "SA", "US"}

MAX_IMAGE_BYTES = 20 * 1024 * 1024

ROTATE = vol.All(vol.Coerce(int), vol.In([0, 90, 180, 270]))


def _whole(low: int, high: int) -> vol.All:
    return vol.All(vol.Coerce(int), vol.Range(min=low, max=high))


COMMON = {
    vol.Optional(ATTR_DEVICE_ID): cv.string,
    vol.Optional("copies", default=1): _whole(1, 50),
    vol.Optional(CONF_DENSITY): _whole(0, 15),
    vol.Optional("preview", default=False): cv.boolean,
}

PRINT_LABEL = vol.Schema(
    {
        **COMMON,
        vol.Required("payload"): vol.All(cv.ensure_list, [dict]),
        vol.Optional("width"): _whole(8, 4000),
        vol.Optional("height"): _whole(8, 4000),
        vol.Optional("rotate", default=0): ROTATE,
        vol.Optional("dither", default=False): cv.boolean,
    }
)

PRINT_IMAGE = vol.All(
    vol.Schema(
        {
            **COMMON,
            vol.Exclusive("url", "source"): cv.url,
            vol.Exclusive("path", "source"): cv.string,
            vol.Exclusive("image_entity", "source"): cv.entity_domain(
                ["camera", "image"]
            ),
            vol.Optional("rotate"): ROTATE,
            vol.Optional("dither", default=True): cv.boolean,
        }
    ),
    cv.has_at_least_one_key("url", "path", "image_entity"),
)

PRINT_LIST = vol.All(
    vol.Schema(
        {
            **COMMON,
            vol.Exclusive("todo_entity", "source"): cv.entity_domain("todo"),
            vol.Exclusive("items", "source"): vol.All(cv.ensure_list, [cv.string]),
            vol.Optional("title", default="Shopping List"): cv.string,
            vol.Optional("min_blank_lines", default=4): _whole(0, 50),
        }
    ),
    cv.has_at_least_one_key("todo_entity", "items"),
)

TIME_FORMAT = {vol.Optional("time_format"): vol.In(["12", "24"])}

PRINT_CALENDAR = vol.Schema(
    {
        **COMMON,
        **TIME_FORMAT,
        vol.Required("calendar_entity"): cv.entities_domain("calendar"),
        vol.Optional("view", default="day"): vol.In(["day", "week"]),
        vol.Optional("start_date"): cv.date,
        vol.Optional("days", default=7): _whole(1, 31),
        vol.Optional("first_hour", default=7): _whole(0, 23),
        vol.Optional("last_hour", default=21): _whole(1, 24),
    }
)

PRINT_WEATHER = vol.Schema(
    {
        **COMMON,
        **TIME_FORMAT,
        vol.Required("weather_entity"): cv.entity_domain("weather"),
        vol.Optional("view", default="today"): vol.In(["today", "week"]),
    }
)

PRINT_BRIEFING = vol.All(
    vol.Schema(
        {
            **COMMON,
            **TIME_FORMAT,
            vol.Optional("weather_entity"): cv.entity_domain("weather"),
            vol.Optional("calendar_entity"): cv.entities_domain("calendar"),
            vol.Optional("todo_entity"): cv.entities_domain("todo"),
        }
    ),
    cv.has_at_least_one_key("weather_entity", "calendar_entity", "todo_entity"),
)

PRINT_NOTE = vol.Schema(
    {
        **COMMON,
        vol.Required("message"): cv.string,
        vol.Optional("title", default=""): cv.string,
    }
)

PRINT_TAG = vol.Schema(
    {
        **COMMON,
        vol.Required("name"): cv.string,
        vol.Optional("qr", default=""): cv.string,
        vol.Optional("footer_left", default=""): cv.string,
        vol.Optional("footer_right", default=""): cv.string,
    }
)

PRINT_WIFI = vol.Schema(
    {
        **COMMON,
        vol.Required("ssid"): cv.string,
        vol.Optional("password", default=""): cv.string,
        vol.Optional("security", default="WPA"): vol.In(["WPA", "WEP", "nopass"]),
        vol.Optional("hidden", default=False): cv.boolean,
        vol.Optional("show_password", default=True): cv.boolean,
        vol.Optional("title", default="Wi-Fi"): cv.string,
    }
)

SEND_RAW = vol.Schema(
    {
        vol.Optional(ATTR_DEVICE_ID): cv.string,
        vol.Exclusive("text", "payload"): cv.string,
        vol.Exclusive("hex", "payload"): cv.string,
        vol.Optional("delay_ms", default=20): _whole(0, 200),
        vol.Optional("write_uuid", default=WRITE_UUID): cv.string,
        vol.Optional("listen", default=2.0): vol.All(
            vol.Coerce(float), vol.Range(min=0, max=30)
        ),
    }
)


def _find_printer(hass: HomeAssistant, call: ServiceCall) -> ConfigEntry:
    loaded = [
        e
        for e in hass.config_entries.async_entries(DOMAIN)
        if e.state is ConfigEntryState.LOADED
    ]
    if device_id := call.data.get(ATTR_DEVICE_ID):
        device = dr.async_get(hass).async_get(device_id)
        for entry in loaded:
            if device and entry.entry_id in device.config_entries:
                return entry
        raise ServiceValidationError(f"{device_id} is not a loaded KNAON printer")
    if len(loaded) == 1:
        return loaded[0]
    if loaded:
        raise ServiceValidationError("More than one printer is set up; pick a device")
    raise ServiceValidationError("No KNAON printer is set up")


def _local(value: Any) -> datetime:
    """An ISO date or time as naive local time."""
    parsed = dt_util.parse_datetime(str(value))
    if parsed is None:
        return datetime.combine(date.fromisoformat(str(value)), time())
    return dt_util.as_local(parsed).replace(tzinfo=None)


def _is_24h(hass: HomeAssistant, call: ServiceCall) -> bool:
    if chosen := call.data.get("time_format"):
        return chosen == "24"
    return hass.config.country not in TWELVE_HOUR


async def _ask(
    hass: HomeAssistant, domain: str, service: str, data: dict[str, Any], key: str
) -> dict[str, list[dict[str, Any]]]:
    """Call an action that answers per entity."""
    reply = await hass.services.async_call(
        domain, service, data, blocking=True, return_response=True
    )
    return {entity: answer[key] for entity, answer in (reply or {}).items()}


async def _read_todos(hass: HomeAssistant, entities: list[str]) -> list[str]:
    """Open items of the lists."""
    data = {"entity_id": entities, "status": ["needs_action"]}
    found = await _ask(hass, "todo", "get_items", data, "items")
    if missing := [e for e in entities if e not in found]:
        raise HomeAssistantError(f"Could not read {', '.join(missing)}")
    return [item["summary"] for e in entities for item in found[e]]


async def _read_events(
    hass: HomeAssistant, entities: list[str], start: date, days: int
) -> list[Event]:
    """Events of several calendars, without duplicates."""
    begin = datetime.combine(start, time(), dt_util.get_default_time_zone())
    data = {
        "entity_id": entities,
        "start_date_time": begin,
        "end_date_time": begin + timedelta(days=days),
    }
    found = await _ask(hass, "calendar", "get_events", data, "events")
    if missing := [e for e in entities if e not in found]:
        raise HomeAssistantError(f"Could not read {', '.join(missing)}")
    events = {
        Event(
            start=_local(raw["start"]),
            end=_local(raw["end"]),
            title=clean(raw.get("summary") or "") or "(no title)",
            all_day=len(str(raw["start"])) == 10,
            location=clean(raw.get("location") or ""),
        ): None
        for e in entities
        for raw in found[e]
    }
    return list(events)


async def _read_weather(hass: HomeAssistant, entity_id: str) -> Weather:
    """Current conditions plus the forecasts the entity offers."""
    state = hass.states.get(entity_id)
    if state is None or state.state in ("unavailable", "unknown"):
        raise HomeAssistantError(f"{entity_id} is not available")
    features = state.attributes.get("supported_features", 0)
    now = dt_util.now().replace(tzinfo=None)

    async def forecast(kind: str, bit: int, since: datetime) -> list[Forecast]:
        if not features & bit:
            return []
        data = {"entity_id": entity_id, "type": kind}
        found = await _ask(hass, "weather", "get_forecasts", data, "forecast")
        rows = [
            Forecast(
                when=_local(raw["datetime"]),
                condition=raw.get("condition"),
                temperature=raw.get("temperature"),
                low=raw.get("templow"),
                rain_chance=raw.get("precipitation_probability"),
            )
            for raw in found.get(entity_id, [])
        ]
        return [row for row in rows if row.when >= since]

    wind = state.attributes.get("wind_speed")
    unit = state.attributes.get("wind_speed_unit", "")
    return Weather(
        condition=state.state,
        temperature=state.attributes.get("temperature"),
        humidity=state.attributes.get("humidity"),
        wind="" if wind is None else f"{round(wind)} {unit}",
        hourly=await forecast("hourly", 2, now - timedelta(minutes=59)),
        daily=await forecast("daily", 1, datetime.combine(now.date(), time())),
    )


async def _read_image(hass: HomeAssistant, data: dict[str, Any]) -> bytes:
    """Load the picture for print_image."""
    if entity_id := data.get("image_entity"):
        if entity_id.startswith("camera."):
            from homeassistant.components.camera import async_get_image
        else:
            from homeassistant.components.image import async_get_image
        return (await async_get_image(hass, entity_id)).content

    if path := data.get("path"):
        if not hass.config.is_allowed_path(path):
            raise ServiceValidationError(
                f"{path} is not in a folder Home Assistant may read "
                "(allowlist_external_dirs)"
            )
        try:
            return await hass.async_add_executor_job(Path(path).read_bytes)
        except OSError as err:
            raise ServiceValidationError(f"Could not read {path}: {err}") from err

    try:
        async with async_get_clientsession(hass).get(
            data["url"], timeout=aiohttp.ClientTimeout(total=30)
        ) as response:
            response.raise_for_status()
            content = bytearray()
            async for chunk in response.content.iter_chunked(65536):
                content += chunk
                if len(content) > MAX_IMAGE_BYTES:
                    raise ServiceValidationError("The image is larger than 20 MB")
            return bytes(content)
    except (aiohttp.ClientError, TimeoutError) as err:
        raise HomeAssistantError(f"Could not download the image: {err}") from err


@callback
def async_setup_services(hass: HomeAssistant) -> None:
    """Register the actions once."""
    lock = asyncio.Lock()

    def font_resolver(name: str) -> str | None:
        """Bundled fonts first, then /config/www/fonts."""
        base = Path(name).name
        for folder in (FONTS, Path(hass.config.path("www", "fonts"))):
            if (folder / base).is_file():
                return str(folder / base)
        return None

    async def output(
        call: ServiceCall, draw: Callable[[tuple[int, int]], list[Image.Image]]
    ) -> dict[str, Any]:
        """Draw the labels, then print them or return a preview."""
        entry = _find_printer(hass, call)
        opts = {**DEFAULTS, **entry.options}
        delay = opts.pop(CONF_DELAY) / 1000
        if CONF_DENSITY in call.data:
            opts[CONF_DENSITY] = call.data[CONF_DENSITY]

        def build() -> list[bytes]:
            labels = draw(label_size(opts[CONF_WIDTH], opts[CONF_HEIGHT]))
            if call.data["preview"]:
                return [png(label) for label in labels]
            return [encode(x, copies=call.data["copies"], **opts) for x in labels]

        try:
            jobs = await hass.async_add_executor_job(build)
        except (RenderError, ValueError, OSError) as err:
            raise ServiceValidationError(f"Could not draw the label: {err}") from err

        if call.data["preview"]:
            return {
                "images": [
                    f"data:image/png;base64,{base64.b64encode(j).decode()}"
                    for j in jobs
                ]
            }
        async with lock:
            result = await exchange(hass, entry.data[CONF_ADDRESS], jobs, delay=delay)
        return {"labels": len(jobs), "bytes_sent": result["bytes_sent"]}

    async def print_label(call: ServiceCall) -> ServiceResponse:
        rotate = call.data["rotate"]

        def draw(size: tuple[int, int]) -> list[Image.Image]:
            # With 90/270 the payload is laid out on a landscape canvas.
            w, h = size if rotate in (0, 180) else (size[1], size[0])
            img = render(
                payload=call.data["payload"],
                width=call.data.get("width", w),
                height=call.data.get("height", h),
                rotate=rotate,
                rotate_mode="image",
                background="white",
                strict=True,  # a typo raises an error instead of wasting a label
                dither=call.data["dither"],
                context=RenderContext(
                    font_resolver=font_resolver,
                    default_font="Lexend-Regular.ttf",
                    palette=["black", "white"],
                ),
            )
            return [on_label(img, size)]

        return await output(call, draw)

    async def print_image(call: ServiceCall) -> ServiceResponse:
        data = await _read_image(hass, call.data)
        return await output(
            call,
            lambda size: [
                fit_image(data, size, call.data.get("rotate"), call.data["dither"])
            ],
        )

    async def print_list(call: ServiceCall) -> ServiceResponse:
        if todo := call.data.get("todo_entity"):
            items = await _read_todos(hass, [todo])
        else:
            items = call.data["items"]
        items = [text for i in items if (text := clean(i))]
        now = dt_util.now()
        result = await output(
            call,
            lambda size: checklist(
                clean(call.data["title"]),
                templates.short_date(now.date()),
                items,
                size,
                call.data["min_blank_lines"],
            ),
        )
        return {"items": items, **result}

    async def print_calendar(call: ServiceCall) -> ServiceResponse:
        day = call.data.get("start_date") or dt_util.now().date()
        week = call.data["view"] == "week"
        days = call.data["days"] if week else 1
        events = await _read_events(hass, call.data["calendar_entity"], day, days)
        h24 = _is_24h(hass, call)
        hours = call.data["first_hour"], call.data["last_hour"]
        result = await output(
            call,
            lambda size: (
                templates.agenda(size, day, days, events, h24)
                if week
                else templates.day_planner(size, day, events, h24, *hours)
            ),
        )
        return {"events": len(events), **result}

    async def print_weather(call: ServiceCall) -> ServiceResponse:
        weather = await _read_weather(hass, call.data["weather_entity"])
        today = dt_util.now().date()
        if call.data["view"] == "week":
            return await output(
                call, lambda size: templates.weather_week(size, today, weather)
            )
        h24 = _is_24h(hass, call)
        return await output(
            call, lambda size: templates.weather_today(size, today, weather, h24)
        )

    async def print_briefing(call: ServiceCall) -> ServiceResponse:
        today = dt_util.now().date()
        weather = events = todos = None
        if entity := call.data.get("weather_entity"):
            weather = await _read_weather(hass, entity)
        if entities := call.data.get("calendar_entity"):
            events = await _read_events(hass, entities, today, 1)
        if entities := call.data.get("todo_entity"):
            todos = [clean(i) for i in await _read_todos(hass, entities)]
        h24 = _is_24h(hass, call)
        return await output(
            call,
            lambda size: templates.briefing(size, today, weather, events, todos, h24),
        )

    async def print_note(call: ServiceCall) -> ServiceResponse:
        message = "\n".join(clean(x) for x in call.data["message"].splitlines())
        title = clean(call.data["title"])
        return await output(call, lambda size: templates.note(size, title, message))

    async def print_tag(call: ServiceCall) -> ServiceResponse:
        name, left, right = (
            clean(call.data[k]) for k in ("name", "footer_left", "footer_right")
        )
        return await output(
            call,
            lambda size: templates.tag(size, name, call.data["qr"], left, right),
        )

    async def print_wifi(call: ServiceCall) -> ServiceResponse:
        keys = ("ssid", "password", "security", "hidden", "show_password")
        return await output(
            call,
            lambda size: templates.wifi(
                size, clean(call.data["title"]), *(call.data[k] for k in keys)
            ),
        )

    async def send_raw(call: ServiceCall) -> ServiceResponse:
        entry = _find_printer(hass, call)
        try:
            data = bytes.fromhex(call.data.get("hex", ""))
        except ValueError as err:
            raise ServiceValidationError(f"Bad hex: {err}") from err
        if text := call.data.get("text"):
            data = "".join(f"{line}\r\n" for line in text.splitlines()).encode()
        async with lock:
            return await exchange(
                hass,
                entry.data[CONF_ADDRESS],
                [data] if data else [],
                delay=call.data["delay_ms"] / 1000,
                listen=call.data["listen"],
                write_uuid=call.data["write_uuid"],
            )

    for name, handler, schema in (
        ("print_label", print_label, PRINT_LABEL),
        ("print_image", print_image, PRINT_IMAGE),
        ("print_list", print_list, PRINT_LIST),
        ("print_calendar", print_calendar, PRINT_CALENDAR),
        ("print_weather", print_weather, PRINT_WEATHER),
        ("print_briefing", print_briefing, PRINT_BRIEFING),
        ("print_note", print_note, PRINT_NOTE),
        ("print_tag", print_tag, PRINT_TAG),
        ("print_wifi", print_wifi, PRINT_WIFI),
        ("send_raw", send_raw, SEND_RAW),
    ):
        hass.services.async_register(
            DOMAIN, name, handler, schema, SupportsResponse.OPTIONAL
        )
