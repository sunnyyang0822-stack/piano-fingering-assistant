"""Exercise explicit hand routing without inferring hand from staff order."""

from pathlib import Path
import unittest
from xml.etree import ElementTree as ET

from fingering_routes import candidate_routes, resolve_route

from .score import load_score, original_fingers, select_line
from .verification import is_attack


SOURCE = Path(__file__).resolve().parents[1] / "baseline/issue10/dual-staff-input.musicxml"


def staff_hand(measure, staff, hand):
    direction = ET.Element("direction")
    ET.SubElement(ET.SubElement(direction, "direction-type"), "words").text = hand
    ET.SubElement(direction, "staff").text = staff
    first_note = next(index for index, event in enumerate(measure) if event.tag == "note")
    measure.insert(first_note, direction)


class ExplicitRouteTest(unittest.TestCase):
    def setUp(self):
        self.score = load_score(SOURCE)
        self.part = self.score.tree.getroot().find("part")
        self.measures = self.part.findall("measure")

    def routes(self, explicit_routes=True):
        return {
            (route["hand"], route["staff"]): route
            for route in candidate_routes(self.part, self.measures, explicit_routes=explicit_routes)
        }

    def test_unmarked_candidates_before_layout_filtering(self):
        routes = self.routes()
        self.assertEqual(set(routes), {("right", "1"), ("right", "2"), ("left", "1"), ("left", "2")})
        self.assertTrue(all(not any(route["marked"]) for route in routes.values()))
        legacy = self.routes(explicit_routes=False)
        self.assertEqual(set(legacy), {("right", "1"), ("left", "2")})
        self.assertTrue(all("marked" not in route for route in legacy.values()))

        with self.assertRaises(ValueError):
            resolve_route([self.part], {"part": 0, "staff": "2"}, "right", 2, 7, explicit_routes=True)
        route = resolve_route([self.part], {"part": 0, "staff": "2", "voice": "2"}, "right", 2, 7,
                              explicit_routes=True)
        self.assertEqual(route.lane, (0, "2", "2"))
        self.assertEqual(route.numbers, list(range(2, 8)))

    def test_marks_override_staff_order_and_conflicting_attacks_are_rejected(self):
        staff_hand(self.measures[1], "2", "R.H.")
        attack = next(note for note in self.measures[2].findall("note") if
                      note.findtext("staff") == "2" and is_attack(note))
        ET.SubElement(ET.SubElement(ET.SubElement(attack, "notations"), "technical"),
                      "other-technical").text = "L.H."

        routes = self.routes()
        right, left = routes["right", "2"], routes["left", "2"]
        self.assertEqual(right["marked"][0], 0)
        self.assertGreater(right["marked"][1], 0)
        self.assertEqual(right["activity"][2], 3)
        self.assertEqual(left["marked"][2], 1)
        self.assertEqual(left["activity"][2], 3)
        raw = {"part": 0, "staff": "2", "voice": "2"}
        with self.assertRaises(ValueError):
            resolve_route([self.part], raw, "right", 2, 7, explicit_routes=True)
        with self.assertRaises(ValueError):
            select_line(self.score, 0, 2, "2", 2, 7, respect_hand_markings=True, explicit_route=True)

    def test_explicit_route_preserves_unmarked_algorithm_context(self):
        staff_hand(self.measures[7], "2", "L.H.")
        line = select_line(self.score, 0, 2, "2", 2, 7, respect_hand_markings=True, explicit_route=True)
        self.assertEqual(len(line.target), 29)
        self.assertTrue(any(note.measure == 1 for note in line.sequence))
        self.assertFalse(any(note.measure >= 8 for note in line.sequence))
        self.assertTrue(all(finger in range(1, 6) for finger in original_fingers(line, 2, 7)))


if __name__ == "__main__":
    unittest.main()
