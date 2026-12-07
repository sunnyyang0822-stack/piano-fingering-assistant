"""Determine the playing hand from staff order and explicit MusicXML text."""

import re

from .verification import timed_events


HAND_TERMS = {
    "右": {"rh", "righthand", "rechtehand", "md", "manodestra", "maindroite",
          "cd", "colladestra", "右手"},
    "左": {"lh", "lefthand", "linkehand", "ms", "manosinistra", "mg", "maingauche",
          "cs", "collasinistra", "左手"},
}


def explicit_hand(elements):
    hands = set()
    for element in elements:
        term = re.sub(r"[\s.．()（）-]+", "", "".join(element.itertext()).casefold())
        term = re.sub(r"(?:sopra|sotto|above|below)$", "", term)
        hands.update(hand for hand, names in HAND_TERMS.items() if term in names)
    if len(hands) > 1:
        return "不明确"
    return next(iter(hands), None)


def note_hands(part):
    events = list(timed_events(part))
    staves = {event.findtext("staff", "1") for _, _, _, event in events if event.tag == "note"}
    split_staffs = len(staves) > 1 or any(
        element.text and int(element.text) > 1 for element in part.findall("measure/attributes/staves")
    )
    directions = {}
    result = {}
    ordered = sorted(events, key=lambda item: (item[0], item[2], item[3].tag != "direction"))
    for index, _, onset, event in ordered:
        staff = event.findtext("staff", "1")
        voice = event.findtext("voice")
        if event.tag == "direction":
            hand = explicit_hand(event.findall("direction-type/words"))
            if hand:
                previous = directions.get((staff, voice))
                if previous and previous[:2] == (index, onset) and previous[2] != hand:
                    hand = "不明确"
                directions[staff, voice] = (index, onset, hand)
            continue
        local = explicit_hand(event.findall("notations/technical/other-technical"))
        candidates = [directions[key] for key in ((staff, voice or "1"), (staff, None)) if key in directions]
        prevailing = max(candidates, key=lambda change: change[:2])[2] if candidates else None
        default = "左" if split_staffs and staff != "1" else "右"
        result[event] = local or prevailing or default
    return result
