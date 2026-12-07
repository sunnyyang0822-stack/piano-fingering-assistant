"""Beginner fingering using PianoPlayer geometry, costs and transition constraints."""

from bisect import bisect_left
from dataclasses import dataclass, replace
from math import inf

from pianoplayer.hand import Hand
from pianoplayer.models import INote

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


def beginner_fingers(line: Line, original: list[int], rests: list[bool],
                     side: str = "right") -> list[int]:
    hand = Hand(line.target, side=side, size="M")
    # Mirror copies for the upstream costs, leaving the real pitches and XML mapping intact.
    geometry = [replace(note, x=-note.x) for note in line.target] if side == "left" else line.target
    # At depth two the upstream movement cost evaluates one adjacent transition.
    hand.depth = 2
    first_choices = (original[0],) if line.target[0].is_anchor else hand.fingers
    costs = {(finger, None): 0.12 * (finger != original[0]) for finger in first_choices}
    parents = []

    for index, (previous, current) in enumerate(zip(line.target, line.target[1:]), start=1):
        first_note, second_note = geometry[index - 1:index + 1]
        choices = (original[index],) if current.is_anchor else hand.fingers
        edges = {}
        for first, _ in costs:
            for second in choices:
                if (first, second) in edges:
                    continue
                if not rests[index] and hand.skip(first, second, first_note, second_note, hand.hf, side, 0):
                    continue
                move = transition(hand, previous, current, first, second, rests[index])
                cost = 0.25 * hand.ave_velocity([first, second], [first_note, second_note])
                cost += (0.35 if move.rest else 2.0) * move.shift
                cost += 0.6 * (move.crossing is not None)
                cost += 0.12 * (second != original[index])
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
                total = cost_so_far + cost + 4.0 * (move.shift and recent)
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


def _statistics(line: Line, fingers: list[int], rests: list[bool], side: str) -> list[dict]:
    hand = Hand(line.target, side=side, size="M")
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


def comparison(line: Line, original: list[int], selected: list[int], rests: list[bool],
               mode: str, side: str = "right") -> list[dict]:
    original_events = _statistics(line, original, rests, side)
    selected_events = original_events if mode == "original" else _statistics(line, selected, rests, side)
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
