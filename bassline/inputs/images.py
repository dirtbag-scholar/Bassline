"""Screenshots, scanned pages and PDFs.

Two recognition paths:

* **Tab / chord-chart images** (e.g. a screenshot of a tab website) are read with OCR
  (Tesseract via ``pytesseract``) and the recovered text goes through the text parser.
* **Standard notation** (sheet music) needs optical music recognition. ``bassline`` shells out
  to an OMR engine that writes MusicXML (``oemer`` or Audiveris) and reads its output.
"""

from __future__ import annotations

import shutil
import subprocess
import tempfile
from pathlib import Path

from ..music import Score
from .musicxml import parse_musicxml
from .text import looks_like_chord_chart, looks_like_tab, parse_text

IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".gif", ".bmp", ".tif", ".tiff", ".webp"}


# ----------------------------------------------------------------------------- OCR


def ocr_image(path: str | Path) -> str:
    """OCR an image, preserving the column layout that ASCII tab depends on."""
    try:
        import pytesseract  # type: ignore
        from PIL import Image, ImageOps
    except ImportError as exc:
        raise RuntimeError("Image OCR needs the 'ocr' extra (pip install 'bassline[ocr]') "
                           "and the tesseract binary") from exc
    if shutil.which("tesseract") is None and not getattr(pytesseract.pytesseract, "tesseract_cmd", None):
        raise RuntimeError("Tesseract is not installed (e.g. 'apt install tesseract-ocr' or 'brew install tesseract')")

    img = Image.open(path)
    img = ImageOps.grayscale(img)
    # Small screenshots OCR far better when upscaled.
    if img.width < 2000:
        factor = max(2, 2000 // max(img.width, 1))
        img = img.resize((img.width * factor, img.height * factor), Image.LANCZOS)
    # Dark-mode screenshots: invert so text is dark on light.
    if img.resize((1, 1)).getpixel((0, 0)) < 128:
        img = ImageOps.invert(img)
    config = "--psm 6 -c preserve_interword_spaces=1"
    return _cleanup_ocr(pytesseract.image_to_string(img, config=config))


_OCR_FIXES = str.maketrans({
    "—": "-", "–": "-", "_": "-", "~": "-", "¦": "|", "I": "|", "l": "|", "!": "|",
    "O": "0", "o": "0", "S": "5", "Z": "2", "B": "8", "q": "9",
})


def _cleanup_ocr(text: str) -> str:
    """Repair common OCR confusions on lines that look like tab (dashes dominate)."""
    out = []
    for line in text.splitlines():
        if line.count("-") + line.count("—") >= 6:
            # Keep the leading string label (e.g. 'e', 'B') but fix the body.
            head, body = line[:2], line[2:]
            out.append(head + body.translate(_OCR_FIXES))
        else:
            out.append(line)
    return "\n".join(out)


def recognize_tab_image_file(path: str | Path, beats_per_measure: float = 4.0,
                             tuning: list[int] | None = None, allow_five: bool = False) -> Score | None:
    try:
        import numpy  # noqa: F401
        import pytesseract  # type: ignore  # noqa: F401
        from PIL import Image
    except ImportError as exc:
        raise RuntimeError("Image tab recognition needs the 'ocr' extra (pip install 'bassline[ocr]') "
                           "and the tesseract binary") from exc
    if shutil.which("tesseract") is None:
        raise RuntimeError("Tesseract is not installed (e.g. 'apt install tesseract-ocr' or 'brew install tesseract')")
    from .tabimage import recognize_tab_image

    with Image.open(path) as img:
        return recognize_tab_image(img, beats_per_measure, tuning, allow_five)


# ----------------------------------------------------------------------------- OMR


def find_omr_engine() -> str | None:
    for cmd in ("oemer", "audiveris", "Audiveris"):
        if shutil.which(cmd):
            return cmd
    return None


def omr_image(path: str | Path) -> Score:
    """Run optical music recognition on a sheet-music image and parse the MusicXML it writes."""
    engine = find_omr_engine()
    if engine is None:
        raise RuntimeError(
            "This looks like standard notation, which needs an optical music recognition engine. "
            "Install one of: 'pip install oemer' or Audiveris (https://audiveris.github.io), "
            "or export the score as MusicXML from your notation software.")
    with tempfile.TemporaryDirectory() as out_dir:
        if engine == "oemer":
            cmd = ["oemer", "-o", out_dir, str(path)]
        else:
            cmd = [engine, "-batch", "-export", "-output", out_dir, str(path)]
        proc = subprocess.run(cmd, capture_output=True, text=True)
        produced = sorted(Path(out_dir).rglob("*.musicxml")) + sorted(Path(out_dir).rglob("*.mxl")) \
            + sorted(Path(out_dir).rglob("*.xml"))
        if proc.returncode != 0 or not produced:
            raise RuntimeError(f"{engine} failed to recognise the score:\n{proc.stderr[-2000:]}")
        score = parse_musicxml(produced[0])
        score.source_kind = f"omr:{engine}"
        score.warnings.append("Notes were read by optical music recognition; verify against the original.")
        return score


# ----------------------------------------------------------------------------- dispatch


def parse_image(path: str | Path, beats_per_measure: float = 4.0, tuning: list[int] | None = None,
                notation: str = "auto") -> Score:
    """Parse a screenshot/scan. ``notation`` is ``"auto"``, ``"tab"`` or ``"sheet"``."""
    if notation in ("auto", "tab"):
        try:
            score = recognize_tab_image_file(path, beats_per_measure, tuning, allow_five=notation == "tab")
        except RuntimeError:
            if notation == "tab":
                raise
            score = None
        if score is not None:
            return score
        try:
            text = ocr_image(path)
        except RuntimeError:
            if notation == "tab":
                raise
            text = ""
        if text and (looks_like_tab(text) or looks_like_chord_chart(text)):
            score = parse_text(text, beats_per_measure, tuning)
            score.source_kind = "image-ocr"
            score.warnings.append("Text was read by OCR; double-check fret numbers.")
            return score
        if notation == "tab":
            raise ValueError("OCR did not find tab or chord symbols in the image")
    return omr_image(path)


def pdf_text(path: str | Path) -> str:
    """Extract text from a PDF keeping horizontal layout (needed for tab alignment)."""
    if shutil.which("pdftotext"):
        proc = subprocess.run(["pdftotext", "-layout", str(path), "-"], capture_output=True, text=True)
        if proc.returncode == 0 and proc.stdout.strip():
            return proc.stdout
    try:
        import pdfplumber  # type: ignore
    except ImportError as exc:
        raise RuntimeError("PDF support needs the 'pdf' extra: pip install 'bassline[pdf]'") from exc
    with pdfplumber.open(str(path)) as pdf:
        return "\n".join(page.extract_text(layout=True) or "" for page in pdf.pages)


def pdf_pages_to_images(path: str | Path, out_dir: Path, dpi: int = 300) -> list[Path]:
    try:
        import pypdfium2 as pdfium  # type: ignore
    except ImportError as exc:
        raise RuntimeError("Rendering scanned PDFs needs the 'pdf' extra: pip install 'bassline[pdf]'") from exc
    pdf = pdfium.PdfDocument(str(path))
    paths = []
    for i in range(len(pdf)):
        image = pdf[i].render(scale=dpi / 72).to_pil()
        p = out_dir / f"page-{i + 1:03d}.png"
        image.save(p)
        paths.append(p)
    return paths


def parse_pdf(path: str | Path, beats_per_measure: float = 4.0, tuning: list[int] | None = None,
              notation: str = "auto") -> Score:
    """PDFs: use embedded text when it holds tab/chords, otherwise rasterise and use OCR/OMR."""
    text = ""
    try:
        text = pdf_text(path)
    except RuntimeError:
        pass
    if notation != "sheet" and text and (looks_like_tab(text) or looks_like_chord_chart(text)):
        score = parse_text(text, beats_per_measure, tuning)
        score.source_kind = "pdf-text"
        return score

    with tempfile.TemporaryDirectory() as tmp:
        pages = pdf_pages_to_images(path, Path(tmp))
        if notation != "sheet":
            page_scores = []
            for page in pages:
                try:
                    page_score = recognize_tab_image_file(page, beats_per_measure, tuning,
                                                          allow_five=notation == "tab")
                except RuntimeError:
                    break
                if page_score is not None:
                    page_scores.append(page_score)
            if page_scores:
                score = _concat(page_scores)
                score.source_kind = "pdf-image-tab"
                return score
            ocr_text = []
            for page in pages:
                try:
                    ocr_text.append(ocr_image(page))
                except RuntimeError:
                    break
            joined = "\n\n".join(ocr_text)
            if joined and (looks_like_tab(joined) or looks_like_chord_chart(joined)):
                score = parse_text(joined, beats_per_measure, tuning)
                score.source_kind = "pdf-ocr"
                score.warnings.append("Text was read by OCR; double-check fret numbers.")
                return score
        scores = [omr_image(page) for page in pages]
    return _concat(scores)


def _concat(scores: list[Score]) -> Score:
    from ..music import ChordSymbol, Note

    if len(scores) == 1:
        return scores[0]
    first = scores[0]
    notes, chords, warnings = [], [], []
    offset_measures = 0
    for s in scores:
        shift = offset_measures * first.beats_per_measure
        notes += [Note(n.pitch, n.start + shift, n.duration, n.measure + offset_measures) for n in s.notes]
        chords += [ChordSymbol(c.symbol, c.start + shift, c.measure + offset_measures, c.duration) for c in s.chords]
        warnings += [w for w in s.warnings if w not in warnings]
        offset_measures += s.num_measures
    return Score(notes, chords, [], first.beats_per_measure, offset_measures, first.title,
                 first.source_kind, warnings)
