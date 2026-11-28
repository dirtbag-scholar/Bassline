"""Primary chord progression and song-structure (form) detection."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field

from ..music import Score
from .chords import ChordEvent


def measure_chord_labels(events: list[ChordEvent], num_measures: int,
                         prefer_flats: bool = False) -> list[str]:
    """One label per measure, e.g. ``"Am"`` or ``"C G"`` for a bar with two chords.

    Bars with no chord inherit the previous bar's chord (a held chord), or ``"N.C."``.
    """
    per_measure: list[list[str]] = [[] for _ in range(num_measures)]
    for ev in events:
        if 0 <= ev.measure < num_measures:
            name = ev.chord.name(prefer_flats)
            if not per_measure[ev.measure] or per_measure[ev.measure][-1] != name:
                per_measure[ev.measure].append(name)
        # Chords spanning several bars (chord charts) fill the following bars too.
    labels: list[str] = []
    for i, names in enumerate(per_measure):
        if names:
            labels.append(" ".join(names))
        else:
            labels.append(labels[-1].split()[-1] if labels else "N.C.")
    return labels


def _chord_sequence(labels: list[str]) -> list[str]:
    """Flatten measure labels into a chord-change sequence (consecutive repeats collapsed)."""
    seq: list[str] = []
    for label in labels:
        for name in label.split():
            if name == "N.C.":
                continue
            if not seq or seq[-1] != name:
                seq.append(name)
    return seq


@dataclass
class Progression:
    chords: list[str]
    occurrences: int

    def __str__(self) -> str:
        return " - ".join(self.chords)


def primary_progression(labels: list[str], max_len: int = 8) -> Progression | None:
    """Find the most prominent repeating chord pattern.

    Every chord-change n-gram (length 2..max_len) is counted (non-overlapping); the winner
    maximises ``occurrences * length`` with at least two occurrences. Rotations of the same
    cycle are treated as one pattern and reported starting from its first appearance.
    """
    seq = _chord_sequence(labels)
    if len(seq) < 2:
        return Progression(seq, 1) if seq else None

    best: tuple[float, int, list[str], int] | None = None
    for length in range(2, min(max_len, len(seq)) + 1):
        counts: Counter[tuple[str, ...]] = Counter()
        first_pos: dict[tuple[str, ...], int] = {}
        last_end: dict[tuple[str, ...], int] = {}
        for i in range(len(seq) - length + 1):
            gram = tuple(seq[i:i + length])
            if len(set(gram)) == 1:
                continue
            # A pattern that is itself two repeats of a shorter one is not interesting.
            if _is_periodic(gram):
                continue
            if i >= last_end.get(gram, -1):
                counts[gram] += 1
                last_end[gram] = i + length
                first_pos.setdefault(gram, i)
        for gram, count in counts.items():
            if count < 2:
                continue
            score = count * length
            cand = (score, -first_pos[gram], list(gram), count)
            if best is None or cand[:2] > best[:2]:
                best = cand
    if best is None:
        # Nothing repeats: report the opening of the piece.
        return Progression(seq[:4], 1)
    return Progression(best[2], best[3])


def _is_periodic(gram: tuple[str, ...]) -> bool:
    n = len(gram)
    for p in range(1, n // 2 + 1):
        if n % p == 0 and gram == gram[:p] * (n // p):
            return True
    return False


@dataclass
class Section:
    label: str  # "A", "B", ... (same letter = same material)
    name: str | None  # name from the source, e.g. "Chorus"
    start_measure: int  # zero-based, inclusive
    end_measure: int  # zero-based, exclusive
    chords: list[str] = field(default_factory=list)

    @property
    def length(self) -> int:
        return self.end_measure - self.start_measure

    def describe(self) -> str:
        title = f"{self.label}" + (f" ({self.name})" if self.name else "")
        bars = f"bars {self.start_measure + 1}-{self.end_measure}"
        return f"{title}: {bars} | {' | '.join(self.chords)} |"


def _similarity(a: list[str], b: list[str]) -> float:
    if not a or not b:
        return 0.0
    n = max(len(a), len(b))
    return sum(1 for x, y in zip(a, b) if x == y) / n


def detect_structure(score: Score, labels: list[str], phrase_len: int | None = None) -> list[Section]:
    """Split the piece into sections and letter them by similarity (A, B, A, C ...).

    If the source contains section markers (``[Verse]``, ``Chorus:``) those boundaries are used.
    Otherwise the piece is cut into phrases (default: 4 bars, or 8 when the piece is long and
    8-bar phrases repeat better) and similar phrases share a letter.
    """
    n = len(labels)
    if n == 0:
        return []

    if score.sections:
        bounds = sorted({max(0, min(s.measure, n)) for s in score.sections} | {0, n})
        names = {s.measure: s.name for s in score.sections}
    else:
        if phrase_len is None:
            phrase_len = _best_phrase_length(labels)
        bounds = list(range(0, n, phrase_len)) + [n]
        names = {}
        # Merge a short trailing fragment into the previous phrase.
        if len(bounds) > 2 and bounds[-1] - bounds[-2] < max(2, phrase_len // 2):
            bounds.pop(-2)

    sections: list[Section] = []
    letters: list[tuple[str, list[str], str | None]] = []  # (letter, chords, name)
    for start, end in zip(bounds, bounds[1:]):
        if end <= start:
            continue
        chords = labels[start:end]
        name = names.get(start)
        letter = None
        for existing_letter, existing_chords, existing_name in letters:
            same_name = name and existing_name and _base_name(name) == _base_name(existing_name)
            if same_name or _similarity(chords, existing_chords) >= 0.75:
                letter = existing_letter
                break
        if letter is None:
            letter = chr(ord("A") + len(letters)) if len(letters) < 26 else f"S{len(letters)}"
            letters.append((letter, chords, name))
        sections.append(Section(letter, name, start, end, chords))
    if not score.sections:
        # Without written section names, back-to-back repeats of a phrase are one section
        # (an 8-bar verse made of the same 4-bar phrase twice is "A", not "A A").
        merged: list[Section] = []
        for sec in sections:
            if merged and merged[-1].label == sec.label:
                last = merged[-1]
                merged[-1] = Section(last.label, None, last.start_measure, sec.end_measure,
                                     last.chords + sec.chords)
            else:
                merged.append(sec)
        sections = merged
    return sections


def _base_name(name: str) -> str:
    """'Verse 2' -> 'verse', 'Chorus x2' -> 'chorus'."""
    word = name.strip().lower().split()
    return word[0].rstrip(":0123456789") if word else ""


def _best_phrase_length(labels: list[str]) -> int:
    n = len(labels)
    if n <= 8:
        return max(1, min(4, n))

    def repetition(p: int) -> float:
        phrases = [labels[i:i + p] for i in range(0, n - p + 1, p)]
        if len(phrases) < 2:
            return 0.0
        matches = 0
        for i, ph in enumerate(phrases):
            if any(_similarity(ph, other) >= 0.75 for j, other in enumerate(phrases) if j != i):
                matches += 1
        return matches / len(phrases)

    scores = {p: repetition(p) for p in (4, 8)}
    # Prefer 8-bar phrases only if they explain the repetition at least as well.
    return 8 if scores[8] > scores[4] + 0.1 else 4


def form_string(sections: list[Section]) -> str:
    return " ".join(s.label for s in sections)
