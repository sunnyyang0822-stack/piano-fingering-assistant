"""Verify the MusicXML evidence from the three Issue #9 reproductions."""

import argparse
from fractions import Fraction
from pathlib import Path
from xml.etree import ElementTree as ET

from fingering.hand_routing import note_hands
from fingering.verification import timed_events


def read_part(path):
    return ET.parse(path).getroot().find("part")


def note_rows(part):
    divisions = 1
    measure_divisions = {}
    for index, measure in enumerate(part.findall("measure"), 1):
        divisions = int(measure.findtext("attributes/divisions", str(divisions)))
        measure_divisions[index] = divisions
    rows = []
    for index, _, onset, event in timed_events(part):
        if event.tag != "note":
            continue
        pitch = event.find("pitch")
        name = None if pitch is None else (
            pitch.findtext("step"), pitch.findtext("octave"), pitch.findtext("alter", "0")
        )
        tie = tuple(node.get("type") for node in event.findall("tie"))
        tied = tuple(node.get("type") for node in event.findall("notations/tied"))
        rows.append((
            index, event.findtext("staff", "1"), onset,
            Fraction(int(event.findtext("duration")), measure_divisions[index]), name, tie, tied,
        ))
    return sorted(rows, key=lambda row: row[:3])


def directions(part):
    return [
        (index, onset, event.findtext("staff"), event.findtext("voice"), word.text)
        for index, _, onset, event in timed_events(part)
        if event.tag == "direction"
        for word in event.findall("direction-type/words")
    ]


def verify(folder, before, after, dual):
    ref = read_part(dual)
    old = read_part(folder / before)
    new = read_part(folder / after)
    assert len(old.findall("measure")) == 6
    assert [m.get("number") for m in new.findall("measure")] == list(map(str, range(1, 9)))
    assert new.find("measure[@number='7']/print[@new-system='yes']") is not None
    ties = [row for row in note_rows(new) if row[0] in {6, 7} and row[5]]
    reference_ties = [row for row in note_rows(ref) if row[0] in {6, 7} and row[5]]
    assert len(ties) == 4 and ties == reference_ties, (ties, reference_ties)
    actual, expected = note_rows(new), note_rows(ref)
    assert actual == expected, f"{after}: musical events differ from reference"
    print(after, "8 measures, both boundary ties and all", len(actual), "events match reference")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("evidence", type=Path)
    args = parser.parse_args()
    folder = args.evidence
    old = read_part(folder / "marked-before.musicxml")
    new = read_part(folder / "marked-after.musicxml")
    assert not directions(old)
    assert directions(new) == [(1, 0, "1", None, "L.H."), (1, 0, "2", None, "R.H.")]
    assert note_rows(old) == note_rows(new)
    hands = note_hands(new)
    assert all(
        hand == {"1": "左", "2": "右"}[note.findtext("staff")]
        for note, hand in hands.items()
    )
    print("marked-after.musicxml: both directions at measure 1 beat 1; integrated hand routes swapped")
    for dpi in (210, 300):
        verify(folder, f"dual-{dpi}-before.musicxml", f"dual-{dpi}-after.musicxml",
               Path("baseline/issue10/dual-staff-input.musicxml"))


if __name__ == "__main__":
    main()
