"""Beginner fingering using PianoPlayer geometry, costs and transition constraints."""

from bisect import bisect_left
from dataclasses import dataclass, replace
from math import inf
from typing import NamedTuple

from pianoplayer.hand import Hand
from pianoplayer.models import INote

from .hand_profiles import validate_hand_size
from .score import Line

# Onsets, rests and the threshold below are measured in quarter notes.
RAPID_INTERVAL = 1.0
MIN_REST = 0.25
SHIFT_DISTANCE = 2 * 16.5 / 7
EPSILON = 1e-7


@dataclass(frozen=True)
class Transition:
    shift: bool
    rest: bool
    crossing: str | None


def rest_opportunities(line: Line) -> list[bool]:
    rests = [(start, end) for start, end in line.rests if end - start >= MIN_REST - EPSILON]
    starts = [start for start, _ in rests]
    opportunities = [False]
    for previous, current in zip(line.target, line.target[1:]):
        release = line.release_times.get(id(previous.note21), previous.time + previous.duration)
        index = bisect_left(starts, release - EPSILON)
        opportunities.append(index < len(rests) and rests[index][1] <= current.time + EPSILON)
    return opportunities


def transition(hand: Hand, previous: INote, current: INote,
               first: int, second: int, rest: bool) -> Transition:
    # The left-hand solver sees decreasing keyboard positions as increasing positions.
    direction = -1 if hand.LR == "left" else 1
    pitch_motion = direction * (current.pitch - previous.pitch)
    displacement = abs(direction * (current.x - previous.x) - (hand.frest[second] - hand.frest[first]))
    crossing = None
    if not rest:
        if first > 1 and second == 1 and pitch_motion > 0:
            crossing = "thumb_under"
        elif first == 1 and second > 1 and pitch_motion < 0:
            crossing = "finger_over_thumb"
    return Transition(displacement >= SHIFT_DISTANCE - EPSILON or crossing is not None,
                      rest, crossing)


@dataclass(frozen=True)
class Weights:
    shift: float = 2.0
    rest: float = 0.35
    rapid: float = 4.0
    crossing: float = 0.6


STRATEGIES = {
    "recommended": (),
    "fewer_shifts": (Weights(4, 1, 6), Weights(8, 3, 10)),
    "fewer_crossings": (Weights(crossing=3), Weights(crossing=8)),
}


class Quality(NamedTuple):
    shifts: int
    rapid: int
    crossings: int
    resting: int
    total: float
    peak: float


