#!/usr/bin/env python3
"""Serve one reviewed report on loopback. Never expose a directory or accept client paths."""

import argparse
import hashlib
import json
import os
import secrets
import stat
import subprocess
import sys
import threading
import time
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import NamedTuple

sys.dont_write_bytecode = True
MAX_BYTES = 16 * 1024 * 1024
REPORT_LIMIT = 256 * 1024**2
MAX_ROWS = 20000
TICKET_TTL = 300
IDLE_TIMEOUT = 60 * 60
PLAN_FILE = ".review-plan.json"
ACTIONS = {"keep", "move", "merge", "trash", "delete"}
POLICY = (
    "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; "
    "img-src data:; font-src data:; connect-src 'self'; frame-ancestors 'none'; frame-src 'none'; "
    "object-src 'none'; form-action 'none'; base-uri 'none'"
)
# Anonymous GET requests do not get a single byte of the user's actual report.
BOOT = """<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>文件体检</title>
<body><p>正在打开本地报告…</p>
<script>
(async () => {
  const token = new URLSearchParams(location.hash.slice(1)).get("token");
  try {
    if (!token) throw Error();
    const response = await fetch("/api/document", {
      method: "POST", headers: {"Content-Type":"application/json", "X-Neat-Token":token},
      body: "{}"
    });
    if (!response.ok) throw Error();
    const report = await response.text();
    document.open();
    document.write(report);
    document.close();
  } catch {
    document.body.textContent = "本地会话无效。请从原来的报告文件夹重新启动整理。";
  }
})();
</script></body></html>""".encode()


def encode(value):
    return json.dumps(
        value, ensure_ascii=True, allow_nan=False, separators=(",", ":")
    ).encode()


def unique(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("重复字段")
    return obj


def decode(data):
    return json.loads(data.decode("utf-8"), object_pairs_hook=unique)


def failure(message):
    return {"ok": False, "errors": [message], "operations": []}


def check(condition, message="请求格式不正确。"):
    if not condition:
        raise ValueError(message)


def read_local(path, max_bytes):
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    with os.fdopen(os.open(path, flags), "rb") as f:
        info = os.fstat(f.fileno())
        check(
            stat.S_ISREG(info.st_mode) and info.st_size <= max_bytes,
            "报告文件无效或过大。",
        )
        data = f.read(info.st_size + 1)
        check(len(data) == info.st_size, "文件已变化，请重开报告。")
        return data


def replace_private(path, data):
    temp = path.parent / (".review-" + secrets.token_hex(12))
    fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, "wb") as out:
            out.write(data)
            out.flush()
            os.fsync(out.fileno())
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def validate_plan(plan, items):
    """Check only the JSON contract here. Filesystem checks belong to prepare()."""
    check(
        isinstance(plan, list) and len(plan) <= MAX_ROWS, "方案最多可含 20,000 条记录。"
    )
    ids = set()
    for row in plan:
        check(isinstance(row, dict) and set(row) == {"id", "action", "folder"})
        check(all(isinstance(s, str) and "\x00" not in s for s in row.values()))
        check(
            row["id"] in items and row["id"] not in ids,
            "对象不在报告中，或方案内有重复项。",
        )
        check(row["action"] in ACTIONS and len(row["folder"]) <= 1024)
        ids.add(row["id"])
    return plan


def reveal(item):
    path = item["path"]
    check(sys.platform == "darwin", "仅在 Mac 上提供访达定位。")
    check(os.path.isabs(path) and os.path.lexists(path), "原位置不存在，请重新检查。")
    result = subprocess.run(
        ["/usr/bin/open", "-R", path],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        timeout=10,
        check=False,
    )
    check(result.returncode == 0, "访达未能定位该对象。")
    return {"ok": True, "errors": []}


class Preview(NamedTuple):
    ticket: str
    expires: float
    confirmation: str
    plan: list
    operations: list
    inventory: dict
    manual: bool


