"""Regression tests for the generation boundary, including corrupt writer output."""

import contextlib
import io
from http.client import HTTPConnection
import json
from pathlib import Path
import sys
from threading import Thread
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

    def test_invalid_generation_options_stop_before_cli(self):
        for changes in ({"mode": []}, {"handSize": None}, {"handSize": "s"}, {"handSize": "XL"},
                        {"handSize": ["M"]}, {"strategy": None}, {"strategy": "other"},
                        {"strategy": {}}, {"strategy": "fewer_shifts"}, {"strategy": "fewer_crossings"}):
            with self.subTest(changes=changes), patch.object(server, "run") as run:
                with self.assertRaises(server.WorkflowError):
                    self.generate(**changes)
                run.assert_not_called()

    def test_generation_command_options(self):
        # 只截取命令，不伪造算法结果或核验成功。
        class CommandCaptured(Exception):
            pass

        def command(**changes):
            with patch.object(server, "run", side_effect=CommandCaptured) as run:
                with self.assertRaises(CommandCaptured):
                    self.generate(**changes)
                return run.call_args.args[1]

        for mode in ("original", "beginner"):
            legacy = command(mode=mode)
            self.assertNotIn("--hand-size", legacy)
            self.assertNotIn("--strategy", legacy)
            for size in "SML":
                with self.subTest(mode=mode, size=size):
                    args = command(mode=mode, handSize=size)
                    self.assertEqual(args[args.index("--hand-size") + 1], size)
                    if mode == "original":
                        self.assertNotIn("--strategy", args)
                    else:
                        self.assertEqual(args[args.index("--strategy") + 1], "recommended")
        for strategy in ("recommended", "fewer_shifts", "fewer_crossings"):
            args = command(mode="beginner", strategy=strategy)
            self.assertEqual(args[args.index("--hand-size") + 1], "M")
            self.assertEqual(args[args.index("--strategy") + 1], strategy)
        self.assertNotIn("--strategy", command(strategy="recommended"))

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


class HandSelectionTest(unittest.TestCase):
    routes = {
        "right": {"part": 0, "staff": "1", "voice": "1"},
        "left": {"part": 0, "staff": "2", "voice": "5"},
    }

    def request(self, hand, mode="original", routes=None):
        return {"hand": hand, "mode": mode, "start": 2, "end": 5,
                "routes": routes or {name: value for name, value in self.routes.items()
                                     if hand in (name, "both")}}

    def generate(self, request):
        with TemporaryDirectory() as directory:
            return server.generate(sys.executable, FIXTURE.read_bytes(), request, Path(directory))

    def test_missing_mode_is_rejected_before_invocation(self):
        with patch.object(server, "ENGINE_HANDS", {"right": ("original", "beginner")}), patch.object(server, "run") as run:
            with self.assertRaisesRegex(server.WorkflowError, "暂未接入"):
                self.generate(self.request("both"))
        run.assert_not_called()

    def test_single_staff_can_explicitly_select_left(self):
        score = ET.parse(FIXTURE).getroot()
        for measure in score.findall("part/measure"):
            for element in list(measure):
                if element.tag == "backup" or element.findtext("staff") == "2":
                    measure.remove(element)
            attributes = measure.find("attributes")
            if attributes is not None:
                for element in list(attributes):
                    if element.tag == "staves" or (element.tag == "clef" and element.get("number") == "2"):
                        attributes.remove(element)
        with patch.object(server, "ENGINE_HANDS", {"left": ("original",)}):
            _, _, _, routes = server.generation_request(
                score, self.request("left", routes={"left": self.routes["right"]}),
            )
        self.assertEqual(routes[0].lane, (0, "1", "1"))

    def test_both_versions_equal_single_hand_union(self):
        for mode in ("original", "beginner"):
            with self.subTest(mode=mode):
                scores = {hand: note_positions(ET.fromstring(self.generate(self.request(hand, mode))))
                          for hand in ("right", "left", "both")}
                both = scores["both"]
                for position in both:
                    hand = "right" if position[1] == "1" else "left"
                    self.assertEqual(both[position].findtext(FINGER), scores[hand][position].findtext(FINGER))
                self.assertEqual(sum(note.find(FINGER) is not None for note in both.values()), 16)
                self.assertIsNone(both[(0, "1", "1", 4, "4", "0", 1)].find(FINGER))

    def test_reject_relabelled_hand_manifest(self):
        def corrupt(executable, arguments, message):
            run(executable, arguments, message)
            report = Path(arguments[arguments.index("--annotation-plan") + 1])
            contents = report.read_text(encoding="utf-8")
            report.write_text(contents.replace('"left":', '"other":', 1), encoding="utf-8")

        run = server.run
        with patch.object(server, "run", side_effect=corrupt), contextlib.redirect_stdout(io.StringIO()):
            with self.assertRaisesRegex(server.WorkflowError, "双手指法核对未通过"):
                self.generate(self.request("both"))



