"""HTTP lifecycle and atomicity tests. Never open the user's database."""

from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPConnection
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
import unittest
from unittest.mock import patch
from uuid import uuid4

import server


BASE = "/api/library"
CONFIRM = BASE + "/confirm"


class LibraryTest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "library.sqlite3"
        self.start()
        self.addCleanup(self.stop)
        quiet = patch.object(server.Handler, "log_message")
        quiet.start()
        self.addCleanup(quiet.stop)

    def start(self):
        self.service = server.PianoServer(("127.0.0.1", 0), self.path)
        self.thread = Thread(target=self.service.serve_forever, args=(0.02,))
        self.thread.start()

    def stop(self):
        self.service.shutdown()
        self.thread.join()
        self.service.server_close()

    def request(self, path=BASE, body=None, status=200, **headers):
        host = f"127.0.0.1:{self.service.server_port}"
        client = HTTPConnection(host, timeout=60)
        headers.setdefault("Origin", "http://" + host)
        try:
            client.request("GET" if body is None else "POST", path,
                           None if body is None else json.dumps(body), headers)
            response = client.getresponse()
            data = response.read()
            self.assertEqual(response.status, status, data[:300])
            if response.getheader("Content-Type").startswith("application/json"):
                return json.loads(data)
            return data
        finally:
            client.close()

    def candidate(self):
        key = uuid4().hex
        links = server.layout_links("results", key, [])
        assets = {url.split("/")[-1]: (url.encode(), "application/octet-stream", True)
                  for url in links["downloads"].values()}
        self.service.publish(key, assets, {}, server.layout_links("library", key, []))
        return {"resultId": key, "downloads": links["downloads"]}

    def test_real_verified_bundle(self):
        source = (Path(__file__).parent / "omr/fixtures/recognized.musicxml").read_bytes()
        choices = server.four_step_recognition(source)["routeChoices"]["2-5"]
        routes = {side: dict(zip(("part", "staff", "voice"), choices[side][0]))
                  for side in ("right", "left")}
        options = dict(start=2, end=5, hand="both", handSize="S", mode="beginner",
                       strategy="fewer_shifts")
        result = self.request("/api/generate", dict(options, workflowVersion=4,
                              musicxml=server.encode(source), routes=routes))
        self.assertTrue(result["writebackVerified"])
        self.assertFalse(self.path.exists())
        confirmation = {k: result[k] for k in ("resultId", "downloads")}
        saved = self.request(CONFIRM, confirmation)
        for field, value in options.items():
            self.assertEqual(saved[field], value)
        self.assertEqual(saved["measures"], server.measure_labels(server.score_tree(source))[1:5])
        self.assertEqual(saved["id"], result["resultId"])
        self.assertEqual(len(saved["systems"]), len(result["systems"]))
        files = {fmt: self.request(result["downloads"][fmt]) for fmt in ("pdfUrl", "musicXmlUrl")}
        previews = [self.request(system["svgUrl"]) for system in result["systems"]]
        self.stop()
        self.start()
        reopened = self.request(BASE + "/" + saved["id"])
        self.assertEqual(reopened, saved)
        for fmt, original in files.items():
            self.assertTrue(original)
            self.assertEqual(self.request(reopened["downloads"][fmt]), original)
        for original, system in zip(previews, reopened["systems"]):
            self.assertEqual(original, self.request(system["svgUrl"]))

    def test_eviction_repeat_restart_and_port_change(self):
        lost = self.candidate()
        self.assertEqual(self.request()["items"], [])
        records = []
        for _ in range(11):
            body = self.candidate()
            records.append((body, self.request(CONFIRM, body)))
        self.assertEqual(self.request(CONFIRM, lost, 410)["code"], "result_expired")
        first, saved = records[0]
        self.request(first["downloads"]["pdfUrl"], status=404)
        self.assertEqual(self.request(CONFIRM, first), saved)
        old = self.service.server_port
        self.stop()
        self.start()
        self.assertNotEqual(self.service.server_port, old)
        self.assertEqual(len(self.request()["items"]), 11)
        for body, record in records:
            self.assertEqual(self.request(BASE + "/" + record["id"]), record)
            self.assertEqual(self.request(CONFIRM, body), record)
            for fmt, url in record["downloads"].items():
                self.assertEqual(self.request(url), body["downloads"][fmt].encode())

    def test_atomic_failure(self):
        previous = self.request(CONFIRM, self.candidate())
        current = self.candidate()
        with self.service.library.connect() as db:
            db.execute("""CREATE TRIGGER fail BEFORE INSERT ON assets
                WHEN NEW.name LIKE '%.musicxml' BEGIN SELECT RAISE(ABORT,'full'); END""")
        self.assertEqual(self.request(CONFIRM, current, 503)["code"], "library_unavailable")
        with self.service.library.connect() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM assets").fetchone()[0], 2)
            db.execute("DROP TRIGGER fail")
        self.assertEqual([v["id"] for v in self.request()["items"]], [previous["id"]])
        self.assertEqual(self.request(BASE + "/" + previous["id"]), previous)
        for url in current["downloads"].values():
            self.assertEqual(self.request(url), url.encode())
        self.request(CONFIRM, current)

    def test_concurrent_confirmation_rename_and_delete(self):
        body = self.candidate()
        with ThreadPoolExecutor(4) as pool:
            copies = list(pool.map(lambda _: self.request(CONFIRM, body), range(4)))
        self.assertTrue(all(item == copies[0] for item in copies))
        self.assertEqual(len(self.request()["items"]), 1)
        path = BASE + "/" + body["resultId"]
        for name in (" ", "x"*81, "a\nb", 1):
            self.request(path + "/rename", {"name": name}, 400)
        external = self.path.with_name("practice.pdf")
        pdf = copies[0]["downloads"]["pdfUrl"]
        external.write_bytes(self.request(pdf))
        self.request(path + "/rename", {"name": str(external)})
        self.assertEqual(self.request(CONFIRM, body)["name"], str(external))
        other = self.request(CONFIRM, dict(self.candidate(), name=str(external)))
        self.request(path + "/delete", {"path": str(external)}, 400)
        self.request(path + "/delete", {})
        self.request(path + "/delete", {}, 404)
        self.request(path, status=404)
        self.request(CONFIRM, body, 410)
        for url in copies[0]["downloads"].values():
            self.request(url, status=404)
        self.assertEqual(external.read_bytes(), self.request(body["downloads"]["pdfUrl"]))
        self.assertEqual(self.request(BASE + "/" + other["id"]), other)
        self.request(other["downloads"]["pdfUrl"])

    def test_request_validation(self):
        self.assertEqual(self.request("/api/status")["libraryVersion"], 1)
        body, other = self.candidate(), self.candidate()
        self.request(CONFIRM, body, 403, Origin="null")
        self.request(status=403, Host="localhost")
        for invalid in ([], {}, dict(body, resultId=other["resultId"]), dict(body, path="a"),
                        dict(body, downloads=dict(body["downloads"], pdfUrl="../file"))):
            self.request(CONFIRM, invalid, 400)
        self.assertEqual(self.request()["items"], [])
        self.request(CONFIRM, body)
        self.request(BASE + "/" + body["resultId"] + "/../library.sqlite3", status=404)
