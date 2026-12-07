"""Live, agent-driven stateless phone E2E session over ADB.

Drives interactive flows directly against the connected Android device:
observe hierarchy/screenshot, act (tap/type/key/swipe/restart), wait, record scenarios,
and check LeakCanary on finish. Zero task-state or plan-gate coupling.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _vnext_common import ValidationError, atomic_write_json, read_json, state_root, utc_now, validate_id  # noqa: E402

STATUSES = ("PASS", "FAIL", "BLOCKED", "SKIPPED")
KEYS = {"BACK": "4", "ENTER": "66", "DEL": "67", "TAB": "61"}
SAFE_TEXT = re.compile(r"[A-Za-z0-9 @._+\-]{1,256}")
MAX_NODES = 90
MAX_SCENARIOS = 40
DEVICE_HUB_PILL = "[Android Device Hub](sidecar://android-cli-plugin/device-hub/)"


def adb_executable() -> str:
    found = shutil.which("adb")
    if found:
        return found
    for env in ("ANDROID_HOME", "ANDROID_SDK_ROOT"):
        root = os.environ.get(env)
        if root:
            candidate = Path(root) / "platform-tools" / ("adb.exe" if os.name == "nt" else "adb")
            if candidate.is_file():
                return str(candidate)
    raise ValidationError("ENV_BLOCKED: adb is unavailable on PATH/ANDROID_HOME; connect the SDK platform-tools.")


def _session_id(args) -> str:
    raw = str(getattr(args, "session", "") or getattr(args, "task_id", "") or "default").strip() or "default"
    return validate_id(raw, "session id")


def session_dir(repo: Path, session_id: str) -> Path:
    return state_root(repo) / "e2e" / validate_id(session_id, "session id")


def _load_session(repo: Path, session_id: str) -> tuple[dict, Path]:
    path = session_dir(repo, session_id) / "session.json"
    if not path.is_file():
        raise ValidationError(f"no phone E2E session '{session_id}'; run: python .agents/harness.py e2e start")
    return read_json(path), path


def _save(path: Path, session: dict) -> None:
    session["updated_at"] = utc_now()
    atomic_write_json(path, session)


def _bound_device(repo: Path, serial_arg: str | None = None) -> tuple[str, dict]:
    """Resolve the connected Android device matching project policy and package identity."""
    from _repo_files import matching_adb_serials
    try:
        from _product import APPLICATION_ID, DEVICE_TARGET_POLICY
    except ImportError:
        APPLICATION_ID = "com.example.app"
        DEVICE_TARGET_POLICY = "allow"
    phones = matching_adb_serials(policy=DEVICE_TARGET_POLICY)
    serial = serial_arg or (phones[0] if len(phones) == 1 else "")
    if serial not in phones:
        raise ValidationError("ENV_BLOCKED: connect exactly one policy-compatible device over adb (or pass --serial).")
    package = str(APPLICATION_ID or "")
    if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*(?:\.[A-Za-z][A-Za-z0-9_]*)+", package):
        package = "com.example.app"
    return serial, {"application_id": package, "target_user": "0"}


class Phone:
    def __init__(self, serial: str, package: str, user: str = "0"):
        if not re.fullmatch(r"[A-Za-z0-9_.:\-]{1,128}", serial):
            raise ValidationError("invalid device serial")
        self.adb = adb_executable()
        self.serial, self.package, self.user = serial, package, str(int(user))

    def call(self, args: list[str], timeout: float = 15, binary: bool = False):
        try:
            result = subprocess.run([self.adb, "-s", self.serial, *args], capture_output=True, timeout=timeout, check=False)
        except subprocess.TimeoutExpired as exc:
            raise ValidationError("ENV_BLOCKED: the phone did not answer in time (screen locked or adb stalled?)") from exc
        if result.returncode:
            detail = result.stderr.decode("utf-8", errors="replace").strip()[:200]
            raise ValidationError(f"ENV_BLOCKED: adb command failed on connected phone: {detail or 'no detail'}")
        return result.stdout if binary else result.stdout.decode("utf-8", errors="replace")

    def foreground(self) -> str:
        out = self.call(["shell", "dumpsys", "activity", "activities"], 10)
        for line in out.splitlines():
            if re.search(r"topResumedActivity|mResumedActivity", line):
                match = re.search(r"([A-Za-z0-9_.]+/[A-Za-z0-9_.$]+)", line)
                if match:
                    return match.group(1)
        return ""

    def nodes(self):
        from _adb_core import parse_ui_hierarchy
        raw = self.call(["exec-out", "uiautomator", "dump", "/dev/tty"], 20)
        nodes = parse_ui_hierarchy(raw)
        if not nodes:
            raise ValidationError(
                "ENV_BLOCKED: UI hierarchy unavailable (screen off/locked or secure window); "
                "unlock the phone and keep the screen on"
            )
        return nodes

    def screen_size(self) -> tuple[int, int]:
        match = re.search(r"(\d+)x(\d+)", self.call(["shell", "wm", "size"], 10).splitlines()[-1])
        return (int(match.group(1)), int(match.group(2))) if match else (1080, 2340)


def _flatten(nodes) -> list:
    flat = []

    def walk(items):
        for node in items:
            flat.append(node)
            walk(node.children)
    walk(nodes)
    return flat


def _meaningful(nodes) -> list[dict]:
    items = []
    for n in _flatten(nodes):
        if n.width <= 0 or n.height <= 0:
            continue
        if not (n.text or n.content_desc or n.resource_id or n.clickable):
            continue
        items.append({
            "id": n.resource_id,
            "text": n.text[:80],
            "desc": n.content_desc[:80],
            "class": n.class_name.rsplit(".", 1)[-1],
            "clickable": n.clickable,
            "enabled": n.enabled,
            "bounds": list(n.bounds),
        })
        if len(items) >= MAX_NODES:
            break
    return items


def _select(phone: Phone, args) -> tuple[int, int, dict]:
    if args.x is not None and args.y is not None:
        return int(args.x), int(args.y), {"x": int(args.x), "y": int(args.y)}
    from _adb_core import find_nodes
    nodes = phone.nodes()
    query = {}
    if args.resource_id:
        query["resource_id"] = args.resource_id
    elif args.text:
        query["text"] = args.text
    elif args.desc:
        query["desc"] = args.desc
    else:
        raise ValidationError("provide --resource-id, --text, --desc, or --x --y")
    found = [n for n in find_nodes(nodes, exact=False, **query) if n.width > 0 and n.height > 0]
    if not found:
        raise ValidationError(f"TARGET_NOT_FOUND: no visible element matches {query}; run `e2e observe` and pick another selector")
    if len(found) > 1 and args.index is None:
        raise ValidationError(f"AMBIGUOUS: {len(found)} elements match {query}; add --index 0..{len(found) - 1}")
    node = found[args.index or 0] if (args.index or 0) < len(found) else found[0]
    if not node.enabled:
        raise ValidationError(f"TARGET_DISABLED: {query} is visible but disabled")
    return node.center[0], node.center[1], {"text": node.text[:60], "id": node.resource_id, "desc": node.content_desc[:60]}


def _log(session: dict, action: str, detail: dict) -> None:
    session.setdefault("actions", []).append({"at": utc_now(), "action": action, **detail})
    session["actions"] = session["actions"][-400:]


def _tools() -> dict:
    android = shutil.which("android")
    tools = {"adb": True, "android_cli": bool(android), "screenshots": True}
    if android:
        tools["device_hub"] = DEVICE_HUB_PILL
    return tools


PROTOCOL = (
    "Drive the phone directly: (1) `e2e observe [--screenshot]`; (2) act via `e2e tap|type|key|swipe|wait|restart`; "
    "(3) record scenarios via `e2e add` / `e2e step`; (4) complete with `e2e finish`."
)


def cmd_start(repo: Path, args) -> dict:
    sid = _session_id(args)
    serial, app = _bound_device(repo, serial_arg=getattr(args, "serial", None))
    directory = session_dir(repo, sid)
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / "session.json"
    existing = read_json(path) if path.is_file() else None
    if existing and existing.get("state") != "FINISHED" and not args.restart:
        session = existing
        session["state"] = "RUNNING"
    else:
        session = {
            "schema_version": 2,
            "session_id": sid,
            "serial_sha256": hashlib.sha256(serial.encode()).hexdigest(),
            "application_id": app["application_id"],
            "target_user": app["target_user"],
            "state": "RUNNING",
            "started_at": utc_now(),
            "scenarios": [],
            "pending_developer": None,
            "actions": [],
        }
    phone = Phone(serial, app["application_id"], app["target_user"])
    session["foreground"] = phone.foreground()
    _save(path, session)
    return {
        "status": "RUNNING",
        "session_id": sid,
        "application_id": app["application_id"],
        "foreground": session["foreground"],
        "tools": _tools(),
        "scenarios": session["scenarios"],
        "session": str(path),
        "protocol": PROTOCOL,
    }


def _phone_for(repo: Path, args) -> tuple[dict, Path, Phone, str]:
    sid = _session_id(args)
    try:
        session, path = _load_session(repo, sid)
    except ValidationError as exc:
        if "no phone E2E session" not in str(exc) or args.action not in {"observe", "screenshot"}:
            raise
        cmd_start(repo, args)
        session, path = _load_session(repo, sid)
    if session.get("state") == "FINISHED" and args.action not in {"observe", "screenshot"}:
        raise ValidationError(f"E2E session '{sid}' already finished; restart with: python .agents/harness.py e2e start --restart")
    from _repo_files import matching_adb_serials
    phones = [s for s in matching_adb_serials(policy="allow") if hashlib.sha256(s.encode()).hexdigest() == session["serial_sha256"]]
    if len(phones) != 1:
        raise ValidationError("ENV_BLOCKED: the bound phone disconnected; reconnect it and retry.")
    return session, path, Phone(phones[0], session["application_id"], session.get("target_user") or "0"), sid


def _screenshot(phone: Phone, directory: Path, index: int) -> str:
    shots = directory / "screens"
    shots.mkdir(parents=True, exist_ok=True)
    target = shots / f"{index:04d}-{int(time.time())}.png"
    data = phone.call(["exec-out", "screencap", "-p"], 20, binary=True)
    if not data.startswith(b"\x89PNG"):
        raise ValidationError("ENV_BLOCKED: screenshot unavailable (secure window or locked screen)")
    target.write_bytes(data)
    for old in sorted(shots.glob("*.png"))[:-60]:
        old.unlink(missing_ok=True)
    return str(target)


def cmd_observe(repo: Path, args) -> dict:
    session, path, phone, _ = _phone_for(repo, args)
    foreground = phone.foreground()
    elements = _meaningful(phone.nodes())
    result = {"foreground": foreground, "in_app": foreground.startswith(session["application_id"] + "/"), "elements": elements}
    if args.screenshot:
        result["screenshot"] = _screenshot(phone, path.parent, len(session.get("actions") or []))
    _log(session, "observe", {"foreground": foreground, "elements": len(elements)})
    _save(path, session)
    return result


def cmd_tap(repo: Path, args) -> dict:
    session, path, phone, _ = _phone_for(repo, args)
    x, y, target = _select(phone, args)
    phone.call(["shell", "input", "tap", str(x), str(y)])
    time.sleep(0.6)
    _log(session, "tap", {"target": target})
    _save(path, session)
    return {"status": "DONE", "tapped": target, "foreground": phone.foreground()}


def cmd_type(repo: Path, args) -> dict:
    session, path, phone, _ = _phone_for(repo, args)
    value = str(args.value or "")
    if not SAFE_TEXT.fullmatch(value):
        raise ValidationError("type accepts 1..256 characters of [A-Za-z0-9 @._+-]; ask the developer for non-ASCII input")
    if args.resource_id or args.text or args.desc or args.x is not None:
        x, y, _ = _select(phone, args)
        phone.call(["shell", "input", "tap", str(x), str(y)])
        time.sleep(0.4)
    phone.call(["shell", "input", "text", value.replace(" ", "%s")])
    selector_hint = f"{args.resource_id or ''} {args.desc or ''} {args.text or ''}"
    is_sensitive = bool(re.search(r"pass|token|secret|key|otp|pin|cvv", selector_hint, re.I))
    log_meta: dict = {"length": len(value)}
    if not is_sensitive:
        log_meta["text_preview"] = value[:120]
    _log(session, "type", log_meta)
    _save(path, session)
    return {"status": "DONE", "typed_length": len(value)}


def cmd_key(repo: Path, args) -> dict:
    session, path, phone, _ = _phone_for(repo, args)
    phone.call(["shell", "input", "keyevent", KEYS[args.name]])
    time.sleep(0.5)
    _log(session, "key", {"name": args.name})
    _save(path, session)
    return {"status": "DONE", "key": args.name, "foreground": phone.foreground()}


def cmd_swipe(repo: Path, args) -> dict:
    session, path, phone, _ = _phone_for(repo, args)
    width, height = phone.screen_size()
    cx, cy = width // 2, height // 2
    dx, dy = {"up": (0, -height // 3), "down": (0, height // 3), "left": (-width // 3, 0), "right": (width // 3, 0)}[args.direction]
    phone.call(["shell", "input", "swipe", str(cx - dx // 2), str(cy - dy // 2), str(cx + dx // 2), str(cy + dy // 2), "300"])
    time.sleep(0.5)
    _log(session, "swipe", {"direction": args.direction})
    _save(path, session)
    return {"status": "DONE", "direction": args.direction}


def cmd_wait(repo: Path, args) -> dict:
    session, path, phone, _ = _phone_for(repo, args)
    seconds = max(0.2, min(float(args.seconds or 2), 20))
    if not args.until_text and not args.until_id:
        time.sleep(seconds)
        return {"status": "DONE", "waited": seconds}
    from _adb_core import find_nodes
    deadline = time.monotonic() + seconds
    query = {"text": args.until_text} if args.until_text else {"resource_id": args.until_id}
    while True:
        if find_nodes(phone.nodes(), exact=False, **query):
            _log(session, "wait", {"found": True, "query": query})
            _save(path, session)
            return {"status": "FOUND", "query": query}
        if time.monotonic() >= deadline:
            return {"status": "NOT_FOUND", "query": query, "waited": seconds}
        time.sleep(0.7)


def cmd_restart(repo: Path, args) -> dict:
    session, path, phone, _ = _phone_for(repo, args)
    phone.call(["shell", "am", "force-stop", "--user", phone.user, phone.package])
    phone.call(["shell", "monkey", "-p", phone.package, "-c", "android.intent.category.LAUNCHER", "1"], 20)
    time.sleep(2.5)
    _log(session, "restart", {})
    _save(path, session)
    return {"status": "DONE", "foreground": phone.foreground(), "note": "App data kept; process restarted."}


def cmd_screenshot(repo: Path, args) -> dict:
    session, path, phone, _ = _phone_for(repo, args)
    shot = _screenshot(phone, path.parent, len(session.get("actions") or []))
    _log(session, "screenshot", {"file": Path(shot).name})
    _save(path, session)
    return {"status": "DONE", "screenshot": shot}


def _scenario(session: dict, identity: str) -> dict:
    for item in session.get("scenarios") or []:
        if item["id"] == identity:
            return item
    raise ValidationError(f"unknown scenario {identity}")


def cmd_add(repo: Path, args) -> dict:
    sid = _session_id(args)
    session, path = _load_session(repo, sid)
    if len(session["scenarios"]) >= MAX_SCENARIOS:
        raise ValidationError("scenario limit reached (40)")
    item = {"id": f"S{len(session['scenarios']) + 1}", "title": str(args.title)[:300], "status": "PENDING"}
    session["scenarios"].append(item)
    _save(path, session)
    return {"status": "ADDED", "scenario": item}


def cmd_step(repo: Path, args) -> dict:
    sid = _session_id(args)
    session, path = _load_session(repo, sid)
    item = _scenario(session, args.scenario)
    item.update(status=args.status, observed=str(args.observed or "")[:600], recorded_at=utc_now())
    if args.screenshot:
        item["screenshot"] = str(args.screenshot)[:400]
    _save(path, session)
    pending = [s["id"] for s in session["scenarios"] if s["status"] == "PENDING"]
    return {"status": "RECORDED", "scenario": item, "remaining": pending}


def cmd_need_developer(repo: Path, args) -> dict:
    sid = _session_id(args)
    session, path = _load_session(repo, sid)
    item = _scenario(session, args.scenario)
    session["pending_developer"] = {"scenario": item["id"], "ask": str(args.ask)[:500], "at": utc_now()}
    item["status"] = "WAITING_DEVELOPER"
    _save(path, session)
    return {"status": "WAITING_FOR_DEVELOPER", "scenario": item["id"], "ask": args.ask}


def cmd_resume(repo: Path, args) -> dict:
    sid = _session_id(args)
    session, path = _load_session(repo, sid)
    pending = session.get("pending_developer")
    if not pending:
        return {"status": "RUNNING", "note": "nothing was waiting for developer"}
    item = _scenario(session, args.scenario or pending["scenario"])
    if item["status"] == "WAITING_DEVELOPER":
        item["status"] = "PENDING"
    item.setdefault("developer_assists", []).append({"ask": pending["ask"], "resumed_at": utc_now()})
    session["pending_developer"] = None
    _save(path, session)
    return {"status": "RUNNING", "scenario": item["id"]}


def cmd_status(repo: Path, args) -> dict:
    sid = _session_id(args)
    session, path = _load_session(repo, sid)
    return {"state": session["state"], "pending_developer": session.get("pending_developer"),
            "scenarios": session["scenarios"], "session": str(path)}


def cmd_finish(repo: Path, args) -> dict:
    sid = _session_id(args)
    session, path = _load_session(repo, sid)
    open_items = [s["id"] for s in session["scenarios"] if s["status"] in ("PENDING", "WAITING_DEVELOPER")]
    if open_items and not args.force:
        raise ValidationError(f"scenarios without a result: {', '.join(open_items)}; record them or pass --force")
    counts = {status: sum(1 for s in session["scenarios"] if s["status"] == status) for status in (*STATUSES, "PENDING", "WAITING_DEVELOPER")}
    verdict = "FAIL" if counts["FAIL"] else "BLOCKED" if (counts["BLOCKED"] or counts["PENDING"] or counts["WAITING_DEVELOPER"]) else "PASS"
    session.update(state="FINISHED", finished_at=utc_now(), verdict=verdict, counts=counts)
    rows = ["| # | Scenario | Result | Observed |", "|---|---|---|---|"]
    for s in session["scenarios"]:
        rows.append(f"| {s['id']} | {s['title'].replace('|', '/')} | {s['status']} | {str(s.get('observed') or '').replace('|', '/')} |")
    report = path.parent / "report.md"
    report.write_text("\n".join([f"# Phone E2E report — `{sid}`", "", f"- **Verdict**: {verdict}", "", *rows, ""]), encoding="utf-8", newline="\n")
    leak_summary: dict = {"status": "SKIPPED"}
    try:
        from static_health_bridge import check_device_leaks
        leak_summary = check_device_leaks(repo, application_id=str(session.get("application_id") or ""))
        session["leak_check"] = leak_summary
    except (ImportError, OSError, ValueError):
        pass
    _save(path, session)
    return {
        "status": verdict,
        "session_id": sid,
        "counts": counts,
        "report": str(report),
        "leak_check": leak_summary,
        "export_maestro_command": f"python .agents/harness.py maestro export-e2e --session {sid}",
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("start", "observe", "tap", "type", "key", "swipe", "wait", "restart", "screenshot",
                                           "add", "step", "need-developer", "resume", "status", "finish"))
    parser.add_argument("--repo", type=Path, default=Path(os.environ.get("HARNESS_REPO") or Path(__file__).resolve().parents[2]))
    parser.add_argument("--session", default="default", help="E2E session name")
    parser.add_argument("--task-id", "--task", dest="task_id", default="")
    parser.add_argument("--serial", default=None)
    parser.add_argument("--restart", action="store_true")
    parser.add_argument("--screenshot", nargs="?", const="1", default=None)
    parser.add_argument("--resource-id")
    parser.add_argument("--text")
    parser.add_argument("--desc")
    parser.add_argument("--index", type=int)
    parser.add_argument("--x", type=int)
    parser.add_argument("--y", type=int)
    parser.add_argument("--value", help="type: text to enter")
    parser.add_argument("--name", choices=sorted(KEYS))
    parser.add_argument("--direction", choices=("up", "down", "left", "right"))
    parser.add_argument("--seconds", type=float)
    parser.add_argument("--until-text")
    parser.add_argument("--until-id")
    parser.add_argument("--scenario")
    parser.add_argument("--status", choices=STATUSES)
    parser.add_argument("--observed")
    parser.add_argument("--title")
    parser.add_argument("--ask")
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    if args.action == "type" and args.value is None and args.text and not (args.resource_id or args.desc):
        args.value, args.text = args.text, None
    required = {"key": "name", "swipe": "direction", "step": "scenario", "need-developer": "scenario", "add": "title"}
    if args.action in required and not getattr(args, required[args.action]):
        parser.error(f"{args.action} requires --{required[args.action]}")
    if args.action == "step" and not args.status:
        parser.error("step requires --status")
    if args.action == "need-developer" and not args.ask:
        parser.error("need-developer requires --ask")
    handlers = {
        "start": cmd_start, "observe": cmd_observe, "tap": cmd_tap, "type": cmd_type, "key": cmd_key,
        "swipe": cmd_swipe, "wait": cmd_wait, "restart": cmd_restart, "screenshot": cmd_screenshot, "add": cmd_add,
        "step": cmd_step, "need-developer": cmd_need_developer, "resume": cmd_resume, "status": cmd_status,
        "finish": cmd_finish,
    }
    repo = args.repo.resolve()
    try:
        result = handlers[args.action](repo, args)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    except (OSError, ValidationError) as exc:
        message = str(exc)
        print(json.dumps({"status": "ENV_BLOCKED" if message.startswith("ENV_BLOCKED") else "ERROR", "reason": message}, ensure_ascii=False))
        return 30 if message.startswith("ENV_BLOCKED") else 1


if __name__ == "__main__":
    raise SystemExit(main())
