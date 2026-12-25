"""识谱重试的独立几何与事件测试，不依赖真实乐谱、个人库或外部引擎。"""

import unittest
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from xml.etree import ElementTree as ET

from PIL import Image, ImageDraw

from omr import recognize
from omr import scan_recovery as scan


def note(staff, units, kind, extra="", step="D"):
    return f"""<note default-x="14"><pitch><step>{step}</step><octave>4</octave></pitch>
    <duration>{units}</duration><voice>{staff}</voice><type>{kind}</type>
    <stem>down</stem><staff>{staff}</staff>{extra}</note>"""


def measure(top, units, bottom, end=""):
    return ET.fromstring(f"""<measure number="1"><attributes><divisions>4</divisions></attributes>
    {top}<backup><duration>{units}</duration></backup>{bottom}{end}</measure>""")


class ScanTests(unittest.TestCase):
    def setUp(self):
        self.img = Image.new("L", (320, 400), 255)
        self.draw = ImageDraw.Draw(self.img)
        self.sheet = ET.fromstring("""
        <sheet><scale><interline main="20"/><stem main-thickness="3"/></scale>
        <page><system><part>
        <staff id="1"><lines><line><point x="0" y="40"/><point x="310" y="40"/></line></lines></staff>
        <staff id="2"><lines><line><point x="0" y="260"/><point x="310" y="260"/></line></lines></staff>
        </part><stack left="20" right="300" expected="1/2"><slot x-offset="90" time-offset="0"/></stack>
        </system></page></sheet>""")
        self.stack = self.sheet.find(".//stack")
        self.old = ET.fromstring("<score-partwise><part/></score-partwise>")
        self.old.find("part").append(
            measure(
                note(1, 4, "quarter"),
                4,
                "<forward><duration>4</duration><voice>2</voice><staff>2</staff></forward>",
            )
        )
        self.new = ET.fromstring("<score-partwise><part/></score-partwise>")
        self.new.find("part").append(measure(note(1, 4, "quarter"), 4, note(2, 4, "quarter")))
        self.draw.rectangle((100, 199, 120, 219), fill=0)
        self.draw.rectangle((94, 216, 125, 219), fill=0)

    def test_empty_gap_and_intact_stem_are_untouched(self):
        self.assertIsNone(scan.retry_image(self.img, self.old, self.sheet))
        self.draw.line((100, 210, 100, 280), fill=0)
        self.assertIsNone(scan.retry_image(self.img, self.old, self.sheet))

    def test_stroke_only_on_copy_and_only_with_forward(self):
        self.draw.line((100, 230, 100, 280), fill=0)
        self.assertIsNone(scan.retry_image(self.img, self.new, self.sheet))
        adjusted, gaps = scan.retry_image(self.img, self.old, self.sheet)
        self.assertEqual(gaps, {0: (100, 220, 230)})
        self.assertEqual(self.img.getpixel((100, 225)), 255)
        self.assertEqual(adjusted.getpixel((100, 225)), 0)
        with self.assertRaises(scan.UncertainScan):
            scan.validate_retry(self.img, self.old, self.new, self.sheet, gaps)
        self.sheet.append(
            ET.fromstring(
                '<head shape="NOTEHEAD_BLACK" staff="2"><bounds x="100" y="199" w="20" h="20"/></head>'
            )
        )
        scan.validate_retry(self.img, self.old, self.new, self.sheet, gaps)
        for path, text in (("note/pitch/step", "B"), ("note[2]/staff", "1"), ("note[2]/duration", "2")):
            changed = deepcopy(self.new)
            changed.find(".//measure/" + path).text = text
            with self.assertRaises(scan.UncertainScan):
                scan.validate_retry(self.img, self.old, changed, self.sheet, gaps)

    def test_real_rest_and_multiple_systems_do_not_trigger(self):
        self.draw.line((100, 230, 100, 280), fill=0)
        self.old.find(".//forward").tag = "note"
        self.old.find(".//note[2]").append(ET.Element("rest"))
        self.assertIsNone(scan.retry_image(self.img, self.old, self.sheet))
        self.old.find(".//note[2]").tag = "forward"
        ET.SubElement(self.sheet.find("page"), "system")
        self.assertIsNone(scan.retry_image(self.img, self.old, self.sheet))

    def test_repeat_needs_both_dots_and_opposite_staff(self):
        self.stack.attrib.update(repeat="RIGHT", excess="1/4")
        self.sheet.append(
            ET.fromstring("""<marks>
        <augmentation-dot staff="1"><bounds x="255" y="65" w="10" h="10"/></augmentation-dot>
        <repeat-dot staff="2" pitch="1"><bounds x="255" y="305" w="10" h="10"/></repeat-dot>
        <repeat-dot staff="2" pitch="-1"><bounds x="255" y="285" w="10" h="10"/></repeat-dot>
        </marks>""")
        )
        m = measure(
            note(1, 12, "half", "<dot/>"),
            12,
            note(2, 8, "half"),
            '<barline location="right"><bar-style>heavy-light</bar-style><repeat direction="backward"/></barline>',
        )
        self.draw.ellipse((255, 65, 265, 75), fill=0)

        def fix():
            scan._fix_excess(self.img, self.sheet, self.stack, deepcopy(m), m, 4, 4, 20)

        with self.assertRaises(scan.UncertainScan):
            fix()
        self.draw.ellipse((255, 85, 265, 95), fill=0)
        fix()
        self.assertIsNone(m.find("note/dot"))
        self.assertEqual(m.findtext("note/duration"), "8")
        self.assertEqual(m.findtext("backup/duration"), "8")
        self.assertEqual(m.findtext("barline/bar-style"), "light-heavy")

    def test_hook_needs_ink_and_two_identified_heads(self):
        self.stack.set("excess", "1/16")
        self.sheet.append(
            ET.fromstring("""<symbols>
        <beam height="12" shape="BEAM"><bounds x="120" y="104" w="60" h="12"/>
        <median><p1 x="120" y="110"/><p2 x="180" y="110"/></median></beam>
        <head staff="1" shape="NOTEHEAD_BLACK"><bounds x="120" y="45" w="21" h="20"/></head>
        <head staff="1" shape="NOTEHEAD_BLACK"><bounds x="180" y="55" w="21" h="20"/></head>
        </symbols>""")
        )
        q = note(1, 4, "quarter")
        bass = note(2, 8, "half")
        old = measure(q + note(1, 4, "quarter", step="C") + note(1, 4, "quarter", "<chord/>"), 8, bass)
        new = measure(
            q
            + note(1, 3, "eighth", '<dot/><beam number="1">begin</beam>')
            + note(1, 2, "eighth", '<beam number="1">end</beam>'),
            9,
            bass,
        )

        def fix():
            scan._fix_excess(self.img, self.sheet, self.stack, old, new, 4, 4, 20)

        with self.assertRaises(scan.UncertainScan):
            fix()
        self.draw.rectangle((160, 90, 180, 102), fill=0)
        fix()
        self.assertEqual(new.findtext("note[3]/type"), "16th")
        self.assertEqual(new.findtext("note[3]/beam[@number='2']"), "backward hook")
        self.assertEqual(new.findtext("backup/duration"), "8")

    def test_sf_without_three_strokes_is_preserved(self):
        self.new.append(ET.fromstring("<dynamics><sf/></dynamics>"))
        self.sheet.append(
            ET.fromstring(
                '<dynamics shape="DYNAMICS_SF"><bounds x="120" y="50" w="55" h="50"/></dynamics>'
            )
        )
        self.assertFalse(scan.restore_dynamic(self.img, self.new, self.sheet))
        self.assertIsNotNone(self.new.find(".//sf"))

    def test_retry_without_recovered_head_never_publishes_xml(self):
        self.draw.line((100, 230, 100, 280), fill=0)
        with TemporaryDirectory() as folder:
            image = Path(folder) / "input.png"
            self.img.save(image)

            def version(command, timeout, log):
                log.write(f"- Version: {recognize.VERSION}\n".encode())
                return 0

            with (
                patch.object(recognize, "run_engine", side_effect=version),
                patch.object(
                    recognize,
                    "transcribe",
                    side_effect=[(None, self.old, self.sheet), (None, self.new, self.sheet)],
                ) as engine,
                patch.object(
                    recognize, "page_coverage", return_value={"status": "matched", "missing_staves": []}
                ),
            ):
                result = recognize.recognize(image, folder, "test")
            self.assertEqual(engine.call_count, 2)
            self.assertFalse(result["ok"])
            self.assertEqual(result["code"], "SCAN_UNCERTAIN")
            self.assertNotIn("musicxml_path", result)
            self.assertFalse(list(Path(folder).rglob("*.musicxml")))