class Session:
    """All mutations are serialized by the HTTP server, including reading the saved plan."""

    def __init__(self, directory, actions, html="report.html"):
        self.directory = Path(directory).expanduser().resolve(strict=True)
        check(
            Path(html).name == html and html.lower().endswith(".html"),
            "只接受同目录的 HTML 文件名。",
        )
        self.html_path = self.directory / html
        self.manifest_path = self.directory / ".review.json"
        self.page = read_local(self.html_path, REPORT_LIMIT)
        raw = read_local(self.manifest_path, REPORT_LIMIT)
        self.manifest_hash = hashlib.sha256(raw).hexdigest()
        self.page_hash = hashlib.sha256(self.page).hexdigest()
        manifest = decode(raw)
        check(isinstance(manifest, dict) and isinstance(manifest.get("items"), dict))
        if "htmlSha256" in manifest:
            check(
                self.page_hash
                in (manifest["htmlSha256"], manifest.get("nextHtmlSha256")),
                "报告与操作清单不匹配，请重新生成。",
            )
        self.report_id = manifest["reportId"]
        check(isinstance(self.report_id, str) and self.report_id, "缺少报告编号。")
        self.items = manifest["items"]
        self.archive = manifest["archive"]
        self.trash = manifest["trash"]
        check(
            all(
                isinstance(p, str) and os.path.isabs(p)
                for p in (self.archive, self.trash)
            )
        )
        for row in self.items.values():
            check(
                isinstance(row, dict)
                and isinstance(row.get("path"), str)
                and os.path.isabs(row["path"])
                and "stamp" in row
                and "locked" in row
                and "_manual" not in row
            )
        self.actions = actions
        self.pending = self.rechecking = None
        self.plan_path = self.directory / PLAN_FILE
        self.completed = set()
        self._mark_done(manifest.get("completed", ()))
        self._read_results()
        # Earlier reports only saved a digest. Recover the fields actually
        # present in their verified HTML, never infer the old values from disk.
        self.offline = False
        self.manual_roots = {}
        if manifest.get("htmlSha256") and b'<script id="payload"' in self.page:
            import review_report

            data = review_report.read_payload(self.page.decode("utf-8"))
            check(data.get("reportId") == self.report_id, "报告编号不一致。")
            check(
                {r["id"] for r in data["items"]} == self.items.keys(),
                "报告中的项目不一致。",
            )
            for row in data["items"]:
                entry = self.items.get(row["id"])
                check(entry and row["path"] == entry["path"], "报告中的路径不一致。")
                if "facts" not in entry:
                    entry["legacy"] = {
                        k: row.get(k)
                        for k in ("type", "size", "modified", "created", "count")
                    }
            self.offline = "charts" in data
            self._mark_done(data.get("completed", ()))
            self.manual_roots = review_report.enable_manual(data)
            if self.offline and (
                b"function pendingView(" not in self.page
                or b"function cardDecision(" not in self.page
                or b"partPicker" not in self.page
                or b"manualCleanup" not in self.page
            ):
                self.page = review_report.render(data).encode("utf-8")

    def _sync_offline(self):
        """Publish a verified pair after execution without rewriting inventory rows."""
        if not self.offline:
            return
        import fcntl

        import review_report

        fd = os.open(self.directory, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)
            data = review_report.read_payload(self.page.decode("utf-8"))
            if self.completed == set(data.get("completed", ())):
                return
            data["completed"] = sorted(self.completed)
            html = review_report.render(data).encode("utf-8")
            digest = hashlib.sha256(html).hexdigest()
            raw = read_local(self.manifest_path, REPORT_LIMIT)
            check(hashlib.sha256(raw).hexdigest() == self.manifest_hash)
            manifest = decode(raw)
            manifest["htmlSha256"] = self.page_hash
            manifest["nextHtmlSha256"] = digest
            transition = review_report.encode(manifest).encode()
            manifest["htmlSha256"] = manifest.pop("nextHtmlSha256")
            final = review_report.encode(manifest).encode()
            check(max(len(html), len(transition), len(final)) <= REPORT_LIMIT)
            check(
                hashlib.sha256(read_local(self.html_path, REPORT_LIMIT)).hexdigest()
                == self.page_hash
            )
            # A crash between any two replacements leaves exactly one valid
            # HTML file, with a matching checksum in the active manifest.
            replace_private(self.manifest_path, transition)
            replace_private(self.html_path, html)
            replace_private(self.manifest_path, final)
            self.page, self.page_hash = html, digest
            self.manifest_hash = hashlib.sha256(final).hexdigest()
        finally:
            os.close(fd)

    def _mark_done(self, ids):
        paths = {self.items[k]["path"] for k in ids if k in self.items}
        if not paths:
            return
        for code, entry in self.items.items():
            path = entry["path"]
            while path:
                if path in paths:
                    self.completed.add(code)
                    break
                path = path.rpartition("/")[0]

    def _read_results(self):
        # A saved draft can outlive a successful run, even if another tab
        # saved it afterwards. Only completed actions in this report count.
        ids = set()
        for log in self.directory.glob("整理记录-*.jsonl"):
            for line in read_local(log, 256 * 1024**2).splitlines():
                try:
                    row = decode(line)
                except (ValueError, UnicodeError) as exc:
                    raise ValueError(
                        f"整理记录未写完整，请先核对「{log.name}」，避免重复执行。"
                    ) from exc
                check(isinstance(row, dict), "无法读取整理记录，请先核对执行结果。")
                if (
                    row.get("reportId") != self.report_id
                    or row.get("stage") != "result"
                ):
                    continue
                for op in row.get("operations", []):
                    code = op.get("id")
                    if code in self.items and self.items[code]["path"] == op.get(
                        "source"
                    ):
                        ids.add(code)
        if ids - self.completed:
            self._mark_done(ids)

    def _active(self, plan, *, manual=False):
        check(
            not any(v["id"] in self.completed for v in plan),
            "方案中有已处理的项目。请刷新页面，未完成的选择会保留。",
        )
        parts = [
            self.items[v["id"]]
            for v in plan
            if self.items[v["id"]].get("trashParent") and v["action"] != "keep"
        ]
        if parts or manual:
            from file_inventory import key

            check(
                manual
                or (
                    len(parts) == len(plan)
                    and all(v["action"] == "trash" and not v["folder"] for v in plan)
                ),
                "分开清理仅支持单独移到废纸篓。",
            )
            paths = {key(self.items[v["id"]]["path"]) for v in plan}
            for row in self.load_plan():
                path = key(self.items[row["id"]]["path"])
                check(
                    not any(
                        path == p
                        or path.startswith(p + "/")
                        or p.startswith(path + "/")
                        for p in paths
                    ),
                    f"与已选的「{Path(self.items[row['id']]['path']).name}」重叠，请先在整理方案中撤回该项。",
                )

    def load_plan(self):
        try:
            saved = decode(read_local(self.plan_path, MAX_BYTES * 2))
        except FileNotFoundError:
            return []
        check(
            isinstance(saved, dict) and saved.get("reportId") == self.report_id,
            "已存方案属于另一份报告，请先核对。",
        )
        rows = validate_plan(saved.get("plan"), self.items)
        return [row for row in rows if row["id"] not in self.completed]

    def save_plan(self, plan):
        data = encode({"reportId": self.report_id, "plan": plan})
        check(len(data) <= MAX_BYTES * 2, "保存内容过大，请减少方案项数。")
        replace_private(self.plan_path, data)

    def preview(self, plan):
        self.pending = self.rechecking = None
        self._read_results()
        self._active(plan)
        observed = {}
        result = self.actions.prepare(
            self.items, plan, self.archive, self.trash, observed=observed
        )
        if result.get("changes"):
            token = secrets.token_urlsafe(32)
            self.rechecking = (
                token,
                time.monotonic() + TICKET_TTL,
                plan,
                observed,
                result["changes"],
            )
            return dict(result, errors=[], recheckToken=token)
        return self._ticket(plan, self.items, result)

    def manual_preview(self, owner, plan):
        """Authorize only a displayed project or its registered direct children."""
        self.pending = self.rechecking = None
        self._read_results()
        check(
            isinstance(owner, str)
            and owner in self.manual_roots
            and owner not in self.completed,
            "请在报告中选择仍待处理的项目。",
        )
        row = self.manual_roots[owner]
        root = self.items[owner]
        path = Path(root["path"])
        check(
            root["locked"]
            and path != self.directory
            and path not in self.directory.parents,
            "请保留当前报告所在目录。",
        )
        check(
            plan
            and len({v["action"] for v in plan}) == 1
            and plan[0]["action"] in ("trash", "delete")
            and all(not v["folder"] for v in plan),
            "请选择一种清理方式。",
        )
        whole = len(plan) == 1 and plan[0]["id"] == owner
        if not whole:
            for v in plan:
                code = v["id"]
                entry = self.items[code]
                check(
                    code in row.get("trashParts", ())
                    and code in root.get("trashParts", ())
                    and entry.get("trashParent") == owner
                    and Path(entry["path"]).parent == path,
                    "请只选整个项目，或单独勾选其中的文件夹。",
                )
        self._active(plan, manual=True)
        reviewed, summary = {}, []
        for v in plan:
            code = v["id"]
            entry = self.items[code]
            source = Path(entry["path"])
            try:
                digest, facts, created = self.actions.inspect_manual(source)
            except FileNotFoundError as exc:
                raise ValueError(
                    f"原位置找不到「{source.name}」或其中的文件，请核对后重试。"
                ) from exc
            reviewed[code] = {
                "path": str(source),
                "stamp": digest,
                "facts": facts,
                "_manual": True,
            }
            files = [f[2] for f in facts.values() if stat.S_ISREG(f[6])]
            links = sum(stat.S_ISLNK(f[6]) for f in facts.values())
            repos = [Path(k).parent for k in facts if Path(k).name == ".git"]
            previous = entry.get("legacy", {}).get("created")
            if previous and created and abs(previous - created) > 0.000001:
                summary.append(
                    f"「{source.name}」的创建时间变了，原位置可能换过文件夹。请在访达核对当前内容。"
                )
            summary.append(
                f"「{source.name}」当前有 {len(files):,} 份文件，合计 {sum(files) / 1024**2:,.1f} MiB。"
            )
            if repos:
                names = "、".join(p.name or source.name for p in repos[:10])
                summary.append(
                    f"包括 {len(repos)} 个代码仓库及其中的本地改动（{names}{' 等' if len(repos) > 10 else ''}）。"
                )
            if links:
                summary.append(
                    f"含 {links} 个软链接，只处理链接本身，不追踪链接指向的文件。"
                )
            if entry.get("stamp") and digest != entry["stamp"]:
                from review_changes import describe

                details = describe(entry.get("facts"), facts, entry.get("legacy"))
                summary.append(f"「{source.name}」自体检后有变化。")
                summary.extend(details)
        note = row.get("manualNote" if whole else "trashNote")
        if note:
            summary.append(note)
        result = self.actions.prepare(reviewed, plan, self.archive, self.trash)
        return self._ticket(plan, reviewed, dict(result, manual=True, summary=summary))

    def recheck(self, plan, token):
        """Only accept the exact observations shown by a previous failed preview."""
        request, self.rechecking = self.rechecking, None
        self.pending = None
        if not request or time.monotonic() >= request[1]:
            return dict(failure("核验已过期，请重新预览。"), expired=True)
        expected, _, previous, observed, changes = request
        check(
            isinstance(token, str)
            and secrets.compare_digest(token.encode(), expected.encode())
            and previous == plan,
            "方案或文件状态已更新，请重新预览。",
        )
        self._read_results()
        self._active(plan)
        # Never modify the original inventory, locks, draft or report on disk.
        reviewed = self.items.copy()
        for code, stamp in observed.items():
            reviewed[code] = dict(self.items[code], stamp=stamp)
        result = self.actions.prepare(reviewed, plan, self.archive, self.trash)
        if result.get("changes"):
            # A second change or a remaining blocker must not silently replace
            # what the person saw. Rebuild the whole comparison from the report.
            return self.preview(plan)
        result["changes"] = [x for x in changes if x["id"] in observed]
        return self._ticket(plan, reviewed, result)

    def _ticket(self, plan, reviewed, result):
        if not result["ok"]:
            return result
        if not result["operations"]:
            return failure("请先选择要整理的项目。仅标记保留时，保存方案即可。")
        word = (
            "永久删除" if any(row["action"] == "delete" for row in plan) else "确认整理"
        )
        if any(
            self.items[row["id"]].get("trashParent") and row["action"] == "trash"
            for row in plan
        ):
            word = "移到废纸篓"
        if result.get("manual"):
            target = (
                Path(result["operations"][0]["source"]).name
                if len(plan) == 1
                else f"{len(plan)} 项"
            )
            word = (
                "永久删除 " + target if plan[0]["action"] == "delete" else "移到废纸篓"
            )
        ticket = secrets.token_urlsafe(32)
        self.pending = Preview(
            ticket,
            time.monotonic() + TICKET_TTL,
            word,
            plan,
            result["operations"],
            reviewed,
            bool(result.get("manual")),
        )
        return dict(
            result, ticket=ticket, expiresIn=TICKET_TTL, requiredConfirmation=word
        )

    def execute(self, data):
        pending, self.pending = self.pending, None
        check(pending is not None, "请先重新预览。")
        ticket, until, word, plan, expected, reviewed, manual = pending
        check(
            time.monotonic() < until
            and isinstance(data["ticket"], str)
            and secrets.compare_digest(ticket.encode(), data["ticket"].encode()),
            "预览已失效，请重新预览。",
        )
        check(
            plan == data["plan"] and data["confirmation"] == word,
            "方案或确认文字与预览不符，请重新预览。",
        )
        self._read_results()
        self._active(plan, manual=manual)
        current = self.actions.prepare(reviewed, plan, self.archive, self.trash)
        if manual and not current["ok"]:
            return dict(current, manual=True)
        if current.get("changes"):
            fresh = self.preview(plan)
            if not fresh["ok"]:
                return fresh
            self.pending = None
            return failure("文件在确认时再次变化。本次未执行，请重新预览。")
        if not current["ok"]:
            return current
        check(current["operations"] == expected, "实际路径已改变，请重新预览。")
        name = (
            "整理记录-"
            + datetime.now().strftime("%Y%m%d-%H%M%S-")
            + secrets.token_hex(5)
            + ".jsonl"
        )
        # Fail closed if an audit trail cannot be started. Preserve it even if an
        # operation is interrupted or its final outcome cannot be written.
        fd = os.open(self.directory / name, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        with os.fdopen(fd, "wb") as log:

            def record(stage, result):
                log.write(
                    encode(
                        {
                            "stage": stage,
                            "time": datetime.now().astimezone().isoformat(),
                            "reportId": self.report_id,
                            **result,
                        }
                    )
                    + b"\n"
                )
                log.flush()
                os.fsync(log.fileno())

            record("planned", {"operations": expected})
            try:
                outcome = self.actions.execute(
                    reviewed,
                    plan,
                    self.archive,
                    self.trash,
                    confirm_delete=word == "永久删除"
                    or (manual and word.startswith("永久删除 ")),
                )
            except Exception:  # noqa: BLE001 - always attempt to record an interrupted batch
                outcome = failure("执行中断。请核对本地记录与实际位置，不要重复执行。")
            try:
                record("result", outcome)
            except OSError:
                outcome.setdefault("errors", []).append(
                    "执行结果未能写入日志，请核对实际位置。"
                )
                outcome["ok"] = False
        completed = {op["id"] for op in outcome["operations"]}
        if completed:
            self._mark_done(completed)
            try:
                if not manual and not any(
                    self.items[i].get("trashParent") for i in completed
                ):
                    self.save_plan(self.load_plan())
            except (OSError, ValueError):
                outcome.setdefault("errors", []).append(
                    "保存方案未更新，请按执行结果重新核对。"
                )
                outcome["ok"] = False
            try:
                self._sync_offline()
            except Exception:  # noqa: BLE001 - preserve the real outcome if rendering fails
                outcome.setdefault("errors", []).append(
                    "离线页未同步，请使用本机模式查看剩余项。已完成的操作无需重复执行。"
                )
        return (
            dict(outcome, log=name, manual=True) if manual else dict(outcome, log=name)
        )

    def handle(self, path, data):
        check(isinstance(data, dict))
        keys = set(data)
        if path == "/api/document" and not data:
            return self.page
        if path == "/api/state" and keys in (set(), {"plan"}):
            self._read_results()
            plan = self.load_plan()
            if keys:
                plan = validate_plan(data["plan"], self.items)
                check(
                    not any(
                        self.items[v["id"]].get("trashParent") and v["action"] != "keep"
                        for v in plan
                    ),
                    "分开清理的操作不能写入普通方案。",
                )
                self._active(plan)
                self.save_plan(plan)
                if self.pending and self.pending.plan != plan:
                    self.pending = None
                if self.rechecking and self.rechecking[2] != plan:
                    self.rechecking = None
            return {
                "ok": True,
                "errors": [],
                "plan": plan,
                "completed": sorted(self.completed),
            }
        if path == "/api/reveal" and keys == {"id"}:
            check(isinstance(data["id"], str) and data["id"] in self.items)
            return reveal(self.items[data["id"]])
        if path == "/api/preview" and keys == {"plan"}:
            return self.preview(validate_plan(data["plan"], self.items))
        if path == "/api/cleanup" and keys == {"id", "plan"}:
            try:
                return self.manual_preview(
                    data["id"], validate_plan(data["plan"], self.items)
                )
            except (OSError, ValueError, RecursionError) as exc:
                return dict(failure(self.actions.issue(exc)), manual=True)
        if path == "/api/recheck" and keys == {"plan", "recheckToken"}:
            return self.recheck(
                validate_plan(data["plan"], self.items), data["recheckToken"]
            )
        if path == "/api/execute" and keys == {"plan", "ticket", "confirmation"}:
            if self.pending and self.pending.manual:
                try:
                    return self.execute(data)
                except ValueError as exc:
                    return dict(failure(str(exc)), manual=True)
            return self.execute(data)
        raise ValueError("未知操作或字段。")


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass  # Never log request lines or session data.

    def setup(self):
        super().setup()
        self.connection.settimeout(15)

    def answer(self, payload, status=200):
        html = isinstance(payload, bytes)
        raw = payload if html else encode(payload)
        self.send_response(status)
        self.send_header(
            "Content-Type",
            ("text/html" if html else "application/json") + "; charset=utf-8",
        )
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Content-Security-Policy", POLICY)
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("Cross-Origin-Opener-Policy", "same-origin")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(raw)

    def field(self, name):
        values = self.headers.get_all(name) or []
        return values[0] if len(values) == 1 else ""

    def do_GET(self):
        if self.field("Host") == self.server.host and self.path == "/":
            return self.answer(BOOT)
        self.answer(failure("页面不存在。"), 404)

    def do_POST(self):
        srv = self.server
        if (
            self.field("Host") != srv.host
            or self.field("Origin") != srv.origin
            or not secrets.compare_digest(
                self.field("X-Neat-Token").encode(), srv.token.encode()
            )
        ):
            return self.answer(failure("会话无效，请重新打开本地报告。"), 403)
        mime = self.field("Content-Type").split(";", 1)[0].lower().strip()
        size = self.field("Content-Length")
        if (
            mime != "application/json"
            or not size.isascii()
            or not size.isdigit()
            or len(size) > 9
            or not 0 < int(size) <= MAX_BYTES
            or "Transfer-Encoding" in self.headers
            or "Content-Encoding" in self.headers
        ):
            return self.answer(failure("请求必须是长度合法的 JSON。"), 400)
        try:
            raw = self.rfile.read(int(size))
            check(len(raw) == int(size))
            data = decode(raw)
            with srv.guard:
                check(not srv.closing.is_set(), "本地会话已关闭。")
                srv.last_used = time.monotonic()
                if self.path == "/api/close" and data == {}:
                    result = {"ok": True, "errors": []}
                    srv.closing.set()
                else:
                    result = srv.session.handle(self.path, data)
                srv.last_used = time.monotonic()
        except (UnicodeError, json.JSONDecodeError, RecursionError):
            return self.answer(failure("无法识别这份 JSON。"), 400)
        except ValueError as exc:
            return self.answer(failure(str(exc)), 400)
        except Exception:  # noqa: BLE001 - never send internal errors through the API
            return self.answer(
                failure("本地操作未能完成。请核对报告目录、文件状态和执行记录。"), 500
            )
        self.answer(result)


class ReviewServer(ThreadingHTTPServer):
    daemon_threads = False

    def __init__(self, session):
        self.session = session
        self.token = secrets.token_urlsafe(32)
        self.guard = threading.Lock()
        self.closing = threading.Event()
        self.last_used = time.monotonic()
        super().__init__(("127.0.0.1", 0), Handler)
        self.host = "127.0.0.1:" + str(self.server_port)
        self.origin = "http://" + self.host
        self.url = self.origin + "/#token=" + self.token
        self.timeout = 0.5

    def handle_error(self, request, client_address):
        pass  # No request details or local filenames on stderr.

    def serve(self, idle=IDLE_TIMEOUT):
        while not self.closing.is_set():
            self.handle_request()
            if time.monotonic() - self.last_used >= idle:
                with self.guard:
                    if time.monotonic() - self.last_used >= idle:
                        self.closing.set()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", help="含 .review.json 的本地报告目录")
    parser.add_argument(
        "--html", default="report.html", help="同目录的报告 HTML 文件名"
    )
    parser.add_argument(
        "--no-open",
        action="store_true",
        help="不启动浏览器，只在当前终端输出临时访问链接",
    )
    args = parser.parse_args(argv)
    if __package__:
        from . import organize_actions as actions
    else:
        import organize_actions as actions
    try:
        with ReviewServer(Session(args.directory, actions, args.html)) as server:
            if args.no_open:
                print(server.url, flush=True)
            else:
                print("本地整理已启动。关闭时请按 Ctrl+C，闲置一小时也会自动退出。")
                if sys.platform == "darwin":
                    subprocess.run(
                        ["/usr/bin/open", server.url],
                        check=True,
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                    )
                else:
                    import webbrowser

                    if not webbrowser.open(server.url):
                        raise OSError("浏览器未启动")
            server.serve()
    except KeyboardInterrupt:
        return 0
    except (OSError, KeyError, ValueError, TypeError, subprocess.SubprocessError):
        parser.exit(
            2, "无法安全启动。请核对报告目录、HTML 和操作清单，必要时重新生成。\n"
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
