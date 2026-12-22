"""固定 MusicXML 输入上的候选质量、手型和兼容性回归。"""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from xml.etree import ElementTree as ET

from .beginner import STRATEGIES, beginner_fingers, comparison, rest_opportunities
from .score import load_line, load_score, original_fingers, select_line
from .test_fingering import BASELINE, run_cli
from .test_hands import SOURCE


def exercise(path, pitches):
    """以 C4 为 0，按白键递增。None 表示八分休止。"""
    root = ET.parse(BASELINE / "practice-input.xml")
    part = root.find("part")
    for i, measure in enumerate(part.findall("measure")):
        for note in measure.findall("note"):
            measure.remove(note)
        for pitch in pitches[i * 4:i * 4 + 4]:
            note = ET.SubElement(measure, "note")
            if pitch is None:
                ET.SubElement(note, "rest")
            else:
                pos = ET.SubElement(note, "pitch")
                ET.SubElement(pos, "step").text = "CDEFGAB"[pitch % 7]
                ET.SubElement(pos, "octave").text = str(4 + pitch // 7)
            ET.SubElement(note, "duration").text = "2"
            ET.SubElement(note, "voice").text = "1"
            ET.SubElement(note, "type").text = "eighth"
            ET.SubElement(note, "staff").text = "1"
    root.write(path, encoding="utf-8")


class StrategyTest(unittest.TestCase):
    def test_cli_objectives_and_fallback(self):
        cases = [
            ([4, 7, 5, None, 0, 0, 0, 0, 1, 3, 6, None, 9, 6, 2, 0],
             [(3, 0, 2, 1), (2, 0, 1, 1), (3, 0, 2, 1)]),
            ([4, 6, 2, 5, 4, 5, 8, 11, 11, 11, 7, 6, 2, 4, 7, 8],
             [(2, 0, 0, 1), (2, 0, 0, 1), (2, 0, 0, 0)]),
        ]
        with TemporaryDirectory() as folder:
            source, output = Path(folder, "in.xml"), Path(folder, "out.xml")
            for pitches, expected in cases:
                exercise(source, pitches)
                for strategy, counts in zip(STRATEGIES, expected, strict=True):
                    result = run_cli(source, "--start", 1, "--end", 4, "--voice", 1,
                                     "--mode", "beginner", "--strategy", strategy, "-o", output)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    data = json.loads(result.stdout)
                    self.assertEqual((data["hand_size"], data["strategy"]), ("M", strategy))
                    hand = data["metrics"]["right"]
                    fields = ("shift", "rapid_shift", "shift_during_rest", "crossing")
                    self.assertEqual(tuple(hand[k] for k in fields), counts)
                    self.assertEqual(hand["fingers"], [int(f.text) for f in ET.parse(output).iter("fingering")])
                    if strategy == "recommended":
                        baseline = hand
                    elif counts == expected[0]:
                        self.assertEqual(hand, baseline)
                    else:
                        self.assertEqual(hand["effective_strategy"], strategy)

    def test_anchors_and_unique_path(self):
        with TemporaryDirectory() as folder:
            path = Path(folder, "simple.xml")
            exercise(path, [2] * 16)
            tree = ET.parse(path)
            for note in tree.iter("note"):
                technical = ET.SubElement(ET.SubElement(note, "notations"), "technical")
                ET.SubElement(technical, "fingering").text = "3"
            tree.write(path, encoding="utf-8")
            line = load_line(path, 0, 1, "1", 1, 4)
            self.assertTrue(all(n.is_anchor for n in line.target))
            for strategy in STRATEGIES:
                fingers = beginner_fingers(line, [1] * 16, rest_opportunities(line), strategy=strategy)
                self.assertEqual(fingers, [3] * 16)

    def test_hand_geometry_and_repeatability(self):
        for side, staff in (("right", 1), ("left", 2)):
            line = select_line(load_score(SOURCE), 0, staff, str(staff), 2, 7, hand=side)
            rests = rest_opportunities(line)
            for size in "SML":
                original = original_fingers(line, 2, 7, side, hand_size=size)
                for strategy in STRATEGIES:
                    args = line, original, rests, side, size, strategy
                    fingers = beginner_fingers(*args)
                    self.assertEqual(fingers, beginner_fingers(*args))
                    self.assertEqual(len(fingers), 29)
                    self.assertTrue(all(1 <= f <= 5 for f in fingers))
                    measures = comparison(line, original, fingers, rests, "beginner", side, size)
                    counts = [m["counts"]["beginner"] for m in measures]
                    self.assertEqual(sum(c["shift"] for c in counts), 4 if size == "L" else 3)
                    self.assertEqual(sum(c["crossing"] for c in counts), 2)
                    if size == "M" and strategy == "recommended":
                        self.assertEqual(fingers, beginner_fingers(line, original, rests, side))
