"""Ready-made labels. No Home Assistant imports.

Everything is laid out for a 4 inch wide label and scaled to the actual width.
All times are naive local times.
"""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from functools import lru_cache
from pathlib import Path

from imagespec import RenderContext, render
from PIL import Image, ImageDraw, ImageFont, ImageOps

FONTS = Path(__file__).parent / "fonts"
HEAD = "Poppins-Bold.ttf"
BODY = "Roboto-Medium.ttf"
TAG = "Lexend-Regular.ttf"

DESIGN_WIDTH = 808

# Home Assistant weather conditions -> Material Design Icons and words
WEATHER = {
    "clear-night": ("weather-night", "Clear"),
    "cloudy": ("weather-cloudy", "Cloudy"),
    "exceptional": ("alert-circle-outline", "Exceptional"),
    "fog": ("weather-fog", "Fog"),
    "hail": ("weather-hail", "Hail"),
    "lightning": ("weather-lightning", "Thunderstorms"),
    "lightning-rainy": ("weather-lightning-rainy", "Thunderstorms"),
    "partlycloudy": ("weather-partly-cloudy", "Partly cloudy"),
    "pouring": ("weather-pouring", "Heavy rain"),
    "rainy": ("weather-rainy", "Rain"),
    "snowy": ("weather-snowy", "Snow"),
    "snowy-rainy": ("weather-snowy-rainy", "Sleet"),
    "sunny": ("weather-sunny", "Sunny"),
    "windy": ("weather-windy", "Windy"),
    "windy-variant": ("weather-windy-variant", "Windy"),
}


@dataclass(frozen=True)
class Event:
    """A calendar event. For all-day events, end is the day after the last day."""

    start: datetime
    end: datetime
    title: str
    all_day: bool = False
    location: str = ""

    def on(self, day: date) -> bool:
        """Whether any part of the event is on this day."""
        midnight = datetime.combine(day, time())
        if self.start == self.end:
            return self.start.date() == day
        return self.start < midnight + timedelta(days=1) and self.end > midnight


@dataclass(frozen=True)
class Forecast:
    """One forecast hour or day."""

    when: datetime
    condition: str | None = None
    temperature: float | None = None
    low: float | None = None
    rain_chance: float | None = None


@dataclass(frozen=True)
class Weather:
    """Current conditions and forecasts."""

    condition: str | None = None
    temperature: float | None = None
    humidity: float | None = None
    wind: str = ""
    hourly: list[Forecast] = field(default_factory=list)
    daily: list[Forecast] = field(default_factory=list)


def clean(text: object) -> str:
    """One line, without emoji: the fonts have none and would print boxes."""
    kept = "".join(
        c
        for c in str(text)
        if ord(c) < 0x10000
        and unicodedata.category(c) not in ("So", "Cf", "Cs", "Co", "Cn")
        and not 0xFE00 <= ord(c) <= 0xFE0F
        or c == "°"
    )
    return " ".join(kept.split())


def clock(when: datetime, h24: bool) -> str:
    """9:30 AM or 09:30."""
    if h24:
        return f"{when:%H:%M}"
    hour = when.hour % 12 or 12
    minutes = f":{when:%M}" if when.minute else ""
    return f"{hour}{minutes} {'AM' if when.hour < 12 else 'PM'}"


def degrees(value: float | None) -> str:
    """Rounded temperature, or a dash."""
    return "–" if value is None else f"{round(value)}°"


def percent(value: float | None) -> str:
    """Rounded percentage, or nothing."""
    return "" if value is None else f"{round(value)}%"


def _draw(element: dict, size: int) -> Image.Image:
    """One imagespec element on a white square."""
    context = RenderContext(palette=["black", "white"])
    return render([element], size, size, background="white", context=context)


@lru_cache(maxsize=256)
def _font(name: str, size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(FONTS / name), max(size, 6))


