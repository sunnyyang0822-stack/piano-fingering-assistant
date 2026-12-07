"""Check serialized annotations against the pitches and finger assignments before write-back."""

from collections import Counter
from fractions import Fraction

from .crossing import CROSSING_LABELS


def _tag(element):
    return element.tag.rsplit("}", 1)[-1]


def timed_events(part):
    """Yield MusicXML notes and directions with measure-local times in quarter beats."""
    divisions = Fraction(1)
    for index, measure in enumerate(part.findall("{*}measure"), 1):
        cursor = onset = Fraction(0)
        for event in measure:
            kind = _tag(event)
            if kind == "attributes" and event.findtext("{*}divisions"):
                divisions = Fraction(event.findtext("{*}divisions"))
            elif kind == "direction":
                offset = Fraction(event.findtext("{*}offset", "0")) / divisions
                yield index, measure.get("number"), cursor + offset, event
            elif kind in {"note", "backup", "forward"}:
                duration = Fraction(event.findtext("{*}duration", "0")) / divisions
                if kind == "backup":
                    cursor -= duration
                elif kind == "forward":
                    cursor += duration
                else:
                    if event.find("{*}chord") is None:
                        onset = cursor
                        cursor += duration
                    yield index, measure.get("number"), onset, event


def note_positions(score):
    """Index separate note events by part, staff, voice, measure and onset in quarter beats."""
    positions = {}
    occurrences = Counter()
    for part_index, part in enumerate(score.findall("{*}part")):
        for index, number, onset, note in timed_events(part):
            if _tag(note) != "note":
                continue
            staff, voice = (note.findtext("{*}staff", "1") or "").strip(), (note.findtext("{*}voice", "1") or "").strip()
            key = (part_index, staff, voice, index, number, str(onset))
            occurrences[key] += 1
            positions[(*key, occurrences[key])] = note
    return positions


def is_attack(note):
    ties = note.findall("{*}tie") + note.findall("{*}notations/{*}tied")
    return note.find("{*}pitch") is not None and not any(
        tie.get("type") in {"stop", "continue"} for tie in ties
    )


def annotation_plan(score, target, fingers, crossings):
    positions = {note: key for key, note in note_positions(score).items()}
    return [
        {"position": positions[note.note21.notes[0]], "finger": finger, "crossing": crossing}
        for note, finger, crossing in zip(target, fingers, crossings, strict=True)
    ]


def written_marks(note):
    fingers = [mark.text for mark in note.findall("{*}notations/{*}technical/{*}fingering")]
    crossings = [
        mark.text for mark in note.findall("{*}notations/{*}technical/{*}other-technical")
        if mark.text in CROSSING_LABELS.values()
    ]
    return fingers, crossings


def _notation_shape(element, ignore_marks=True):
    # Ignore application-owned annotations and containers made empty by removing them.
    children = []
    removed = False
    for child in element:
        annotation = ignore_marks and _tag(element) == "technical" and (
            _tag(child) == "fingering" or
            (_tag(child) == "other-technical" and child.text in CROSSING_LABELS.values())
        )
        shape = None if annotation else _notation_shape(child, ignore_marks)
        if shape is None:
            removed = True
        else:
            children.append(shape)
    content = (element.text or "").strip()
    tail = (element.tail or "").strip()
    if _tag(element) in {"technical", "notations"} and removed and not (
        children or element.attrib or content or tail
    ):
        return None
    return element.tag, element.attrib, content, tail, children


def _route_assignments(before, plan, part, staff, voice, start, end, index):
    attacks = sorted((
        key for key, note in before.items()
        if key[:3] == (part, str(staff), voice)
        and start <= index(key) <= end and is_attack(note)
    ), key=lambda key: (key[3], Fraction(key[5]), key[6]))
    reported = [tuple(row["position"]) for row in plan]
    if not attacks or attacks != reported:
        difference = next(((expected, actual) for expected, actual in zip(attacks, reported)
                           if expected != actual), None)
        raise ValueError(f"algorithm targets differ: expected {len(attacks)}, reported {len(reported)}, "
                         f"first position mismatch={difference!r}")
    return dict(zip(reported, plan, strict=True))


def _verify_annotations(source, output, routes, start, end, mode, index):
    before, after = note_positions(source), note_positions(output)
    if before.keys() != after.keys():
        missing = next(iter(before.keys() - after.keys()), None)
        added = next(iter(after.keys() - before.keys()), None)
        raise ValueError(f"note positions changed: missing={missing!r}, added={added!r}")
    assignments = {}
    for route in routes:
        assignment = _route_assignments(before, route["annotation_plan"], route["part"],
                                        route["staff"], route["voice"], start, end, index)
        if assignments.keys() & assignment.keys():
            raise ValueError("hand routes overlap")
        assignments.update(assignment)

    for key, note in before.items():
        mark = assignments.get(key)
        expected = written_marks(note)
        if mark is not None:
            finger, crossing = mark["finger"], mark["crossing"]
            if type(finger) is not int or not 1 <= finger <= 5:
                raise ValueError(f"invalid algorithm finger at {key!r}: {finger!r}")
            if mode == "beginner":
                if crossing is not None and crossing not in CROSSING_LABELS:
                    raise ValueError(f"invalid crossing at {key!r}: {crossing!r}")
                expected = [str(finger)], [CROSSING_LABELS[crossing]] if crossing else []
            else:
                expected = [str(finger)], expected[1]
        actual = written_marks(after[key])
        if expected != actual:
            raise ValueError(f"annotations differ at {key!r}: expected={expected!r}, actual={actual!r}")
        if _notation_shape(note, mark is not None) != _notation_shape(after[key], mark is not None):
            raise ValueError(f"musical event changed at {key!r}")
    if _notation_shape(source) != _notation_shape(output):
        raise ValueError("score structure or musical context changed")


def verify_writeback(source, output, plan, part, staff, voice, start, end, mode):
    """Keep the Issue #9 server adapter, whose range uses 1-based measure positions."""
    route = {"annotation_plan": plan, "part": part, "staff": staff, "voice": voice}
    _verify_annotations(source, output, [route], start, end, mode, lambda key: key[3])


def verify_manifest(source, output, manifest):
    """Verify all selected routes against one score using printed measure numbers."""
    routes = [manifest]
    if manifest.get("hand") == "both":
        hands = manifest.get("hands", {})
        if set(hands) != {"right", "left"}:
            raise ValueError("the dual-hand manifest must contain both hand routes")
        routes = list(hands.values())
    _verify_annotations(source, output, routes, manifest["start"], manifest["end"],
                        manifest["mode"], lambda key: int(key[4]))
