"""Zero-dependency PNG contact-sheet compositor for Real-Phone QA montages.

Pure Python 3.10+ stdlib only. Decodes 8-bit non-interlaced PNGs (grayscale,
RGB, indexed palette, grayscale+alpha, RGBA), downscales tiles efficiently,
stamps crisp uppercase labels, and composes a single multi-profile comparison PNG.
"""
from __future__ import annotations

import struct
import sys
import zlib
from pathlib import Path
from typing import Any

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from _vnext_common import ValidationError, atomic_write_bytes  # noqa: E402

_PNG_SIG = b"\x89PNG\r\n\x1a\n"
_MAX_DIM = 16384
_MAX_PIXELS = 40_000_000
_BG_RGB = (15, 23, 42)      # #0F172A canvas
_TILE_BG = (24, 24, 27)     # #18181B tile backdrop
_BAR_BG = (30, 41, 59)      # #1E293B header bar
_TEXT_FG = (248, 250, 252)  # #F8FAFC label text

_COLOR_BPP = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}

# 5x7 uppercase ASCII bitmap font (5 bits wide x 7 rows tall)
_FONT_5X7: dict[str, tuple[int, ...]] = {
    " ": (0, 0, 0, 0, 0, 0, 0),
    "A": (0b01110, 0b10001, 0b10001, 0b11111, 0b10001, 0b10001, 0b10001),
    "B": (0b11110, 0b10001, 0b10001, 0b11110, 0b10001, 0b10001, 0b11110),
    "C": (0b01110, 0b10001, 0b10000, 0b10000, 0b10000, 0b10001, 0b01110),
    "D": (0b11100, 0b10010, 0b10001, 0b10001, 0b10001, 0b10010, 0b11100),
    "E": (0b11111, 0b10000, 0b10000, 0b11110, 0b10000, 0b10000, 0b11111),
    "F": (0b11111, 0b10000, 0b10000, 0b11110, 0b10000, 0b10000, 0b10000),
    "G": (0b01110, 0b10001, 0b10000, 0b10111, 0b10001, 0b10001, 0b01110),
    "H": (0b10001, 0b10001, 0b10001, 0b11111, 0b10001, 0b10001, 0b10001),
    "I": (0b01110, 0b00100, 0b00100, 0b00100, 0b00100, 0b00100, 0b01110),
    "J": (0b00111, 0b00010, 0b00010, 0b00010, 0b10010, 0b10010, 0b01100),
    "K": (0b10001, 0b10010, 0b10100, 0b11000, 0b10100, 0b10010, 0b10001),
    "L": (0b10000, 0b10000, 0b10000, 0b10000, 0b10000, 0b10000, 0b11111),
    "M": (0b10001, 0b11011, 0b10101, 0b10101, 0b10001, 0b10001, 0b10001),
    "N": (0b10001, 0b11001, 0b10101, 0b10011, 0b10001, 0b10001, 0b10001),
    "O": (0b01110, 0b10001, 0b10001, 0b10001, 0b10001, 0b10001, 0b01110),
    "P": (0b11110, 0b10001, 0b10001, 0b11110, 0b10000, 0b10000, 0b10000),
    "Q": (0b01110, 0b10001, 0b10001, 0b10001, 0b10101, 0b10010, 0b01101),
    "R": (0b11110, 0b10001, 0b10001, 0b11110, 0b10100, 0b10010, 0b10001),
    "S": (0b01111, 0b10000, 0b10000, 0b01110, 0b00001, 0b00001, 0b11110),
    "T": (0b11111, 0b00100, 0b00100, 0b00100, 0b00100, 0b00100, 0b00100),
    "U": (0b10001, 0b10001, 0b10001, 0b10001, 0b10001, 0b10001, 0b01110),
    "V": (0b10001, 0b10001, 0b10001, 0b10001, 0b10001, 0b01010, 0b00100),
    "W": (0b10001, 0b10001, 0b10001, 0b10101, 0b10101, 0b11011, 0b10001),
    "X": (0b10001, 0b10001, 0b01010, 0b00100, 0b01010, 0b10001, 0b10001),
    "Y": (0b10001, 0b10001, 0b01010, 0b00100, 0b00100, 0b00100, 0b00100),
    "Z": (0b11111, 0b00001, 0b00010, 0b00100, 0b01000, 0b10000, 0b11111),
    "0": (0b01110, 0b10001, 0b10011, 0b10101, 0b11001, 0b10001, 0b01110),
    "1": (0b00100, 0b01100, 0b00100, 0b00100, 0b00100, 0b00100, 0b01110),
    "2": (0b01110, 0b10001, 0b00001, 0b00110, 0b01000, 0b10000, 0b11111),
    "3": (0b11110, 0b00001, 0b00001, 0b01110, 0b00001, 0b00001, 0b11110),
    "4": (0b00010, 0b00110, 0b01010, 0b10010, 0b11111, 0b00010, 0b00010),
    "5": (0b11111, 0b10000, 0b11110, 0b00001, 0b00001, 0b10001, 0b01110),
    "6": (0b01110, 0b10000, 0b10000, 0b11110, 0b10001, 0b10001, 0b01110),
    "7": (0b11111, 0b00001, 0b00010, 0b00100, 0b01000, 0b01000, 0b01000),
    "8": (0b01110, 0b10001, 0b10001, 0b01110, 0b10001, 0b10001, 0b01110),
    "9": (0b01110, 0b10001, 0b10001, 0b01111, 0b00001, 0b00001, 0b01110),
    "/": (0b00001, 0b00010, 0b00010, 0b00100, 0b01000, 0b01000, 0b10000),
    ".": (0b00000, 0b00000, 0b00000, 0b00000, 0b00000, 0b01100, 0b01100),
    "+": (0b00000, 0b00100, 0b00100, 0b11111, 0b00100, 0b00100, 0b00000),
    "-": (0b00000, 0b00000, 0b00000, 0b11111, 0b00000, 0b00000, 0b00000),
    "_": (0b00000, 0b00000, 0b00000, 0b00000, 0b00000, 0b00000, 0b11111),
    ":": (0b00000, 0b01100, 0b01100, 0b00000, 0b01100, 0b01100, 0b00000),
    "|": (0b00100, 0b00100, 0b00100, 0b00100, 0b00100, 0b00100, 0b00100),
    "(": (0b00010, 0b00100, 0b01000, 0b01000, 0b01000, 0b00100, 0b00010),
    ")": (0b01000, 0b00100, 0b00010, 0b00010, 0b00010, 0b00100, 0b01000),
}


