from bassline.inputs.text import parse_ascii_tab, parse_chord_chart, parse_text, looks_like_tab

SIMPLE_TAB = """\
e|-----------------|
B|-----------------|
G|-----------------|
D|-----------------|
A|---------3-------|
E|-0---3-----------|
"""


def test_tab_pitches_and_timing():
    score = parse_ascii_tab(SIMPLE_TAB)
    assert [n.pitch for n in score.notes] == [40, 43, 48]  # E2, G2, C3
    assert [n.start for n in score.notes] == [0.0, 1.0, 2.0]
    assert score.num_measures == 1
    assert score.input_tuning == [64, 59, 55, 50, 45, 40]


def test_two_digit_frets_and_chords():
    tab = """\
e|-12-------|
B|-13-------|
G|-12-------|
D|-14-------|
A|-14-------|
E|-12-------|
"""
    score = parse_ascii_tab(tab)
    assert sorted(n.pitch for n in score.notes) == [52, 59, 64, 67, 72, 76]
    assert len({n.start for n in score.notes}) == 1


def test_drop_d_labels_change_tuning():
    tab = SIMPLE_TAB.replace("E|-0---3", "D|-0---3")
    score = parse_ascii_tab(tab)
    assert score.notes[0].pitch == 38  # open low D


def test_chord_line_and_sections_above_tab():
    text = "[Chorus]\n   Am               C\n" + SIMPLE_TAB.replace("|\n", "|-----------------|\n")
    score = parse_ascii_tab(text)
    assert [c.symbol for c in score.chords] == ["Am", "C"]
    assert [c.measure for c in score.chords] == [0, 1]
    assert score.sections[0].name == "Chorus"


def test_bass_tab_is_recognised():
    tab = """\
G|-----------------|
D|-----------------|
A|-----------------|
E|-0---3---5---3---|
"""
    score = parse_ascii_tab(tab)
    assert [n.pitch for n in score.notes] == [28, 31, 33, 31]


def test_chord_chart_with_bars_repeats_and_percent():
    text = "Verse\n| C | Am | F G | % |\nChorus\nF C x2\n"
    score = parse_chord_chart(text)
    symbols = [(c.symbol, c.measure) for c in score.chords]
    assert symbols[:5] == [("C", 0), ("Am", 1), ("F", 2), ("G", 2), ("F", 3)]
    assert symbols[6:] == [("F", 4), ("C", 5), ("F", 6), ("C", 7)]
    assert [s.name for s in score.sections] == ["Verse", "Chorus"]
    assert score.num_measures == 8


def test_chords_over_lyrics():
    text = "G         D\nHello there my friend\nEm        C\nGoodbye again\n"
    score = parse_text(text)
    assert [c.symbol for c in score.chords] == ["G", "D", "Em", "C"]
    assert not looks_like_tab(text)
