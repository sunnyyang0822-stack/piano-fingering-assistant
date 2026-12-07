"""Check serialized annotations against the pitches and finger assignments before write-back."""

from collections import Counter
from fractions import Fraction

from .crossing import CROSSING_LABELS


def timed_events(part):
    """Yield MusicXML notes and directions with measure-local times in quarter beats."""
    divisions = Fraction(1)
    for index, measure in enumerate(part.findall("measure"), 1):
        cursor = onset = Fraction(0)
        for event in measure:
            if event.tag == "attributes" and event.findtext("divisions"):
                divisions = Fraction(event.findtext("divisions"))
            elif event.tag == "direction":
                offset = Fraction(event.findtext("offset", "0")) / divisions
                yield index, measure.get("number"), cursor + offset, event
            elif event.tag in {"note", "backup", "forward"}:
                duration = Fraction(event.findtext("duration", "0")) / divisions
                if event.tag == "backup":
                    cursor -= duration
                elif event.tag == "forward":
                    cursor += duration
                else:
                    if event.find("chord") is None:
                        onset = cursor
                        cursor += duration
                    yield index, measure.get("number"), onset, event


def note_positions(score):
    """Index separate note events by part, staff, voice, measure and onset in quarter beats."""
    positions = {}
    occurrences = Counter()
    for part_index, part in enumerate(score.findall("part")):
        for index, number, onset, note in timed_events(part):
            if note.tag != "note":
                continue
            staff, voice = note.findtext("staff", "1"), note.findtext("voice", "1")
            key = (part_index, staff, voice, index, number, str(onset))
            occurrences[key] += 1
            positions[(*key, occurrences[key])] = note
    return positions


def is_attack(note):
    ties = note.findall("tie") + note.findall("notations/tied")
    return note.find("pitch") is not None and not any(
        tie.get("type") in {"stop", "continue"} for tie in ties
    )


def annotation_plan(score, target, fingers, crossings):
    positions = {note: key for key, note in note_positions(score).items()}
    return [
        {"position": positions[note.note21.notes[0]], "finger": finger, "crossing": crossing}
        for note, finger, crossing in zip(target, fingers, crossings, strict=True)
    ]


def written_marks(note):
    fingers = [mark.text for mark in note.findall("notations/technical/fingering")]
    crossings = [
        mark.text for mark in note.findall("notations/technical/other-technical")
        if mark.text in CROSSING_LABELS.values()
    ]
    return fingers, crossings


def _notation_shape(element):
    # Ignore application-owned annotations and containers made empty by removing them.
    children = []
    removed = False
    for child in element:
        annotation = element.tag == "technical" and (
            child.tag == "fingering" or
            (child.tag == "other-technical" and child.text in CROSSING_LABELS.values())
        )
        shape = None if annotation else _notation_shape(child)
        if shape is None:
            removed = True
        else:
            children.append(shape)
    content = (element.text or "").strip()
    tail = (element.tail or "").strip()
    if element.tag in {"technical", "notations"} and removed and not (
        children or element.attrib or content or tail
    ):
        return None
    return element.tag, element.attrib, content, tail, children


def verify_writeback(source, output, plan, part, staff, voice, start, end, mode):
    before, after = note_positions(source), note_positions(output)
    if before.keys() != after.keys():
        missing = next(iter(before.keys() - after.keys()), None)
        added = next(iter(after.keys() - before.keys()), None)
        raise ValueError(f"note positions changed: missing={missing!r}, added={added!r}")
    attacks = sorted((
        key for key, note in before.items()
        if key[:3] == (part, staff, voice) and start <= key[3] <= end and is_attack(note)
    ), key=lambda key: (key[3], Fraction(key[5]), key[6]))
    reported = [tuple(row["position"]) for row in plan]
    if not attacks or attacks != reported:
        difference = next(((expected, actual) for expected, actual in zip(attacks, reported)
                           if expected != actual), None)
        raise ValueError(f"algorithm targets differ: expected {len(attacks)}, reported {len(reported)}, "
                         f"first position mismatch={difference!r}")
    assignments = dict(zip(reported, plan, strict=True))
    for key, note in before.items():
        expected = written_marks(note)
        if key in assignments:
            finger = assignments[key]["finger"]
            crossing = assignments[key]["crossing"]
            if type(finger) is not int or not 1 <= finger <= 5:
                raise ValueError(f"invalid algorithm finger at {key!r}: {finger!r}")
            if mode == "beginner":
                expected = [str(finger)], [CROSSING_LABELS[crossing]] if crossing else []
            else:
                expected = [str(finger)], expected[1]
        actual = written_marks(after[key])
        if expected != actual:
            raise ValueError(f"annotations differ at {key!r}: expected={expected!r}, actual={actual!r}")
        if _notation_shape(note) != _notation_shape(after[key]):
            raise ValueError(f"musical event changed at {key!r}")
    if _notation_shape(source) != _notation_shape(output):
        raise ValueError("score structure or musical context changed")
