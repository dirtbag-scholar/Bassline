from bassline.analysis import analyze
from bassline.analysis.chords import parse_chord, recognize_chord, roman_numeral
from bassline.analysis.key import detect_key
from bassline.analysis.structure import primary_progression
from bassline.inputs.text import parse_chord_chart
from bassline.music import Note, Score


def test_parse_chord_variants():
    assert parse_chord("F#m7").tones == (6, 9, 1, 4)
    assert parse_chord("Bb/D").bass == 2
    assert parse_chord("E5").quality == "5"
    assert parse_chord("Cmaj7").quality == "maj7"
    assert parse_chord("G7").quality == "7"
    assert parse_chord("Bm7b5").quality == "m7b5"
    assert parse_chord("Asus4").quality == "sus4"
    assert parse_chord("Dadd9").quality == "maj"
    assert parse_chord("Hello") is None
    assert parse_chord("A") is not None


def test_recognize_chords_from_notes():
    def notes(*pitches):
        return [Note(p, 0, 1) for p in pitches]

    assert recognize_chord(notes(40, 47, 52, 55, 59, 64)).name() == "Em"
    assert recognize_chord(notes(48, 52, 55)).name() == "C"
    assert recognize_chord(notes(40, 47, 52)).name() == "E5"
    assert recognize_chord(notes(43, 47, 50, 53)).name() == "G7"
    assert recognize_chord(notes(40, 48, 55)).name() == "C/E"


def test_key_detection_major_and_minor():
    c_major = parse_chord_chart("| C | F | G | C |")
    assert detect_key(c_major).name == "C major"
    a_minor = parse_chord_chart("| Am | Dm | E | Am |")
    assert detect_key(a_minor).name == "A minor"
    flat_key = parse_chord_chart("| Bb | Eb | F | Bb |")
    assert detect_key(flat_key).name == "Bb major"


def test_roman_numerals():
    assert roman_numeral(parse_chord("Am"), 0, "major") == "vi"
    assert roman_numeral(parse_chord("G7"), 0, "major") == "V7"
    assert roman_numeral(parse_chord("Bb"), 0, "major") == "bVII"
    assert roman_numeral(parse_chord("C"), 9, "minor") == "III"
    assert roman_numeral(parse_chord("Bdim"), 0, "major") == "vii°"


def test_primary_progression_finds_repeating_cycle():
    labels = ["C", "G", "Am", "F"] * 3 + ["Dm", "G"]
    prog = primary_progression(labels)
    assert prog.chords == ["C", "G", "Am", "F"]
    assert prog.occurrences == 3


def test_structure_from_phrases_without_markers():
    verse = "| G | Em | C | D |\n" * 2
    chorus = "| C | D | G | G |\n" * 2
    score = parse_chord_chart(verse + chorus + verse)
    a = analyze(score)
    assert a.form == "A B A"
    assert a.key.name == "G major"


def test_structure_uses_section_markers(examples):
    from bassline.inputs import load

    a = analyze(load(examples / "chord_chart.txt"))
    assert [s.name for s in a.sections] == ["Verse", "Chorus", "Verse"]
    assert a.form == "A B A"
    assert a.progression_numerals == ["I", "vi", "IV", "V"]


def test_analysis_of_notes_only():
    # E minor riff: E G A B D E over two bars, no chord symbols.
    pitches = [40, 43, 45, 47, 50, 47, 45, 40]
    notes = [Note(p, i * 1.0, 1.0, i // 4) for i, p in enumerate(pitches)]
    a = analyze(Score(notes))
    assert a.key.name in ("E minor", "G major")
