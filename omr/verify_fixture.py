"""Compare the chosen right-hand fixture phrase in two full-page exports."""
import argparse
from fractions import Fraction
from pathlib import Path
from xml.etree import ElementTree


def read_right_hand(path):
    score = ElementTree.parse(path).getroot()
    part = score.find("./part[@id='P1']")
    if part is None:
        raise ValueError(f"{path}: missing piano part P1")
    measures = {}
    divisions = None
    for measure in part.findall("measure"):
        number = measure.attrib["number"]
        cursor = Fraction()
        events = []
        for element in measure:
            if element.tag == "attributes":
                divisions = int(element.findtext("divisions", str(divisions)))
            if element.tag not in {"note", "backup", "forward"}:
                continue
            duration = Fraction(int(element.findtext("duration")), divisions)
            if element.tag == "backup":
                cursor -= duration
                continue
            if element.tag == "note" and element.findtext("staff", "1") == "1":
                if element.findtext("voice", "1") != "1" or element.find("chord") is not None:
                    raise ValueError(f"{path}: measure {number} has unexpected right-hand polyphony")
                pitch = element.find("pitch")
                name = (
                    pitch.findtext("step") + pitch.findtext("octave")
                    + ({-1: "b", 0: "", 1: "#"}.get(int(pitch.findtext("alter", "0")), "?"))
                    if pitch is not None else "rest"
                )
                if pitch is None and element.find("rest") is None:
                    raise ValueError(f"{path}: measure {number} has a non-pitched event other than a rest")
                ties = tuple(tie.attrib["type"] for tie in element.findall("tie"))
                tied = tuple(tie.attrib["type"] for tie in element.findall("notations/tied"))
                events.append((cursor, duration, element.findtext("type"), name, ties, tied))
            if element.find("chord") is None:
                cursor += duration
        if number in measures:
            raise ValueError(f"{path}: repeated measure number {number}")
        measures[number] = events
    return measures


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reference", type=Path)
    parser.add_argument("recognized", type=Path)
    args = parser.parse_args()
    reference = read_right_hand(args.reference)
    recognized = read_right_hand(args.recognized)
    if list(reference) != list(recognized):
        print(f"Measure boundaries differ: expected {list(reference)}, got {list(recognized)}")
        return 1

    failed = False
    for number in ("2", "3", "4", "5"):
        expected, actual = reference[number], recognized[number]
        if expected != actual or sum(event[1] for event in actual) != 4:
            failed = True
            print(f"Measure {number}: expected {expected}, got {actual}")
        else:
            print(f"Measure {number}: matched {len(actual)} events, 4 quarter beats")
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
