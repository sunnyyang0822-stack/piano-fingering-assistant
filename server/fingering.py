"""Generate and verify range-limited piano fingering in MusicXML."""

from __future__ import annotations

from collections import Counter, defaultdict
from itertools import combinations
from pathlib import Path
from typing import TYPE_CHECKING
from xml.etree import ElementTree as ET

if TYPE_CHECKING:
    from pianoplayer.models import INote


class FingeringError(ValueError):
    """A score or fingering request the service could not complete."""


NoteLocation = tuple[int, int]
FINGERS = (1, 2, 3, 4, 5)


def _parse_score(path: Path) -> ET.ElementTree:
    parser = ET.XMLParser(target=ET.TreeBuilder(insert_comments=True, insert_pis=True))
    try:
        return ET.parse(path, parser=parser)
    except (ET.ParseError, OSError) as error:
        raise FingeringError("无法读取 MusicXML 乐谱。") from error


def _score_notes(root: ET.Element) -> tuple[list[ET.Element], dict[NoteLocation, ET.Element]]:
    parts = root.findall("{*}part")
    if root.tag.rsplit("}", 1)[-1] != "score-partwise" or len(parts) != 1:
        raise FingeringError("请使用一个钢琴声部的 MusicXML 乐谱。")
    measures = parts[0].findall("{*}measure")
    notes = {
        (measure_index, note_index): note
        for measure_index, measure in enumerate(measures)
        for note_index, note in enumerate(measure.findall("{*}note"))
    }
    return measures, notes


def _staff(note: ET.Element) -> int:
    return int(note.findtext("{*}staff", "1") or "1")


def _attack(note: ET.Element) -> bool:
    if (note.find("{*}pitch") is None or note.find("{*}grace") is not None
            or int(note.findtext("{*}duration", "0") or "0") <= 0):
        return False
    ties = note.findall("{*}tie") + note.findall("{*}notations/{*}tied")
    return all(tie.get("type") not in {"stop", "continue"} for tie in ties)


def _fingerings(note: ET.Element) -> list[ET.Element]:
    return note.findall("{*}notations/{*}technical/{*}fingering")


def _pianoplayer_notes(input_path: Path) -> dict[NoteLocation, INote]:
    try:
        from pianoplayer.musicxml_io import noteseq_from_part, parse_musicxml
    except ImportError as error:
        raise FingeringError("生成服务缺少 PianoPlayer，请按项目说明安装固定版本。") from error

    try:
        score = parse_musicxml(str(input_path))
        _, source_notes = _score_notes(score.tree.getroot())
        locations = {note: location for location, note in source_notes.items()}
        next_note_in_event = Counter()
        event_attacks = {}
        result = {}
        for note in noteseq_from_part(score.parts[0], chord_note_stagger_s=0.05):
            event = note.note21
            event_key = id(event)
            if event_key not in event_attacks:
                # Match the upstream sequence to the original note element, including
                # chord members with identical pitches and the skip rules of its reader.
                event_attacks[event_key] = [
                    source for source, ties in zip(event.notes, event.note_tie_types)
                    if source.find("{*}pitch") is not None and not ties.intersection({"stop", "continue"})
                ]
            location = locations[event_attacks[event_key][next_note_in_event[event_key]]]
            next_note_in_event[event_key] += 1
            note.measure = location[0] + 1
            result[location] = note
        return result
    except (ET.ParseError, OSError, IndexError, KeyError, ArithmeticError, TypeError, ValueError) as error:
        if isinstance(error, FingeringError):
            raise
        raise FingeringError("乐谱含无法匹配的音符，请检查识谱结果。") from error


def _original_fingers(
    notes: list[tuple[NoteLocation, INote]], side: str, start: int, count: int
) -> dict[NoteLocation, int]:
    from pianoplayer.hand import Hand

    hand = Hand([note for _, note in notes], side=side, size="M")
    hand.verbose = False
    hand.generate(start_measure=start + 1, nmeasures=count)
    return {location: int(note.fingering) for location, note in notes if start <= location[0] < start + count}


