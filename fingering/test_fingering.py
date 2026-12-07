"""Regression checks for pitch/timing preservation, scope and CLI failures."""

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from xml.etree import ElementTree as ET

from .crossing import CROSSING_LABELS

BASELINE = Path(__file__).resolve().parents[1] / "baseline"


def run_cli(*args):
    return subprocess.run([sys.executable, "-m", "fingering", *map(str, args)],
                          cwd=BASELINE.parent, text=True, capture_output=True)


def strip_generated(note, original):
    original_notations = original.findall("notations")
    for i, notation in enumerate(note.findall("notations")):
        original_tech = original_notations[i].findall("technical") if i < len(original_notations) else []
        for j, technical in enumerate(notation.findall("technical")):
            for label in list(technical):
                if label.tag == "fingering" or (
                    label.tag == "other-technical" and label.text in CROSSING_LABELS.values()
                ):
                    technical.remove(label)
            if not len(technical) and j >= len(original_tech):
                notation.remove(technical)
        if not len(notation) and i >= len(original_notations):
            note.remove(notation)


class FingeringTest(unittest.TestCase):
    def check_fixture(self, stem, start, end, voice="1"):
        source = BASELINE / f"{stem}-input.xml"
        with tempfile.TemporaryDirectory() as temp:
            temp = Path(temp)
            for mode in ("original", "beginner"):
                destination = temp / f"result {mode}.musicxml"
                report_path = temp / f"{mode}.json"
                result = run_cli(source, "--start", start, "--end", end, "--voice", voice,
                                 "--mode", mode, "--output", destination, "--report", report_path)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertTrue(json.loads(result.stdout)["ok"])
                self.assertEqual(destination.read_bytes(), (BASELINE / f"{stem}-{mode}.xml").read_bytes())
                report = json.loads(report_path.read_text(encoding="utf-8"))
                if mode == "beginner":
                    self.assertEqual(report, json.loads(
                        (BASELINE / f"{stem}-comparison.json").read_text(encoding="utf-8")
                    ))

                expected = ET.parse(source).getroot()
                actual = ET.parse(destination).getroot()
                rows = {str(m["measure"]): iter(m["notes"]) for m in report["measures"]}
                for before, after in zip(expected.findall("./part/measure"),
                                         actual.findall("./part/measure"), strict=True):
                    number = before.attrib["number"]
                    for old_note, new_note in zip(before.findall("note"), after.findall("note"), strict=True):
                        fingers = new_note.findall("./notations/technical/fingering")
                        labels = new_note.findall("./notations/technical/other-technical")
                        target = (number in rows and old_note.findtext("staff", "1") == "1"
                                  and old_note.findtext("voice", "1") == voice
                                  and old_note.find("pitch") is not None
                                  and old_note.find("tie[@type='stop']") is None)
                        self.assertEqual(len(fingers), int(target))
                        if target:
                            row = next(rows[number])
                            self.assertEqual(fingers[0].text, str(row[mode]["finger"]))
                            self.assertIn(fingers[0].text, "12345")
                            crossing = row[mode]["crossing"] if mode == "beginner" else None
                            self.assertEqual([label.text for label in labels],
                                             [CROSSING_LABELS[crossing]] if crossing else [])
                            strip_generated(new_note, old_note)
                    if number in rows:
                        self.assertEqual(list(rows[number]), [], number)
                self.assertEqual(ET.canonicalize(ET.tostring(expected), strip_text=True),
                                 ET.canonicalize(ET.tostring(actual), strip_text=True))

    def test_baseline(self):
        self.check_fixture("smoke", 2, 5)

    def test_practice(self):
        self.check_fixture("practice", 1, 4)

    def test_invalid_selection_has_machine_readable_error(self):
        with tempfile.TemporaryDirectory() as temp:
            output = Path(temp) / "result.xml"
            result = run_cli(BASELINE / "smoke-input.xml", "--start", 2, "--end", 5,
                             "--voice", "missing", "--output", output)
            self.assertEqual(result.returncode, 1)
            self.assertFalse(json.loads(result.stderr)["ok"])
            self.assertFalse(output.exists())


if __name__ == "__main__":
    unittest.main()
