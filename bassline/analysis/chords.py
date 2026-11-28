"""Chord symbol parsing, chord recognition from notes, and Roman numeral analysis."""

from __future__ import annotations

import re
from dataclasses import dataclass

from ..music import Note, Score, note_name, pitch_class

# Quality name -> intervals above the root. Order matters for parsing: longest first.
CHORD_QUALITIES: dict[str, tuple[int, ...]] = {
    "maj7": (0, 4, 7, 11),
    "m7b5": (0, 3, 6, 10),
    "dim7": (0, 3, 6, 9),
    "m7": (0, 3, 7, 10),
    "7": (0, 4, 7, 10),
    "maj": (0, 4, 7),
    "m": (0, 3, 7),
    "dim": (0, 3, 6),
    "aug": (0, 4, 8),
    "sus2": (0, 2, 7),
    "sus4": (0, 5, 7),
    "5": (0, 7),
}

# Aliases used in the wild, mapped onto a canonical quality plus optional extensions.
_QUALITY_ALIASES = [
    ("min7", "m7"), ("mi7", "m7"), ("-7", "m7"), ("ø", "m7b5"), ("ø7", "m7b5"),
    ("M7", "maj7"), ("Δ7", "maj7"), ("Δ", "maj7"), ("ma7", "maj7"),
    ("min", "m"), ("mi", "m"), ("-", "m"),
    ("°7", "dim7"), ("o7", "dim7"), ("°", "dim"), ("o", "dim"),
    ("+", "aug"), ("sus", "sus4"),
]

CHORD_RE = re.compile(
    r"^(?P<root>[A-G][#b♯♭]?)"
    r"(?P<qual>maj7|maj9|maj|M7|Δ7?|ma7|m7b5|ø7?|min7|mi7|m7|m9|m11|m6|min|mi|m|-7|-|dim7|dim|°7?|o7?|aug|\+|sus2|sus4|sus)?"
    r"(?P<ext>(?:add)?(?:b|#)?(?:13|11|9|7|6|5|2|4))*"
    r"(?:\((?P<paren>[^)]*)\))?"
    r"(?:/(?P<bass>[A-G][#b♯♭]?))?$"
)


@dataclass(frozen=True)
class Chord:
    root: int  # pitch class
    quality: str  # key of CHORD_QUALITIES
    bass: int | None = None  # pitch class of slash bass, if different from root
    extensions: str = ""

    @property
    def tones(self) -> tuple[int, ...]:
        return tuple((self.root + i) % 12 for i in CHORD_QUALITIES[self.quality])

    @property
    def bass_note(self) -> int:
        return self.root if self.bass is None else self.bass

    @property
    def is_minor(self) -> bool:
        return self.quality in ("m", "m7", "m7b5", "dim", "dim7")

    def name(self, prefer_flats: bool = False) -> str:
        qual = {"maj": ""}.get(self.quality, self.quality)
        text = note_name(self.root, prefer_flats) + qual + self.extensions
        if self.bass is not None and self.bass != self.root:
            text += "/" + note_name(self.bass, prefer_flats)
        return text


def parse_chord(symbol: str) -> Chord | None:
    """Parse a chord symbol such as ``"F#m7"``, ``"Bb/D"`` or ``"E5"``. Returns ``None`` if invalid."""
    text = symbol.strip().replace("♯", "#").replace("♭", "b")
    m = CHORD_RE.match(text)
    if not m:
        return None
    root = pitch_class(m.group("root"))
    qual = m.group("qual") or ""
    ext = m.group("ext") or ""
    for alias, canonical in _QUALITY_ALIASES:
        if qual == alias:
            qual = canonical
            break
    # Fold common extensions onto the base qualities we can recognise.
    if qual == "maj9":
        qual, ext = "maj7", "9" + ext
    elif qual in ("m9", "m11"):
        ext = qual[1:] + ext
        qual = "m7"
    elif qual == "m6":
        qual, ext = "m", "6" + ext
    if qual == "":
        if ext.startswith("7") or ext.startswith("9") or ext.startswith("13") or ext.startswith("11"):
            qual = "7"
            ext = ext[1:] if ext.startswith("7") else ext
        elif ext == "5":
            qual, ext = "5", ""
        elif ext in ("2",):
            qual, ext = "sus2", ""
        elif ext in ("4",):
            qual, ext = "sus4", ""
        else:
            qual = "maj"
    elif qual == "m" and ext.startswith("7b5"):
        qual, ext = "m7b5", ext[3:]
    elif qual == "m" and ext.startswith("7"):
        qual, ext = "m7", ext[1:]
    elif qual == "dim" and ext.startswith("7"):
        qual, ext = "dim7", ext[1:]
    elif qual == "maj" and ext.startswith("7"):
        qual, ext = "maj7", ext[1:]
    if qual not in CHORD_QUALITIES:
        return None
    bass = pitch_class(m.group("bass")) if m.group("bass") else None
    return Chord(root=root, quality=qual, bass=bass, extensions=ext)


def is_chord_symbol(token: str) -> bool:
    return parse_chord(token) is not None


# --------------------------------------------------------------------------- recognition

# Templates tried when guessing chords from notes. Seventh chords need their 7th to win.
_TEMPLATE_QUALITIES = ["maj", "m", "7", "maj7", "m7", "dim", "m7b5", "aug", "sus4", "sus2", "5"]
# Slight preference for simpler chords when scores tie.
_QUALITY_PRIOR = {"maj": 0.06, "m": 0.06, "5": 0.04, "7": 0.0, "m7": 0.0, "maj7": -0.01,
                  "sus4": -0.03, "sus2": -0.03, "dim": -0.04, "m7b5": -0.05, "aug": -0.06}


