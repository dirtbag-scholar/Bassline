"""Bass fretboard model and fingering (string/fret) assignment."""

from __future__ import annotations

from dataclasses import dataclass

import re

from ..music import name_to_midi, note_name, pitch_class

# Highest string first, matching how tab is written top-to-bottom.
BASS_TUNINGS: dict[str, list[int]] = {
    "standard": [43, 38, 33, 28],  # G D A E
    "5-string": [43, 38, 33, 28, 23],  # G D A E B
    "6-string": [48, 43, 38, 33, 28, 23],  # C G D A E B
    "drop-d": [43, 38, 33, 26],  # G D A D
    "half-step-down": [42, 37, 32, 27],  # Gb Db Ab Eb
    "d-standard": [41, 36, 31, 26],  # F C G D
}


def parse_tuning(spec: str) -> list[int]:
    """Parse a tuning name (``"5-string"``) or notes low-to-high (``"B0,E1,A1,D2,G2"`` or ``"EADG"``).

    Returns open-string pitches highest string first.
    """
    key = spec.strip().lower()
    if key in BASS_TUNINGS:
        return list(BASS_TUNINGS[key])
    parts = [p for p in spec.replace(" ", ",").split(",") if p]
    if len(parts) == 1:
        # Compact form like "EADG" or "BEADG": letters (with optional #/b), low to high.
        parts = re.findall(r"[A-Ga-g][#b]?", spec)
        if not parts:
            raise ValueError(f"cannot parse tuning {spec!r}")
        # Assign octaves: ascending from the lowest string near E1/B0.
        pitches = []
        for i, part in enumerate(parts):
            pc = pitch_class(part)
            if i == 0:
                p = 24 + pc if pc >= 4 else 36 + pc  # E1..B1 or C2..D#2
                if len(parts) >= 5 and pc == 11:
                    p = 23  # low B
            else:
                p = pitches[-1] + 1
                while p % 12 != pc:
                    p += 1
            pitches.append(p)
        return list(reversed(pitches))
    pitches = [name_to_midi(p) for p in parts]
    return sorted(pitches, reverse=True)


def tuning_label(tuning: list[int]) -> list[str]:
    """Note-name labels for each string, highest first (e.g. ['G', 'D', 'A', 'E'])."""
    flats = any(p % 12 in (1, 3, 6, 8, 10) for p in tuning) and 28 not in tuning
    return [note_name(p, prefer_flats=flats) for p in tuning]


@dataclass(frozen=True)
class Position:
    string: int  # index into the tuning list (0 = highest string)
    fret: int


@dataclass
class Fretboard:
    tuning: list[int]
    max_fret: int = 20

    @property
    def lowest(self) -> int:
        return min(self.tuning)

    @property
    def highest(self) -> int:
        return max(self.tuning) + self.max_fret

    def positions(self, pitch: int) -> list[Position]:
        return [Position(s, pitch - open_p) for s, open_p in enumerate(self.tuning)
                if 0 <= pitch - open_p <= self.max_fret]

    def fit(self, pitch: int) -> int:
        """Move a pitch by octaves into the playable range."""
        while pitch < self.lowest:
            pitch += 12
        while pitch > self.highest:
            pitch -= 12
        return pitch


def _transition_cost(prev: Position | None, cur: Position, hand: float) -> float:
    cost = 0.0
    if cur.fret > 0:
        # Distance from the current hand position; small reaches inside a 4-fret box are cheap.
        dist = abs(cur.fret - hand)
        cost += max(0.0, dist - 1.5) * 1.0 + dist * 0.15
        cost += 0.03 * cur.fret  # mild preference for lower positions
    else:
        cost += 0.1  # open strings are easy but less controllable
    if prev is not None:
        cost += 0.25 * abs(cur.string - prev.string)
        if prev.string == cur.string and prev.fret == cur.fret:
            cost -= 0.1
    return cost


def assign_fingering(pitches: list[int], board: Fretboard) -> list[Position]:
    """Choose a string/fret for each pitch minimising hand movement (Viterbi over positions)."""
    if not pitches:
        return []
    layers = [board.positions(board.fit(p)) for p in pitches]
    # cost table: list of dicts position -> (cost, back_pointer_index, hand_position)
    first = []
    for pos in layers[0]:
        hand = float(pos.fret) if pos.fret else 3.0
        first.append((0.03 * pos.fret, -1, hand))
    table = [first]
    for li in range(1, len(layers)):
        row = []
        for pos in layers[li]:
            best = None
            for pi, prev_pos in enumerate(layers[li - 1]):
                prev_cost, _, hand = table[li - 1][pi]
                c = prev_cost + _transition_cost(prev_pos, pos, hand)
                if best is None or c < best[0]:
                    new_hand = hand if pos.fret == 0 else 0.6 * pos.fret + 0.4 * hand
                    best = (c, pi, new_hand)
            row.append(best)
        table.append(row)
    # Backtrack.
    idx = min(range(len(table[-1])), key=lambda i: table[-1][i][0])
    path = []
    for li in range(len(layers) - 1, -1, -1):
        path.append(layers[li][idx])
        idx = table[li][idx][1]
    return list(reversed(path))