class FourStepResultTest(unittest.TestCase):
    def test_unmarked_grand_staff_rejects_swapped_routes(self):
        score = ET.parse(FIXTURE).getroot()
        options = server.four_step_recognition(FIXTURE.read_bytes())["routeChoices"]["1-4"]
        self.assertEqual(options, {"right": [(0, "1", "1")], "left": [(0, "2", "5")]})
        for hand, other in (("left", "right"), ("right", "left")):
            with self.subTest(hand=hand):
                request = {"workflowVersion": 4, "start": 1, "end": 4, "hand": hand,
                           "routes": {hand: HandSelectionTest.routes[other]}}
                with self.assertRaises(server.WorkflowError):
                    server.generation_request(score, request)
                request["routes"][hand] = HandSelectionTest.routes[hand]
                route = server.generation_request(score, request)[3][0]
                self.assertEqual([route.lane], options[hand])

    def test_marked_hand_overrides_layout_only_where_in_effect(self):
        score = ET.parse(FIXTURE).getroot()
        mark_hand(score.find("part/measure[@number='5']"), 1, "L.H.")
        choices = server.four_step_recognition(ET.tostring(score))["routeChoices"]
        self.assertEqual(choices["1-4"]["left"], [(0, "2", "5")])
        self.assertEqual(choices["2-5"]["left"], [(0, "1", "1")])
        self.assertEqual(choices["2-5"]["right"], [(0, "2", "5")])

    def test_ambiguous_clefs_preserve_manual_choices(self):
        score = ET.parse(FIXTURE).getroot()
        score.find("part/measure/attributes/clef[@number='2']/sign").text = "G"
        choices = server.four_step_recognition(ET.tostring(score))["routeChoices"]["1-4"]
        for hand in ("right", "left"):
            self.assertCountEqual(choices[hand], [(0, "1", "1"), (0, "2", "5")])

    def test_single_line_is_available_to_either_hand_but_cannot_be_shared(self):
        source = (Path(__file__).parent / "baseline/practice-input.xml").read_bytes()
        options = server.four_step_recognition(source)["routeChoices"]["1-4"]
        self.assertEqual(options, {"left": [(0, "1", "1")], "right": [(0, "1", "1")]})
        lane = {"part": 0, "staff": "1", "voice": "1"}
        request = {"workflowVersion": 4, "start": 1, "end": 4, "hand": "both",
                   "routes": {"left": lane, "right": lane}}
        with self.assertRaises(server.WorkflowError):
            server.generation_request(server.score_tree(source), request)

    def test_silent_lower_staff_does_not_move_left_hand_to_upper_staff(self):
        score = ET.parse(FIXTURE).getroot()
        for note in score.findall("part/measure/note[staff='2']"):
            pitch = note.find("pitch")
            if pitch is not None:
                note.remove(pitch)
                ET.SubElement(note, "rest")
        options = server.four_step_recognition(ET.tostring(score))["routeChoices"]["1-4"]
        self.assertEqual(options["left"], [])

    def test_explicit_mark_beats_unmarked_candidate(self):
        score = ET.parse(FIXTURE).getroot()
        mark_hand(score.find("part/measure"), 2, "R.H.")
        request = {"workflowVersion": 4, "start": 2, "end": 5, "hand": "right",
                   "routes": {"right": {"part": 0, "staff": "1", "voice": "1"}}}
        with self.assertRaisesRegex(server.WorkflowError, "请选择|请为右手选择"):
            server.generation_request(score, request)
        request["routes"]["right"] = {"part": 0, "staff": "2", "voice": "5"}
        self.assertEqual(server.generation_request(score, request)[3][0].lane, (0, "2", "5"))

    def test_left_writeback_failure_publishes_neither_download(self):
        reference = Path(__file__).parent / "omr/fixtures/issue9/marked-reference.musicxml"
        request = {
            "workflowVersion": 4, "musicxml": server.encode(reference.read_bytes()),
            "hand": "both", "mode": "original", "start": 2, "end": 5,
            "routes": {
                "right": {"part": 0, "staff": "2", "voice": "2"},
                "left": {"part": 0, "staff": "1", "voice": "1"},
            },
        }
        run = server.run

        def corrupt_left(executable, arguments, message):
            run(executable, arguments, message)
            output = Path(arguments[arguments.index("--output") + 1])
            tree = ET.parse(output)
            note = tree.find("./part/measure[@number='2']/note[staff='1']/notations/technical/fingering")
            self.assertIsNotNone(note)
            note.text = "1" if note.text != "1" else "2"
            tree.write(output, encoding="utf-8")

        with server.PianoServer(("127.0.0.1", 0)) as local:
            thread = Thread(target=local.serve_forever)
            thread.start()
            try:
                connection = HTTPConnection("127.0.0.1", local.server_port, timeout=20)
                try:
                    with patch.object(server, "run", side_effect=corrupt_left), patch.object(server, "engrave") as engrave:
                        connection.request("POST", "/api/generate", json.dumps(request), {
                            "Origin": f"http://127.0.0.1:{local.server_port}",
                            "Content-Type": "application/json",
                        })
                        response = connection.getresponse()
                        payload = json.loads(response.read())
                        engrave.assert_not_called()
                finally:
                    connection.close()
                self.assertEqual(response.status, 422)
                self.assertEqual(payload, {"error": "双手指法核对未通过，请重试。"})
                self.assertEqual(local.results, {})
            finally:
                local.shutdown()
                thread.join()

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


