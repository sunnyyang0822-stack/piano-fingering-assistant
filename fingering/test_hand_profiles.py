"""使用自编旋律和双谱表样例验证 PianoPlayer 手型。"""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from xml.etree import ElementTree as ET

from . import score
from .hand_profiles import HAND_SIZES

DUAL = Path(__file__).resolve().parents[1] / "baseline/issue10/dual-staff-input.musicxml"
MELODIES = {
    "短距离": "C4 D4 E4 D4 C4 D4 C4 C4",
    "音阶": "C4 D4 E4 F4 G4 A4 B4 C5",
    "大跨度": "C4 G4 C5 E5 C5 G4 E4 C4",
    "频繁换位": "C4 D4 C6 D6 E4 F4 E6 F6",
}


def melody(pitches, anchor=False):
    notes = []
    for index, (step, octave) in enumerate(pitches.split()):
        mark = ("<notations><technical><fingering>3</fingering></technical></notations>"
                if anchor and index == 3 else "")
        notes.append(f"<note><pitch><step>{step}</step><octave>{octave}</octave></pitch>"
                     f"<duration>1</duration><type>quarter</type>{mark}</note>")
    with TemporaryDirectory() as folder:
        path = Path(folder, "melody.musicxml")
        path.write_text(
            '<score-partwise version="4.0"><part-list><score-part id="P1">'
            '<part-name>Piano</part-name></score-part></part-list><part id="P1">'
            '<measure number="1"><attributes><divisions>1</divisions></attributes>'
            + "".join(notes[:4]) + '</measure><measure number="2">'
            + "".join(notes[4:]) + '</measure></part></score-partwise>', encoding="utf-8")
        return score.load_line(path, 0, 1, None, 1, 2)


class HandProfilesTest(unittest.TestCase):
    def test_invalid_size_never_reaches_solver(self):
        self.assertEqual(HAND_SIZES, ("S", "M", "L"))
        line = melody(MELODIES["音阶"])
        with patch.object(score, "generate_hands") as generate:
            for invalid in ("XS", "XL", "XXS", "XXL", "s", " M", "", None, 1, []):
                with self.subTest(value=invalid), self.assertRaises(ValueError):
                    score.original_fingers(line, 1, 2, hand_size=invalid)
            generate.assert_not_called()

    def test_melodies_and_anchors(self):
        for name, pitches in MELODIES.items():
            for anchored in (False, True):
                line = melody(pitches, anchored)
                xml = ET.tostring(line.score.tree.getroot())
                self.assertEqual(line.target[3].is_anchor, anchored)
                for side in ("right", "left"):
                    default = score.original_fingers(line, 1, 2, side)
                    for size in HAND_SIZES:
                        with self.subTest(name=name, anchor=anchored, side=side, size=size):
                            result = score.original_fingers(line, 1, 2, side, size)
                            self.assertEqual(len(result), 8)
                            self.assertTrue(all(1 <= finger <= 5 for finger in result))
                            if size == "M":
                                self.assertEqual(default, result)
                            if anchored:
                                self.assertEqual(result[3], 3)
                            self.assertEqual(ET.tostring(line.score.tree.getroot()), xml)

    def test_both_hands_use_selected_geometry(self):
        generate = score.generate_hands
        for size, factor in zip(HAND_SIZES, (0.64, 0.82, 1.0), strict=True):
            source = score.load_score(DUAL)
            for side, staff in (("right", 1), ("left", 2)):
                line = score.select_line(source, 0, staff, str(staff), 2, 7, hand=side)
                before = [(id(n), id(n.note21), n.x, n.fingering) for n in line.sequence]

                def inspect(options, right, left):
                    hands = generate(options, right, left)
                    hand = hands[0 if side == "right" else 1]
                    self.assertEqual((hand.LR, hand.size, hand.hf), (side, size, factor))
                    self.assertEqual(hand.frest[1:], [x * factor for x in (-7, -2.8, 0, 2.8, 5.6)])
                    self.assertEqual(hand.max_span_cm, 21 * factor)
                    self.assertEqual([n.x for n in hand.noteseq], [n.x for n in line.sequence])
                    return hands

                with patch.object(score, "generate_hands", side_effect=inspect) as calls:
                    result = score.original_fingers(line, 2, 7, side, size)
                    self.assertTrue(calls.called)
                self.assertEqual(len(result), len(line.target))
                self.assertEqual(before, [(id(n), id(n.note21), n.x, n.fingering) for n in line.sequence])

    def test_retry_keeps_size_and_discards_partial_assignments(self):
        generate = score.generate_hands
        for side in ("right", "left"):
            for size in HAND_SIZES:
                line = melody(MELODIES["大跨度"])
                attempts = []

                def incomplete(options, right, left):
                    attempts.append((options.depth, options.hand_size))
                    notes = right if side == "right" else left
                    self.assertTrue(all(n.fingering == 0 for n in notes))
                    if options.depth == 0:
                        notes[0].fingering = 5
                        return None
                    return generate(options, right, left)

                with patch.object(score, "generate_hands", side_effect=incomplete):
                    score.original_fingers(line, 1, 2, side, size)
                self.assertEqual(attempts, [(0, size), (9, size)])
                self.assertEqual(line.original_depth, 9)
