"""Command-line interface: ``bassline convert`` and ``bassline analyze``."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import __version__
from .bass import MODES, PATTERNS
from .bass.fretboard import BASS_TUNINGS, parse_tuning
from .music import name_to_midi
from .pipeline import convert_file


def _input_tuning(spec: str | None) -> list[int] | None:
    if not spec:
        return None
    parts = [p for p in spec.replace(" ", ",").split(",") if p]
    return sorted((name_to_midi(p) for p in parts), reverse=True)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="bassline",
        description="Transcribe guitar tabs, chord charts and sheet music into bass tab, "
                    "and identify key, chord progression and song structure.")
    parser.add_argument("--version", action="version", version=f"bassline {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("input", type=Path, help="PDF, image/screenshot, .txt tab or chord chart, "
                                                  "MusicXML (.musicxml/.mxl) or Guitar Pro (.gp3-5)")
    common.add_argument("--time", type=float, default=4.0, metavar="BEATS",
                        help="beats (quarter notes) per bar when the source doesn't say (default 4)")
    common.add_argument("--input-tuning", metavar="NOTES",
                        help="tuning of the source tab, low to high, e.g. D2,A2,D3,G3,B3,E4")
    common.add_argument("--notation", choices=["auto", "tab", "sheet"], default="auto",
                        help="for images/PDFs: force OCR of tab text or OMR of standard notation")
    common.add_argument("--format", choices=["text", "json"], default="text")
    common.add_argument("-o", "--output", type=Path, help="write to a file instead of stdout")
    common.add_argument("--debug", action="store_true", help="show the full traceback on errors")

    conv = sub.add_parser("convert", parents=[common], help="produce bass tab (plus analysis)")
    conv.add_argument("--mode", choices=MODES, default="auto",
                      help="lowest: lowest note of each guitar chord/riff; roots: chord roots in a "
                           "rhythm pattern; melody: top line; keep: source is already bass "
                           "(default auto)")
    conv.add_argument("--pattern", choices=PATTERNS, default="root-fifth",
                      help="rhythm for --mode roots (default root-fifth)")
    conv.add_argument("--tuning", default="standard",
                      help=f"bass tuning: {', '.join(BASS_TUNINGS)} or notes low-high like B0,E1,A1,D2,G2")
    conv.add_argument("--max-fret", type=int, default=20)
    conv.add_argument("--simplify", action="store_true",
                      help="drop arpeggiated chord tones and keep a simpler bass line")
    conv.add_argument("--width", type=int, default=80, help="tab line width (default 80)")
    conv.add_argument("--no-analysis", action="store_true", help="print only the tab")

    sub.add_parser("analyze", parents=[common], help="key, chord progression and structure only")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        kwargs = {}
        if args.command == "convert":
            kwargs = dict(mode=args.mode, pattern=args.pattern, tuning=parse_tuning(args.tuning),
                          max_fret=args.max_fret, simplify=args.simplify, width=args.width)
        result = convert_file(args.input, args.time, _input_tuning(args.input_tuning), args.notation, **kwargs)
    except (ValueError, RuntimeError, FileNotFoundError, NotImplementedError) as exc:
        if args.debug:
            raise
        print(f"bassline: error: {exc}", file=sys.stderr)
        if "binary incompatibility" in str(exc) or "numpy.dtype size changed" in str(exc):
            print("bassline: hint: your installed NumPy doesn't match a compiled library. "
                  "Run: pip install --upgrade \"numpy>=2\"  (inside your virtual environment)",
                  file=sys.stderr)
        else:
            print("bassline: run again with --debug for the full traceback", file=sys.stderr)
        return 1

    if args.format == "json":
        data = result.to_dict()
        if args.command == "analyze":
            data = {k: data[k] for k in ("title", "source", "bars", "beats_per_bar", "analysis", "warnings")}
        text = json.dumps(data, indent=2) + "\n"
    elif args.command == "analyze":
        text = result.report(show_tab=False)
    else:
        text = result.tab if args.no_analysis else result.report()

    if args.output:
        args.output.write_text(text, encoding="utf-8")
        print(f"wrote {args.output}", file=sys.stderr)
    else:
        sys.stdout.write(text)
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
