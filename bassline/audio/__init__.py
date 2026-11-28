"""Audio transcription (planned).

The rest of the pipeline only needs a :class:`~bassline.music.Score`, so audio support plugs in
by implementing :class:`AudioTranscriber`. The intended design:

1. **Source separation** — isolate the bass stem (and optionally guitar/other) from a mixed
   recording, e.g. with Demucs (``htdemucs``).
2. **Pitch transcription** — convert the stem to notes, e.g. Spotify's Basic Pitch
   (polyphonic, outputs MIDI note events) or a monophonic tracker such as CREPE/pYIN for bass.
3. **Beat & downbeat tracking** — e.g. madmom or librosa ``beat_track`` to turn seconds into
   beats and bars, so notes land in measures and tab rhythm is meaningful.
4. Build a ``Score`` (``source_kind="audio"``) and reuse key/chord/structure analysis and the
   bass tab renderer unchanged.
"""

from __future__ import annotations

from pathlib import Path
from typing import Protocol

from ..music import Score

AUDIO_SUFFIXES = {".wav", ".mp3", ".flac", ".ogg", ".m4a", ".aiff", ".aif"}


class AudioTranscriber(Protocol):
    def transcribe(self, path: Path) -> Score:  # pragma: no cover - interface
        ...


def transcribe_audio(path: str | Path) -> Score:
    raise NotImplementedError(
        "Audio transcription is not implemented yet. See bassline/audio/__init__.py and the "
        "roadmap in README.md for the planned Demucs + Basic Pitch pipeline.")
