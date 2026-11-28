"""Render a bass line as ASCII tablature."""

from __future__ import annotations

from dataclasses import dataclass

from ..analysis.chords import ChordEvent
from ..analysis.structure import Section
from ..music import Note
from .fretboard import Fretboard, Position, assign_fingering, tuning_label


@dataclass
class TabNote:
    note: Note
    position: Position


def _grid_resolution(notes: list[Note], beats_per_measure: float) -> float:
    for res in (1.0, 0.5, 0.25):
        if all(abs((n.start / res) - round(n.start / res)) < 1e-3 for n in notes):
            return res
    return 0.25


def render_tab(notes: list[Note], board: Fretboard, beats_per_measure: float, num_measures: int,
               chord_events: list[ChordEvent] | None = None, sections: list[Section] | None = None,
               width: int = 80, prefer_flats: bool = False) -> str:
    """Render notes as bass tab, wrapping by width and starting a new row at each section."""
    positions = assign_fingering([n.pitch for n in notes], board)
    tab_notes = [TabNote(n, p) for n, p in zip(notes, positions)]
    res = _grid_resolution(notes, beats_per_measure) if notes else 0.5
    res = min(res, 0.5)  # at least eighth-note spacing so the tab breathes
    slots = max(1, int(round(beats_per_measure / res)))
    cell = 3 if any(p.fret >= 10 for p in positions) else 2

    labels = tuning_label(board.tuning)
    label_w = max(len(l) for l in labels)
    by_measure: dict[int, list[TabNote]] = {}
    for tn in tab_notes:
        by_measure.setdefault(tn.note.measure, []).append(tn)
    total_measures = max(num_measures, (max(by_measure) + 1) if by_measure else 0)

    def render_measure(m: int) -> tuple[list[str], str]:
        rows = [["-"] * (slots * cell + 1) for _ in board.tuning]
        chord_row = [" "] * (slots * cell + 1)
        for tn in by_measure.get(m, []):
            slot = int(round((tn.note.start - m * beats_per_measure) / res))
            slot = max(0, min(slots - 1, slot))
            text = str(tn.position.fret)
            col = 1 + slot * cell
            for k, ch in enumerate(text):
                if col + k < len(rows[tn.position.string]):
                    rows[tn.position.string][col + k] = ch
        for ev in chord_events or []:
            if ev.measure == m:
                slot = int(round((ev.start - m * beats_per_measure) / res))
                col = 1 + max(0, min(slots - 1, slot)) * cell
                name = ev.chord.name(prefer_flats)
                if all(c == " " for c in chord_row[col:col + len(name)]):
                    for k, ch in enumerate(name):
                        if col + k < len(chord_row):
                            chord_row[col + k] = ch
                        else:
                            chord_row.append(ch)
        return ["".join(r) for r in rows], "".join(chord_row)

    section_starts = {s.start_measure: s for s in sections or []}
    measure_w = slots * cell + 2
    per_row = max(1, (width - label_w - 1) // measure_w)

    out: list[str] = []
    m = 0
    while m < total_measures:
        row_measures = []
        while m < total_measures and len(row_measures) < per_row:
            if row_measures and m in section_starts:
                break
            row_measures.append(m)
            m += 1
        first = row_measures[0]
        if first in section_starts:
            s = section_starts[first]
            header = f"[{s.label}" + (f" - {s.name}" if s.name else "") + "]"
            if out:
                out.append("")
            out.append(header)
        rendered = [render_measure(i) for i in row_measures]
        chord_line = " " * (label_w + 1) + "".join(c + " " for _, c in rendered)
        if chord_line.strip():
            out.append(chord_line.rstrip())
        for s_idx, label in enumerate(labels):
            out.append(label.ljust(label_w) + "|" + "".join(r[s_idx] + "|" for r, _ in rendered))
        out.append(" " * (label_w + 1) + f"bar {first + 1}")
        out.append("")
    return "\n".join(out).rstrip() + "\n"