class RecognitionFailureTest(unittest.TestCase):
    def test_diagnostic_codes_have_short_localized_messages(self):
        cases = {
            "HAND_TEXT_CONFLICT": "手别标记冲突",
            "HAND_TEXT_UNCERTAIN": "无法确认手别标记",
            "STAFF_COVERAGE_MISMATCH": "识别不完整",
        }
        for code, message in cases.items():
            with self.subTest(code=code), TemporaryDirectory() as directory:
                with patch.object(server, "recognize_score", return_value={
                    "ok": False, "code": code, "message": "local diagnostic details",
                }), contextlib.redirect_stdout(io.StringIO()) as log:
                    with self.assertRaisesRegex(server.RecognitionBlocked, message) as caught:
                        server.recognize("Audiveris.exe", b"\x89PNG\r\n\x1a\n", Path(directory))
                self.assertEqual(caught.exception.code, code)
                self.assertNotIn("local diagnostic details", str(caught.exception))
                self.assertIn("local diagnostic details", log.getvalue())

    def test_missing_hand_ocr_model_does_not_fall_back_to_clef_order(self):
        with TemporaryDirectory() as directory, contextlib.redirect_stdout(io.StringIO()):
            with patch.object(server, "recognize_score", return_value={
                "ok": True, "hand_text": {"status": "unconfirmed", "reason": "ocr_model_missing"},
            }):
                with self.assertRaisesRegex(server.RecognitionBlocked, "手别识别未就绪"):
                    server.recognize("Audiveris.exe", b"\x89PNG\r\n\x1a\n", Path(directory))

    def test_contradictory_musicxml_directions_are_blocked(self):
        score = ET.parse(FIXTURE)
        first = score.find("part/measure")
        mark_hand(first, 1, "L.H.")
        mark_hand(first, 1, "R.H.")
        with TemporaryDirectory() as directory, contextlib.redirect_stdout(io.StringIO()):
            directory = Path(directory)
            xml = directory / "recognized.musicxml"
            score.write(xml, encoding="utf-8", xml_declaration=True)
            with patch.object(server, "recognize_score", return_value={"ok": True, "musicxml_path": str(xml)}):
                with self.assertRaisesRegex(server.RecognitionBlocked, "手别标记冲突"):
                    server.recognize("Audiveris.exe", b"\x89PNG\r\n\x1a\n", directory)
