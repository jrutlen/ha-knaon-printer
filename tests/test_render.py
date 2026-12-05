"""Rendering and TSPL encoding. Runs without Home Assistant."""

import importlib.util
import io
import json
import re
from pathlib import Path

import pytest
from PIL import Image

COMPONENT = Path(__file__).parents[1] / "custom_components" / "knaon_printer"
spec = importlib.util.spec_from_file_location("render", COMPONENT / "render.py")
render = importlib.util.module_from_spec(spec)
spec.loader.exec_module(render)

SIZE = render.label_size(101.6, 152.4)
PAPER = {
    "width_mm": 101.6,
    "height_mm": 152.4,
    "gap_mm": 3.0,
    "density": 8,
    "direction": 0,
}


def decode(job: bytes) -> Image.Image:
    """Replay the BITMAP commands of a job."""
    page = Image.new("1", SIZE, 1)
    pattern, pos = re.compile(rb"BITMAP (\d+),(\d+),(\d+),(\d+),0,"), 0
    while match := pattern.search(job, pos):
        x, y, w, h = map(int, match.groups())
        pos = match.end() + w * h
        page.paste(Image.frombytes("1", (w * 8, h), job[match.end() : pos]), (x, y))
    return page


def test_label_size():
    assert SIZE == (808, 1219)


def test_job_reproduces_the_page():
    (page,) = render.checklist("Shopping List", "Fri Dec 4", ["Milk", "Eggs"], SIZE)
    job = render.encode(page, invert=False, copies=2, **PAPER)
    assert job.startswith(b"SIZE 101.6 mm,152.4 mm\r\nGAP 3 mm,0 mm\r\n")
    assert job.endswith(b"PRINT 1,2\r\n")
    assert decode(job).tobytes() == render._black_and_white(page).tobytes()


def test_offset_moves_the_print():
    page = Image.new("L", SIZE, 255)
    page.paste(0, (100, 200, 108, 216))
    job = render.encode(page, invert=False, offset_x_mm=1, offset_y_mm=-2, **PAPER)
    ink = decode(job).convert("L").point(lambda v: 255 - v).getbbox()
    assert ink == (108, 184, 116, 200)


def test_blank_label_sends_no_bitmap():
    job = render.encode(Image.new("L", SIZE, 255), invert=False, **PAPER)
    assert b"BITMAP" not in job


def test_long_list_uses_more_labels():
    items = [f"Item {i}" for i in range(20)]
    assert len(render.checklist("List", "", items, SIZE, 4)) == 2
    assert len(render.checklist("List", "", items, SIZE, 5)) == 3


def test_drawing_must_fit():
    assert render.on_label(Image.new("L", (400, 240), 0), SIZE).size == SIZE
    with pytest.raises(ValueError):
        render.on_label(Image.new("L", (900, 240), 0), SIZE)


@pytest.mark.parametrize("dither", [True, False])
def test_picture_is_rotated_and_flattened(dither):
    out = io.BytesIO()
    Image.new("RGBA", (600, 300), (0, 0, 0, 0)).save(out, "PNG")
    label = render.fit_image(out.getvalue(), SIZE, None, dither)
    assert label.size == SIZE
    assert label.convert("L").getextrema() == (255, 255)  # transparent = white

    out = io.BytesIO()
    Image.new("L", (600, 300), 0).save(out, "PNG")
    label = render.fit_image(out.getvalue(), SIZE, None, dither).convert("L")
    assert label.getpixel((SIZE[0] // 2, 10)) == 0  # fills the height when turned


def test_translations_match():
    assert json.loads((COMPONENT / "strings.json").read_text("utf-8")) == json.loads(
        (COMPONENT / "translations" / "en.json").read_text("utf-8")
    )
