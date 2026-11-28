"""Turn a parsed score (guitar tab, sheet music, chord chart) into a bass line."""

from __future__ import annotations

from collections import defaultdict

from ..analysis import Analysis
from ..analysis.chords import ChordEvent
from ..music import Note, Score
from .fretboard import Fretboard

MODES = ("auto", "lowest", "roots", "melody", "keep")
PATTERNS = ("whole", "half", "quarter", "eighth", "root-fifth", "walking")


def is_bass_source(score: Score) -> bool:
    if score.input_tuning:
        return min(score.input_tuning) < 36
    return bool(score.notes) and max(n.pitch for n in score.notes) < 55 and min(n.pitch for n in score.notes) < 36


def resolve_mode(score: Score, mode: str) -> str:
    if mode != "auto":
        return mode
    if not score.notes:
        return "roots"
    if is_bass_source(score):
        return "keep"
    return "lowest"


def make_bassline(score: Score, analysis: Analysis, board: Fretboard, mode: str = "auto",
                  pattern: str = "root-fifth", simplify: bool = False) -> list[Note]:
    mode = resolve_mode(score, mode)
    if mode == "roots":
        return _roots_line(analysis.chord_events, score, board, pattern)
    if mode == "keep":
        line = [_monophonic_lowest(group) for group in _onset_groups(score.notes)]
        return [Note(board.fit(n.pitch), n.start, n.duration, n.measure) for n in line]

    groups = _onset_groups(score.notes)
    if mode == "melody":
        line = [_monophonic_highest(g) for g in groups]
    else:
        line = [_monophonic_lowest(g) for g in groups]
        # Skip onsets that happen above a lower note that is still sounding (e.g. a piano melody
        # moving over a held left-hand bass note).
        line = [n for n in line if not _under_sustain(n, score.notes)]
    if simplify and mode == "lowest":
        line = _drop_arpeggio_notes(line, analysis.chord_events)
    line = _trim_overlaps(line)
    return _transpose_into_range(line, board)


def _onset_groups(notes: list[Note]) -> list[list[Note]]:
    groups: dict[float, list[Note]] = defaultdict(list)
    for n in notes:
        groups[round(n.start, 4)].append(n)
    return [groups[k] for k in sorted(groups)]


def _under_sustain(note: Note, notes: list[Note]) -> bool:
    return any(o.start < note.start - 1e-6 and o.end > note.start + 1e-6 and o.pitch < note.pitch
               for o in notes)


def _monophonic_lowest(group: list[Note]) -> Note:
    return min(group, key=lambda n: n.pitch)


def _monophonic_highest(group: list[Note]) -> Note:
    return max(group, key=lambda n: n.pitch)


def _trim_overlaps(line: list[Note]) -> list[Note]:
    out = []
    for i, n in enumerate(line):
        dur = n.duration
        if i + 1 < len(line):
            dur = min(dur, line[i + 1].start - n.start) or dur
        out.append(Note(n.pitch, n.start, dur, n.measure))
    return out


def _drop_arpeggio_notes(line: list[Note], events: list[ChordEvent]) -> list[Note]:
    """Keep only notes within a fifth of the lowest note of each chord span (removes arpeggios)."""
    if not events:
        return line
    out = []
    for ev in events:
        span = [n for n in line if ev.start <= n.start < ev.start + ev.duration]
        if not span:
            continue
        low = min(n.pitch for n in span)
        out += [n for n in span if n.pitch - low <= 7]
    covered = {id(n) for n in out}
    out += [n for n in line if not any(ev.start <= n.start < ev.start + ev.duration for ev in events)
            and id(n) not in covered]
    out.sort(key=lambda n: n.start)
    # Extend notes to fill the gaps left by removed notes.
    return [Note(n.pitch, n.start, (out[i + 1].start - n.start) if i + 1 < len(out) and out[i + 1].measure == n.measure
                 else n.duration, n.measure) for i, n in enumerate(out)]


def _transpose_into_range(line: list[Note], board: Fretboard) -> list[Note]:
    """Shift the whole line down by octaves as far as it fits (guitar sounds an octave above bass),
    then fold any stragglers into the playable range."""
    if not line:
        return []
    low = min(n.pitch for n in line)
    shift = 0
    while low + shift - 12 >= board.lowest:
        shift -= 12
    while low + shift < board.lowest - 5 and low + shift + 12 <= board.highest:
        shift += 12
    return [Note(board.fit(n.pitch + shift), n.start, n.duration, n.measure) for n in line]


# ----------------------------------------------------------------------------- roots


def _root_pitch(pc: int, board: Fretboard) -> int:
    """Place a pitch class in the lowest comfortable octave (open E string to just below A string 7th fret)."""
    p = board.lowest + ((pc - board.lowest) % 12)
    return p


def _roots_line(events: list[ChordEvent], score: Score, board: Fretboard, pattern: str) -> list[Note]:
    if pattern not in PATTERNS:
        raise ValueError(f"unknown pattern {pattern!r}; choose from {', '.join(PATTERNS)}")
    bpm = score.beats_per_measure
    notes: list[Note] = []
    for i, ev in enumerate(events):
        root = _root_pitch(ev.chord.bass_note, board)
        tones = ev.chord.tones
        third = root + ((tones[1] - tones[0]) % 12) if len(tones) > 2 else root + 7
        fifth = root + (7 if (ev.chord.root + 7) % 12 in tones else ((tones[-1] - tones[0]) % 12))
        if ev.chord.bass is not None and ev.chord.bass != ev.chord.root:
            fifth = root + 7 if (ev.chord.bass + 7) % 12 in tones else root + 12
        nxt = events[i + 1] if i + 1 < len(events) else None
        start, length = ev.start, ev.duration

        def emit(pitch: int, offset: float, dur: float) -> None:
            if offset < length - 1e-6:
                t = start + offset
                notes.append(Note(board.fit(pitch), t, min(dur, length - offset), int(t // bpm)))

        if pattern == "whole":
            # One note per bar, re-struck on each new bar for long chords.
            o = 0.0
            while o < length - 1e-6:
                emit(root, o, min(bpm, length - o))
                o += bpm
        elif pattern in ("half", "quarter", "eighth"):
            step = {"half": 2.0, "quarter": 1.0, "eighth": 0.5}[pattern]
            o = 0.0
            while o < length - 1e-6:
                emit(root, o, step)
                o += step
        elif pattern == "root-fifth":
            o, k = 0.0, 0
            while o < length - 1e-6:
                emit(root if k % 2 == 0 else fifth, o, 2.0)
                o += 2.0
                k += 1
        elif pattern == "walking":
            beats = int(round(length))
            target = _root_pitch(nxt.chord.bass_note, board) if nxt else root
            line = [root, third, fifth]
            for b in range(beats):
                if b == beats - 1 and beats > 1 and nxt is not None:
                    # Chromatic approach into the next chord's root.
                    pitch = target - 1 if target - 1 >= board.lowest and abs(target - 1 - root) <= 7 else target + 1
                else:
                    pitch = line[b % len(line)]
                emit(pitch, float(b), 1.0)
    return notes
