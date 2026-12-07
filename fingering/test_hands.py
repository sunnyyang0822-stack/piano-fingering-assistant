"""Issue #10 coverage across hand routing, annotations and failure atomicity."""

import contextlib
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from xml.etree import ElementTree as ET

from . import __main__, score
from .test_fingering import run_cli
from .verification import is_attack, note_positions, verify_manifest, written_marks


SOURCE = Path(__file__).resolve().parents[1] / "baseline/issue10/dual-staff-input.musicxml"
ROUTES = {
    "right": ("--part", "0", "--staff", "1", "--voice", "1"),
    "left": ("--part", "0", "--staff", "2", "--voice", "2"),
    "both": ("--right-part", "0", "--right-staff", "1", "--right-voice", "1",
             "--left-part", "0", "--left-staff", "2", "--left-voice", "2"),
}


def arguments(hand, mode, output, source=SOURCE, start="2", end="7"):
    return (str(source), "--start", start, "--end", end, "--hand", hand,
            *ROUTES[hand], "--mode", mode, "--output", str(output))


class HandTest(unittest.TestCase):
    def test_three_hand_modes_and_scope(self):
        before = ET.parse(SOURCE).getroot()
        with TemporaryDirectory() as folder:
            folder = Path(folder)
            for mode in ("original", "beginner"):
                results = {}
                for hand in ROUTES:
                    output = folder / f"{hand}.musicxml"
                    plan = folder / f"{hand}.json"
                    result = run_cli(*arguments(hand, mode, output), "--annotation-plan", plan)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertEqual(json.loads(result.stdout)["notes"], 58 if hand == "both" else 29)
                    results[hand] = ET.parse(output).getroot()
                    manifest = json.loads(plan.read_text(encoding="utf-8"))
                    verify_manifest(before, results[hand], manifest)
                both = note_positions(results["both"])
                singles = {staff: note_positions(results[hand]) for staff, hand in
                           (("1", "right"), ("2", "left"))}
                for key, note in both.items():
                    self.assertEqual(written_marks(note), written_marks(singles[key[1]][key]))
                    other = "2" if key[1] == "1" else "1"
                    self.assertEqual(written_marks(singles[other][key]), ([], []))
                    active = 2 <= int(key[4]) <= 7 and is_attack(note)
                    self.assertEqual(len(written_marks(note)[0]), int(active))
                if mode == "beginner":
                    self.check_crossings(manifest)

                self.check_corruptions(before, results["both"], manifest)

    def check_crossings(self, manifest):
        notes = note_positions(ET.parse(SOURCE).getroot())
        found = {}
        for hand, route in manifest["hands"].items():
            previous_pitch = None
            for row in route["annotation_plan"]:
                note = notes[tuple(row["position"])]
                pitch = 12 * int(note.findtext("pitch/octave")) + {
                    "C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11,
                }[note.findtext("pitch/step")]
                if row["crossing"]:
                    found[hand, row["crossing"]] = pitch > previous_pitch
                previous_pitch = pitch
        self.assertEqual(found, {("right", "thumb_under"): True, ("right", "finger_over_thumb"): False,
                                 ("left", "thumb_under"): False, ("left", "finger_over_thumb"): True})

    def check_corruptions(self, before, result, manifest):
        positions = note_positions(result)
        pair = next(
            (note.find("notations/technical/fingering"), positions[other].find("notations/technical/fingering"))
            for key, note in positions.items()
            if key[1] == "1" and written_marks(note)[0]
            and (other := (key[0], "2", "2", *key[3:])) in positions
            and written_marks(positions[other])[0]
            and written_marks(note)[0] != written_marks(positions[other])[0]
        )
        pair[0].text, pair[1].text = pair[1].text, pair[0].text
        with self.assertRaisesRegex(ValueError, "annotations differ"):
            verify_manifest(before, result, manifest)
        pair[0].text, pair[1].text = pair[1].text, pair[0].text

        continuation = next(note for note in positions.values() if note.find("tie[@type='stop']") is not None)
        technical = ET.SubElement(continuation.find("notations"), "technical")
        ET.SubElement(technical, "fingering").text = "3"
        with self.assertRaisesRegex(ValueError, "annotations differ"):
            verify_manifest(before, result, manifest)

    def test_second_hand_failure_keeps_previous_outputs(self):
        with TemporaryDirectory() as folder:
            output = Path(folder, "result.musicxml")
            plan = Path(folder, "plan.json")
            output.write_bytes(b"previous score")
            plan.write_bytes(b"previous plan")
            args = arguments("both", "beginner", output) + ("--annotation-plan", str(plan))
            invalid = list(args)
            invalid[invalid.index("--left-voice") + 1] = "missing"
            result = run_cli(*invalid)
            self.assertEqual(result.returncode, 1)
            self.assertIn("左手", json.loads(result.stderr)["error"])

            def corrupt_left(note, finger):
                written = score_write(note, finger)
                if note.staff == 2:
                    written.text = str(finger % 5 + 1)
                return written

            score_write = score.write_finger
            error = io.StringIO()
            with patch("sys.argv", ["fingering", *args]), patch.object(score, "write_finger", corrupt_left):
                with contextlib.redirect_stderr(error):
                    self.assertEqual(__main__.main(), 1)
            self.assertIn("annotations differ", json.loads(error.getvalue())["error"])
            self.assertEqual(output.read_bytes(), b"previous score")
            self.assertEqual(plan.read_bytes(), b"previous plan")

    def test_target_notation_survives_finger_writeback(self):
        with TemporaryDirectory() as folder:
            source = Path(folder, "source.musicxml")
            output = Path(folder, "result.musicxml")
            tree = ET.parse(SOURCE)
            note = tree.find("./part/measure[@number='2']/note[staff='2']")
            ET.SubElement(note, "notations", {"print-object": "no"})
            tree.write(source, encoding="utf-8", xml_declaration=True)
            for mode in ("original", "beginner"):
                result = run_cli(*arguments("both", mode, output, source=source))
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(json.loads(result.stdout)["notes"], 58)
                written = ET.parse(output).find("./part/measure[@number='2']/note[staff='2']")
                hidden = written.find("notations[@print-object='no']")
                self.assertIsNotNone(hidden)
                self.assertEqual(len(hidden), 0)
                self.assertEqual(len(written_marks(written)[0]), 1)

    def test_second_hand_retries_incomplete_original_on_clean_notes(self):
        with TemporaryDirectory() as folder:
            output = Path(folder, "result.musicxml")
            report = Path(folder, "report.json")
            original_generate = score.generate_hands
            left_depths = []

            def generate(options, right, left):
                if not options.left_only:
                    return original_generate(options, right, left)
                left_depths.append(options.depth)
                self.assertTrue(all(note.fingering == 0 for note in left))
                if options.depth == 0:
                    left[1].fingering = 5
                    return None
                return original_generate(options, right, left)

            response = io.StringIO()
            args = arguments("both", "beginner", output) + ("--report", str(report))
            with patch("sys.argv", ["fingering", *args]), patch.object(score, "generate_hands", generate):
                with contextlib.redirect_stdout(response):
                    self.assertEqual(__main__.main(), 0)
            self.assertEqual(left_depths, [0, 9])
            self.assertEqual(json.loads(response.getvalue())["recovered_original_depth"], {"left": 9})
            self.assertEqual(json.loads(report.read_text(encoding="utf-8"))["hands"]["left"]["original_depth"], 9)
            self.assertEqual(len(ET.parse(output).findall(".//fingering")), 58)

    def test_left_on_single_staff_and_double_hand_range(self):
        with TemporaryDirectory() as folder:
            output = Path(folder, "result.musicxml")
            result = run_cli(*arguments("both", "original", output, end="4"))
            self.assertEqual(result.returncode, 1)
            self.assertFalse(output.exists())
            practice = SOURCE.parents[1] / "practice-input.xml"
            for mode in ("original", "beginner"):
                result = run_cli(practice, "--hand", "left", "--part", 0, "--staff", 1,
                                 "--voice", 1, "--start", 1, "--end", 4, "--mode", mode,
                                 "--output", output, "--respect-hand-markings")
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(json.loads(result.stdout)["notes"], 25)