def _position_preferences(notes, rests, side, *, open_start=False, open_end=False):
    """按真实休止分句。只在五个相邻白键能唯一确定手位时给出软偏好。"""
    preferred = [None] * len(notes)
    start = 0
    for end in range(1, len(notes) + 1):
        if end < len(notes) and not rests[end]:
            continue
        if (start == 0 and open_start) or (end == len(notes) and open_end):
            start = end
            continue
        phrase = notes[start:end]
        if 3 <= len(phrase) <= 8 and not any(n.isBlack for n in phrase):
            # 按白键序号计算，跨越半音和八度时仍是一键一指。
            keys = [7 * (n.pitch // 12) + (0, 2, 4, 5, 7, 9, 11).index(n.pitch % 12)
                    for n in phrase]
            low, high = min(keys), max(keys)
            if high - low == 4:
                fingers = [1 + (k - low if side == "right" else high - k) for k in keys]
                if all(not n.is_anchor or n.fingering == f for n, f in zip(phrase, fingers)):
                    preferred[start:end] = fingers
        start = end
    return preferred


def _selected_positions(line, rests, side):
    # 选段可能截在连续乐句中。相邻起音若未被休止隔开，边界句保留原搜索。
    def connected(i):
        pair = line.sequence[i - 1:i + 1]
        return not rest_opportunities(replace(line, target=pair))[1]

    start = next(i for i, n in enumerate(line.sequence) if n is line.target[0])
    end = start + len(line.target)
    return _position_preferences(line.target, rests, side,
                                 open_start=start > 0 and connected(start),
                                 open_end=end < len(line.sequence) and connected(end))


def _solve(line, original, rests, hand, geometry, weights, preferred):
    def preference_cost(index, finger):
        return 1.0 if preferred[index] is not None and preferred[index] != finger else 0.0

    side = hand.LR
    first_choices = (line.target[0].fingering,) if line.target[0].is_anchor else hand.fingers
    costs = {(finger, None): 0.12 * (finger != original[0]) + preference_cost(0, finger)
             for finger in first_choices}
    parents = []

    for index, (previous, current) in enumerate(zip(line.target, line.target[1:]), start=1):
        first_note, second_note = geometry[index - 1:index + 1]
        choices = (current.fingering,) if current.is_anchor else hand.fingers
        edges = {}
        for first, _ in costs:
            for second in choices:
                if (first, second) in edges:
                    continue
                if not rests[index] and hand.skip(first, second, first_note, second_note, hand.hf, side, 0):
                    continue
                move = transition(hand, previous, current, first, second, rests[index])
                cost = 0.25 * hand.ave_velocity([first, second], [first_note, second_note])
                cost += (weights.rest if move.rest else weights.shift) * move.shift
                cost += weights.crossing * (move.crossing is not None)
                cost += 0.12 * (second != original[index])
                cost += preference_cost(index, second)
                edges[first, second] = (move, cost)

        next_costs = {}
        step_parents = {}
        for state, cost_so_far in costs.items():
            first, last_shift = state
            recent = last_shift is not None and (
                current.time - line.target[last_shift].time <= RAPID_INTERVAL + EPSILON
            )
            for second in choices:
                edge = edges.get((first, second))
                if edge is None:
                    continue
                move, cost = edge
                next_shift = index if move.shift else (last_shift if recent else None)
                next_state = (second, next_shift)
                total = cost_so_far + cost + weights.rapid * (move.shift and recent)
                if total < next_costs.get(next_state, inf):
                    next_costs[next_state] = total
                    step_parents[next_state] = state
        if not next_costs:
            raise ValueError(f"第 {current.measure} 小节找不到满足指法锚点和上游转指约束的路径")
        costs = next_costs
        parents.append(step_parents)

    best = min(costs, key=costs.get)
    fingers = [best[0]]
    for step in reversed(parents):
        best = step[best]
        fingers.append(best[0])
    return fingers[::-1]


def _statistics(line: Line, fingers: list[int], rests: list[bool], side: str,
                hand_size: str = "M") -> list[dict]:
    hand = Hand(line.target, side=side, size=validate_hand_size(hand_size))
    events = [{"shift": False, "rapid_shift": False, "shift_during_rest": False, "crossing": None}]
    last_shift = -inf
    for index, (previous, current) in enumerate(zip(line.target, line.target[1:]), start=1):
        move = transition(hand, previous, current, fingers[index - 1], fingers[index], rests[index])
        events.append({
            "shift": move.shift,
            "rapid_shift": move.shift and current.time - last_shift <= RAPID_INTERVAL + EPSILON,
            "shift_during_rest": move.shift and move.rest,
            "crossing": move.crossing,
        })
        if move.shift:
            last_shift = current.time
    return events


def _movement(hand, geometry, fingers):
    speeds = [hand.ave_velocity(fingers[i:i + 2], geometry[i:i + 2])
              for i in range(len(geometry) - 1)]
    return sum(speeds), max(speeds, default=0)


def beginner_fingers(line: Line, original: list[int], rests: list[bool],
                     side: str = "right", hand_size: str = "M",
                     strategy: str = "recommended") -> list[int]:
    return choose_fingers(line, original, rests, side, hand_size, strategy)[0]


def choose_fingers(line: Line, original: list[int], rests: list[bool], side: str,
                   hand_size: str, strategy: str) -> tuple[list[int], str]:
    """返回指法和本手实际采用的策略，未改善时沿用推荐方案。"""
    if strategy not in STRATEGIES:
        raise ValueError("无效的初学者策略")
    hand = Hand(line.target, side=side, size=validate_hand_size(hand_size))
    # 只镜像运动计算用的坐标，保留真实音高和 XML 映射。
    geometry = [replace(n, x=-n.x) for n in line.target] if side == "left" else line.target
    hand.depth = 2  # 每次仅计算相邻两音的运动代价。
    preferred = _selected_positions(line, rests, side)
    baseline = _solve(line, original, rests, hand, geometry, Weights(), preferred)
    if strategy == "recommended":
        return baseline, strategy

    def quality(fingers):
        events = _statistics(line, fingers, rests, side, hand_size)
        shifts, rapid, crossings, resting = (
            sum(bool(event[key]) for event in events)
            for key in ("shift", "rapid_shift", "crossing", "shift_during_rest")
        )
        total, peak = _movement(hand, geometry, fingers)
        return Quality(shifts, rapid, crossings, resting, total, peak)

    base = quality(baseline)
    if base.shifts == 0 or (strategy == "fewer_crossings" and base.crossings == 0):
        return baseline, "recommended"
    best, best_key = baseline, None
    for weights in STRATEGIES[strategy]:
        candidate = _solve(line, original, rests, hand, geometry, weights, preferred)
        shifts, rapid, crossings, resting, total, peak = quality(candidate)
        # 限制整段与最难单步的运动代价，避免以局部过大跳跃换取计数下降。
        if (rapid > base.rapid or total > base.total * 1.15 + EPSILON
                or peak > base.peak * 1.15 + EPSILON):
            continue
        if strategy == "fewer_shifts":
            if shifts >= base.shifts:
                continue
            key = shifts, rapid, -resting, crossings, total
        else:
            if crossings >= base.crossings or shifts > base.shifts + 1:
                continue
            key = crossings, rapid, shifts, -resting, total
        if best_key is None or key < best_key:
            best, best_key = candidate, key
    return best, strategy if best_key is not None else "recommended"


def comparison(line: Line, original: list[int], selected: list[int], rests: list[bool],
               mode: str, side: str = "right", hand_size: str = "M") -> list[dict]:
    original_events = _statistics(line, original, rests, side, hand_size)
    selected_events = original_events if mode == "original" else _statistics(line, selected, rests, side, hand_size)
    measures = {number: [] for number in line.measures}
    for index, note in enumerate(line.target):
        rows = measures[note.measure]
        rows.append({
            "attack": len(rows) + 1,
            "pitch": f"{note.name}{note.octave}",
            "midi": note.pitch,
            "onset_quarters": round(note.time, 8),
            "duration_quarters": round(note.duration, 8),
            "rest_before": rests[index],
            "original": {"finger": original[index], **original_events[index]},
            mode: {"finger": selected[index], **selected_events[index]},
        })
    return [
        {
            "measure": measure,
            "notes": notes,
            "counts": {
                key: {
                    field: sum(bool(row[key][field]) for row in notes)
                    for field in ("shift", "rapid_shift", "shift_during_rest", "crossing")
                }
                for key in dict.fromkeys(("original", mode))
            },
        }
        for measure, notes in measures.items()
    ]