class Page:
    """A blank label with design units: 808 units are the label width."""

    def __init__(self, size: tuple[int, int]) -> None:
        self.img = Image.new("L", size, 255)
        self.d = ImageDraw.Draw(self.img)
        self.k = size[0] / DESIGN_WIDTH
        self.w = DESIGN_WIDTH
        self.h = size[1] / self.k

    def px(self, value: float) -> int:
        return round(value * self.k)

    def font(self, name: str, size: float) -> ImageFont.FreeTypeFont:
        return _font(name, self.px(size))

    def text(
        self,
        x: float,
        y: float,
        text: str,
        size: float,
        *,
        font: str = BODY,
        anchor: str = "lm",
        width: float | None = None,
        smallest: float | None = None,
        fill: int = 0,
    ) -> None:
        """One line. Shrinks to the smallest size, then cuts with an ellipsis."""
        if width is not None:
            limit = self.px(width)
            smallest = smallest or size * 0.7
            while size > smallest and self._length(text, font, size) > limit:
                size -= 1
            if self._length(text, font, size) > limit:
                while text and self._length(text + "…", font, size) > limit:
                    text = text[:-1]
                text = text.rstrip() + "…"
        self.d.text(
            (self.px(x), self.px(y)),
            text,
            fill=fill,
            font=self.font(font, size),
            anchor=anchor,
        )

    def _length(self, text: str, font: str, size: float) -> float:
        return self.d.textlength(text, self.font(font, size))

    def line(
        self, x1: float, y1: float, x2: float, y2: float, width: float = 2
    ) -> None:
        self.d.line(
            [(self.px(x1), self.px(y1)), (self.px(x2), self.px(y2))],
            fill=0,
            width=max(1, self.px(width)),
        )

    def box(
        self,
        x1: float,
        y1: float,
        x2: float,
        y2: float,
        *,
        radius: float = 6,
        width: float = 3,
        fill: int | None = None,
    ) -> None:
        self.d.rounded_rectangle(
            [self.px(x1), self.px(y1), self.px(x2), self.px(y2)],
            radius=self.px(radius),
            outline=0,
            width=max(1, self.px(width)),
            fill=fill,
        )

    def icon(self, name: str, cx: float, cy: float, size: float) -> None:
        """A Material Design Icon, centred."""
        n = self.px(size)
        element = {"type": "icon", "value": name, "x": 0, "y": 0, "size": n}
        self._paste_centred(_draw(element, n * 2), cx, cy)

    def qr(self, data: str, cx: float, top: float, size: float) -> float:
        """The largest crisp QR code that fits, centred on cx. Returns its bottom."""
        n = self.px(size)
        element = {
            "type": "qrcode",
            "data": data,
            "x": 0,
            "y": 0,
            "width": n,
            "height": n,
            "border": 0,
            "eclevel": "l",
        }
        return self._paste_centred(_draw(element, n), cx, top + size / 2)

    def _paste_centred(self, img: Image.Image, cx: float, cy: float) -> float:
        """Centre the inked part of a drawing. Returns its bottom edge."""
        grey = img.convert("L")
        inked = ImageOps.invert(grey).getbbox()
        if not inked:
            return cy
        grey = grey.crop(inked)
        left = self.px(cx) - grey.width // 2
        top = self.px(cy) - grey.height // 2
        self.img.paste(grey, (left, top))
        return (top + grey.height) / self.k

    def paragraph(
        self,
        text: str,
        x: float,
        y: float,
        width: float,
        height: float,
        *,
        font: str,
        largest: float,
        smallest: float = 24,
        spacing: float = 1.2,
    ) -> None:
        """Centred text in a box, wrapped at the largest size that fits."""
        size = largest
        while True:
            lines = self._wrap(text, font, size, self.px(width))
            fits = len(lines) * size * spacing <= height and all(
                self._length(line, font, size) <= self.px(width) for line in lines
            )
            if fits or size <= smallest:
                break
            size = max(smallest, size - 2)
        shown = max(1, int(height // (size * spacing)))
        if len(lines) > shown:
            lines = [*lines[: shown - 1], lines[shown - 1] + "…"]
        step = size * spacing
        first = y + height / 2 - step * (len(lines) - 1) / 2
        for i, line in enumerate(lines):
            self.text(
                x + width / 2,
                first + i * step,
                line,
                size,
                font=font,
                anchor="mm",
                width=width,
                smallest=size,
            )

    def _wrap(self, text: str, font: str, size: float, limit: int) -> list[str]:
        lines: list[str] = []
        for part in text.splitlines() or [""]:
            line = ""
            for word in part.split():
                longer = f"{line} {word}".strip()
                if line and self._length(longer, font, size) > limit:
                    lines.append(line)
                    line = word
                else:
                    line = longer
            lines.append(line)
        return lines

    def heading(self, title: str, right: str) -> float:
        """Bold title with a rule under it. Returns the top of the content."""
        self.text(36, 66, title, 60, font=HEAD, width=500, smallest=34)
        self.text(self.w - 36, 70, right, 30, anchor="rm", width=220)
        self.line(36, 112, self.w - 36, 112, 5)
        return 130

    def check_row(self, y: float, text: str, size: float = 34) -> None:
        """A checkbox with text, or with a line to write on."""
        self.box(36, y - size / 2, 36 + size, y + size / 2)
        x = 36 + size + 18
        if text:
            self.text(x, y, text, size, width=self.w - 36 - x)
        else:
            self.line(x, y + size / 2, self.w - 36, y + size / 2)


def short_date(day: date) -> str:
    """Fri Dec 4."""
    return f"{day:%a %b} {day.day}"


def long_date(day: date) -> str:
    """December 4, 2026."""
    return f"{day:%B} {day.day}, {day.year}"


def _sorted_for(day: date, events: list[Event]) -> list[Event]:
    return sorted(
        (e for e in events if e.on(day)),
        key=lambda e: (not e.all_day, e.start, e.title),
    )


def _when(event: Event, day: date, h24: bool) -> str:
    if event.all_day:
        return "All day"
    if event.start.date() < day:
        return f"to {clock(event.end, h24)}" if event.end.date() == day else "All day"
    return clock(event.start, h24)


def _columns(events: list[tuple[float, float, Event]]):
    """Put overlapping events side by side: (start, end, event, column, columns)."""
    groups: list[list[list]] = []
    group_end = float("-inf")
    for start, end, event in sorted(events, key=lambda e: (e[0], -e[1])):
        if start >= group_end:
            groups.append([])
        group = groups[-1]
        taken = {g[3] for g in group if g[1] > start}
        column = next(c for c in range(len(group) + 1) if c not in taken)
        group.append([start, end, event, column])
        group_end = end if len(group) == 1 else max(group_end, end)
    for group in groups:
        count = max(g[3] for g in group) + 1
        for start, end, event, column in group:
            yield start, end, event, column, count


def day_planner(
    size: tuple[int, int],
    day: date,
    events: list[Event],
    h24: bool,
    first_hour: int = 7,
    last_hour: int = 21,
) -> list[Image.Image]:
    """One day: all-day events on top, then an hour grid."""
    page = Page(size)
    y = page.heading(f"{day:%A}", long_date(day))
    today = _sorted_for(day, events)

    all_day = [e for e in today if e.all_day]
    shown = all_day if len(all_day) <= 4 else all_day[:3]
    for event in shown:
        page.box(36, y, page.w - 36, y + 44, fill=0)
        page.text(52, y + 22, event.title, 28, width=page.w - 104, fill=255)
        y += 52
    if len(all_day) > len(shown):
        page.text(52, y + 16, f"+{len(all_day) - len(shown)} more all day", 26)
        y += 40

    midnight = datetime.combine(day, time())
    timed = []
    for event in today:
        if event.all_day:
            continue
        start = max(0.0, (event.start - midnight) / timedelta(hours=1))
        end = min(24.0, (event.end - midnight) / timedelta(hours=1))
        timed.append((start, max(end, start + 0.5), event))
    first = min([first_hour, *(int(t[0]) for t in timed)])
    last = max([last_hour, first + 1, *(min(24, -int(-t[1] // 1)) for t in timed)])

    y += 16
    hour_height = (page.h - 30 - y) / (last - first)
    left = 140
    for hour in range(first, last + 1):
        line_y = y + (hour - first) * hour_height
        page.line(left, line_y, page.w - 36, line_y, 1)
        if hour < 24:
            label = clock(midnight + timedelta(hours=hour), h24)
            page.text(left - 14, line_y, label, min(26, hour_height * 0.7), anchor="rm")

    for start, end, event, column, count in _columns(timed):
        width = (page.w - 36 - left - 8) / count
        x1 = left + 8 + column * width
        y1 = y + (start - first) * hour_height + 3
        y2 = min(y + (end - first) * hour_height - 3, page.h - 28)
        page.box(x1, y1, x1 + width - 6, y2, fill=255)
        page.box(x1, y1, x1 + 12, y2, radius=4, fill=0)
        text_size = min(30, (y2 - y1) * 0.75)
        inner = width - 36
        when = f"{clock(event.start, h24)} – {clock(event.end, h24)}"
        if y2 - y1 >= 74:
            page.text(x1 + 24, y1 + 22, event.title, text_size, width=inner)
            page.text(x1 + 24, y1 + 54, when, 24, width=inner)
            if event.location and y2 - y1 >= 106:
                page.text(x1 + 24, y1 + 84, event.location, 24, width=inner)
        else:
            page.text(x1 + 24, (y1 + y2) / 2, event.title, text_size, width=inner)
    return [page.img]


def agenda(
    size: tuple[int, int], start: date, days: int, events: list[Event], h24: bool
) -> list[Image.Image]:
    """Several days, one block each. Continues on more labels if needed."""
    end = start + timedelta(days=days - 1)
    title = "This Week" if days == 7 else "Agenda"
    right = f"{start:%b} {start.day} – {end:%b} {end.day}"
    top, bottom = 130.0, Page(size).h - 24
    plan = [
        (day, _sorted_for(day, events))
        for day in (start + timedelta(days=i) for i in range(days))
    ]

    def height(todays: list[Event], row: float) -> float:
        return max(76.0, len(todays) * row + 18)

    def split(row: float) -> list[list[tuple[date, list[Event]]]]:
        """Divide the days over labels. A day only breaks if it fills a label."""
        per_label = max(1, int((bottom - top - 18) // row))
        labels: list[list[tuple[date, list[Event]]]] = [[]]
        used = 0.0
        for day, todays in plan:
            for part in range(0, max(1, len(todays)), per_label):
                block = todays[part : part + per_label]
                if labels[-1] and used + height(block, row) > bottom - top:
                    labels.append([])
                    used = 0
                labels[-1].append((day, block))
                used += height(block, row)
        return labels

    # The largest rows that need the fewest labels.
    row = min(range(40, 27, -2), key=lambda r: (len(split(r)), -r))
    labels = split(row)

    images = []
    for number, label in enumerate(labels, 1):
        page = Page(size)
        page.heading(
            title, right if len(labels) == 1 else f"{right}  {number}/{len(labels)}"
        )
        y = top
        # Spread what is left over the days, as room to write.
        spare = bottom - top - sum(height(todays, row) for _, todays in label)
        extra = max(0.0, min(spare / len(label), 60))
        for i, (day, todays) in enumerate(label):
            if i:
                page.line(36, y, page.w - 36, y, 2)
            page.text(36, y + 28, f"{day:%a}", 34, font=HEAD)
            page.text(36, y + 60, f"{day:%b} {day.day}", 24)
            for n, event in enumerate(todays):
                row_y = y + 9 + row * (n + 0.5)
                when = _when(event, day, h24)
                page.text(272, row_y, when, row * 0.64, anchor="rm", width=130)
                page.text(290, row_y, event.title, row * 0.76, width=page.w - 326)
            y += height(todays, row) + extra
        images.append(page.img)
    return images


def _range_bar(
    page: Page,
    x1: float,
    x2: float,
    y: float,
    low: float,
    high: float,
    scale: tuple[float, float],
) -> None:
    """Where low..high lies on the scale."""
    span = (scale[1] - scale[0]) or 1
    a = x1 + (low - scale[0]) / span * (x2 - x1)
    b = x1 + (high - scale[0]) / span * (x2 - x1)
    page.line(x1, y, x2, y, 2)
    page.box(min(a, x2 - 14), y - 8, max(b, a + 14), y + 8, radius=8, fill=0)


def _now_band(page: Page, y: float, weather: Weather, day: date) -> float:
    """Big icon, temperature and today's numbers. Returns the bottom."""
    today = next((f for f in weather.daily if f.when.date() == day), None)
    condition = weather.condition or (today.condition if today else None)
    icon, words = WEATHER.get(condition or "", (None, (condition or "").capitalize()))
    if icon:
        page.icon(icon, 140, y + 100, 190)
    if weather.temperature is not None:
        page.text(262, y + 82, degrees(weather.temperature), 130, font=HEAD, width=250)
    page.text(266, y + 168, words, 34, width=250)
    facts = []
    if today:
        facts.append(("High", degrees(today.temperature)))
        if today.low is not None:
            facts.append(("Low", degrees(today.low)))
        if today.rain_chance is not None:
            facts.append(("Rain", percent(today.rain_chance)))
    if weather.wind:
        facts.append(("Wind", weather.wind))
    if weather.humidity is not None:
        facts.append(("Humidity", percent(weather.humidity)))
    for i, (name, value) in enumerate(facts[:5]):
        page.text(530, y + 24 + i * 38, name, 26)
        page.text(page.w - 36, y + 24 + i * 38, value, 28, anchor="rm", width=130)
    return y + 208


def weather_today(
    size: tuple[int, int], day: date, weather: Weather, h24: bool
) -> list[Image.Image]:
    """Current conditions and the next hours."""
    page = Page(size)
    y = _now_band(page, page.heading("Weather", short_date(day)), weather, day) + 8
    hours = weather.hourly[: max(1, min(14, int((page.h - 20 - y) // 56)))]
    temps = [f.temperature for f in hours if f.temperature is not None]
    if not hours:
        return [page.img]
    page.line(36, y, page.w - 36, y, 3)
    step = min(80, (page.h - 20 - y) / len(hours))
    scale = (min(temps), max(temps)) if temps else (0, 1)
    for i, hour in enumerate(hours):
        row = y + step * (i + 0.5)
        page.text(150, row, clock(hour.when, h24), 30, anchor="rm")
        icon = WEATHER.get(hour.condition or "", (None,))[0]
        if icon:
            page.icon(icon, 204, row, 46)
        page.text(330, row, degrees(hour.temperature), 36, font=HEAD, anchor="rm")
        if hour.temperature is not None:
            _range_bar(page, 360, 660, row, scale[0], hour.temperature, scale)
        page.text(page.w - 36, row, percent(hour.rain_chance), 30, anchor="rm")
    return [page.img]


def weather_week(
    size: tuple[int, int], start: date, weather: Weather
) -> list[Image.Image]:
    """One row per day with the temperature range."""
    page = Page(size)
    days = [f for f in weather.daily if f.when.date() >= start][:7]
    if not days:
        raise ValueError("the weather entity has no daily forecast")
    last = days[-1].when
    y = page.heading(
        "Forecast", f"{days[0].when:%b} {days[0].when.day} – {last:%b} {last.day}"
    )
    temps = [t for f in days for t in (f.temperature, f.low) if t is not None]
    scale = (min(temps), max(temps)) if temps else (0, 1)
    step = min(170, (page.h - 20 - y) / len(days))
    for i, day in enumerate(days):
        top, row = y + step * i, y + step * (i + 0.5)
        if i:
            page.line(36, top, page.w - 36, top, 2)
        page.text(36, row - 16, f"{day.when:%a}", 44, font=HEAD)
        page.text(36, row + 30, f"{day.when:%b} {day.when.day}", 26)
        icon, words = WEATHER.get(day.condition or "", (None, day.condition or ""))
        if icon:
            page.icon(icon, 216, row, 92)
        page.text(290, row - 34, words, 30, width=300)
        if day.rain_chance is not None:
            chance = f"{percent(day.rain_chance)} rain"
            page.text(page.w - 36, row - 34, chance, 28, anchor="rm")
        if day.temperature is None:
            continue
        low = day.low if day.low is not None else day.temperature
        page.text(370, row + 20, degrees(low), 36, anchor="rm")
        _range_bar(page, 390, 660, row + 20, low, day.temperature, scale)
        page.text(
            page.w - 36, row + 20, degrees(day.temperature), 48, font=HEAD, anchor="rm"
        )
    return [page.img]


def briefing(
    size: tuple[int, int],
    day: date,
    weather: Weather | None,
    events: list[Event] | None,
    todos: list[str] | None,
    h24: bool,
) -> list[Image.Image]:
    """The day on one label: weather, schedule and to-dos. None leaves a part out."""
    page = Page(size)
    y = page.heading(f"{day:%A}", long_date(day))
    if weather:
        y = _now_band(page, y, weather, day) + 10

    def section(title: str) -> None:
        nonlocal y
        page.box(36, y, page.w - 36, y + 42, radius=4, fill=0)
        page.text(52, y + 21, title, 28, font=HEAD, fill=255)
        y += 52

    bottom = page.h - 20
    if events is not None:
        todays = _sorted_for(day, events)
        section("Schedule")
        room = bottom - y
        if todos is not None:
            # Leave the to-dos what they need, but at least a third.
            room -= max(room / 3, min(room / 2, 62 + 50 * len(todos)))
        fit = max(1, int(room // 42))
        shown = todays if len(todays) <= fit else todays[: fit - 1]
        for event in shown:
            page.text(170, y + 20, _when(event, day, h24), 27, anchor="rm", width=134)
            page.text(190, y + 20, event.title, 31, width=page.w - 36 - 190)
            y += 42
        if len(todays) > len(shown):
            page.text(190, y + 20, f"+{len(todays) - len(shown)} more", 28)
            y += 42
        if not todays:
            page.text(52, y + 20, "Nothing scheduled", 30)
            y += 42
        y += 12
    if todos is not None and bottom - y >= 102:
        section("To do")
        fit = int((bottom - y) // 50)
        shown = todos if len(todos) <= fit else todos[: fit - 1]
        for i in range(fit):
            if i < len(shown):
                page.check_row(y + 24, shown[i])
            elif i == len(shown) and len(todos) > len(shown):
                page.text(88, y + 24, f"+{len(todos) - len(shown)} more", 30)
            else:
                page.check_row(y + 24, "")
            y += 50
    return [page.img]


def note(size: tuple[int, int], title: str, message: str) -> list[Image.Image]:
    """A message as large as it fits."""
    page = Page(size)
    y = 30.0
    if title:
        page.text(
            page.w / 2, 74, title, 64, font=HEAD, anchor="mm", width=736, smallest=30
        )
        page.line(36, 122, page.w - 36, 122, 5)
        y = 140
    page.paragraph(message, 36, y, page.w - 72, page.h - 30 - y, font=BODY, largest=200)
    return [page.img]


def tag(
    size: tuple[int, int],
    name: str,
    qr: str = "",
    footer_left: str = "",
    footer_right: str = "",
) -> list[Image.Image]:
    """A storage label: QR code, a big name and two small texts at the bottom."""
    page = Page(size)
    bottom = page.h - 40
    if footer_left or footer_right:
        base = page.h - 58
        half = (page.w - 120 - 20) / 2
        if not (footer_left and footer_right):
            half = page.w - 120
        page.text(60, base, footer_left, 46, font=TAG, anchor="ls", width=half)
        page.text(
            page.w - 60, base, footer_right, 46, font=TAG, anchor="rs", width=half
        )
        bottom = base - 60
    top = 40.0
    if qr:
        side = min(570, (bottom - 50) * 0.6)
        top = page.qr(qr, page.w / 2, 50, side) + 40
    page.paragraph(
        name, 40, top, page.w - 80, bottom - top, font=TAG, largest=170, smallest=40
    )
    return [page.img]


def wifi_payload(ssid: str, password: str, security: str, hidden: bool) -> str:
    """The text phones expect in a Wi-Fi QR code."""

    def escape(text: str) -> str:
        return "".join("\\" + c if c in r'\;,:"' else c for c in text)

    out = f"WIFI:T:{security};S:{escape(ssid)};"
    if security != "nopass":
        out += f"P:{escape(password)};"
    return out + ("H:true;" if hidden else "") + ";"


def wifi(
    size: tuple[int, int],
    title: str,
    ssid: str,
    password: str,
    security: str,
    hidden: bool,
    show_password: bool,
) -> list[Image.Image]:
    """Scan to join, with the details in plain text."""
    page = Page(size)
    page.icon("wifi", page.w / 2, 80, 110)
    page.text(
        page.w / 2, 178, title, 60, font=HEAD, anchor="mm", width=736, smallest=30
    )
    side = min(600, page.h - 230 - 300)
    code = wifi_payload(ssid, password, security, hidden)
    y = page.qr(code, page.w / 2, 230, side) + 62
    rows = [("Network", ssid)]
    if show_password and security != "nopass":
        rows.append(("Password", password))
    for name, value in rows:
        page.text(page.w / 2, y, name, 28, anchor="mm")
        page.text(page.w / 2, y + 50, value, 52, anchor="mm", width=736, smallest=22)
        y += 126
    return [page.img]
