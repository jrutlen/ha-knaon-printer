"""The ready-made labels. Runs without Home Assistant."""

import importlib.util
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest
import yaml
from PIL import ImageOps

COMPONENT = Path(__file__).parents[1] / "custom_components" / "knaon_printer"
spec = importlib.util.spec_from_file_location("templates", COMPONENT / "templates.py")
templates = importlib.util.module_from_spec(spec)
sys.modules["templates"] = templates
spec.loader.exec_module(templates)

Event, Forecast, Weather = templates.Event, templates.Forecast, templates.Weather
SIZE = (808, 1219)
SIZES = [SIZE, (400, 600), (808, 800)]
DAY = date(2026, 12, 4)


def at(hour, day=4, minute=0):
    return datetime(2026, 12, day, hour, minute)


EVENTS = [
    Event(at(0), at(0, 5), "Trash", True),
    Event(at(9), at(10), "One", location="Here"),
    Event(at(9, minute=30), at(11), "Two"),
    Event(at(23), at(2, 5), "Past midnight"),
    Event(at(5), at(5), "No length"),
    Event(at(8, 6), at(9, 6), "A very long title " * 10),
]
WEATHER = Weather(
    "sunny",
    61.5,
    40,
    "5 mph",
    [
        Forecast(at(8) + timedelta(hours=i), "rainy", 50 + i, None, 10)
        for i in range(48)
    ],
    [Forecast(at(12) + timedelta(days=i), "snowy", 40, 30, 80) for i in range(8)],
)


def inked(img):
    assert img.mode == "L"
    return ImageOps.invert(img).getbbox() is not None


@pytest.mark.parametrize("size", SIZES)
@pytest.mark.parametrize("h24", [True, False])
def test_every_template_draws(size, h24):
    labels = [
        *templates.day_planner(size, DAY, EVENTS, h24),
        *templates.day_planner(size, DAY, [], h24, 8, 8),
        *templates.agenda(size, DAY, 7, EVENTS, h24),
        *templates.weather_today(size, DAY, WEATHER, h24),
        *templates.weather_today(size, DAY, Weather("odd", 5), h24),
        *templates.weather_week(size, DAY, WEATHER),
        *templates.briefing(size, DAY, WEATHER, EVENTS, ["Milk"] * 40, h24),
        *templates.briefing(size, DAY, None, [], None, h24),
        *templates.note(size, "Title", "Some words\nand more"),
        *templates.note(size, "", "word " * 400),
        *templates.tag(size, "EXTRAS", "https://example.com/1", "Room", "Shelf"),
        *templates.tag(size, "Only a name"),
        *templates.wifi(size, "Wi-Fi", "Net", "secret", "WPA", False, True),
    ]
    for label in labels:
        assert label.size == size
        assert inked(label)


def test_event_days():
    trash, late, instant = EVENTS[0], EVENTS[3], EVENTS[4]
    assert trash.on(DAY) and not trash.on(DAY + timedelta(days=1))
    assert late.on(DAY) and late.on(DAY + timedelta(days=1))
    assert instant.on(DAY) and not instant.on(DAY - timedelta(days=1))


def test_overlapping_events_share_the_width():
    events = [(9, 10, "a"), (9.5, 11, "b"), (10, 11, "c"), (12, 13, "d")]
    placed = {
        e: (column, count) for _, _, e, column, count in templates._columns(events)
    }
    assert placed == {"a": (0, 2), "b": (1, 2), "c": (0, 2), "d": (0, 1)}


def test_busy_week_continues_on_another_label():
    busy = [
        Event(at(h, d), at(h + 1, d), f"{d} {h}")
        for d in range(4, 11)
        for h in range(8)
    ]
    assert len(templates.agenda(SIZE, DAY, 7, busy, False)) > 1


@pytest.mark.parametrize(
    "data", ["x", "https://example.com/location/56e7db3a-a5a2-4d49-99c1-9f1b743a9cda"]
)
def test_tag_qr_is_centred(data):
    (label,) = templates.tag(SIZE, "", data)
    left, _, right, _ = ImageOps.invert(label).getbbox()
    assert abs(left - (SIZE[0] - right)) <= 1


def test_week_needs_a_daily_forecast():
    with pytest.raises(ValueError):
        templates.weather_week(SIZE, DAY, Weather("sunny", 60))


def test_clean():
    assert templates.clean("🎂 Mum's  birthday ❤️\n") == "Mum's birthday"
    assert templates.clean("Café 70°") == "Café 70°"


def test_clock():
    assert [templates.clock(at(h), False) for h in (0, 9, 12, 15)] == [
        "12 AM",
        "9 AM",
        "12 PM",
        "3 PM",
    ]
    assert templates.clock(at(9, minute=5), True) == "09:05"


def test_wifi_payload():
    make = templates.wifi_payload
    assert make("Net", 'a;b"c', "WPA", False) == 'WIFI:T:WPA;S:Net;P:a\\;b\\"c;;'
    assert make("Open", "", "nopass", True) == "WIFI:T:nopass;S:Open;H:true;;"


def test_every_action_is_described():
    import json

    actions = yaml.safe_load((COMPONENT / "services.yaml").read_text("utf-8"))
    texts = json.loads((COMPONENT / "strings.json").read_text("utf-8"))["services"]
    assert {k: set(v["fields"]) for k, v in actions.items()} == {
        k: set(v["fields"]) for k, v in texts.items()
    }
