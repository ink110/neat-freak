"""Loopback tests. All file operations, Finder and browser launches are mocked."""

import hashlib
import http.client
import io
import json
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, mock

import review_server as bridge


class ReviewBridge(TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.dir = Path(temp.name).resolve()
        self.page = b"<!doctype html><title>Synthetic private test</title>"
        (self.dir / "report.html").write_bytes(self.page)
        self.items = {}
        for target in ("one", "two"):
            path = self.dir / target
            path.write_bytes(b"synthetic")
            self.items[target] = {
                "path": str(path),
                "stamp": "example",
                "locked": "",
                "size": 9,
            }
        self.manifest = {
            "reportId": "synthetic-id",
            "archive": str(self.dir),
            "trash": str(self.dir),
            "items": self.items,
            "htmlSha256": hashlib.sha256(self.page).hexdigest(),
        }
        (self.dir / ".review.json").write_bytes(bridge.encode(self.manifest))
        self.actions = mock.Mock()
        self.plan = [
            {"id": "one", "action": "delete", "folder": ""},
            {"id": "two", "action": "keep", "folder": ""},
        ]
        self.ops = [
            {
                "id": "one",
                "action": "delete",
                "source": self.items["one"]["path"],
                "destination": "",
            }
        ]
        self.actions.prepare.return_value = {
            "ok": True,
            "operations": self.ops,
            "errors": [],
        }
        self.actions.execute.return_value = {
            "ok": True,
            "operations": self.ops,
            "errors": [],
        }
        self.session = bridge.Session(self.dir, self.actions)
        self.server = bridge.ReviewServer(self.session)
        self.server.timeout = 0.02
        self.thread = threading.Thread(target=self.server.serve)
        self.thread.start()
        self.addCleanup(self.stop)

    def stop(self):
        self.server.closing.set()
        self.thread.join(timeout=2)
        self.server.server_close()
        self.assertFalse(self.thread.is_alive())
        self.assertEqual((self.dir / "one").read_bytes(), b"synthetic")
        self.assertEqual((self.dir / "two").read_bytes(), b"synthetic")

    def request(self, path, obj=None, method="POST", extra=None):
        conn = http.client.HTTPConnection(*self.server.server_address, timeout=3)
        try:
            headers = {
                "Content-Type": "application/json",
                "Origin": self.server.origin,
                "X-Neat-Token": self.server.token,
            }
            headers.update(extra or {})
            body = obj if isinstance(obj, bytes) else bridge.encode(obj or {})
            conn.request(
                method, path, body=body if method == "POST" else None, headers=headers
            )
            response = conn.getresponse()
            value = response.read()
            if response.getheader("Content-Type", "").startswith("application/json"):
                value = json.loads(value)
            self.assertEqual(response.getheader("Cache-Control"), "no-store")
            self.assertIn(
                "frame-ancestors 'none'", response.getheader("Content-Security-Policy")
            )
            self.assertIsNone(response.getheader("Access-Control-Allow-Origin"))
            return response.status, value
        finally:
            conn.close()

    def post(self, api, obj=None):
        return self.request("/api/" + api, obj)[1]

    def preview(self):
        preview = self.post("preview", {"plan": self.plan})
        self.assertTrue(preview["ok"])
        return {
            "ticket": preview["ticket"],
            "plan": self.plan,
            "confirmation": preview["requiredConfirmation"],
        }

    def test_report_is_private_and_no_static_files(self):
        self.assertEqual(self.server.server_address[0], "127.0.0.1")
        self.assertTrue(self.server.url.endswith("/#token=" + self.server.token))
        code, html = self.request("/", method="GET")
        self.assertEqual(code, 200)
        self.assertNotIn(self.page, html)
        self.assertNotIn(self.server.token.encode(), html)
        self.assertIn(b"/api/document", html)
        for path in (
            "/.review.json",
            "/report.html",
            "/api/document",
            "/one",
            "/../one",
        ):
            self.assertEqual(self.request(path, method="GET")[0], 404)
        self.assertEqual(self.post("document"), self.page)

    def test_host_origin_token_and_json_checks(self):
        for header in (
            {"Host": "other-site.invalid"},
            {"Origin": "null"},
            {"Origin": ""},
            {"Origin": "https://example.org"},
            {"X-Neat-Token": ""},
        ):
            self.assertEqual(self.request("/api/document", extra=header)[0], 403)
        for header in (
            {"Content-Type": "text/plain"},
            {"Transfer-Encoding": "chunked"},
            {"Content-Length": "99999999999"},
        ):
            self.assertEqual(self.request("/api/document", extra=header)[0], 400)
        for body in (b"invalid", b'{"plan":[],"plan":[]}', b"[]", b"\xff"):
            self.assertEqual(self.request("/api/state", body)[0], 400)
        self.assertEqual(self.request("/api/unknown")[0], 400)
        self.actions.prepare.assert_not_called()
        self.actions.execute.assert_not_called()

    def test_incomplete_saved_plan_and_invalid_data(self):
        self.assertEqual(self.post("state")["plan"], [])
        unfinished = [{"id": "one", "action": "merge", "folder": ""}]
        self.assertTrue(self.post("state", {"plan": unfinished})["ok"])
        self.assertEqual(bridge.Session(self.dir, self.actions).load_plan(), unfinished)
        for rows in (
            [dict(unfinished[0], action="anything")],
            [dict(unfinished[0], id="not-in-report")],
            [dict(unfinished[0], path="/not/allowed")],
            unfinished * 2,
            unfinished * 20001,
        ):
            self.assertFalse(self.post("state", {"plan": rows})["ok"])
        self.assertEqual(self.post("state")["plan"], unfinished)
        self.assertTrue(self.post("state", {"plan": []})["ok"])
        self.assertEqual(self.post("state")["plan"], [])
        self.actions.prepare.assert_not_called()
        self.actions.execute.assert_not_called()

    def test_saved_plan_does_not_follow_links_or_cross_reports(self):
        path = self.dir / bridge.PLAN_FILE
        path.symlink_to(self.dir / "one")
        self.assertFalse(self.post("state", {"plan": self.plan})["ok"])
        path.unlink()
        path.write_bytes(bridge.encode({"reportId": "other", "plan": []}))
        self.assertFalse(self.post("state", {"plan": self.plan})["ok"])
        self.assertEqual(json.loads(path.read_text())["reportId"], "other")

    def test_wrong_confirmation_stale_replaced_ticket_and_changed_plan(self):
        request = self.preview()
        self.assertEqual(request["confirmation"], "永久删除")
        for patch in (
            {"confirmation": "确认整理"},
            {"plan": self.plan[:1]},
            {"ticket": "wrong"},
        ):
            req = self.preview()
            self.assertFalse(self.post("execute", {**req, **patch})["ok"])
            self.assertFalse(self.post("execute", req)["ok"])
        self.preview()
        self.assertFalse(self.post("execute", request)["ok"])
        with mock.patch.object(bridge, "TICKET_TTL", -1):
            req = self.preview()
        self.assertFalse(self.post("execute", req)["ok"])
        req = self.preview()
        self.post("state", {"plan": []})
        self.assertFalse(self.post("execute", req)["ok"])
        self.actions.execute.assert_not_called()
        self.assertFalse(list(self.dir.glob("*.jsonl")))

    def test_preflight_rechecked_before_execution(self):
        req = self.preview()
        self.actions.prepare.return_value = {
            "ok": True,
            "operations": [dict(self.ops[0], destination="changed")],
        }
        self.assertFalse(self.post("execute", req)["ok"])
        req = self.preview()
        self.actions.prepare.return_value = bridge.failure("changed")
        self.assertFalse(self.post("execute", req)["ok"])
        self.assertFalse(self.post("preview", {"plan": self.plan})["ok"])
        self.actions.execute.assert_not_called()

    def test_execute_once_persists_kept_items_and_records_result(self):
        self.post("state", {"plan": self.plan})
        req = self.preview()
        with ThreadPoolExecutor(max_workers=2) as pool:
            answers = list(pool.map(lambda _: self.post("execute", req), range(2)))
        self.assertEqual(sum(bool(x["ok"]) for x in answers), 1)
        self.actions.execute.assert_called_once_with(
            self.items, self.plan, str(self.dir), str(self.dir), confirm_delete=True
        )
        self.assertEqual(self.post("state")["plan"], self.plan[1:])
        raw = (self.dir / next(x["log"] for x in answers if x["ok"])).read_text()
        self.assertNotIn(req["ticket"], raw)
        self.assertNotIn(self.server.token, raw)
        self.assertEqual(
            [json.loads(line)["stage"] for line in raw.splitlines()],
            ["planned", "result"],
        )

    def test_non_delete_confirmation_and_partial_result(self):
        self.plan = [{"id": i, "action": "move", "folder": "资料"} for i in self.items]
        ops = [
            dict(row, source=self.items[row["id"]]["path"], destination="example")
            for row in self.plan
        ]
        self.actions.prepare.return_value = {
            "ok": True,
            "operations": ops,
            "errors": [],
        }
        self.actions.execute.return_value = {
            "ok": False,
            "operations": ops[:1],
            "errors": ["error"],
        }
        self.post("state", {"plan": self.plan})
        req = self.preview()
        self.assertEqual(req["confirmation"], "确认整理")
        outcome = self.post("execute", req)
        self.assertEqual(outcome["operations"], ops[:1])
        self.assertFalse(self.actions.execute.call_args.kwargs["confirm_delete"])
        self.assertEqual(self.post("state")["plan"], self.plan[1:])

    def test_reveal_uses_finder_only_and_server_known_path(self):
        with (
            mock.patch.object(bridge.sys, "platform", "darwin"),
            mock.patch.object(bridge.subprocess, "run") as run,
        ):
            run.return_value.returncode = 0
            self.assertFalse(self.post("reveal", {"id": "other"})["ok"])
            self.assertFalse(self.post("reveal", {"id": "one", "path": "other"})["ok"])
            self.assertTrue(self.post("reveal", {"id": "one"})["ok"])
            self.assertEqual(run.call_count, 1)
            self.assertEqual(
                run.call_args.args[0],
                ["/usr/bin/open", "-R", self.items["one"]["path"]],
            )

    def test_no_open_and_alternate_html(self):
        (self.dir / "开始整理.html").write_bytes(self.page)
        with (
            mock.patch.dict(sys.modules, {"organize_actions": self.actions}),
            mock.patch.object(bridge.ReviewServer, "serve"),
            mock.patch.object(bridge.subprocess, "run") as run,
            redirect_stdout(io.StringIO()) as out,
        ):
            self.assertEqual(
                bridge.main([str(self.dir), "--no-open", "--html", "开始整理.html"]), 0
            )
            run.assert_not_called()
        self.assertRegex(out.getvalue(), r"^http://127\.0\.0\.1:\d+/#token=[\w-]+\n$")
        with self.assertRaises(ValueError):
            bridge.Session(self.dir, self.actions, "../report.html")
        (self.dir / "report.html").write_bytes(b"modified")
        with self.assertRaises(ValueError):
            bridge.Session(self.dir, self.actions)

    def test_idle_and_explicit_close(self):
        with bridge.ReviewServer(self.session) as idle:
            idle.timeout = 0.01
            idle.serve(idle=0.001)
            self.assertTrue(idle.closing.is_set())
        self.assertTrue(self.post("close")["ok"])
        self.thread.join(timeout=2)
        self.assertFalse(self.thread.is_alive())
