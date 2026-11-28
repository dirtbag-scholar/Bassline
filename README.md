# bassline

Turn guitar tabs, chord charts and sheet music into **bass tab**, and get the **key**, **primary
chord progression** (with Roman numerals) and **song structure** along the way.

```
$ bassline convert examples/smoke_on_the_riff.txt

## Analysis
Key: E minor  (confidence 0.89; also possible: G major, C major)
Primary progression: Em - C - G - D   (i - VI - III - VII)  x3
Form: A B C
  A (Intro): bars 1-4 | Em | C | G | D |
  B (Verse): bars 5-12 | Em | C | G | D | Em | C | G | D |
  C (Chorus): bars 13-16 | C | G | D | Em |

## Bass tab
[B - Verse]
   Em                C                 G                 D
G|-----------------|-----------------|-----------------|-----------------|
D|-----------------|-----------------|-----------------|-0-------0-------|
A|-----------------|-3-------3-------|-----------------|-----------------|
E|-0-------0-------|-----------------|-3-------3-------|-----------------|
```

## Inputs

| Input | How it's read |
|---|---|
| ASCII tab (`.txt`, `.tab`): guitar or bass, any tuning in the string labels | Parsed directly. Chord names above the tab and `[Verse]`-style labels are kept. |
| Chord charts: chords over lyrics, or `\| Am \| F \| C G \|` bar charts with `%` and `x2` | Parsed directly. A bass line is generated from the chord roots. |
| PDF | Uses the embedded text if it has tab or chords. Otherwise each page is rendered and treated as an image. |
| Screenshots and scans (`.png`, `.jpg`, …) of tab: ASCII or drawn with lines | String lines and bar lines are found by geometry, then only the fret digits are OCR'd and placed by position. Works on dark-mode screenshots too. |
| Screenshots of chord charts | OCR text, then parsed as a chord chart. |
| Sheet music (standard notation) in images or PDFs | Optical music recognition through [oemer](https://github.com/BreezeWhite/oemer) or [Audiveris](https://audiveris.github.io), if installed. Their MusicXML output is then parsed. |
| MusicXML (`.musicxml`, `.xml`, `.mxl`) | Parsed directly. Notes, voices, ties and chord symbols are read. Any notation program can export this. |
| Guitar Pro (`.gp3`, `.gp4`, `.gp5`) | Read with `pyguitarpro`. If the file has a bass track, that track is used. |
| Audio (`.wav`, `.mp3`, …) | Planned. See the [roadmap](#roadmap). |

## Install

```bash
pip install -e .            # core: text tabs, chord charts, MusicXML (no dependencies)
pip install -e ".[all]"     # + PDF, screenshot OCR, Guitar Pro
pip install -e ".[dev]"     # + pytest and test helpers
```

Reading screenshots needs the Tesseract binary (`apt install tesseract-ocr` or `brew install tesseract`).
Reading sheet music from images needs an OMR engine (`pip install oemer`, or Audiveris).

## Usage

```bash
bassline convert song.pdf                      # analysis + bass tab
bassline convert screenshot.png -o bass.txt
bassline convert chart.txt --pattern walking   # walking line from a chord chart
bassline convert riff.txt --tuning 5-string    # BEADG; also drop-d, half-step-down, "B0,E1,A1,D2,G2"
bassline convert tab.txt --input-tuning D2,A2,D3,G3,B3,E4   # source tab is in drop D
bassline analyze song.musicxml                 # key / progression / structure only
bassline convert song.gp5 --format json        # machine-readable output
```

### Bass line modes (`--mode`)

* `auto` (default): `keep` when the source is already bass, `roots` when there are only chord
  symbols, `lowest` otherwise.
* `lowest`: takes the lowest note of each guitar chord or riff, ignores melody notes played over a
  held bass note, and drops it an octave into bass range. Add `--simplify` to remove arpeggiated
  chord tones.
* `roots`: chord roots (or the slash-chord bass note) played in a `--pattern`: `whole`, `half`,
  `quarter`, `eighth`, `root-fifth` or `walking` (chord tones plus a chromatic approach note).
* `melody`: the top line, transposed into bass range.
* `keep`: re-tabs an existing bass part.

Fingering is chosen by a Viterbi search that keeps the fretting hand in position and avoids big
shifts.

### Analysis

* **Key**: the Krumhansl–Kessler key-finding profiles, weighted by note duration and by written
  chord symbols. The first and last chord or bass note help choose between relative major and
  minor.
* **Chords**: written chord symbols are used when present. Otherwise chords are identified from
  the notes in each bar, including power chords, sevenths, sus chords and slash chords.
* **Primary progression**: the repeating chord cycle that covers the most of the song, with Roman
  numerals.
* **Structure**: uses section labels from the source if there are any. Otherwise the song is cut
  into 4- or 8-bar phrases and similar phrases get the same letter, giving a form like `A B A C`.

## Python API

```python
from bassline import convert_file

result = convert_file("song.pdf", mode="roots", pattern="walking")
print(result.analysis.key.name, result.analysis.form)
print(result.tab)
data = result.to_dict()
```

## Limitations

* ASCII tab gives exact pitches but only rough rhythm. Note timing is estimated from horizontal
  spacing and rounded to 16th notes.
* Image tab assumes standard tuning unless you pass `--input-tuning`. Chord names and section
  labels printed in an image are not read yet.
* OCR and OMR make mistakes, so check the output against the original. Every result lists warnings
  about where it came from.
* Repeat signs and endings are not expanded.

## Roadmap

1. **Audio transcription.** `bassline/audio` defines the interface. The plan:
   source separation with Demucs to isolate the bass and guitar stems, note transcription with
   Basic Pitch (or a monophonic pitch tracker for bass), and beat/downbeat tracking with madmom or
   librosa to place notes in bars. The result is a normal `Score`, so analysis and tab rendering
   work unchanged.
2. Read chord names and section labels from tab images, and string labels to detect the tuning.
3. Expand repeats and endings. Detect rhythm from tab notation that marks note lengths.
4. Export to MusicXML, Guitar Pro and MIDI so the bass part can be opened in notation software.
5. A small web UI: drop in a file, get the tab.

## Development

```bash
pip install -e ".[dev]"
pytest
```

Layout:

```
bassline/
  music.py            core data model (Note, Score, pitch helpers)
  inputs/             text tab + chord charts, MusicXML, Guitar Pro, PDF, images (tabimage.py)
  analysis/           key.py, chords.py (parse/recognise/Roman numerals), structure.py
  bass/               arrange.py (bass line), fretboard.py (fingering), render.py (ASCII tab)
  audio/              future audio transcription
  pipeline.py, cli.py
```