def _beginner_fingers(notes: list[tuple[NoteLocation, INote]], side: str) -> dict[NoteLocation, int]:
    # Chords and separately encoded voices with the same onset share one hand shape.
    onsets = defaultdict(list)
    direction = 1 if side == "right" else -1
    for location, note in notes:
        onsets[round(note.note21.offset, 6)].append((location, note))

    # Each entry stores (total cost, previous hand shape) for one onset.
    layers = []
    for time, group in sorted(onsets.items()):
        group.sort(key=lambda pair: (direction * pair[1].pitch, pair[0]))
        pitches = sorted({direction * note.pitch for _, note in group})
        pitch_slots = [pitches.index(direction * note.pitch) for _, note in group]
        layer = {}
        for shape in combinations(FINGERS, len(pitches)):
            fingers = tuple(shape[slot] for slot in pitch_slots)
            if any(note.is_anchor and note.fingering != finger for (_, note), finger in zip(group, fingers)):
                continue
            cost = sum((1.5 if note.isBlack and finger == 1 else 0) + 0.05 * abs(finger - 3)
                       for (_, note), finger in zip(group, fingers))
            cost += 0.5 * sum(
                abs((higher - lower) - 2 * (outer - inner))
                for lower, higher, inner, outer in zip(pitches, pitches[1:], shape, shape[1:])
            )
            if layers:
                previous_time, previous_pitches, _, previous_layer = layers[-1]
                cost, predecessor = min(
                    (cost + previous_cost + _beginner_transition(
                        previous_pitches[-1], previous_shape[-1], pitches[-1], shape[-1],
                        time - previous_time,
                    ), previous_shape)
                    for previous_shape, (previous_cost, _) in previous_layer.items()
                )
            else:
                predecessor = ()
            layer[shape] = (cost, predecessor)
        if not layer:
            raise FingeringError("此选段有超出单手范围的和弦，或已有指法与谱面冲突。")
        layers.append((time, pitches, list(zip((location for location, _ in group), pitch_slots)), layer))

    if not layers:
        return {}
    shape = min(layers[-1][3], key=lambda candidate: (layers[-1][3][candidate][0], candidate))
    result = {}
    for _, _, locations, layer in reversed(layers):
        result.update((location, shape[slot]) for location, slot in locations)
        shape = layer[shape][1]
    return result


def _beginner_transition(previous_pitch: int, previous_finger: int, pitch: int, finger: int, gap: float) -> float:
    pitch_step = pitch - previous_pitch
    finger_step = finger - previous_finger
    if not pitch_step:
        return 0.0 if not finger_step else 3.0
    if gap >= 3 or abs(pitch_step) >= 8:
        return 0.25 * abs(finger - 3)
    if pitch_step * finger_step > 0:
        return 0.6 * abs(abs(pitch_step) / 2 - abs(finger_step))
    if pitch_step * finger_step < 0 and min(finger, previous_finger) == 1:
        return 1.8
    return 5.0 + abs(pitch_step) * 0.3


def _tag_like(element: ET.Element, name: str) -> str:
    return element.tag.rpartition("}")[0] + "}" + name if element.tag.startswith("{") else name


def _insert_finger(note: ET.Element, value: int) -> tuple[bool, bool]:
    notations = note.find("{*}notations")
    created_notations = notations is None
    if created_notations:
        notations = ET.Element(_tag_like(note, "notations"))
        # MusicXML places notations before lyric, play and listen.
        trailing_tags = {_tag_like(note, name) for name in ("lyric", "play", "listen")}
        insertion_point = next((index for index, child in enumerate(note) if child.tag in trailing_tags), len(note))
        note.insert(insertion_point, notations)
    technical = notations.find("{*}technical")
    created_technical = technical is None
    if created_technical:
        technical = ET.SubElement(notations, _tag_like(notations, "technical"))
    ET.SubElement(technical, _tag_like(technical, "fingering")).text = str(value)
    return created_notations, created_technical


