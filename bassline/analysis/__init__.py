"""Harmonic analysis: key, chords, progression and structure."""

from __future__ import annotations

from dataclasses import dataclass, field

from ..music import Score
from .chords import ChordEvent, chords_for_score, roman_numeral, parse_chord
from .key import Key, detect_key, rank_keys
from .structure import (Progression, Section, detect_structure, form_string,
                        measure_chord_labels, primary_progression)


@dataclass
class Analysis:
    key: Key | None
    alternatives: list[Key]
    chord_events: list[ChordEvent]
    measure_chords: list[str]
    progression: Progression | None
    progression_numerals: list[str]
    sections: list[Section] = field(default_factory=list)

    @property
    def form(self) -> str:
        return form_string(self.sections)

    def to_dict(self) -> dict:
        return {
            "key": self.key.name if self.key else None,
            "key_confidence": self.key.confidence if self.key else None,
            "alternative_keys": [k.name for k in self.alternatives],
            "measure_chords": self.measure_chords,
            "primary_progression": {
                "chords": self.progression.chords if self.progression else [],
                "roman_numerals": self.progression_numerals,
                "occurrences": self.progression.occurrences if self.progression else 0,
            },
            "form": self.form,
            "sections": [
                {"label": s.label, "name": s.name, "start_bar": s.start_measure + 1,
                 "end_bar": s.end_measure, "chords": s.chords}
                for s in self.sections
            ],
        }


def analyze(score: Score) -> Analysis:
    ranked = rank_keys(score)
    key = ranked[0] if ranked else None
    flats = key.prefer_flats if key else False
    events = chords_for_score(score, key.tonic if key else None, key.scale if key else None)
    labels = measure_chord_labels(events, score.num_measures, flats)
    prog = primary_progression(labels)
    numerals: list[str] = []
    if prog and key:
        for name in prog.chords:
            chord = parse_chord(name)
            numerals.append(roman_numeral(chord, key.tonic, key.mode) if chord else "?")
    sections = detect_structure(score, labels)
    return Analysis(key, ranked[1:3], events, labels, prog, numerals, sections)


__all__ = ["Analysis", "analyze", "Key", "detect_key"]