def recognize_chord(notes: list[Note], key_tonic: int | None = None,
                    scale: set[int] | None = None) -> Chord | None:
    """Guess the chord sounded by a group of notes using weighted template matching."""
    if not notes:
        return None
    weights = [0.0] * 12
    for n in notes:
        weights[n.pitch % 12] += max(n.duration, 0.25)
    total = sum(weights)
    if total == 0:
        return None
    weights = [w / total for w in weights]
    lowest = min(notes, key=lambda n: (n.pitch, n.start)).pitch % 12
    present = {pc for pc, w in enumerate(weights) if w > 0}

    best: tuple[float, Chord] | None = None
    for root in range(12):
        if weights[root] == 0:
            continue
        for qual in _TEMPLATE_QUALITIES:
            intervals = CHORD_QUALITIES[qual]
            tones = {(root + i) % 12 for i in intervals}
            if len(present) >= 3 and qual == "5":
                # Power chords only when the source really is just root + fifth.
                if not present <= tones:
                    continue
            covered = sum(weights[t] for t in tones)
            missing = sum(1 for t in tones if weights[t] == 0)
            score = covered - 0.18 * missing + _QUALITY_PRIOR[qual]
            if root == lowest:
                score += 0.12
            if scale is not None and tones <= scale:
                score += 0.04
            if best is None or score > best[0]:
                best = (score, Chord(root=root, quality=qual))
    if best is None:
        return None
    chord = best[1]
    if lowest != chord.root and lowest in chord.tones:
        chord = Chord(chord.root, chord.quality, bass=lowest)
    return chord


@dataclass(frozen=True)
class ChordEvent:
    chord: Chord
    start: float
    duration: float
    measure: int


def chords_for_score(score: Score, key_tonic: int | None = None,
                     scale: set[int] | None = None, per_measure: int = 1) -> list[ChordEvent]:
    """Return a chord timeline: written chord symbols if present, else recognised from notes.

    ``per_measure`` controls how finely notes are segmented when guessing (1 = one chord per bar,
    2 = one per half bar).
    """
    bpm = score.beats_per_measure
    events: list[ChordEvent] = []
    if score.chords:
        parsed = [(c, parse_chord(c.symbol)) for c in score.chords]
        parsed = [(c, ch) for c, ch in parsed if ch is not None]
        end_of_piece = max(score.num_measures * bpm, parsed[-1][0].start + bpm) if parsed else 0
        for i, (c, ch) in enumerate(parsed):
            nxt = parsed[i + 1][0].start if i + 1 < len(parsed) else end_of_piece
            dur = c.duration if c.duration else max(nxt - c.start, 0.25)
            events.append(ChordEvent(ch, c.start, dur, c.measure))
        return events

    seg_len = bpm / per_measure
    for m in range(score.num_measures):
        for seg in range(per_measure):
            seg_start = m * bpm + seg * seg_len
            seg_notes = [n for n in score.notes if n.start < seg_start + seg_len and n.end > seg_start]
            # Clip durations to the segment so long held notes don't dominate.
            clipped = [Note(n.pitch, max(n.start, seg_start),
                            min(n.end, seg_start + seg_len) - max(n.start, seg_start), m)
                       for n in seg_notes]
            ch = recognize_chord(clipped, key_tonic, scale)
            if ch is None:
                continue
            events.append(ChordEvent(ch, seg_start, seg_len, m))
    return merge_repeated(events)


def merge_repeated(events: list[ChordEvent]) -> list[ChordEvent]:
    """Merge consecutive identical chords *within the same measure* (keeps one chord per bar)."""
    merged: list[ChordEvent] = []
    for ev in events:
        if merged and merged[-1].chord == ev.chord and merged[-1].measure == ev.measure:
            last = merged[-1]
            merged[-1] = ChordEvent(last.chord, last.start, last.duration + ev.duration, last.measure)
        else:
            merged.append(ev)
    return merged


# --------------------------------------------------------------------------- Roman numerals

_NUMERALS = ["I", "bII", "II", "bIII", "III", "IV", "#IV", "V", "bVI", "VI", "bVII", "VII"]
# In minor keys, spell degrees relative to the natural minor scale.
_NUMERALS_MINOR = ["I", "bII", "II", "III", "#III", "IV", "#IV", "V", "VI", "#VI", "VII", "#VII"]


def roman_numeral(chord: Chord, tonic: int, mode: str) -> str:
    degree = (chord.root - tonic) % 12
    base = (_NUMERALS_MINOR if mode == "minor" else _NUMERALS)[degree]
    accidental = base[0] if base[0] in "b#" else ""
    numeral = base[len(accidental):]
    if chord.is_minor:
        numeral = numeral.lower()
    suffix = {"dim": "°", "dim7": "°7", "m7b5": "ø7", "aug": "+", "7": "7", "m7": "7",
              "maj7": "maj7", "sus2": "sus2", "sus4": "sus4", "5": "5"}.get(chord.quality, "")
    text = accidental + numeral + suffix
    if chord.bass is not None and chord.bass != chord.root:
        inv = (chord.bass - chord.root) % 12
        text += {3: "6", 4: "6", 7: "64", 10: "42", 11: "42"}.get(inv, "/" + note_name(chord.bass))
    return text
