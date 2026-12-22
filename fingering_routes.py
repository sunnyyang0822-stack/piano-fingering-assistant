"""Find candidate hand routes and validate a shared range before generation."""

from dataclasses import dataclass

from fingering.hand_routing import note_hands
from fingering.verification import is_attack


HAND_LABELS = {"right": "右手", "left": "左手"}
SELECTIONS = {"right": ("right",), "left": ("left",), "both": ("right", "left")}
MODES = ("original", "beginner")


def matches_hand(hand, note_hand):
    return note_hand == HAND_LABELS[hand][0]


def _compatible_hand(hand, note_hand, explicit_routes):
    return matches_hand(hand, note_hand) or (explicit_routes and note_hand is None)


def _unsupported_note(note, explicit_routes):
    if note.find("chord") is not None or note.find("unpitched") is not None:
        return True
    return explicit_routes and note.find("grace") is not None


def lane_note_groups(measures):
    groups = {}
    for index, measure in enumerate(measures):
        for note in measure.findall("note"):
            key = (note.findtext("staff", "1"), note.findtext("voice", "1"))
            groups.setdefault(key, []).append((index, note))
    return groups


def candidate_routes(part, measures, *, explicit_routes=False):
    """Report per-measure activity and explicit hand marks for each available lane."""
    groups = lane_note_groups(measures)
    explicit_assignments = note_hands(part, explicit_only=True) if explicit_routes else None
    routes = []
    for hand, label in HAND_LABELS.items():
        assignments = explicit_assignments if explicit_routes else note_hands(part, single_staff_hand=label[0])
        for (staff, voice), notes in groups.items():
            activity = [0] * len(measures)
            marked = [0] * len(measures)
            for index, note in notes:
                if is_attack(note):
                    assigned = assignments[note]
                    activity[index] |= 1 if _compatible_hand(hand, assigned, explicit_routes) else 2
                    if explicit_routes and matches_hand(hand, assigned):
                        marked[index] += 1
                if _unsupported_note(note, explicit_routes):
                    activity[index] |= 4
            if any(value & 1 for value in activity):
                route = {"hand": hand, "staff": staff, "voice": voice, "activity": activity}
                if explicit_routes:
                    route["marked"] = marked
                routes.append(route)
    return routes


def route_choices(parts, start, end):
    """Return the same eligible (part, staff, voice) lanes for display and generation."""
    section = slice(start - 1, end)
    choices = {hand: [] for hand in HAND_LABELS}
    marked = {hand: set() for hand in HAND_LABELS}
    for part in parts:
        if len(part["measures"]) < end:
            continue
        for route in part["routes"]:
            hand = route["hand"]
            lane = (part["index"], route["staff"], route["voice"])
            if any(route["marked"][section]):
                marked[hand].add(lane)
            activity = route["activity"][section]
            if any(value & 1 for value in activity) and not any(value & 6 for value in activity):
                choices[hand].append(lane)

    # A marked but unplayable line must not silently fall back to another staff.
    for hand, lanes in marked.items():
        if lanes:
            choices[hand] = [lane for lane in choices[hand] if lane in lanes]

    if sum(part["staffCount"] for part in parts) != 2:
        return choices
    upper, lower = (0, "1"), (0, "2") if len(parts) == 1 else (1, "1")
    clefs = [parts[index]["clefs"].get(staff) for index, staff in (upper, lower)]
    for hand, other, default in (("right", "left", upper), ("left", "right", lower)):
        if marked[hand]:
            continue
        occupied = {lane[:2] for lane in marked[other]}
        if len(occupied) == 1:
            # One explicit hand on a reversed piano layout also locates its partner.
            target = lower if upper in occupied else upper
        elif not occupied and clefs == ["G", "F"]:
            target = default
        else:
            continue
        choices[hand] = [lane for lane in choices[hand] if lane[:2] == target]
    return choices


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


def resolve_route(parts, raw, hand, start, end, *, explicit_routes=False):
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
    if not 1 <= start <= end <= len(measures):
        raise ValueError(f"{label}谱表没有完整的所选小节。")
    try:
        numbers = [int(measure.get("number", "")) for measure in measures]
    except ValueError:
        raise ValueError("需要连续的数字小节编号，请换一张截图。") from None
    if numbers != list(range(numbers[0], numbers[0] + len(numbers))):
        raise ValueError("需要连续的数字小节编号，请换一张截图。")
    groups = lane_note_groups(measures)
    if voice is None and not explicit_routes:
        voices = [key[1] for key in groups if key[0] == staff]
        if len(voices) != 1:
            raise ValueError(f"请选择{label}的单一声部。")
        voice = voices[0]
    if not isinstance(voice, str) or (staff, voice) not in groups:
        raise ValueError(f"请选择有效的{label}声部。")
    notes = [note for index, note in groups[staff, voice] if start - 1 <= index < end]
    attacks = [note for note in notes if is_attack(note)]
    assignments = note_hands(part, single_staff_hand=label[0], explicit_only=explicit_routes)
    if any(not _compatible_hand(hand, assignments[note], explicit_routes) for note in attacks):
        other = "左手" if hand == "right" else "右手"
        raise ValueError(f"选段含{other}或手别不明确的音符，请重新选择{label}片段。")
    if not attacks or any(_unsupported_note(note, explicit_routes) for note in notes):
        raise ValueError(f"{label}需要含起音的单声部选段。")
    return Route(hand, part_index, staff, voice, numbers[start - 1:end])
