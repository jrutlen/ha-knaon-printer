"""Draw labels and encode them as TSPL. No Home Assistant imports."""

from __future__ import annotations

import io
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps

DOTS_PER_MM = 8  # 203 dpi
BAND_ROWS = 16
FONTS = Path(__file__).parent / "fonts"

MARGIN = 36
ROW = 82
BOX = 44
TEXT_X = MARGIN + BOX + 24


def label_size(width_mm: float, height_mm: float) -> tuple[int, int]:
    """Label size in dots. The width is cut to whole bytes."""
    return int(width_mm * DOTS_PER_MM) // 8 * 8, int(height_mm * DOTS_PER_MM)


def on_label(img: Image.Image, size: tuple[int, int]) -> Image.Image:
    """Place a drawing at the top left of a blank label."""
    if img.width > size[0] or img.height > size[1]:
        raise ValueError(
            f"The drawing is {img.width}x{img.height} dots, but the label is only "
            f"{size[0]}x{size[1]}"
        )
    label = Image.new("L", size, 255)
    label.paste(img.convert("L"), (0, 0))
    return label


def fit_image(
    data: bytes, size: tuple[int, int], rotate: int | None, dither: bool
) -> Image.Image:
    """Scale a picture to the label, centred. rotate None = best orientation."""
    img = ImageOps.exif_transpose(Image.open(io.BytesIO(data))).convert("RGBA")
    flat = Image.new("RGBA", img.size, "white")
    flat.alpha_composite(img)
    img = flat.convert("L")
    if rotate is None:
        rotate = 90 if (img.width > img.height) != (size[0] > size[1]) else 0
    if rotate:
        img = img.rotate(-rotate, expand=True)
    img = ImageOps.contain(img, size, Image.Resampling.LANCZOS)
    label = Image.new("L", size, 255)
    label.paste(img, ((size[0] - img.width) // 2, (size[1] - img.height) // 2))
    return label.convert("1") if dither else label


def png(img: Image.Image) -> bytes:
    """The label as it will print."""
    out = io.BytesIO()
    _black_and_white(img).save(out, "PNG")
    return out.getvalue()


def _black_and_white(img: Image.Image) -> Image.Image:
    return img.convert("L").point(lambda v: 255 if v >= 128 else 0, mode="1")


def _font(name: str, size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(FONTS / name), size)


def _fit(draw: ImageDraw.ImageDraw, text: str, width: int, size: int, smallest: int):
    """Largest font that fits on one line; below the smallest size, cut the text."""
    while (
        size > smallest
        and draw.textlength(text, _font("Roboto-Medium.ttf", size)) > width
    ):
        size -= 2
    font = _font("Roboto-Medium.ttf", size)
    if draw.textlength(text, font) > width:
        while text and draw.textlength(text + "…", font) > width:
            text = text[:-1]
        text = text.rstrip() + "…"
    return text, font


def checklist(
    title: str,
    subtitle: str,
    items: list[str],
    size: tuple[int, int],
    min_blank: int = 4,
) -> list[Image.Image]:
    """One image per label. Blank write-in rows fill the rest of the last one."""
    w, h = size
    top = 132
    per_page = max(1, (h - top - 24) // ROW)

    rows = [*items, *[""] * min_blank]
    rows += [""] * (-len(rows) % per_page)
    pages = [rows[i : i + per_page] for i in range(0, len(rows), per_page)]

    images = []
    for number, page in enumerate(pages, 1):
        img = Image.new("L", (w, h), 255)
        d = ImageDraw.Draw(img)
        d.text(
            (MARGIN, 66), title, fill=0, font=_font("Poppins-Bold.ttf", 60), anchor="lm"
        )
        sub = subtitle if len(pages) == 1 else f"{subtitle}  {number}/{len(pages)}"
        d.text(
            (w - MARGIN, 70),
            sub,
            fill=0,
            font=_font("Roboto-Medium.ttf", 30),
            anchor="rm",
        )
        d.line([(MARGIN, 112), (w - MARGIN, 112)], fill=0, width=5)
        for i, text in enumerate(page):
            y = top + i * ROW
            mid = y + ROW // 2
            d.rounded_rectangle(
                [MARGIN, mid - BOX // 2, MARGIN + BOX, mid + BOX // 2],
                radius=6,
                outline=0,
                width=4,
            )
            if text:
                text, font = _fit(d, text, w - MARGIN - TEXT_X, 46, 28)
                d.text((TEXT_X, mid), text, fill=0, font=font, anchor="lm")
            else:
                d.line(
                    [(TEXT_X, mid + BOX // 2), (w - MARGIN, mid + BOX // 2)],
                    fill=0,
                    width=2,
                )
        images.append(img)
    return images


def encode(
    img: Image.Image,
    width_mm: float,
    height_mm: float,
    gap_mm: float,
    density: int,
    direction: int,
    invert: bool,
    copies: int = 1,
    offset_x_mm: float = 0,
    offset_y_mm: float = 0,
) -> bytes:
    """TSPL job. BITMAP bits: 1 = blank, 0 = burn, same as PIL mode "1"."""
    bw = Image.new("1", img.size, 1)
    shift = round(offset_x_mm * DOTS_PER_MM), round(offset_y_mm * DOTS_PER_MM)
    bw.paste(_black_and_white(img), shift)
    stride = (bw.width + 7) // 8
    data = bw.tobytes()
    out = bytearray(
        (
            f"SIZE {width_mm:g} mm,{height_mm:g} mm\r\n"
            f"GAP {gap_mm:g} mm,0 mm\r\n"
            f"DIRECTION {direction}\r\n"
            "REFERENCE 0,0\r\n"
            f"DENSITY {density}\r\n"
            "SPEED 4\r\n"
            "CLS\r\n"
        ).encode("ascii")
    )
    # Send only the inked part of each band, because BLE is slow.
    for y in range(0, bw.height, BAND_ROWS):
        rows = [
            data[r * stride : (r + 1) * stride]
            for r in range(y, min(y + BAND_ROWS, bw.height))
        ]
        inked = [c for c in range(stride) if any(row[c] != 0xFF for row in rows)]
        if not inked:
            continue
        left, right = inked[0], inked[-1] + 1
        band = b"".join(row[left:right] for row in rows)
        if invert:
            band = bytes(b ^ 0xFF for b in band)
        out += f"BITMAP {left * 8},{y},{right - left},{len(rows)},0,".encode("ascii")
        out += band + b"\r\n"
    out += f"PRINT 1,{copies}\r\n".encode("ascii")
    return bytes(out)