def _paeth(a: int, b: int, c: int) -> int:
    p = a + b - c
    pa = abs(p - a)
    pb = abs(p - b)
    pc = abs(p - c)
    if pa <= pb and pa <= pc:
        return a
    if pb <= pc:
        return b
    return c


def _parse_png_chunks(path: Path) -> tuple[int, int, int, bytes, bytes, bytes]:
    raw = path.read_bytes()
    if len(raw) < 33 or not raw.startswith(_PNG_SIG):
        raise ValidationError(f"invalid PNG signature: {path}")

    pos = len(_PNG_SIG)
    width = height = bit_depth = color_type = interlace = 0
    saw_ihdr = False
    idat_parts: list[bytes] = []
    palette = b""
    trns = b""

    while pos + 8 <= len(raw):
        try:
            length, ctype = struct.unpack(">I4s", raw[pos : pos + 8])
        except struct.error as exc:
            raise ValidationError(f"corrupt PNG chunk header in {path}") from exc
        pos += 8
        if pos + length + 4 > len(raw):
            raise ValidationError(f"truncated PNG chunk in {path}")
        chunk_data = raw[pos : pos + length]
        pos += length + 4
        if ctype == b"IHDR":
            if length != 13:
                raise ValidationError(f"invalid IHDR length in {path}")
            width, height, bit_depth, color_type, comp, filt, interlace = struct.unpack(">IIBBBBB", chunk_data)
            if comp != 0 or filt != 0:
                raise ValidationError(f"unsupported PNG compression/filter method in {path}")
            saw_ihdr = True
        elif ctype == b"PLTE":
            palette = chunk_data
        elif ctype == b"tRNS":
            trns = chunk_data
        elif ctype == b"IDAT":
            idat_parts.append(chunk_data)
        elif ctype == b"IEND":
            break

    if not saw_ihdr or width <= 0 or height <= 0:
        raise ValidationError(f"missing/invalid IHDR in {path}")
    if width > _MAX_DIM or height > _MAX_DIM or (width * height) > _MAX_PIXELS:
        raise ValidationError(f"PNG dimensions exceed safety cap ({width}x{height}) in {path}")
    if bit_depth != 8 or color_type not in _COLOR_BPP or interlace != 0:
        raise ValidationError(
            f"unsupported PNG format in {path} (depth={bit_depth}, color={color_type}, interlace={interlace})"
        )
    if color_type == 3 and (not palette or len(palette) % 3 != 0):
        raise ValidationError(f"indexed PNG missing valid PLTE chunk in {path}")

    try:
        decompressed = zlib.decompress(b"".join(idat_parts))
    except zlib.error as exc:
        raise ValidationError(f"corrupt compressed IDAT in {path}: {exc}") from exc

    bpp = _COLOR_BPP[color_type]
    expected_len = height * (1 + width * bpp)
    if len(decompressed) < expected_len:
        raise ValidationError(f"corrupt/incomplete PNG image data in {path}")
    return width, height, color_type, palette, trns, decompressed


