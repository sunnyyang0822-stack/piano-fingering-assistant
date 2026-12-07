"""Select a right-hand line and associate PianoPlayer notes with source XML elements."""

from dataclasses import dataclass, replace
from math import isclose
from pathlib import Path
from xml.etree import ElementTree as ET

from pianoplayer.core import generate_hands
from pianoplayer.models import AnnotateOptions, INote
from pianoplayer.musicxml_io import (
    ScoreInfo, _child, _children, _local_name, _set_note_fingering,
    noteseq_from_part, parse_musicxml,
)


@dataclass
class Line:
    score: ScoreInfo
    sequence: list[INote]
    target: list[INote]
    rests: list[tuple[float, float]]
    measures: list[int]
    voice: str


def _text(note: ET.Element, name: str, default: str) -> str:
    element = _child(note, name)
    return (element.text or "").strip() if element is not None else default


def load_line(source: Path, part: int, staff: int, voice: str | None,
              start: int, end: int, respect_hand_markings: bool = False) -> Line:
    if source.suffix.lower() not in {".xml", ".musicxml"}:
        raise ValueError("输入应为未压缩的 .xml 或 .musicxml")
    if part < 0 or staff < 1 or not 0 <= start <= end:
        raise ValueError("part 从 0 编号，staff 从 1 编号，且小节须满足 0 ≤ start ≤ end")
    score = parse_musicxml(str(source))
    root = score.tree.getroot()
    if _local_name(root.tag) != "score-partwise":
        raise ValueError("需使用 score-partwise MusicXML")
    parts = _children(root, "part")
    if part >= len(parts):
        raise ValueError(f"part {part} 不存在，输入包含 {len(parts)} 个 part")
    all_measures = _children(parts[part], "measure")
    labels = [m.get("number", "") for m in all_measures]
    if any(not label.isascii() or not label.isdecimal() for label in labels):
        raise ValueError("目标 part 的小节编号须为非负整数")
    numbers = list(map(int, labels))
    if numbers != sorted(set(numbers)):
        raise ValueError("目标 part 的小节编号须唯一并按升序排列")
    if start not in numbers or end not in numbers:
        raise ValueError(f"起止小节 {start}–{end} 必须存在于所选 part")

    on_staff = {
        note for measure in all_measures for note in _children(measure, "note")
        if int(_text(note, "staff", "1")) == staff
    }
    voices = {_text(note, "voice", "1") for note in on_staff}
    if voice is None:
        if len(voices) != 1:
            raise ValueError(f"staff {staff} 上的声部为 {sorted(voices)}，请指定 --voice")
        voice = next(iter(voices))
    selected = {note for note in on_staff if _text(note, "voice", "1") == voice}
    if respect_hand_markings:
        from .hand_routing import note_hands

        hands = note_hands(parts[part])
        selected = {note for note in selected if hands[note] == "右"}
    if not selected:
        raise ValueError(f"staff {staff} 上找不到 voice {voice}")

    parsed_part = score.parts[part]
    events = []
    mapped = set()
    previous_end = 0.0
    for event in sorted(parsed_part.events, key=lambda event: event.offset):
        matches = selected.intersection(event.notes)
        if not matches:
            continue
        note = event.notes[0]
        if event.kind == "chord" or len(event.notes) != 1 or _child(note, "chord") is not None:
            raise ValueError(f"第 {event.measure} 小节存在和弦，目标声部须为单声部")
        if event.duration <= 0 or (event.kind == "note" and not event.pitches):
            raise ValueError(f"第 {event.measure} 小节存在无法处理的音符或时值")
        if event.offset < previous_end and not isclose(event.offset, previous_end, rel_tol=0.0, abs_tol=1e-7):
            raise ValueError(f"第 {event.measure} 小节所选声部有时间重叠")
        previous_end = event.offset + event.duration
        mapped.add(note)
        # A visual tie may be present even when the corresponding sound tie is absent.
        ties = event.tie_types | {
            tied.get("type") for notations in _children(note, "notations")
            for tied in _children(notations, "tied")
        }
        events.append(replace(event, tie_types=ties, note_tie_types=[ties]))
    if mapped != selected:
        raise ValueError("所选声部含装饰音、重叠同音或无法一一映射的音符")

    sequence = noteseq_from_part(replace(parsed_part, events=events))
    target = [note for note in sequence if start <= note.measure <= end]
    if not target:
        raise ValueError(f"第 {start}–{end} 小节内的所选声部没有新起音")
    return Line(score, sequence, target,
                [(event.offset, event.offset + event.duration) for event in events
                 if event.kind == "rest"],
                [number for number in numbers if start <= number <= end], voice)


def original_fingers(line: Line, start: int, end: int) -> list[int]:
    options = AnnotateOptions(filename="", start_measure=start, n_measures=end - start + 1,
                              right_only=True, quiet=True, hand_size="M", depth=0)
    generate_hands(options, line.sequence, None)
    for note in line.target:
        if note.fingering not in (1, 2, 3, 4, 5):
            raise ValueError(f"PianoPlayer 在第 {note.measure} 小节返回缺失指法，MIDI 音高 {note.pitch}")
    return [int(note.fingering) for note in line.target]


def write_finger(note: INote, finger: int) -> ET.Element:
    element = note.note21.notes[0]
    notation = _child(element, "notations")
    original_fingers = [f for n in _children(element, "notations")
                        for t in _children(n, "technical") for f in _children(t, "fingering")]
    if len(original_fingers) == 1 and original_fingers[0].text == str(finger):
        return original_fingers[0]
    _set_note_fingering(element, finger, lyrics=False, anchored=False)
    written = _child(element, "notations")
    if written is not notation:
        for index, child in enumerate(element):
            if _local_name(child.tag) in {"lyric", "play", "listen"}:
                element.remove(written)
                element.insert(index, written)
                break
    return _child(_child(written, "technical"), "fingering")