def _write_verified(
    tree: ET.ElementTree,
    before: bytes,
    targets: dict[NoteLocation, int],
    notes: dict[NoteLocation, ET.Element],
    output_path: Path,
) -> None:
    additions = {location: _insert_finger(notes[location], value) for location, value in targets.items()}
    payload = ET.tostring(tree.getroot(), encoding="utf-8", xml_declaration=True)
    parser = ET.XMLParser(target=ET.TreeBuilder(insert_comments=True, insert_pis=True))
    saved = ET.fromstring(payload, parser=parser)
    _, saved_notes = _score_notes(saved)
    for location, (created_notations, created_technical) in additions.items():
        note = saved_notes[location]
        notations = note.find("{*}notations")
        technical = notations.find("{*}technical") if notations is not None else None
        fingers = _fingerings(note)
        if technical is None or len(fingers) != 1 or fingers[0].text != str(targets[location]):
            raise FingeringError("指法写回核对未通过。")
        technical.remove(fingers[0])
        if created_technical:
            notations.remove(technical)
        if created_notations:
            note.remove(notations)
    if ET.tostring(saved, encoding="utf-8") != before:
        raise FingeringError("指法写回核对未通过，谱面其余内容发生变化。")
    output_path.write_bytes(payload)


def annotate(
    input_path: Path, output_path: Path, start: int, end: int, hand: str, version: str
) -> set[int]:
    """Write a full score and return zero-based measures with new verified fingerings."""
    if hand not in {"left", "right", "both"} or version not in {"original", "beginner"}:
        raise FingeringError("请选择有效的手别和指法版本。")

    tree = _parse_score(input_path)
    root = tree.getroot()
    measures, notes = _score_notes(root)
    count = end - start + 1
    if not (0 <= start <= end < len(measures) and 4 <= count <= 8):
        raise FingeringError("请选择 4–8 个有效小节。")

    try:
        staff_count = max(
            max((int(node.text or "1") for node in root.findall(".//{*}attributes/{*}staves")), default=1),
            max((_staff(note) for note in notes.values()), default=1),
        )
        if staff_count not in {1, 2} or (hand == "both" and staff_count != 2):
            raise FingeringError("双手指法需要上下两条钢琴谱表。" if hand == "both" else "仅支持一条或两条钢琴谱表。")
        sides = ("right", "left") if hand == "both" else (hand,)
        generated = {}
        sequence = None
        for side in sides:
            staff = 2 if side == "left" and staff_count == 2 else 1
            targets = {
                location for location, note in notes.items()
                if start <= location[0] <= end and _staff(note) == staff and _attack(note) and not _fingerings(note)
            }
            if not targets:
                continue
            # The original version uses the complete score for lookahead.
            if sequence is None:
                sequence = _pianoplayer_notes(input_path)
            side_notes = [(location, entry) for location, entry in sequence.items()
                          if _staff(notes[location]) == staff and _attack(notes[location])]
            targets.difference_update(location for location, entry in side_notes if entry.is_anchor)
            if not targets:
                continue
            if version == "original":
                assigned = _original_fingers(side_notes, side, start, count)
            else:
                assigned = _beginner_fingers([(location, note) for location, note in side_notes
                                               if start <= location[0] <= end], side)
            if any(assigned.get(location) not in FINGERS for location in targets):
                raise FingeringError("部分目标音符无法取得有效指法，请调整选段。")
            generated.update((location, assigned[location]) for location in sorted(targets))
    except (ArithmeticError, TypeError, ValueError) as error:
        if isinstance(error, FingeringError):
            raise
        raise FingeringError("乐谱含无法处理的音符，请检查识谱结果。") from error

    if not generated:
        raise FingeringError("此选段没有需要新增指法的音符，请调整选段或手别。")
    _write_verified(tree, ET.tostring(root, encoding="utf-8"), generated, notes, output_path)
    return {measure for measure, _ in generated}