def _blend_pixel(r: int, g: int, b: int, a: int) -> tuple[int, int, int]:
    if a == 255:
        return r, g, b
    if a == 0:
        return _TILE_BG
    inv = 255 - a
    bg_r, bg_g, bg_b = _TILE_BG
    return (
        (r * a + bg_r * inv) // 255,
        (g * a + bg_g * inv) // 255,
        (b * a + bg_b * inv) // 255,
    )


def _sample_row_to_rgb(
    row_buf: bytes | bytearray | memoryview,
    row_off: int,
    x_indices: list[int],
    color_type: int,
    palette: bytes,
    trns: bytes,
    dst: bytearray,
    dst_off: int,
) -> None:
    if color_type == 2:
        for i, sx in enumerate(x_indices):
            s = row_off + sx * 3
            d = dst_off + i * 3
            dst[d] = row_buf[s]
            dst[d + 1] = row_buf[s + 1]
            dst[d + 2] = row_buf[s + 2]
        return
    if color_type == 6:
        for i, sx in enumerate(x_indices):
            s = row_off + sx * 4
            r, g, b = _blend_pixel(row_buf[s], row_buf[s + 1], row_buf[s + 2], row_buf[s + 3])
            d = dst_off + i * 3
            dst[d], dst[d + 1], dst[d + 2] = r, g, b
        return
    if color_type == 0:
        for i, sx in enumerate(x_indices):
            v = row_buf[row_off + sx]
            d = dst_off + i * 3
            dst[d] = dst[d + 1] = dst[d + 2] = v
        return
    if color_type == 4:
        for i, sx in enumerate(x_indices):
            s = row_off + sx * 2
            v = row_buf[s]
            r, g, b = _blend_pixel(v, v, v, row_buf[s + 1])
            d = dst_off + i * 3
            dst[d], dst[d + 1], dst[d + 2] = r, g, b
        return
    # color_type == 3 (indexed palette)
    pal_count = len(palette) // 3
    for i, sx in enumerate(x_indices):
        idx = row_buf[row_off + sx]
        if idx >= pal_count:
            idx = 0
        p_off = idx * 3
        a = trns[idx] if idx < len(trns) else 255
        r, g, b = _blend_pixel(palette[p_off], palette[p_off + 1], palette[p_off + 2], a)
        d = dst_off + i * 3
        dst[d], dst[d + 1], dst[d + 2] = r, g, b


def _unfilter_row(
    ftype: int,
    src: memoryview,
    src_off: int,
    row_bytes: int,
    bpp: int,
    prev_row: bytearray,
    cur_row: bytearray,
) -> None:
    if ftype == 0:
        cur_row[:] = src[src_off : src_off + row_bytes]
    elif ftype == 1:
        for i in range(row_bytes):
            left = cur_row[i - bpp] if i >= bpp else 0
            cur_row[i] = (src[src_off + i] + left) & 0xFF
    elif ftype == 2:
        for i in range(row_bytes):
            cur_row[i] = (src[src_off + i] + prev_row[i]) & 0xFF
    elif ftype == 3:
        for i in range(row_bytes):
            left = cur_row[i - bpp] if i >= bpp else 0
            cur_row[i] = (src[src_off + i] + ((left + prev_row[i]) >> 1)) & 0xFF
    elif ftype == 4:
        for i in range(row_bytes):
            left = cur_row[i - bpp] if i >= bpp else 0
            up = prev_row[i]
            up_left = prev_row[i - bpp] if i >= bpp else 0
            cur_row[i] = (src[src_off + i] + _paeth(left, up, up_left)) & 0xFF
    else:
        raise ValidationError(f"unsupported PNG filter type {ftype}")


