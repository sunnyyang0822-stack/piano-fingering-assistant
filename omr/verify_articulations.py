"""Check the Issue #9 false-articulation export and the same-note positive control."""

import argparse
from pathlib import Path
from xml.etree import ElementTree as ET

from .verify_issue9 import directions, note_rows, read_part


MARKS = ("strong-accent", "staccato")
HAND_TEXT = [(1, 0, "1", None, "L.H."), (1, 0, "2", None, "R.H.")]
REFERENCE = Path("omr/fixtures/issue9/marked-reference.musicxml")


def first_upper_note(part):
    note = part.find("measure[1]/note[staff='1']")
    assert note.findtext("voice") == "1"
    assert note.findtext("pitch/step") == "B" and note.findtext("pitch/octave") == "4"
    assert note.findtext("type") == "whole"
    return note


def marks(note):
    return [mark.tag for mark in note.findall("notations/articulations/*")]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("before", type=Path)
    parser.add_argument("after", type=Path)
    parser.add_argument("positive", type=Path)
    args = parser.parse_args()
    reference, before, after, positive = map(
        read_part, (REFERENCE, args.before, args.after, args.positive)
    )
    for part in (before, after, positive):
        assert note_rows(part) == note_rows(reference)
        assert directions(part) == HAND_TEXT
    before_note = first_upper_note(before)
    assert sorted(marks(before_note)) == sorted(MARKS)
    assert not marks(first_upper_note(after))
    assert sorted(marks(first_upper_note(positive))) == sorted(MARKS)
    notations = before_note.find("notations")
    notations.remove(notations.find("articulations"))
    if not len(notations):
        before_note.remove(notations)
    ET.indent(before)
    ET.indent(after)
    assert ET.tostring(before) == ET.tostring(after), "Other part content changed"
    print("Removed only the two false marks, preserved both hand directions and real marks.")


if __name__ == "__main__":
    main()
