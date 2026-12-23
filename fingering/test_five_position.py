"""五指手位、跨小节回落和需要预留手指的后续走向。"""

from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from xml.etree import ElementTree as ET

from pianoplayer.hand import Hand

from .beginner import (STRATEGIES, _position_preferences, _selected_positions,
                       beginner_fingers, rest_opportunities, transition)
from .score import original_fingers
from .test_fingering import run_cli
from .test_hand_profiles import melody

SOURCE = Path(__file__).with_name("fixtures") / "five-position.musicxml"
PHRASE = "G3 B3 E3 A3 G3"
POSITION = [3, 1, 5, 2, 3]


class PositionTest(unittest.TestCase):
    def test_written_notes_across_barline(self):
        with TemporaryDirectory() as folder:
            path = Path(folder, "out.musicxml")
            for size, original in zip("SML", ("31512", "31523", "21423"), strict=True):
                for mode in ("original", "beginner"):
                    result = run_cli(SOURCE, "--hand", "left", "--part", 0, "--staff", 1,
                                     "--voice", 1, "--start", 1, "--end", 4, "--mode", mode,
                                     "--hand-size", size, "--respect-hand-markings",
                                     "--explicit-route", "-o", path)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    xml = ET.parse(path)
                    self.assertEqual("".join(n.text for n in xml.iter("fingering")),
                                     original if mode == "original" else "31523")
                    self.assertEqual(len(xml.findall(".//rest")), 11)

    def test_transposition_and_mirror(self):
        for notes, side in ((PHRASE, "left"), ("E3 G3 C3 F3 E3", "left"),
                            ("E4 C4 G4 D4 E4", "right"), ("B3 D4 G3 C4 B3", "left")):
            line = melody(notes)
            for size in "SML":
                original = original_fingers(line, 1, 2, side, size)
                for strategy in STRATEGIES:
                    with self.subTest(notes=notes, size=size, strategy=strategy):
                        self.assertEqual(beginner_fingers(line, original, rest_opportunities(line),
                                                          side, size, strategy), POSITION)

    def test_complete_path_costs_before_position_preference(self):
        # 单独重算基线，确认候选通过约束，并定位续句改变排序的原因。
        cases = ((PHRASE, "31523", 0.522901), (PHRASE, "31534", 1.236299),
                 (PHRASE + " A3 B3 C4", "31523212", 5.279796),
                 (PHRASE + " A3 B3 C4", "31534321", 1.247385))
        for notes, digits, expected in cases:
            line = melody(notes)
            original = original_fingers(line, 1, 2, "left")
            hand = Hand(line.target, side="left", size="M")
            hand.depth = 2
            fingers = list(map(int, digits))
            cost = 0.12 * sum(a != b for a, b in zip(original, fingers, strict=True))
            last_shift = None
            for i, (a, b) in enumerate(zip(fingers, fingers[1:])):
                pair = line.target[i:i + 2]
                mirror = [replace(n, x=-n.x) for n in pair]
                self.assertFalse(hand.skip(a, b, *mirror, hand.hf, "left", 0))
                move = transition(hand, *pair, a, b, False)
                cost += 0.25 * hand.ave_velocity([a, b], mirror)
                cost += 2 * move.shift + 0.6 * bool(move.crossing)
                if move.shift:
                    self.assertIsNone(last_shift)
                    last_shift = i
            self.assertAlmostEqual(cost, expected, places=5)

    def test_continuation_and_skip(self):
        for tail, expected in (("A3 B3 C4", "31534321"), ("E3 D3 C3", "31412345")):
            line = melody(PHRASE + " " + tail)
            original = original_fingers(line, 1, 2, "left")
            rests = rest_opportunities(line)
            self.assertEqual(_position_preferences(line.target, rests, "left"), [None] * 8)
            self.assertEqual(beginner_fingers(line, original, rests, "left"), list(map(int, expected)))
            if tail.startswith("A3"):
                for note, finger in zip(line.target, POSITION):
                    note.is_anchor, note.fingering = True, finger
                self.assertEqual(beginner_fingers(line, original, rests, "left"),
                                 POSITION + [2, 1, 2])

    def test_selection_is_not_a_rest(self):
        line = melody(PHRASE + " A3 B3 C4")
        line.target = line.target[:5]
        self.assertEqual(_selected_positions(line, rest_opportunities(line), "left"), [None] * 5)
        line.target[4].duration = 0.5
        line.rests = [(4.5, 5)]
        self.assertEqual(_selected_positions(line, rest_opportunities(line), "left"), POSITION)
        line = melody("D3 " + PHRASE)
        line.target = line.target[1:]
        self.assertEqual(_selected_positions(line, rest_opportunities(line), "left"), [None] * 5)

    def test_anchor_rest_and_black_key(self):
        line = melody(PHRASE, anchor=True)
        rests = rest_opportunities(line)
        self.assertEqual(_position_preferences(line.target, rests, "left"), [None] * 5)
        original = original_fingers(line, 1, 2, "left")
        self.assertEqual(beginner_fingers(line, original, rests, "left")[3], 3)

        line = melody(PHRASE)
        line.target[2] = replace(line.target[2], duration=0.5)
        line.rests = [(2.5, 3)]
        rests = rest_opportunities(line)
        self.assertEqual(rests, [False, False, False, True, False])
        self.assertEqual(_position_preferences(line.target, rests, "left"), [3, 1, 5, None, None])
        # 延音实际释放晚于休止开始时，不能将此空隙用作重新落手的机会。
        line.release_times[id(line.target[2].note21)] = 3
        rests = rest_opportunities(line)
        self.assertEqual(_position_preferences(line.target, rests, "left"), POSITION)
        line.target[3] = replace(line.target[3], isBlack=True, pitch=70)
        self.assertEqual(_position_preferences(line.target, rests, "left"), [None] * 5)
