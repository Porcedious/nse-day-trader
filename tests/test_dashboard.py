"""app/server.py: local only, token + origin for every change, allow-listed tools, files read only."""

import json
import os
import sys
import threading
import unittest
import urllib.error
import urllib.request

import helpers

sys.path.insert(0, os.path.join(helpers.ROOT, "app"))
import server as SV  # noqa: E402


class Server(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = SV.http.server.ThreadingHTTPServer(("127.0.0.1", 0), SV.Handler)
        cls.port = cls.srv.server_address[1]
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()

    def setUp(self):
        helpers.temp_journal(self)

    def req(self, path, method="GET", body=None, headers=None):
        r = urllib.request.Request("http://127.0.0.1:%d%s" % (self.port, path), method=method,
                                   data=json.dumps(body).encode() if body is not None else None, headers=headers or {})
        try:
            with urllib.request.urlopen(r, timeout=10) as resp:
                return resp.status, resp.read()
        except urllib.error.HTTPError as e:
            return e.code, e.read()

    def good(self, origin="http://localhost:%d"):
        return {"X-NDT-Token": SV.TOKEN, "Origin": origin % self.port, "Content-Type": "application/json"}

    def test_style_choice(self):
        import tempfile
        d = tempfile.mkdtemp()
        old = SV.STYLE_FILE
        SV.STYLE_FILE = os.path.join(d, "style.json")
        try:
            code, body = self.req("/api/run", "POST", {"tool": "lab-picks"}, self.good())
            self.assertEqual(code, 400)                     # no style chosen yet: nothing runs
            self.assertEqual(self.req("/api/style", "POST", {"style": "lowvol30"}, {})[0], 403)
            self.assertEqual(self.req("/api/style", "POST", {"style": "../../etc"}, self.good())[0], 400)
            code, body = self.req("/api/style", "POST", {"style": "lowvol30"}, self.good())
            self.assertEqual(code, 200)
            self.assertEqual(json.loads(self.req("/api/style")[1])["style"], "lowvol30")
        finally:
            SV.STYLE_FILE = old

    def test_report_upload(self):
        import base64
        import holdings as HO
        from ndt import journal
        old = HO.refresh
        HO.refresh = lambda: {}                       # keep the real data/holdings.json untouched
        try:
            csv_bytes = b"Client Code,XY99\n\nSymbol,Net Qty,Avg. Price\nSBC,81,60.10\n"
            body = {"filename": "holdings.csv", "content_b64": base64.b64encode(csv_bytes).decode()}
            self.assertEqual(self.req("/api/holdings/import", "POST", body, {})[0], 403)
            code, out = self.req("/api/holdings/import", "POST", body, self.good())
            self.assertEqual(code, 200)
            self.assertEqual(json.loads(out)["added"], 1)
            self.assertEqual([h["symbol"] for h in journal.holdings()], ["SBC"])
            big = {"filename": "x.csv", "content_b64": "A" * (8 * 1024 * 1024)}
            self.assertEqual(self.req("/api/holdings/import", "POST", big, self.good())[0], 400)
        finally:
            HO.refresh = old

    def test_page_carries_the_token(self):
        code, body = self.req("/")
        self.assertEqual(code, 200)
        self.assertIn(SV.TOKEN.encode(), body)

    def test_reads(self):
        code, body = self.req("/api/status")
        self.assertEqual(code, 200)
        self.assertIn("market", json.loads(body))
        self.assertEqual(self.req("/api/journal/suggestions")[0], 200)
        self.assertEqual(self.req("/api/nope")[0], 404)

    def test_changes_need_token_and_origin(self):
        for h in ({}, {"X-NDT-Token": SV.TOKEN}, dict(self.good(), Origin="http://evil.example"),
                  dict(self.good(), **{"X-NDT-Token": "wrong"})):
            self.assertEqual(self.req("/api/journal/notes", "POST", {"text": "x"}, h)[0], 403, h)
        code, body = self.req("/api/journal/notes", "POST", {"text": "first note"}, self.good())
        self.assertEqual(code, 200)
        code, _ = self.req("/api/journal/notes", "POST", {"text": "second"}, self.good("http://127.0.0.1:%d"))
        self.assertEqual(code, 200)

    def test_only_allowed_tools(self):
        code, body = self.req("/api/run", "POST", {"tool": "ticket.py approve"}, self.good())
        self.assertEqual(code, 400)
        code, body = self.req("/api/run", "POST", {"tool": "results", "symbol": "TCS; rm -rf ~"}, self.good())
        self.assertEqual(code, 400)
        self.assertNotIn("approve", " ".join(" ".join(v) for v in SV.RUN.values()))
        self.assertNotIn("paper-fill", " ".join(" ".join(v) for v in SV.RUN.values()))

    def test_decide_suggestion(self):
        from ndt import journal
        sid = journal.record_suggestion("scan_daily", "TCS", "t", {}, "s", "2026-10-23 close")
        code, body = self.req("/api/journal/suggestions/%d" % sid, "POST", {"status": "watching", "note": "n"}, self.good())
        self.assertEqual((code, json.loads(body)["status"]), (200, "watching"))
        code, _ = self.req("/api/journal/suggestions/%d" % sid, "POST", {"status": "bogus"}, self.good())
        self.assertEqual(code, 400)


if __name__ == "__main__":
    unittest.main()
