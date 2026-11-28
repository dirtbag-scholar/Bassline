from bassline.bass.fretboard import Fretboard, assign_fingering, parse_tuning
from bassline.bass.render import render_tab
from bassline.inputs.text import parse_ascii_tab, parse_chord_chart
from bassline.music import Note
from bassline.pipeline import convert_score

STANDARD = [43, 38, 33, 28]


def test_parse_tuning_forms():
    assert parse_tuning("standard") == STANDARD
    assert parse_tuning("EADG") == STANDARD
    assert parse_tuning("BEADG") == [43, 38, 33, 28, 23]
    assert parse_tuning("B0,E1,A1,D2,G2") == [43, 38, 33, 28, 23]
    assert parse_tuning("drop-d")[-1] == 26


def test_fingering_stays_in_position():
    board = Fretboard(STANDARD)
    # A minor pentatonic box at the 5th fret: A1 C2 D2 E2 G2 A2
    pitches = [33, 36, 38, 40, 43, 45]
    frets = [p.fret for p in assign_fingering(pitches, board)]
    assert max(f for f in frets if f) - min(f for f in frets if f) <= 4


def test_guitar_tab_drops_an_octave():
    tab = """\
e|-----------------|
B|-----------------|
G|-----------------|
D|-----------------|
A|-----------------|
E|-0---3---5---3---|
"""
    result = convert_score(parse_ascii_tab(tab))
    assert [n.pitch for n in result.bassline] == [28, 31, 33, 31]
    assert "E|-0---3" in result.tab


def test_lowest_note_of_chords():
    tab = """\
e|-0-------3-------|
B|-1-------0-------|
G|-0-------0-------|
D|-2-------0-------|
A|-3-------2-------|
E|---------3-------|
"""
    result = convert_score(parse_ascii_tab(tab), mode="lowest")
    assert [n.pitch for n in result.bassline] == [36, 31]  # C2, G1


def test_bass_source_is_kept():
    tab = """\
G|-----------------|
D|-----------------|
A|-----------------|
E|-0---3---5---3---|
"""
    result = convert_score(parse_ascii_tab(tab))
    assert result.mode == "keep"
    assert [n.pitch for n in result.bassline] == [28, 31, 33, 31]


def test_roots_patterns_from_chord_chart():
    score = parse_chord_chart("| A | D | E | A |")
    whole = convert_score(score, pattern="whole")
    assert [n.pitch for n in whole.bassline] == [33, 38, 28, 33]
    rf = convert_score(score, pattern="root-fifth")
    assert [n.pitch for n in rf.bassline][:2] == [33, 40]
    walk = convert_score(score, pattern="walking")
    assert len(walk.bassline) == 16
    assert walk.bassline[3].pitch in (37, 39)  # approach note into D


def test_five_string_tuning_uses_low_b():
    score = parse_chord_chart("| B | E |")
    result = convert_score(score, pattern="whole", tuning=parse_tuning("5-string"))
    assert result.bassline[0].pitch == 23
    assert result.tab.splitlines()[-2].startswith("B|-0")


def test_render_wraps_and_labels():
    board = Fretboard(STANDARD)
    notes = [Note(28, m * 4.0, 4.0, m) for m in range(8)]
    tab = render_tab(notes, board, 4.0, 8, width=60)
    assert tab.count("G|") >= 2
    assert all(len(line) <= 60 for line in tab.splitlines())
