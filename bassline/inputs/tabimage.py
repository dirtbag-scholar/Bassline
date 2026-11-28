"""Recognise tablature in images by geometry + digit OCR.

Plain OCR cannot read ASCII tab reliably (rows of dashes look like graphics to Tesseract), and
many PDFs draw tab with real lines. Both cases look the same to this module:

1. find thin horizontal lines and group evenly spaced ones into tab systems (4-7 strings);
2. find vertical bar lines spanning a system;
3. erase the string lines, OCR only digits (with bounding boxes), and snap each number to its
   string by vertical position and to a beat by horizontal position inside its bar.
"""

from __future__ import annotations

from dataclasses import dataclass

from ..music import Note, Score
from .text import DEFAULT_TUNINGS


@dataclass
class _System:
    lines: list[float]  # y centres, top (highest string) first
    thickness: int
    x_left: int
    x_right: int

    @property
    def spacing(self) -> float:
        gaps = [b - a for a, b in zip(self.lines, self.lines[1:])]
        return sorted(gaps)[len(gaps) // 2]


def _runs(mask_row) -> int:
    """Length of the longest run of True values in a 1-D boolean array."""
    import numpy as np

    if not mask_row.any():
        return 0
    padded = np.concatenate(([0], mask_row.astype(np.int8), [0]))
    diff = np.diff(padded)
    starts, ends = np.where(diff == 1)[0], np.where(diff == -1)[0]
    return int((ends - starts).max())


def _dilate_h(dark, k: int):
    import numpy as np

    pad = np.pad(dark.astype(np.int32), ((0, 0), (k, k)))
    cs = np.cumsum(pad, axis=1)
    cs = np.pad(cs, ((0, 0), (1, 0)))
    return (cs[:, 2 * k + 1:] - cs[:, :-2 * k - 1]) > 0


def find_systems(dark, allow_five: bool = False) -> list[_System]:
    import numpy as np

    h, w = dark.shape
    k = max(3, w // 160)
    dil = _dilate_h(dark, k)
    min_run = 0.35 * w
    line_rows = [y for y in range(h) if _runs(dil[y]) >= min_run]

    # Group consecutive rows into lines; keep only thin ones (text bands are thick).
    groups: list[list[int]] = []
    for y in line_rows:
        if groups and y - groups[-1][-1] <= 1:
            groups[-1].append(y)
        else:
            groups.append([y])
    max_thick = max(4, h // 120)
    lines = [(sum(g) / len(g), len(g)) for g in groups if len(g) <= max_thick]

    systems: list[_System] = []
    current: list[tuple[float, int]] = []

    def flush() -> None:
        n = len(current)
        valid = {4, 6, 7} | ({5} if allow_five else set())
        if n in valid:
            ys = [c[0] for c in current]
            thick = max(c[1] for c in current)
            rows = [int(round(y)) for y in ys]
            cover = np.mean([dil[r] for r in rows], axis=0) > 0.5
            xs = np.where(cover)[0]
            if len(xs):
                systems.append(_System(ys, thick, int(xs[0]), int(xs[-1])))

    for y, t in lines:
        if not current:
            current = [(y, t)]
            continue
        gap = y - current[-1][0]
        first_gap = current[1][0] - current[0][0] if len(current) > 1 else None
        if (first_gap is None and gap < h / 6) or (first_gap and 0.75 * first_gap <= gap <= 1.33 * first_gap):
            current.append((y, t))
        else:
            flush()
            current = [(y, t)]
    flush()
    return systems


def find_barlines(dark, system: _System) -> list[int]:
    """Columns with a long vertical stroke through every string line.

    A drawn bar line spans the whole system; stacked ``|`` characters in an ASCII-tab image
    give a stroke of ~0.7-1.0x the line spacing at each line. Fret digits are shorter
    (~0.5x), so they don't qualify.
    """
    import numpy as np

    s = system.spacing
    x0 = max(0, system.x_left - 3)
    x1 = min(dark.shape[1], system.x_right + 4)
    h = dark.shape[0]
    reach = int(s)
    ok = np.ones(x1 - x0, dtype=bool)
    for y in system.lines:
        yc = int(round(y))
        cols = dark[:, x0:x1]
        up = np.zeros(x1 - x0, dtype=np.int32)
        alive = cols[yc].copy()
        for r in range(1, reach):
            if yc - r < 0:
                break
            alive &= cols[yc - r]
            up += alive
        down = np.zeros(x1 - x0, dtype=np.int32)
        alive = cols[yc].copy()
        for r in range(1, reach):
            if yc + r >= h:
                break
            alive &= cols[yc + r]
            down += alive
        run = np.where(cols[yc], up + down + 1, 0)
        ok &= run >= 0.65 * s
    xs = [x0 + int(i) for i in np.where(ok)[0]]
    bars: list[list[int]] = []
    for x in xs:
        if bars and x - bars[-1][-1] <= 2:
            bars[-1].append(x)
        else:
            bars.append([x])
    return [int(sum(b) / len(b)) for b in bars]


def _erase_lines(gray, dark, system: _System, bars: list[int]):
    img = gray.copy()
    t = max(1, system.thickness // 2 + 1)
    h = img.shape[0]
    for y in system.lines:
        yc = int(round(y))
        above, below = max(0, yc - t - 2), min(h - 1, yc + t + 2)
        keep = dark[above] | dark[below]  # a glyph stroke continues through the line here
        for r in range(max(0, yc - t), min(h, yc + t + 1)):
            img[r, ~keep] = 255
    s = system.spacing
    top = max(0, int(system.lines[0] - 0.6 * s))
    bottom = int(system.lines[-1] + 0.6 * s) + 1
    for x in bars:
        img[top:bottom, max(0, x - 3):x + 4] = 255
    return img


_DIGITS = "-c tessedit_char_whitelist=0123456789"


def _blobs(dark_band, min_w: int, gap: int) -> list[tuple[int, int]]:
    """Horizontal extents [a, b) of ink clusters in a strip."""
    cols = dark_band.any(axis=0)
    spans: list[list[int]] = []
    for x, on in enumerate(cols):
        if not on:
            continue
        if spans and x - spans[-1][1] <= gap:
            spans[-1][1] = x + 1
        else:
            spans.append([x, x + 1])
    return [(a, b) for a, b in spans if b - a >= min_w]


def _ocr_digits(img, system: _System):
    """OCR fret numbers string by string.

    Each string is OCR'd as a single text line; any ink blob the line pass missed is then OCR'd
    on its own. Returns (text, x, y, w, h) boxes in image coordinates.
    """
    import pytesseract  # type: ignore
    from PIL import Image

    s = system.spacing
    left = max(0, system.x_left)
    right = min(img.shape[1], system.x_right)
    words = []
    for y in system.lines:
        top = max(0, int(y - 0.48 * s))
        bottom = min(img.shape[0], int(y + 0.48 * s))
        strip = img[top:bottom, left:right]
        dark = strip < 150
        # Ignore specks shorter than a third of a digit (bar-line leftovers, dust).
        tall = dark.sum(axis=0) >= max(2, int(0.15 * s))
        blobs = _blobs(dark & tall[None, :], max(2, int(0.05 * s)), max(2, int(0.25 * s)))
        if not blobs:
            continue
        pad = int(0.5 * s)
        canvas = Image.new("L", (strip.shape[1] + 2 * pad, strip.shape[0] + 2 * pad), 255)
        canvas.paste(Image.fromarray(strip), (pad, pad))
        data = pytesseract.image_to_data(canvas, config=f"--psm 7 {_DIGITS}",
                                         output_type=pytesseract.Output.DICT)
        found = []
        for text, x, w in zip(data["text"], data["left"], data["width"]):
            text = (text or "").strip()
            if text.isdigit():
                found.append((text, x - pad, w))

        # Each blob is one fret number. Label blobs from the line pass where that is
        # unambiguous; OCR the rest one by one.
        labels: dict[int, str] = {}
        for text, x, w in found:
            inside = [i for i, (a, b) in enumerate(blobs) if x - 2 <= (a + b) / 2 <= x + w + 2]
            if len(inside) == 1:
                labels[inside[0]] = text
            elif len(inside) > 1 and len(text) == len(inside):
                for i, ch in zip(inside, text):
                    labels[i] = ch
        for i, (a, b) in enumerate(blobs):
            text = labels.get(i)
            if text is None:
                crop = Image.new("L", (b - a + 2 * pad, strip.shape[0] + 2 * pad), 255)
                crop.paste(Image.fromarray(strip[:, a:b]), (pad, pad))
                text = pytesseract.image_to_string(crop, config=f"--psm 8 {_DIGITS}").strip()
            if text.isdigit():
                words.append((text, a + left, int(y - 0.25 * s), b - a, int(0.5 * s)))
    return words


def recognize_tab_image(image, beats_per_measure: float = 4.0, tuning: list[int] | None = None,
                        allow_five: bool = False) -> Score | None:
    """Return a Score if the image contains tab systems with fret numbers, else ``None``."""
    import numpy as np
    from PIL import Image, ImageOps

    img = ImageOps.grayscale(image)
    if img.width < 1600:
        factor = -(-1600 // img.width)
        img = img.resize((img.width * factor, img.height * factor), Image.LANCZOS)
    gray = np.asarray(img, dtype=np.uint8)
    if gray.mean() < 128:
        gray = 255 - gray
    # Normalise contrast (screenshots often have grey backgrounds), then binarise.
    lo, hi = np.percentile(gray, 1), np.percentile(gray, 99)
    if hi - lo > 30:
        gray = np.clip((gray.astype(np.float32) - lo) * 255.0 / (hi - lo), 0, 255).astype(np.uint8)
    dark = gray < 150
    gray = np.where(dark, 0, 255).astype(np.uint8)

    systems = find_systems(dark, allow_five)
    if not systems:
        return None

    notes: list[Note] = []
    measure_index = 0
    for system in systems:
        n_strings = len(system.lines)
        open_pitches = tuning if tuning and len(tuning) == n_strings else DEFAULT_TUNINGS[n_strings]
        bars = find_barlines(dark, system)
        # Drop the string-name labels ("e|", "B|") left of the opening bar line.
        width = system.x_right - system.x_left
        if bars and bars[0] - system.x_left < 0.1 * width:
            system.x_left = bars[0]
        if bars and system.x_right - bars[-1] < 0.1 * width:
            system.x_right = bars[-1]
        edges = sorted(set([system.x_left] + bars + [system.x_right]))
        spans = [(a, b) for a, b in zip(edges, edges[1:]) if b - a > system.spacing]
        if not spans:
            continue
        cleaned = _erase_lines(gray, dark, system, bars)
        words = _ocr_digits(cleaned, system)

        events = []  # (measure_k, x_offset_fraction, string, fret)
        for text, x, y, w, h in words:
            cy = y + h / 2
            string = min(range(n_strings), key=lambda i: abs(system.lines[i] - cy))
            if abs(system.lines[string] - cy) > 0.5 * system.spacing:
                continue
            # "12" is fret twelve; "35" or longer runs are separate single-digit frets.
            frets = [text] if len(text) == 1 or (len(text) == 2 and int(text) <= 24) else list(text)
            step = w / len(frets)
            for j, f in enumerate(frets):
                xc = x + (j + 0.5) * step
                k = next((i for i, (a, b) in enumerate(spans) if a <= xc < b), None)
                if k is None:
                    continue
                events.append((k, xc, string, int(f)))
        if not events:
            continue

        # Estimate the empty padding at the start of each bar from the earliest notes.
        offsets = {}
        for k, xc, _, _ in events:
            a, _b = spans[k]
            offsets[k] = min(offsets.get(k, 1e9), xc - a)
        avg_w = sum(b - a for a, b in spans) / len(spans)
        firsts = sorted(offsets.values())
        median = firsts[len(firsts) // 2]
        robust = [o for o in firsts if o >= 0.5 * median] or firsts  # ignore stray specks
        pad = min(robust[0], 0.2 * avg_w)

        by_measure: dict[int, list[tuple[float, int]]] = {}
        for k, xc, string, fret in events:
            a, b = spans[k]
            frac = max(0.0, (xc - a - pad) / max(b - a - pad, 1))
            beat = min(round(frac * beats_per_measure * 4) / 4, beats_per_measure - 0.25)
            by_measure.setdefault(k, []).append((beat, open_pitches[string] + fret))
        for k in range(len(spans)):
            evs = sorted(by_measure.get(k, []))
            starts = sorted({b for b, _ in evs})
            for beat, pitch in evs:
                later = [s for s in starts if s > beat]
                end = later[0] if later else beats_per_measure
                notes.append(Note(pitch, (measure_index + k) * beats_per_measure + beat, end - beat,
                                  measure_index + k))
        measure_index += len(spans)

    if not notes:
        return None
    n_strings = len(systems[0].lines)
    input_tuning = tuning if tuning and len(tuning) == n_strings else DEFAULT_TUNINGS[n_strings]
    return Score(notes, [], [], beats_per_measure, measure_index, None, "image-tab",
                 ["Tab was read from an image (line detection + digit OCR); double-check fret "
                  "numbers. String tuning assumed standard unless --input-tuning is given.",
                  "Rhythm is estimated from note spacing."],
                 input_tuning=list(input_tuning))
