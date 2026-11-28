import json
import shutil

import pytest

from bassline.cli import main
from bassline.inputs import load
from bassline.inputs.musicxml import parse_musicxml

TAB_TEXT = """\
[Verse]
e|-----------------|-----------------|-----------------|-----------------|
B|-----------------|-----------------|-----------------|-----------------|
G|-----------------|-----------------|-----------------|-----------------|
D|-----------------|-----------------|-----------------|-----------------|
A|-----------------|-3-------3-------|-----------------|-0-------0-------|
E|-0-------0-------|-----------------|-3-------3-------|-----------------|
"""


def test_musicxml_parsing(examples):
    score = parse_musicxml(examples / "melody.musicxml")
    assert score.beats_per_measure == 3.0
    assert score.num_measures == 4
    assert [c.symbol for c in score.chords] == ["G", "C", "D7", "G"]
    assert min(n.pitch for n in score.notes) == 43


def test_cli_convert_text(examples, capsys):
    assert main(["convert", str(examples / "smoke_on_the_riff.txt")]) == 0
    out = capsys.readouterr().out
    assert "Key: E minor" in out
    assert "Em - C - G - D" in out
    assert "Form: A B C" in out


def test_cli_json(examples, capsys):
    assert main(["analyze", str(examples / "chord_chart.txt"), "--format", "json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["analysis"]["key"] == "F major"
    assert data["analysis"]["form"] == "A B A"


def test_cli_missing_file(capsys):
    assert main(["convert", "nope.txt"]) == 1
    assert "error" in capsys.readouterr().err


def test_audio_not_yet_supported(tmp_path, capsys):
    wav = tmp_path / "song.wav"
    wav.write_bytes(b"RIFF")
    assert main(["convert", str(wav)]) == 1
    assert "not implemented" in capsys.readouterr().err


def test_pdf_with_text_tab(tmp_path):
    canvas_mod = pytest.importorskip("reportlab.pdfgen.canvas")
    pdf = tmp_path / "tab.pdf"
    c = canvas_mod.Canvas(str(pdf))
    c.setFont("Courier", 9)
    y = 780
    for line in TAB_TEXT.splitlines():
        c.drawString(40, y, line)
        y -= 11
    c.save()
    score = load(pdf)
    assert score.source_kind == "pdf-text"
    assert [n.pitch for n in score.notes][:2] == [40, 40]
    assert score.sections[0].name == "Verse"


def _render_text_image(text, path):
    from PIL import Image, ImageDraw, ImageFont

    font = ImageFont.truetype("DejaVuSansMono.ttf", 22)
    lines = text.splitlines()
    img = Image.new("RGB", (40 + 14 * max(len(l) for l in lines), 40 + 30 * len(lines)), "white")
    draw = ImageDraw.Draw(img)
    for i, line in enumerate(lines):
        draw.text((20, 20 + 30 * i), line, fill="black", font=font)
    img.save(path)


def test_screenshot_ocr(tmp_path):
    pytest.importorskip("pytesseract")
    if shutil.which("tesseract") is None:
        pytest.skip("tesseract not installed")
    try:
        png = tmp_path / "tab.png"
        _render_text_image(TAB_TEXT, png)
    except OSError:
        pytest.skip("DejaVu Sans Mono font not available")
    score = load(png)
    assert score.source_kind == "image-tab"
    assert [n.pitch for n in score.notes] == [40, 40, 48, 48, 43, 43, 45, 45]
    assert [n.start for n in score.notes] == [0, 2, 4, 6, 8, 10, 12, 14]


def _draw_graphical_tab(path, dark_mode=False):
    """A tab drawn with real lines, like most PDF/website tab renderers."""
    from PIL import Image, ImageDraw, ImageFont

    bg, fg = ("#1e1e1e", "#e0e0e0") if dark_mode else ("white", "black")
    font = ImageFont.truetype("DejaVuSans.ttf", 20)
    img = Image.new("RGB", (900, 260), bg)
    d = ImageDraw.Draw(img)
    top, gap, x0, x1 = 50, 30, 40, 860
    for i in range(6):
        d.line([(x0, top + i * gap), (x1, top + i * gap)], fill=fg, width=2)
    for x in (x0, 450, x1):
        d.line([(x, top), (x, top + 5 * gap)], fill=fg, width=3)
    # bar 1: A-power chord (A string 0, D string 2) on beat 1, then E string 12 on beat 3
    # bar 2: open E on beat 1, G (E string 3) on beat 3
    notes = [(0, 4, "0"), (0, 3, "2"), (2, 5, "12"), (4, 5, "0"), (6, 5, "3")]
    for beat, string, text in notes:
        bar_x = x0 if beat < 4 else 450
        x = bar_x + 25 + (beat % 4) * ((450 - x0 - 40) / 4)
        y = top + string * gap
        w = d.textlength(text, font=font)
        d.rectangle([x - 2, y - 11, x + w + 2, y + 11], fill=bg)
        d.text((x, y), text, fill=fg, font=font, anchor="lm")
    img.save(path)


@pytest.mark.parametrize("dark_mode", [False, True])
def test_graphical_tab_image(tmp_path, dark_mode):
    pytest.importorskip("pytesseract")
    if shutil.which("tesseract") is None:
        pytest.skip("tesseract not installed")
    png = tmp_path / "drawn.png"
    try:
        _draw_graphical_tab(png, dark_mode)
    except OSError:
        pytest.skip("DejaVu fonts not available")
    score = load(png)
    assert score.num_measures == 2
    got = sorted((n.start, n.pitch) for n in score.notes)
    assert got == [(0, 45), (0, 52), (2, 52), (4, 40), (6, 43)]


def test_guitar_pro(tmp_path):
    gp = pytest.importorskip("guitarpro")
    song = gp.Song()
    song.title = "GP test"
    voice = song.tracks[0].measures[0].voices[0]
    for fret, string in [(0, 6), (3, 6), (2, 5), (0, 5)]:
        beat = gp.Beat(voice)
        beat.duration = gp.Duration(value=4)
        beat.notes.append(gp.Note(beat, value=fret, string=string, type=gp.NoteType.normal))
        beat.status = gp.BeatStatus.normal
        voice.beats.append(beat)
    path = tmp_path / "t.gp5"
    gp.write(song, str(path))
    score = load(path)
    assert [n.pitch for n in score.notes] == [40, 43, 47, 45]
    assert [n.start for n in score.notes] == [0, 1, 2, 3]


def test_small_font_full_page_screenshot(tmp_path, examples):
    """A whole tab page at screen-size font must read exactly like the text file."""
    pytest.importorskip("pytesseract")
    if shutil.which("tesseract") is None:
        pytest.skip("tesseract not installed")
    from PIL import Image, ImageDraw, ImageFont

    from bassline.inputs.text import parse_ascii_tab

    text = (examples / "smoke_on_the_riff.txt").read_text()
    try:
        font = ImageFont.truetype("DejaVuSansMono.ttf", 13)
    except OSError:
        pytest.skip("DejaVu Sans Mono font not available")
    lines = text.splitlines()
    img = Image.new("RGB", (700, 18 * len(lines) + 20), "#fafafa")
    draw = ImageDraw.Draw(img)
    for i, line in enumerate(lines):
        draw.text((10, 10 + 18 * i), line, fill="#222", font=font)
    png = tmp_path / "shot.png"
    img.save(png)
    from_image = [(n.start, n.pitch) for n in load(png).notes]
    from_text = [(n.start, n.pitch) for n in parse_ascii_tab(text).notes]
    assert from_image == from_text
