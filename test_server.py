"""Regression tests for the generation boundary, including corrupt writer output."""

import contextlib
import io
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from xml.etree import ElementTree as ET

import server
from fingering.verification import note_positions


FIXTURE = Path(__file__).parent / "omr/fixtures/recognized.musicxml"
REQUEST = {"part": 0, "staff": 1, "start": 2, "end": 5, "mode": "original"}
FINGER = "notations/technical/fingering"


class GenerationVerificationTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = FIXTURE.read_bytes()

    def generate(self, **changes):
        with TemporaryDirectory() as directory:
            return server.generate(sys.executable, self.source, {**REQUEST, **changes}, Path(directory))

    def reject_mutation(self, mutate, expected_position):
        run = server.run

        def corrupt(executable, arguments, message):
            run(executable, arguments, message)
            destination = Path(arguments[arguments.index("--output") + 1])
            output = ET.parse(destination)
            mutate(output.getroot())
            output.write(destination, encoding="utf-8")

        log = io.StringIO()
        with patch.object(server, "run", side_effect=corrupt), contextlib.redirect_stdout(log):
            with self.assertRaisesRegex(server.WorkflowError, "^指法核对未通过，请重试。$"):
                self.generate()
        self.assertIn(expected_position, log.getvalue())

    def test_normal_output_and_repeated_attacks(self):
        for mode in ("original", "beginner"):
            with self.subTest(mode=mode):
                notes = note_positions(ET.fromstring(self.generate(mode=mode)))
                first = notes[(0, "1", "1", 2, "2", "0", 1)]
                second = notes[(0, "1", "1", 2, "2", "1", 1)]
                self.assertEqual([first.findtext(FINGER), second.findtext(FINGER)], ["2", "2"])
                self.assertEqual(sum(note.find(FINGER) is not None for note in notes.values()), 12)

    def test_swapped_valid_fingers(self):
        def swap(output):
            notes = note_positions(output)
            first = notes[(0, "1", "1", 2, "2", "0", 1)].find(FINGER)
            later = notes[(0, "1", "1", 2, "2", "3", 1)].find(FINGER)
            self.assertNotEqual(first.text, later.text)
            first.text, later.text = later.text, first.text
        self.reject_mutation(swap, "(0, '1', '1', 2, '2', '0', 1)")

    def test_finger_added_to_wrong_staff(self):
        def wrong_staff(output):
            note = note_positions(output)[(0, "2", "5", 2, "2", "0", 1)]
            add_finger(note)
        self.reject_mutation(wrong_staff, "(0, '2', '5', 2, '2', '0', 1)")

    def test_finger_added_to_rest(self):
        def rest(output):
            note = note_positions(output)[(0, "1", "1", 2, "2", "2", 1)]
            self.assertIsNotNone(note.find("rest"))
            add_finger(note)
        self.reject_mutation(rest, "(0, '1', '1', 2, '2', '2', 1)")

    def test_finger_added_to_tie_continuation(self):
        def continuation(output):
            note = note_positions(output)[(0, "1", "1", 4, "4", "0", 1)]
            self.assertTrue(any(tie.get("type") == "stop" for tie in note.findall("tie")))
            add_finger(note)
        self.reject_mutation(continuation, "(0, '1', '1', 4, '4', '0', 1)")

    def test_lower_grand_staff_never_reaches_right_hand_algorithm(self):
        self.assertEqual(server.score_parts(ET.fromstring(self.source))[0]["staffs"], {"1": ["1"]})
        with patch.object(server, "run") as run:
            with self.assertRaisesRegex(server.WorkflowError, "选段含左手"):
                self.generate(staff=2, start=1, end=4)
        run.assert_not_called()

    def test_explicit_right_hand_on_lower_staff(self):
        source = ET.fromstring(self.source)
        first = source.find("part/measure")
        mark_hand(first, 2, "m.d.")
        self.source = ET.tostring(source, encoding="utf-8")
        self.assertEqual(server.score_parts(source)[0]["staffs"], {"1": ["1"], "2": ["5"]})
        output = ET.fromstring(self.generate(staff=2, start=1, end=4))
        marked = [note for note in output.findall("part/measure/note") if note.find(FINGER) is not None]
        self.assertEqual([note.findtext("staff") for note in marked], ["2"] * 4)

    def test_explicit_left_hand_and_mid_measure_switch(self):
        source = ET.fromstring(self.source)
        measure = source.find("part/measure[@number='2']")
        divisions = int(source.findtext("part/measure/attributes/divisions"))
        mark_hand(measure, 1, "L.H.", offset=divisions)
        mark_hand(measure, 1, "R.H.", offset=3 * divisions)
        self.source = ET.tostring(source, encoding="utf-8")
        part = server.score_parts(source)[0]
        self.assertEqual(part["measures"][1]["attack_staffs"], ["1"])
        self.assertIn("1", part["measures"][1]["other_staffs"])
        with patch.object(server, "run") as run:
            with self.assertRaisesRegex(server.WorkflowError, "选段含左手"):
                self.generate()
        run.assert_not_called()


def add_finger(note):
    notation = note.find("notations")
    if notation is None:
        notation = ET.SubElement(note, "notations")
    ET.SubElement(ET.SubElement(notation, "technical"), "fingering").text = "2"


def mark_hand(measure, staff, term, offset=0):
    direction = ET.Element("direction")
    ET.SubElement(ET.SubElement(direction, "direction-type"), "words").text = term
    if offset:
        ET.SubElement(direction, "offset").text = str(offset)
    ET.SubElement(direction, "staff").text = str(staff)
    insertion = next(index for index, event in enumerate(measure) if event.tag == "note")
    measure.insert(insertion, direction)
