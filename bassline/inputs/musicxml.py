"""Minimal MusicXML reader (``.musicxml``, ``.xml`` and compressed ``.mxl``).

Handles pitched notes, chords, rests, ties, backup/forward (multiple voices), time signatures
and ``<harmony>`` chord symbols. This is also the format produced by optical music recognition
(OMR) tools, so scanned sheet music flows through here.
"""

from __future__ import annotations

import io
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path

from ..music import ChordSymbol, Note, Score, note_name

_STEP_PC = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}
_KIND_SUFFIX = {
    "major": "", "minor": "m", "dominant": "7", "major-seventh": "maj7", "minor-seventh": "m7",
    "diminished": "dim", "diminished-seventh": "dim7", "half-diminished": "m7b5",
    "augmented": "aug", "suspended-fourth": "sus4", "suspended-second": "sus2", "power": "5",
    "major-sixth": "6", "minor-sixth": "m6", "dominant-ninth": "9", "major-ninth": "maj9",
    "minor-ninth": "m9",
}


def _strip_ns(root: ET.Element) -> None:
    for el in root.iter():
        if isinstance(el.tag, str) and "}" in el.tag:
            el.tag = el.tag.split("}", 1)[1]


def _read_xml_bytes(path: Path) -> bytes:
    data = path.read_bytes()
    if zipfile.is_zipfile(io.BytesIO(data)):
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            target = None
            if "META-INF/container.xml" in zf.namelist():
                container = ET.fromstring(zf.read("META-INF/container.xml"))
                _strip_ns(container)
                rootfile = container.find(".//rootfile")
                if rootfile is not None:
                    target = rootfile.get("full-path")
            if target is None:
                target = next(n for n in zf.namelist()
                              if n.endswith((".xml", ".musicxml")) and not n.startswith("META-INF"))
            return zf.read(target)
    return data


def parse_musicxml(path: str | Path, parts: list[str] | None = None) -> Score:
    """Parse a MusicXML file. ``parts`` optionally restricts to part ids or names."""
    return parse_musicxml_string(_read_xml_bytes(Path(path)), parts)


def parse_musicxml_string(data: bytes | str, parts: list[str] | None = None) -> Score:
    root = ET.fromstring(data)
    _strip_ns(root)
    if root.tag == "score-timewise":
        raise ValueError("score-timewise MusicXML is not supported; export as score-partwise")

    part_names = {sp.get("id"): (sp.findtext("part-name") or "").strip()
                  for sp in root.iter("score-part")}
    title = root.findtext(".//work-title") or root.findtext(".//movement-title")

    notes: list[Note] = []
    chords: list[ChordSymbol] = []
    beats_per_measure = 4.0
    num_measures = 0
    chord_keys: set[tuple[float, str]] = set()

    for part in root.findall("part"):
        pid = part.get("id")
        if parts and pid not in parts and part_names.get(pid) not in parts:
            continue
        divisions = 1.0
        measure_start = 0.0
        measure_len = 4.0
        open_ties: dict[int, int] = {}  # pitch -> index in notes of a tied note awaiting continuation
        for m_idx, measure in enumerate(part.findall("measure")):
            cursor = 0.0
            last_onset = 0.0
            max_cursor = 0.0
            for el in measure:
                if el.tag == "attributes":
                    if el.findtext("divisions"):
                        divisions = float(el.findtext("divisions"))
                    t = el.find("time")
                    if t is not None and t.findtext("beats") and t.findtext("beat-type"):
                        try:
                            beats = sum(float(b) for b in t.findtext("beats").split("+"))
                            measure_len = beats * 4.0 / float(t.findtext("beat-type"))
                            if m_idx == 0:
                                beats_per_measure = measure_len
                        except ValueError:
                            pass
                elif el.tag == "backup":
                    cursor -= float(el.findtext("duration") or 0) / divisions
                elif el.tag == "forward":
                    cursor += float(el.findtext("duration") or 0) / divisions
                elif el.tag == "harmony":
                    sym = _harmony_symbol(el)
                    offset = float(el.findtext("offset") or 0) / divisions
                    if sym:
                        start = measure_start + cursor + offset
                        if (start, sym) not in chord_keys:
                            chord_keys.add((start, sym))
                            chords.append(ChordSymbol(sym, start, m_idx))
                elif el.tag == "note":
                    if el.find("grace") is not None:
                        continue
                    dur = float(el.findtext("duration") or 0) / divisions
                    is_chord = el.find("chord") is not None
                    onset = last_onset if is_chord else cursor
                    if not is_chord:
                        last_onset = cursor
                        cursor += dur
                    max_cursor = max(max_cursor, cursor)
                    pitch_el = el.find("pitch")
                    if pitch_el is None or el.find("rest") is not None:
                        continue
                    pitch = (_STEP_PC[pitch_el.findtext("step").strip()]
                             + int(float(pitch_el.findtext("alter") or 0))
                             + (int(pitch_el.findtext("octave")) + 1) * 12)
                    tie_types = {t.get("type") for t in el.findall("tie")}
                    if "stop" in tie_types and pitch in open_ties:
                        idx = open_ties.pop(pitch)
                        prev = notes[idx]
                        notes[idx] = Note(prev.pitch, prev.start, prev.duration + dur, prev.measure)
                        if "start" in tie_types:
                            open_ties[pitch] = idx
                        continue
                    notes.append(Note(pitch, measure_start + onset, dur, m_idx))
                    if "start" in tie_types:
                        open_ties[pitch] = len(notes) - 1
            measure_start += max(measure_len, max_cursor) if max_cursor else measure_len
            num_measures = max(num_measures, m_idx + 1)

    if not notes and not chords:
        raise ValueError("no notes or chord symbols found in the MusicXML file")
    return Score(notes, chords, [], beats_per_measure, num_measures, title, "musicxml", [])


def _harmony_symbol(el: ET.Element) -> str | None:
    step = el.findtext("root/root-step")
    if not step:
        return None
    pc = (_STEP_PC[step.strip()] + int(float(el.findtext("root/root-alter") or 0))) % 12
    kind_el = el.find("kind")
    kind = kind_el.text.strip() if kind_el is not None and kind_el.text else "major"
    suffix = _KIND_SUFFIX.get(kind, "")
    flats = "b" in step or float(el.findtext("root/root-alter") or 0) < 0
    sym = note_name(pc, flats) + suffix
    bass_step = el.findtext("bass/bass-step")
    if bass_step:
        bpc = (_STEP_PC[bass_step.strip()] + int(float(el.findtext("bass/bass-alter") or 0))) % 12
        sym += "/" + note_name(bpc, flats)
    return sym
