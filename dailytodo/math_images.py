"""Pictures of `$formulas$`: drawn once with matplotlib's mathtext (a LaTeX subset, no TeX install
needed) into a cache folder and reused afterwards. Drawing is slow (loading matplotlib alone takes
seconds): the app only looks in the cache itself, and leaves drawing to formula_worker.py.

Text centres a picture on some height above the line its letters stand on. ``line`` says which, so that
the letters in the picture stand on that line too: (that height, how high the picture is at least), in
pixels. A picture as high as a line of text doesn't move the text when it appears."""
from __future__ import annotations

import hashlib
import math
import os
import struct
from pathlib import Path

SCALE = 2  # drawn at twice the size it is shown at, so it stays sharp on a high-DPI screen
Line = tuple[float, int]
_PNG_HEADER = 8 + 8  # signature + the IHDR chunk's length and name; width and height follow


def _hex_colour(colour: str) -> str:
    """QML writes colours as #rrggbb or #aarrggbb; matplotlib wants #rrggbbaa."""
    if len(colour) == 9 and colour.startswith("#"):
        return "#" + colour[3:] + colour[1:3]
    return colour or "#000000"


def _picture_path(latex: str, colour: str, pixel_size: float, line: Line, folder: Path) -> Path:
    key = hashlib.sha1(f"v3|{latex}|{colour}|{pixel_size}|{line[0]}|{line[1]}".encode()).hexdigest()[:20]
    return folder / f"{key}.png"


def cached_formula(latex: str, colour: str, pixel_size: float, line: Line, folder: Path) -> dict | None:
    """What ``render_formula`` gives, if the formula was drawn before; else None. Fast."""
    path = _picture_path(latex, colour, pixel_size, line, folder)
    try:
        with path.open("rb") as handle:
            head = handle.read(_PNG_HEADER + 8)
        width, height = struct.unpack(">II", head[_PNG_HEADER:])
    except (OSError, struct.error):
        return None
    return {"path": str(path), "width": width / SCALE, "height": height / SCALE}


def render_formula(latex: str, colour: str, pixel_size: float, line: Line, folder: Path) -> dict | None:
    """{"path", "width", "height"} (logical pixels) of the formula, or None when it can't be
    drawn: matplotlib isn't installed or the formula isn't valid."""
    path = _picture_path(latex, colour, pixel_size, line, folder)
    if not path.is_file():
        unfinished = path.with_suffix(f".{os.getpid()}.tmp")  # never a half-written picture in the cache
        try:
            from matplotlib.backends.backend_agg import FigureCanvasAgg
            from matplotlib.figure import Figure
            from matplotlib.transforms import Bbox

            folder.mkdir(parents=True, exist_ok=True)
            dpi = 96 * SCALE
            figure = Figure(dpi=dpi)
            drawn = figure.text(0, 0, f"${latex}$", fontsize=pixel_size * 0.75,  # points at 96 dpi
                                color=_hex_colour(colour), va="baseline")
            box = drawn.get_window_extent(FigureCanvasAgg(figure).get_renderer())
            middle, least = line[0] * SCALE, line[1]
            # whole pixels, and as much above the text as below it: it isn't blurred then
            higher = math.ceil(max(box.y1 - middle, middle - box.y0) / SCALE - least / 2)
            half = (least / 2 + max(0, higher)) * SCALE
            width = math.ceil((box.width + 4) / SCALE) * SCALE
            left = box.x0 - (width - box.width) / 2
            around = Bbox.from_extents(left, middle - half, left + width, middle + half)
            # math_to_image would paint a white background, which hides light text
            figure.savefig(str(unfinished), format="png", transparent=True,
                           bbox_inches=Bbox(around.get_points() / dpi), pad_inches=0)
            unfinished.replace(path)
        except Exception:  # not installed, or not a formula mathtext understands
            unfinished.unlink(missing_ok=True)
            return None
    return cached_formula(latex, colour, pixel_size, line, folder)
