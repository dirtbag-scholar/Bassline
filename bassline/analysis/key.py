"""Key detection using the Krumhansl-Kessler key-finding algorithm."""

from __future__ import annotations

import math
from dataclasses import dataclass

from ..music import FLAT_KEYS, Score, note_name
from .chords import parse_chord

# Krumhansl-Kessler probe-tone profiles (index 0 = tonic).
MAJOR_PROFILE = [6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88]
MINOR_PROFILE = [6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17]

MAJOR_SCALE = (0, 2, 4, 5, 7, 9, 11)
NATURAL_MINOR_SCALE = (0, 2, 3, 5, 7, 8, 10)


@dataclass(frozen=True)
class Key:
    tonic: int
    mode: str  # "major" or "minor"
    confidence: float  # Pearson correlation of the best match, -1..1

    @property
    def prefer_flats(self) -> bool:
        return "b" in self.tonic_name or self._flat_spelling() in FLAT_KEYS

    def _flat_spelling(self) -> str:
        return note_name(self.tonic, True) + ("m" if self.mode == "minor" else "")

    def short_name_sharp(self) -> str:
        return note_name(self.tonic) + ("m" if self.mode == "minor" else "")

    @property
    def tonic_name(self) -> str:
        flat = self._flat_spelling()
        sharp = self.short_name_sharp()
        if flat in FLAT_KEYS:
            return note_name(self.tonic, True)
        if sharp in FLAT_KEYS:
            return note_name(self.tonic, False)
        # Prefer conventional spellings: F# major / C# minor use sharps; Gb/Db/Ab/Eb/Bb use flats.
        if self.mode == "major" and self.tonic in (1, 3, 8, 10):
            return note_name(self.tonic, True)
        return note_name(self.tonic, False)

    @property
    def name(self) -> str:
        return f"{self.tonic_name} {self.mode}"

    @property
    def scale(self) -> set[int]:
        steps = MAJOR_SCALE if self.mode == "major" else NATURAL_MINOR_SCALE
        return {(self.tonic + s) % 12 for s in steps}

    @property
    def relative(self) -> "Key":
        if self.mode == "major":
            return Key((self.tonic + 9) % 12, "minor", self.confidence)
        return Key((self.tonic + 3) % 12, "major", self.confidence)


def _pearson(xs: list[float], ys: list[float]) -> float:
    n = len(xs)
    mx, my = sum(xs) / n, sum(ys) / n
    num = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    den = math.sqrt(sum((x - mx) ** 2 for x in xs) * sum((y - my) ** 2 for y in ys))
    return num / den if den else 0.0


def pitch_class_histogram(score: Score) -> list[float]:
    """Duration-weighted pitch-class histogram, including tones of any written chord symbols."""
    hist = [0.0] * 12
    for n in score.notes:
        hist[n.pitch % 12] += max(n.duration, 0.25)
    bpm = score.beats_per_measure
    for i, c in enumerate(score.chords):
        chord = parse_chord(c.symbol)
        if chord is None:
            continue
        nxt = score.chords[i + 1].start if i + 1 < len(score.chords) else c.start + bpm
        dur = c.duration or max(nxt - c.start, 0.5)
        for j, pc in enumerate(chord.tones):
            # Root weighted highest, then fifth/third.
            hist[pc] += dur * (1.5 if j == 0 else 1.0)
    return hist


def rank_keys(score: Score) -> list[Key]:
    hist = pitch_class_histogram(score)
    if not any(hist):
        return []
    results = []
    for tonic in range(12):
        rotated = hist[tonic:] + hist[:tonic]
        results.append(Key(tonic, "major", _pearson(rotated, MAJOR_PROFILE)))
        results.append(Key(tonic, "minor", _pearson(rotated, MINOR_PROFILE)))

    # Tie-break with the chord/bass evidence: the first and last chords and the lowest
    # notes strongly hint at the tonic, which separates relative major/minor pairs.
    hints = _tonic_hints(score)
    adjusted = [Key(k.tonic, k.mode, k.confidence + hints.get((k.tonic, k.mode), 0.0)) for k in results]
    adjusted.sort(key=lambda k: k.confidence, reverse=True)
    # Report raw correlation as confidence, ordered by adjusted score.
    raw = {(k.tonic, k.mode): k.confidence for k in results}
    return [Key(k.tonic, k.mode, round(raw[(k.tonic, k.mode)], 3)) for k in adjusted]


def _tonic_hints(score: Score) -> dict[tuple[int, str], float]:
    hints: dict[tuple[int, str], float] = {}

    def bump(pc: int, minor: bool, amount: float) -> None:
        key = (pc, "minor" if minor else "major")
        hints[key] = hints.get(key, 0.0) + amount

    chords = [parse_chord(c.symbol) for c in score.chords]
    chords = [c for c in chords if c is not None]
    if chords:
        bump(chords[0].root, chords[0].is_minor, 0.04)
        bump(chords[-1].root, chords[-1].is_minor, 0.05)
    elif score.notes:
        first_bar = [n for n in score.notes if n.measure == score.notes[0].measure]
        last_bar = [n for n in score.notes if n.measure == score.notes[-1].measure]
        for bar, amount in ((first_bar, 0.03), (last_bar, 0.04)):
            low = min(bar, key=lambda n: n.pitch).pitch % 12
            pcs = {n.pitch % 12 for n in bar}
            minor = (low + 3) % 12 in pcs and (low + 4) % 12 not in pcs
            bump(low, minor, amount)
            bump(low, not minor, amount / 2)
    return hints


def detect_key(score: Score) -> Key | None:
    ranked = rank_keys(score)
    return ranked[0] if ranked else None
