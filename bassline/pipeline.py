"""High-level API: file in, bass tab + analysis out."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from .analysis import Analysis, analyze
from .bass import Fretboard, make_bassline, render_tab
from .bass.arrange import resolve_mode
from .bass.fretboard import BASS_TUNINGS, tuning_label
from .inputs import load
from .music import Note, Score, midi_to_name


@dataclass
class Result:
    score: Score
    analysis: Analysis
    bassline: list[Note]
    board: Fretboard
    mode: str
    tab: str

    def report(self, show_analysis: bool = True, show_tab: bool = True) -> str:
        a = self.analysis
        flats = a.key.prefer_flats if a.key else False
        lines: list[str] = []
        title = self.score.title or "Untitled"
        lines.append(f"# {title}")
        lines.append(f"Source: {self.score.source_kind} | {self.score.num_measures} bars | "
                     f"time {self.score.beats_per_measure:g}/4 | bass mode: {self.mode}")
        lines.append(f"Bass tuning: {' '.join(reversed(tuning_label(self.board.tuning)))}")
        if show_analysis:
            lines.append("")
            lines.append("## Analysis")
            if a.key:
                alt = ", ".join(k.name for k in a.alternatives)
                lines.append(f"Key: {a.key.name}  (confidence {a.key.confidence:.2f}; also possible: {alt})")
            else:
                lines.append("Key: unknown")
            if a.progression and a.progression.chords:
                lines.append(f"Primary progression: {a.progression}"
                             + (f"   ({' - '.join(a.progression_numerals)})" if a.progression_numerals else "")
                             + (f"  x{a.progression.occurrences}" if a.progression.occurrences > 1 else ""))
            if a.sections:
                lines.append(f"Form: {a.form}")
                for s in a.sections:
                    lines.append(f"  {s.describe()}")
        if show_tab:
            lines.append("")
            lines.append("## Bass tab")
            if self.bassline:
                low = min(n.pitch for n in self.bassline)
                high = max(n.pitch for n in self.bassline)
                lines.append(f"Range: {midi_to_name(low, flats)} - {midi_to_name(high, flats)}")
            lines.append("")
            lines.append(self.tab.rstrip())
        if self.score.warnings:
            lines.append("")
            lines.append("Notes:")
            lines += [f"  * {w}" for w in self.score.warnings]
        return "\n".join(lines) + "\n"

    def to_dict(self) -> dict:
        from .bass.fretboard import assign_fingering

        positions = assign_fingering([n.pitch for n in self.bassline], self.board)
        return {
            "title": self.score.title,
            "source": self.score.source_kind,
            "bars": self.score.num_measures,
            "beats_per_bar": self.score.beats_per_measure,
            "bass_mode": self.mode,
            "bass_tuning": [midi_to_name(p) for p in self.board.tuning],
            "analysis": self.analysis.to_dict(),
            "bassline": [
                {"pitch": midi_to_name(n.pitch), "midi": n.pitch, "start_beat": n.start,
                 "duration": n.duration, "bar": n.measure + 1,
                 "string": self.board.tuning.__len__() - p.string, "fret": p.fret}
                for n, p in zip(self.bassline, positions)
            ],
            "tab": self.tab,
            "warnings": self.score.warnings,
        }


def convert_score(score: Score, mode: str = "auto", pattern: str = "root-fifth",
                  tuning: list[int] | None = None, max_fret: int = 20, simplify: bool = False,
                  width: int = 80) -> Result:
    board = Fretboard(tuning or list(BASS_TUNINGS["standard"]), max_fret)
    analysis = analyze(score)
    resolved = resolve_mode(score, mode)
    line = make_bassline(score, analysis, board, resolved, pattern, simplify)
    flats = analysis.key.prefer_flats if analysis.key else False
    tab = render_tab(line, board, score.beats_per_measure, score.num_measures,
                     analysis.chord_events, analysis.sections, width, flats)
    label = f"roots ({pattern})" if resolved == "roots" else resolved
    return Result(score, analysis, line, board, label, tab)


def convert_file(path: str | Path, beats_per_measure: float = 4.0, input_tuning: list[int] | None = None,
                 notation: str = "auto", **kwargs) -> Result:
    score = load(path, beats_per_measure, input_tuning, notation)
    return convert_score(score, **kwargs)
