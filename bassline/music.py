"""Core music data model shared by every input parser, analyser and renderer.

Everything is expressed in MIDI pitch numbers (middle C = 60) and time in
quarter-note beats measured from the start of the piece.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

NOTE_NAMES_SHARP = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
NOTE_NAMES_FLAT = ["C", "Db", "D", "Eb", "E", "F", "Gb", "G", "Ab", "A", "Bb", "B"]

_PC_BY_NAME = {name: i for i, name in enumerate(NOTE_NAMES_SHARP)}
_PC_BY_NAME.update({name: i for i, name in enumerate(NOTE_NAMES_FLAT)})
_PC_BY_NAME.update({"Cb": 11, "Fb": 4, "E#": 5, "B#": 0})

# Keys whose signatures use flats; used to spell note names nicely.
FLAT_KEYS = {"F", "Bb", "Eb", "Ab", "Db", "Gb", "Cb", "Dm", "Gm", "Cm", "Fm", "Bbm", "Ebm", "Abm"}


def pitch_class(name: str) -> int:
    """Return the pitch class (0-11) for a note name such as ``"F#"`` or ``"bb"``."""
    norm = name.strip()
    if not norm:
        raise ValueError("empty note name")
    norm = norm[0].upper() + norm[1:].replace("♯", "#").replace("♭", "b")
    if norm not in _PC_BY_NAME:
        raise ValueError(f"unknown note name: {name!r}")
    return _PC_BY_NAME[norm]


def note_name(pc: int, prefer_flats: bool = False) -> str:
    names = NOTE_NAMES_FLAT if prefer_flats else NOTE_NAMES_SHARP
    return names[pc % 12]


def midi_to_name(pitch: int, prefer_flats: bool = False) -> str:
    return f"{note_name(pitch, prefer_flats)}{pitch // 12 - 1}"


_NOTE_OCTAVE_RE = re.compile(r"^([A-Ga-g])([#b♯♭]?)(-?\d+)$")


def name_to_midi(name: str) -> int:
    """Parse a scientific pitch name like ``"E1"`` or ``"Bb2"`` into a MIDI number."""
    m = _NOTE_OCTAVE_RE.match(name.strip())
    if not m:
        raise ValueError(f"expected a note with octave such as 'E1', got {name!r}")
    return pitch_class(m.group(1) + m.group(2)) + (int(m.group(3)) + 1) * 12


@dataclass(frozen=True)
class Note:
    pitch: int
    start: float  # beats from start of piece
    duration: float = 1.0
    measure: int = 0  # zero-based measure index

    @property
    def end(self) -> float:
        return self.start + self.duration


@dataclass(frozen=True)
class ChordSymbol:
    """A chord symbol that was written in the source (e.g. above a tab or in MusicXML)."""

    symbol: str
    start: float
    measure: int = 0
    duration: float | None = None


@dataclass(frozen=True)
class SectionMarker:
    """A section label found in the source, e.g. ``[Chorus]``."""

    name: str
    measure: int


@dataclass
class Score:
    """A source-agnostic representation of a piece of music."""

    notes: list[Note] = field(default_factory=list)
    chords: list[ChordSymbol] = field(default_factory=list)
    sections: list[SectionMarker] = field(default_factory=list)
    beats_per_measure: float = 4.0
    num_measures: int = 0
    title: str | None = None
    source_kind: str = "unknown"
    # Free-form messages for the user (e.g. "rhythm estimated from tab spacing").
    warnings: list[str] = field(default_factory=list)
    # Open-string pitches (highest string first) when the source was tablature.
    input_tuning: list[int] | None = None

    def __post_init__(self) -> None:
        self.finalize()

    def finalize(self) -> "Score":
        self.notes.sort(key=lambda n: (n.start, n.pitch))
        self.chords.sort(key=lambda c: c.start)
        self.sections.sort(key=lambda s: s.measure)
        derived = 0
        if self.notes:
            derived = max(derived, max(n.measure for n in self.notes) + 1)
        if self.chords:
            derived = max(derived, max(c.measure for c in self.chords) + 1)
        self.num_measures = max(self.num_measures, derived)
        return self

    @property
    def is_empty(self) -> bool:
        return not self.notes and not self.chords

    def notes_in_measure(self, measure: int) -> list[Note]:
        return [n for n in self.notes if n.measure == measure]

    def measure_start(self, measure: int) -> float:
        return measure * self.beats_per_measure
