"""Guitar Pro reader (``.gp3``, ``.gp4``, ``.gp5``) using the optional ``pyguitarpro`` package."""

from __future__ import annotations

from pathlib import Path

from ..music import Note, Score

QUARTER_TICKS = 960


def parse_guitarpro(path: str | Path, track: int | None = None) -> Score:
    try:
        import guitarpro  # type: ignore
    except ImportError as exc:  # pragma: no cover - depends on optional extra
        raise RuntimeError("Guitar Pro support needs the 'gp' extra: pip install 'bassline[gp]'") from exc

    song = guitarpro.parse(str(path))
    tracks = [t for t in song.tracks if not t.isPercussionTrack]
    if not tracks:
        raise ValueError("the Guitar Pro file has no pitched tracks")
    if track is not None:
        tracks = [tracks[track]]
    else:
        # Prefer an existing bass track; otherwise use every guitar track.
        bass = [t for t in tracks if min(s.value for s in t.strings) < 36]
        tracks = bass[:1] or tracks

    notes: list[Note] = []
    num_measures = 0
    first_header = song.measureHeaders[0] if song.measureHeaders else None
    beats_per_measure = 4.0
    if first_header is not None:
        ts = first_header.timeSignature
        beats_per_measure = ts.numerator * 4.0 / ts.denominator.value
    measure_starts = [h.start for h in song.measureHeaders]

    for t in tracks:
        open_pitch = {s.number: s.value for s in t.strings}
        for m_idx, measure in enumerate(t.measures):
            num_measures = max(num_measures, m_idx + 1)
            for voice in measure.voices:
                for beat in voice.beats:
                    start = (beat.start - measure_starts[0]) / QUARTER_TICKS
                    dur = beat.duration.time / QUARTER_TICKS
                    for n in beat.notes:
                        kind = getattr(n.type, "name", str(n.type))
                        if kind in ("rest", "dead"):
                            continue
                        pitch = open_pitch[n.string] + n.value
                        if kind == "tie":
                            # Extend the previous note on this pitch.
                            for k in range(len(notes) - 1, -1, -1):
                                if notes[k].pitch == pitch:
                                    p = notes[k]
                                    notes[k] = Note(p.pitch, p.start, start + dur - p.start, p.measure)
                                    break
                            continue
                        notes.append(Note(pitch, start, dur, m_idx))

    title = song.title or None
    return Score(notes, [], [], beats_per_measure, num_measures, title, "guitar-pro", [])