def read_and_downscale_png_rgb(
    path: Path,
    *,
    max_width: int = 360,
    max_height: int = 780,
) -> tuple[int, int, bytearray]:
    """Decode and downscale a PNG in one pass, converting only sampled pixels."""
    if not path.is_file():
        raise ValidationError(f"PNG file not found: {path}")
    width, height, color_type, palette, trns, decompressed = _parse_png_chunks(path)

    scale = min(1.0, max_width / float(width), max_height / float(height))
    nw = max(1, int(round(width * scale)))
    nh = max(1, int(round(height * scale)))

    y_targets: dict[int, list[int]] = {}
    for dy in range(nh):
        sy = min(height - 1, (dy * height) // nh)
        y_targets.setdefault(sy, []).append(dy)
    x_indices = [min(width - 1, (dx * width) // nw) for dx in range(nw)]

    bpp = _COLOR_BPP[color_type]
    row_bytes = width * bpp
    stride = 1 + row_bytes
    src_view = memoryview(decompressed)
    prev_row = bytearray(row_bytes)
    cur_row = bytearray(row_bytes)
    out = bytearray(nw * nh * 3)
    out_row_bytes = nw * 3

    for y in range(height):
        src_off = y * stride
        ftype = src_view[src_off]
        next_ftype = src_view[src_off + stride] if (y + 1 < height) else 0
        need_sample = y in y_targets
        need_prev_for_next = next_ftype in (2, 3, 4)

        if ftype == 0 and not need_prev_for_next:
            if need_sample:
                for dy in y_targets[y]:
                    _sample_row_to_rgb(src_view, src_off + 1, x_indices, color_type, palette, trns, out, dy * out_row_bytes)
            continue

        _unfilter_row(ftype, src_view, src_off + 1, row_bytes, bpp, prev_row, cur_row)
        if need_sample:
            for dy in y_targets[y]:
                _sample_row_to_rgb(cur_row, 0, x_indices, color_type, palette, trns, out, dy * out_row_bytes)
        prev_row, cur_row = cur_row, prev_row

    return nw, nh, out


def read_png_rgb(path: Path) -> tuple[int, int, bytearray]:
    """Decode a PNG file to full-resolution `(width, height, flat_rgb_bytearray)`."""
    if not path.is_file():
        raise ValidationError(f"PNG file not found: {path}")
    width, height, color_type, palette, trns, decompressed = _parse_png_chunks(path)
    bpp = _COLOR_BPP[color_type]
    row_bytes = width * bpp
    stride = 1 + row_bytes
    src_view = memoryview(decompressed)
    prev_row = bytearray(row_bytes)
    cur_row = bytearray(row_bytes)
    x_indices = list(range(width))
    rgb = bytearray(width * height * 3)
    out_row_bytes = width * 3

    for y in range(height):
        src_off = y * stride
        ftype = src_view[src_off]
        _unfilter_row(ftype, src_view, src_off + 1, row_bytes, bpp, prev_row, cur_row)
        _sample_row_to_rgb(cur_row, 0, x_indices, color_type, palette, trns, rgb, y * out_row_bytes)
        prev_row, cur_row = cur_row, prev_row

    return width, height, rgb


def downscale_rgb(
    w: int,
    h: int,
    rgb: bytearray | bytes,
    *,
    max_width: int = 360,
    max_height: int = 780,
) -> tuple[int, int, bytearray]:
    """Downscale an RGB buffer preserving aspect ratio using fast nearest sampling."""
    if w <= 0 or h <= 0:
        raise ValidationError("invalid image dimensions for downscale")
    scale = min(1.0, max_width / float(w), max_height / float(h))
    nw = max(1, int(round(w * scale)))
    nh = max(1, int(round(h * scale)))
    if nw == w and nh == h:
        return w, h, bytearray(rgb)

    out = bytearray(nw * nh * 3)
    x_map = [min(w - 1, (x * w) // nw) * 3 for x in range(nw)]
    src_stride = w * 3
    for y in range(nh):
        sy = min(h - 1, (y * h) // nh)
        src_row_off = sy * src_stride
        dst_off = y * nw * 3
        for x, sx_off in enumerate(x_map):
            s = src_row_off + sx_off
            d = dst_off + x * 3
            out[d : d + 3] = rgb[s : s + 3]
    return nw, nh, out


def _fill_rect(
    canvas: bytearray,
    canvas_w: int,
    x: int,
    y: int,
    w: int,
    h: int,
    color: tuple[int, int, int],
) -> None:
    row_bytes = bytes(color) * w
    for py in range(y, y + h):
        off = (py * canvas_w + x) * 3
        canvas[off : off + w * 3] = row_bytes


def draw_label_bar(
    canvas: bytearray,
    canvas_w: int,
    x: int,
    y: int,
    bar_w: int,
    bar_h: int,
    text: str,
) -> None:
    """Fill a header banner and draw crisp 2x-scaled 5x7 ASCII label text."""
    _fill_rect(canvas, canvas_w, x, y, bar_w, bar_h, _BAR_BG)
    cleaned = str(text or "SCREEN").upper()
    scale = 2 if bar_h >= 22 else 1
    char_step = 6 * scale
    max_chars = max(1, (bar_w - 12) // char_step)
    if len(cleaned) > max_chars:
        cleaned = cleaned[:max_chars]

    start_x = x + 6
    start_y = y + max(2, (bar_h - 7 * scale) // 2)
    fg_r, fg_g, fg_b = _TEXT_FG

    for idx, ch in enumerate(cleaned):
        glyph = _FONT_5X7.get(ch, _FONT_5X7[" "])
        gx = start_x + idx * char_step
        for row_idx, bits in enumerate(glyph):
            for col_idx in range(5):
                if (bits >> (4 - col_idx)) & 1:
                    px = gx + col_idx * scale
                    py = start_y + row_idx * scale
                    for sy in range(scale):
                        for sx in range(scale):
                            cx = px + sx
                            cy = py + sy
                            if cx < x + bar_w and cy < y + bar_h:
                                off = (cy * canvas_w + cx) * 3
                                canvas[off] = fg_r
                                canvas[off + 1] = fg_g
                                canvas[off + 2] = fg_b


def _png_chunk(ctype: bytes, data: bytes) -> bytes:
    crc = zlib.crc32(ctype)
    crc = zlib.crc32(data, crc) & 0xFFFFFFFF
    return struct.pack(">I", len(data)) + ctype + data + struct.pack(">I", crc)


def write_png_rgb(path: Path, width: int, height: int, rgb: bytearray | bytes) -> None:
    """Encode an RGB buffer as a standard 8-bit PNG and write it atomically."""
    row_bytes = width * 3
    if len(rgb) != height * row_bytes:
        raise ValidationError("RGB buffer length does not match dimensions")
    raw_scanlines = bytearray(height * (1 + row_bytes))
    for y in range(height):
        src_off = y * row_bytes
        dst_off = y * (1 + row_bytes)
        raw_scanlines[dst_off] = 0
        raw_scanlines[dst_off + 1 : dst_off + 1 + row_bytes] = rgb[src_off : src_off + row_bytes]

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    idat = zlib.compress(bytes(raw_scanlines), level=6)
    png_bytes = _PNG_SIG + _png_chunk(b"IHDR", ihdr) + _png_chunk(b"IDAT", idat) + _png_chunk(b"IEND", b"")
    path.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_bytes(path, png_bytes)


def build_contact_sheet(
    tiles: list[tuple[str, Path]],
    out_path: Path,
    *,
    max_cols: int = 4,
    tile_width: int = 360,
    tile_height: int = 780,
) -> dict[str, Any]:
    """Compose labeled screenshot tiles into a compact single contact-sheet PNG."""
    if not tiles:
        raise ValidationError("build_contact_sheet requires at least one screenshot tile")

    cols = max(1, min(int(max_cols), len(tiles)))
    pad = 10
    bar_h = 28
    decoded: list[tuple[str, Path, int, int, bytearray]] = []
    max_tw = 1
    max_th = 1

    for label, src_path in tiles:
        dw, dh, drgb = read_and_downscale_png_rgb(src_path, max_width=tile_width, max_height=tile_height)
        max_tw = max(max_tw, dw)
        max_th = max(max_th, dh)
        decoded.append((label, src_path, dw, dh, drgb))

    cell_w = max(max_tw, 120)
    cell_h = bar_h + max_th
    rows = (len(decoded) + cols - 1) // cols
    out_w = pad + cols * (cell_w + pad)
    out_h = pad + rows * (cell_h + pad)

    bg_row = bytes(_BG_RGB) * out_w
    canvas = bytearray(bg_row * out_h)

    tile_meta: list[dict[str, str]] = []
    for idx, (label, src_path, dw, dh, drgb) in enumerate(decoded):
        r = idx // cols
        c = idx % cols
        cx = pad + c * (cell_w + pad)
        cy = pad + r * (cell_h + pad)
        _fill_rect(canvas, out_w, cx, cy + bar_h, cell_w, max_th, _TILE_BG)
        draw_label_bar(canvas, out_w, cx, cy, cell_w, bar_h, label)

        img_x = cx + (cell_w - dw) // 2
        img_y = cy + bar_h
        row_len = dw * 3
        for py in range(dh):
            src_off = py * row_len
            dst_off = ((img_y + py) * out_w + img_x) * 3
            canvas[dst_off : dst_off + row_len] = drgb[src_off : src_off + row_len]
        tile_meta.append({"label": label, "source": str(src_path)})

    write_png_rgb(out_path, out_w, out_h, canvas)
    return {
        "path": str(out_path),
        "width": out_w,
        "height": out_h,
        "cols": cols,
        "rows": rows,
        "tile_count": len(decoded),
        "tiles": tile_meta,
    }
