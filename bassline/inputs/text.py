"""Parsers for plain-text music: ASCII guitar/bass tablature and chord charts.

ASCII tab carries pitch exactly but rhythm only approximately (by horizontal spacing), so note
onsets are estimated from each note's column position inside its bar.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from ..analysis.chords import is_chord_symbol
from ..music import ChordSymbol, Note, Score, SectionMarker, pitch_class

# Default tunings, listed from the highest string (top line of a tab) to the lowest.
DEFAULT_TUNINGS: dict[int, list[int]] = {
    4: [43, 38, 33, 28],  # bass: G2 D2 A1 E1
    5: [43, 38, 33, 28, 23],  # 5-string bass: G D A E B0
    6: [64, 59, 55, 50, 45, 40],  # guitar: E4 B3 G3 D3 A2 E2
    7: [64, 59, 55, 50, 45, 40, 35],  # 7-string guitar
    8: [64, 59, 55, 50, 45, 40, 35, 30],
}

_LABEL_RE = re.compile(r"^\s*(?P<label>[A-Ga-g][#b]?)?\s*(?P<sep>[|:\]\[])?")
_BODY_CHARS = set("0123456789-|hpbrsx/\\~()<>.*=^vtXSHPBR[]{} ")
_SECTION_RE = re.compile(
    r"^\s*[\[(]?\s*(?P<name>(?:intro|verse|pre[- ]?chorus|chorus|bridge|outro|solo|interlude|"
    r"refrain|hook|break(?:down)?|riff|coda|instrumental|ending|tag|post[- ]?chorus|main riff|"
    r"part)\b[^\]):]*)[\]):]?\s*$",
    re.IGNORECASE,
)
_REPEAT_RE = re.compile(r"^\(?[xX×]\s*(\d+)\)?$|^\(?(\d+)\s*[xX×]\)?$")


@dataclass
class _TabLine:
    raw: str
    label: str | None
    body: str  # text after the label/separator, starting at the first bar or dash
    body_offset: int  # column in raw where body starts


def _parse_tab_line(line: str) -> _TabLine | None:
    stripped = line.rstrip()
    if len(stripped.strip()) < 6:
        return None
    m = _LABEL_RE.match(stripped)
    label = m.group("label") if m else None
    start = m.end() if m else 0
    # Body begins at the first bar line or dash after the label.
    rest = stripped[start:]
    if m and m.group("sep") == "|":
        start -= 1  # keep the opening bar line as part of the body
        rest = stripped[start:]
    body = rest.rstrip()
    if not body:
        return None
    if any(ch not in _BODY_CHARS for ch in body):
        # Allow trailing annotations like "x2" or "(repeat)" after the final bar line.
        last_bar = body.rfind("|")
        if last_bar <= 0 or any(ch not in _BODY_CHARS for ch in body[:last_bar + 1]):
            return None
        body = body[:last_bar + 1]
    dashes = body.count("-")
    if dashes < 4 or dashes < 0.4 * len(body.replace(" ", "")):
        return None
    if label is None and not body.lstrip().startswith(("|", "-")):
        return None
    return _TabLine(stripped, label, body, start)


def _tuning_from_labels(labels: list[str | None], override: list[int] | None) -> list[int]:
    n = len(labels)
    if override is not None:
        if len(override) != n:
            raise ValueError(f"tuning has {len(override)} strings but the tab has {n} lines")
        return override
    default = DEFAULT_TUNINGS.get(n)
    if default is None:
        raise ValueError(f"unsupported number of tab lines: {n}")
    tuning = []
    for lab, ref in zip(labels, default):
        if lab is None:
            tuning.append(ref)
            continue
        try:
            pc = pitch_class(lab)
        except ValueError:
            tuning.append(ref)
            continue
        # Choose the octave of this pitch class closest to the default string pitch.
        candidates = [pc + 12 * octave for octave in range(0, 10)]
        tuning.append(min(candidates, key=lambda p: (abs(p - ref), p)))
    return tuning


def _read_frets(body: str) -> list[tuple[int, int]]:
    """Return (column, fret) pairs found in one tab line body."""
    out = []
    i = 0
    while i < len(body):
        ch = body[i]
        if ch.isdigit():
            j = i + 1
            if j < len(body) and body[j].isdigit() and int(body[i:j + 1]) <= 24:
                j += 1
            out.append((i, int(body[i:j])))
            i = j
        else:
            i += 1
    return out


def _bar_columns(bodies: list[str]) -> list[int]:
    width = max(len(b) for b in bodies)
    cols = []
    for c in range(width):
        bars = sum(1 for b in bodies if c < len(b) and b[c] == "|")
        if bars * 2 > len(bodies):
            cols.append(c)
    return cols


def _measure_spans(bodies: list[str]) -> list[tuple[int, int]]:
    """Column spans [start, end) of each bar in a system."""
    width = max(len(b) for b in bodies)
    bars = _bar_columns(bodies)
    edges = [-1] + bars + [width]
    spans = []
    for a, b in zip(edges, edges[1:]):
        start, end = a + 1, b
        if end - start < 2:
            continue  # double bar lines / repeat signs
        segment = [body[start:end] for body in bodies]
        if not any(any(ch.isdigit() or ch == "-" for ch in s) for s in segment):
            continue
        spans.append((start, end))
    return spans


def _is_chord_line(line: str) -> bool:
    tokens = [t for t in re.split(r"[\s|]+", line.strip()) if t and t not in ("-", "/", "%", "N.C.", "NC")]
    tokens = [t for t in tokens if not _REPEAT_RE.match(t)]
    return bool(tokens) and all(is_chord_symbol(t) for t in tokens)


def _section_name(line: str) -> str | None:
    m = _SECTION_RE.match(line)
    if not m:
        return None
    name = m.group("name").strip()
    return name[:1].upper() + name[1:]


def looks_like_tab(text: str) -> bool:
    return sum(1 for line in text.splitlines() if _parse_tab_line(line)) >= 4


def looks_like_chord_chart(text: str) -> bool:
    return sum(1 for line in text.splitlines() if line.strip() and _is_chord_line(line)) >= 2


def parse_text(text: str, beats_per_measure: float = 4.0,
               tuning: list[int] | None = None) -> Score:
    """Parse text that contains ASCII tab, a chord chart, or both."""
    if looks_like_tab(text):
        return parse_ascii_tab(text, beats_per_measure, tuning)
    if looks_like_chord_chart(text):
        return parse_chord_chart(text, beats_per_measure)
    raise ValueError("no guitar/bass tab or chord symbols were recognised in the text")


# ----------------------------------------------------------------------------- tab


def parse_ascii_tab(text: str, beats_per_measure: float = 4.0,
                    tuning: list[int] | None = None) -> Score:
    lines = text.splitlines()
    parsed = [_parse_tab_line(line) for line in lines]
    notes: list[Note] = []
    chords: list[ChordSymbol] = []
    sections: list[SectionMarker] = []
    measure_index = 0
    pending_chord_line: str | None = None
    title = None
    warnings = ["Rhythm is estimated from tab spacing; check note lengths against the recording."]
    tunings_seen: set[tuple[int, ...]] = set()

    i = 0
    while i < len(lines):
        if parsed[i] is None:
            line = lines[i]
            if line.strip():
                name = _section_name(line)
                if name:
                    sections.append(SectionMarker(name, measure_index))
                    pending_chord_line = None
                elif _is_chord_line(line):
                    pending_chord_line = line
                elif title is None and not sections and measure_index == 0 and len(line.strip()) < 80:
                    title = line.strip()
            i += 1
            continue

        system: list[_TabLine] = []
        while i < len(lines) and parsed[i] is not None:
            system.append(parsed[i])
            i += 1
        if len(system) not in DEFAULT_TUNINGS:
            warnings.append(f"Skipped a {len(system)}-line block that does not look like a full tab system.")
            pending_chord_line = None
            continue

        system_tuning = _tuning_from_labels([t.label for t in system], tuning)
        tunings_seen.add(tuple(system_tuning))
        # Re-align bodies on a common origin in case labels differ in width.
        origin = min(t.body_offset for t in system)
        bodies = [" " * (t.body_offset - origin) + t.body for t in system]
        spans = _measure_spans(bodies)
        if not spans:
            continue
        if len(spans) == 1 and spans[0][1] - spans[0][0] > 40:
            warnings.append("A tab line has no bar lines; it was treated as a single bar.")

        fret_events = [(row, col, fret) for row, body in enumerate(bodies) for col, fret in _read_frets(body)]
        onsets_by_measure: dict[int, list[tuple[float, int]]] = {}
        for row, col, fret in fret_events:
            for k, (start, end) in enumerate(spans):
                if start <= col < end:
                    # Skip the conventional leading dash; quantise onsets to 1/16 note.
                    lead = 1 if all(start < len(b) and b[start] == "-" for b in bodies) else 0
                    frac = (col - start - lead) / max(end - start - lead, 1)
                    beat = round(frac * beats_per_measure * 4) / 4
                    beat = min(beat, beats_per_measure - 0.25)
                    onsets_by_measure.setdefault(k, []).append((beat, system_tuning[row] + fret))
                    break

        for k in range(len(spans)):
            events = sorted(onsets_by_measure.get(k, []))
            starts = sorted({b for b, _ in events})
            for beat, pitch in events:
                later = [s for s in starts if s > beat]
                end = later[0] if later else beats_per_measure
                notes.append(Note(pitch, (measure_index + k) * beats_per_measure + beat,
                                  end - beat, measure_index + k))

        if pending_chord_line is not None:
            for m in re.finditer(r"\S+", pending_chord_line):
                token = m.group(0)
                if not is_chord_symbol(token):
                    continue
                col = m.start() - origin
                k = next((idx for idx, (s, e) in enumerate(spans) if col < e), len(spans) - 1)
                s, e = spans[k]
                frac = max(0, col - s - 1) / max(e - s - 1, 1)
                beat = min(round(frac * beats_per_measure), beats_per_measure - 1)
                chords.append(ChordSymbol(token, (measure_index + k) * beats_per_measure + beat,
                                          measure_index + k))
            pending_chord_line = None
        measure_index += len(spans)

    if len(tunings_seen) > 1:
        warnings.append("The tab changes tuning between systems.")
    return Score(notes, chords, sections, beats_per_measure, measure_index, title, "ascii-tab",
                 warnings, input_tuning=list(sorted(tunings_seen)[0]) if tunings_seen else None)


# ------------------------------------------------------------------------ chord chart


def parse_chord_chart(text: str, beats_per_measure: float = 4.0) -> Score:
    """Parse chord charts: chords-over-lyrics sheets or bar-line charts like ``| Am | F | C G |``.

    Without bar lines each chord is assumed to last one bar. ``%`` repeats the previous bar and a
    trailing ``x2`` repeats the whole line.
    """
    chords: list[ChordSymbol] = []
    sections: list[SectionMarker] = []
    measure = 0
    title = None
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        name = _section_name(stripped)
        if name:
            sections.append(SectionMarker(name, measure))
            continue
        if not _is_chord_line(stripped):
            if title is None and measure == 0 and not sections and len(stripped) < 80:
                title = stripped
            continue

        tokens = stripped.split()
        repeat = 1
        if tokens and _REPEAT_RE.match(tokens[-1]):
            rm = _REPEAT_RE.match(tokens[-1])
            repeat = int(rm.group(1) or rm.group(2))
            stripped = stripped[: stripped.rfind(tokens[-1])]

        if "|" in stripped:
            bars = [b.split() for b in stripped.split("|")]
            bars = [b for b in bars if b]
        else:
            bars = [[t] for t in stripped.split() if t not in ("-", "/")]

        line_bars: list[list[str]] = []
        for bar in bars:
            if bar == ["%"] and line_bars:
                line_bars.append(line_bars[-1])
            else:
                line_bars.append([t for t in bar if is_chord_symbol(t)])
        for _ in range(repeat):
            for bar in line_bars:
                if bar:
                    step = beats_per_measure / len(bar)
                    for j, sym in enumerate(bar):
                        chords.append(ChordSymbol(sym, measure * beats_per_measure + j * step, measure, step))
                measure += 1

    return Score([], chords, sections, beats_per_measure, measure, title, "chord-chart", [])
