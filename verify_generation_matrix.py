"""在项目根目录运行 python -m unittest verify_generation_matrix，需完整排版依赖。"""

from itertools import product
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

import pymupdf

import server


class GenerationMatrix(unittest.TestCase):
    def test_verified_assets(self):
        fixtures = Path(__file__).parent / "omr/fixtures"
        cases = [(fixtures / "recognized.musicxml", ("1", "2")),
                 (fixtures / "issue9/marked-reference.musicxml", ("2", "1"))]
        strategies = (None, "recommended", "fewer_shifts", "fewer_crossings")
        with server.PianoServer(("127.0.0.1", 0)) as service:
            for path, expected_staffs in cases:
                source = path.read_bytes()
                choices = server.four_step_recognition(source)["routeChoices"]["2-5"]
                for side, staff in zip(("right", "left"), expected_staffs):
                    self.assertEqual([lane[1] for lane in choices[side]], [staff])
                for size, hand, strategy in product("SML", ("right", "left", "both"), strategies):
                    with self.subTest(score=path.name, size=size, hand=hand, strategy=strategy):
                        routes = {side: dict(zip(("part", "staff", "voice"), choices[side][0]))
                                  for side in server.SELECTIONS[hand]}
                        payload = {"workflowVersion": 4, "start": 2, "end": 5, "routes": routes,
                                   "hand": hand, "handSize": size, "mode": "original"}
                        if strategy:
                            payload.update(mode="beginner", strategy=strategy)
                        with TemporaryDirectory() as directory:
                            self.check_assets(service, source, payload, Path(directory))

    def check_assets(self, service, source, payload, work):
        prepared = server.generation_request(server.score_tree(source), payload)
        output = server.generate(sys.executable, source, payload, work, prepared)
        result = server.four_step_result(service, source, output, prepared, work)

        def asset(url):
            base, name = url.rsplit("/", 1)
            self.assertEqual(base, "/api/results/" + result["resultId"])
            return service.asset(result["resultId"], name)[0]

        self.assertIs(result["writebackVerified"], True)
        self.assertEqual(asset(result["downloads"]["musicXmlUrl"]), output)
        self.assertEqual((work / "fingering.musicxml").read_bytes(), output)
        preview = next(system for system in result["systems"] if system["annotatedMeasureIds"])
        self.assertIn(b"<svg", asset(preview["svgUrl"]))
        with pymupdf.open(stream=asset(result["downloads"]["pdfUrl"]), filetype="pdf") as pdf:
            self.assertGreater(len(pdf), 0)
