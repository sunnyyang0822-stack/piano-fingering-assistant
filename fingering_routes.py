"""Find candidate hand routes and validate a shared range before generation."""

from dataclasses import dataclass

from fingering.hand_routing import note_hands
from fingering.verification import is_attack


HAND_LABELS = {"right": "右手", "left": "左手"}
SELECTIONS = {"right": ("right",), "left": ("left",), "both": ("right", "left")}
MODES = ("original", "beginner")


def matches_hand(hand, note_hand):
    return note_hand == HAND_LABELS[hand][0]


def lane_note_groups(measures):
    groups = {}
    for index, measure in enumerate(measures):
        for note in measure.findall("note"):
            key = (note.findtext("staff", "1"), note.findtext("voice", "1"))
            groups.setdefault(key, []).append((index, note))
    return groups


def candidate_routes(part, measures):
    routes = []
    for hand, label in HAND_LABELS.items():
        assignments = note_hands(part, single_staff_hand=label[0])
        for (staff, voice), notes in lane_note_groups(measures).items():
            activity = [0] * len(measures)
            for index, note in notes:
                if is_attack(note):
                    activity[index] |= 1 if matches_hand(hand, assignments[note]) else 2
                if note.find("chord") is not None or note.find("unpitched") is not None:
                    activity[index] |= 4
            if any(value & 1 for value in activity):
                routes.append({"hand": hand, "staff": staff, "voice": voice, "activity": activity})
    return routes


@dataclass(frozen=True)
class Route:
    hand: str
    part: int
    staff: str
    voice: str
    numbers: list[int]

    @property
    def label(self):
        return HAND_LABELS[self.hand]

    @property
    def lane(self):
        return self.part, self.staff, self.voice


def resolve_route(parts, raw, hand, start, end):
    label = HAND_LABELS[hand]
    if not isinstance(raw, dict):
        raise ValueError(f"请选择{label}谱表和声部。")
    part_index, staff, voice = raw.get("part"), str(raw.get("staff")), raw.get("voice")
    if type(part_index) is not int or not 0 <= part_index < len(parts):
        raise ValueError(f"请选择有效的{label}谱表。")
    if not staff.isascii() or not staff.isdigit() or int(staff) < 1:
        raise ValueError(f"请选择有效的{label}谱表。")
    part = parts[part_index]
    measures = part.findall("measure")
    if end > len(measures):
        raise ValueError(f"{label}谱表没有完整的所选小节。")
    try:
        numbers = [int(measure.get("number", "")) for measure in measures]
    except ValueError:
        raise ValueError("需要连续的数字小节编号，请换一张截图。") from None
    if numbers != list(range(numbers[0], numbers[0] + len(numbers))):
        raise ValueError("需要连续的数字小节编号，请换一张截图。")
    groups = lane_note_groups(measures)
    if voice is None:
        voices = [key[1] for key in groups if key[0] == staff]
        if len(voices) != 1:
            raise ValueError(f"请选择{label}的单一声部。")
        voice = voices[0]
    if not isinstance(voice, str) or (staff, voice) not in groups:
        raise ValueError(f"请选择有效的{label}声部。")
    notes = [note for index, note in groups[staff, voice] if start - 1 <= index < end]
    attacks = [note for note in notes if is_attack(note)]
    assignments = note_hands(part, single_staff_hand=label[0])
    if any(not matches_hand(hand, assignments[note]) for note in attacks):
        other = "左手" if hand == "right" else "右手"
        raise ValueError(f"选段含{other}或手别不明确的音符，请重新选择{label}片段。")
    if not attacks or any(note.find("chord") is not None or note.find("unpitched") is not None for note in notes):
        raise ValueError(f"{label}需要含起音的单声部选段。")
    return Route(hand, part_index, staff, voice, numbers[start - 1:end])
