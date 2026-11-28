"""Load any supported input file into a :class:`~bassline.music.Score`."""

from __future__ import annotations

from pathlib import Path

from ..audio import AUDIO_SUFFIXES, transcribe_audio
from ..music import Score
from .images import IMAGE_SUFFIXES, parse_image, parse_pdf
from .musicxml import parse_musicxml
from .text import parse_ascii_tab, parse_chord_chart, parse_text

TEXT_SUFFIXES = {".txt", ".tab", ".crd", ".chopro", ".pro", ".text", ""}
MUSICXML_SUFFIXES = {".musicxml", ".xml", ".mxl"}
GP_SUFFIXES = {".gp3", ".gp4", ".gp5"}


def load(path: str | Path, beats_per_measure: float = 4.0, tuning: list[int] | None = None,
         notation: str = "auto") -> Score:
    """Detect the file type and parse it.

    ``tuning`` overrides the open-string pitches of a tab source (highest string first).
    ``notation`` hints image/PDF recognition: ``"auto"``, ``"tab"`` or ``"sheet"``.
    """
    p = Path(path)
    if not p.exists():
        raise FileNotFoundError(f"file not found: {p}")
    suffix = p.suffix.lower()
    if suffix == ".pdf":
        return parse_pdf(p, beats_per_measure, tuning, notation)
    if suffix in IMAGE_SUFFIXES:
        return parse_image(p, beats_per_measure, tuning, notation)
    if suffix in MUSICXML_SUFFIXES:
        return parse_musicxml(p)
    if suffix in GP_SUFFIXES:
        from .guitarpro import parse_guitarpro
        return parse_guitarpro(p)
    if suffix in AUDIO_SUFFIXES:
        return transcribe_audio(p)
    text = p.read_text(encoding="utf-8", errors="replace")
    return parse_text(text, beats_per_measure, tuning)


__all__ = ["load", "parse_text", "parse_ascii_tab", "parse_chord_chart", "parse_musicxml"]
