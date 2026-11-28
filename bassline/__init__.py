"""bassline: transcribe guitar tab, chord charts and sheet music into bass tab."""

__version__ = "0.1.0"

from .pipeline import Result, convert_file, convert_score  # noqa: E402

__all__ = ["__version__", "Result", "convert_file", "convert_score"]
