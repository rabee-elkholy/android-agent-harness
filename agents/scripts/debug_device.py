"""Bounded Android diagnostics, isolated from task/workflow state."""
from decimal import Decimal
import re
import subprocess
import time

from _vnext_common import (HarnessError, ValidationError, atomic_write_json, canonical_sha256,
                           read_json, redact_text, sha256_bytes, sha256_file, state_root, utc_now)


def adb(serial, *args, timeout=20):
    try:
        result = subprocess.run(["adb", "-s", serial, *args], capture_output=True, encoding="utf8",
                                errors="replace", timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ValidationError(f"READ_FAILED: {exc}") from exc
    if result.returncode:
        raise ValidationError(f"READ_FAILED: {redact_text(result.stderr or result.stdout)[:500]}")
    return result.stdout.strip()


def arm(serial, user, package, attempt):
    clock = adb(serial, "shell", "date", "+%s.%N")
    if not re.fullmatch(r"\d+\.\d{1,9}", clock):
        second = adb(serial, "shell", "date", "+%s")
        if not second.isdecimal():
            raise ValidationError("READ_FAILED: invalid device clock")
        time.sleep(1)
        clock = str(int(second) + 1) + ".000"
    return {"serial_hash": sha256_bytes(serial.encode()), "package": package, "user": user,
            "attempt": attempt, "start_epoch": clock}


def _parse_window_seconds(raw: str) -> int:
    m = re.fullmatch(r"\s*(\d+)\s*([smh]?)\s*", str(raw or ""), re.I)
    if not m:
        raise ValidationError(f"Invalid --window value '{raw}'; expected e.g. 30s, 1m, 5m, 1h")
    amount = int(m.group(1))
    unit = (m.group(2) or "s").lower()
    mult = {"s": 1, "m": 60, "h": 3600}[unit]
    secs = amount * mult
    if not 1 <= secs <= 86400:
        raise ValidationError("Expected --window between 1s and 24h")
    return secs


def read_window(serial, start):
    common = ["logcat", "-d", "-b", "main,system,crash", "-v", "threadtime", "-v", "epoch"]
    if start:
        try:
            return adb(serial, *common, "-T", start), False
        except ValidationError as exc:
            if not re.search(r"unknown option|invalid option|unrecognized option", str(exc), re.I):
                raise
    return adb(serial, *common, "-t", "5000"), bool(start)


def summarize(raw, package, start, ids, show_all, limit, pattern, current_pids=()):
    """Attribute crash blocks per process; expire ownership at each PID start."""
    pids = set(current_pids)
    blocks = {}
    crashes = []
    logs = []
    pat_terms = [t.strip().lower() for t in re.split(r"::|\|", str(pattern)) if t.strip()] if pattern else []
    for line in raw.splitlines():
        match = re.match(r"\s*(\d+\.\d+)\s+(\d+)\s+\d+\s+[VDIWEFA]\s+([^:]+):\s?(.*)", line)
        if not match or start and Decimal(match[1]) < Decimal(start):
            continue
        _, pid, tag, msg = match.groups()
        launched = re.search(r"\bStart proc (\d+):([^/\s]+)", msg)
        if launched:
            pids.discard(launched[1])
            blocks.pop(launched[1], None)
            if launched[2].split(":")[0] == package:
                pids.add(launched[1])
        if tag.strip() == "AndroidRuntime":
            if "FATAL EXCEPTION" in msg:
                blocks[pid] = [msg]
            elif pid in blocks:
                blocks[pid].append(msg)
                proc = re.search(r"\bProcess:\s*([^,\s]+)", msg)
                if proc and proc[1].split(":")[0] == package:
                    pids.add(pid)
                    crashes.append(blocks[pid])
                elif proc:
                    blocks.pop(pid, None)
        if re.search(r"\bANR in " + re.escape(package) + r"(?=[:\s(]|$)", msg) or pid in pids and "Fatal signal" in msg:
            crashes.append([msg])
        owned = any("#" + ident in msg for ident in ids)
        haystack = f"{tag.strip()}: {msg}".lower()
        if (owned or show_all and pid in pids) and (not pat_terms or any(term in haystack for term in pat_terms)):
            if logs and logs[-1][0] == msg:
                logs[-1][1] += 1
            else:
                logs.append([msg, 1])
    fatal = [line for group in crashes for line in group]
    if len(fatal) > 60:
        fatal = (fatal[:15] + [line for line in fatal[15:-30] if "Caused by:" in line][:15] + fatal[-30:])
    rows = fatal[:limit]
    remaining = limit - len(rows)
    if remaining > 0:
        for line, count in logs[-remaining:]:
            rows.append(line + (f" (x{count})" if count > 1 else ""))
    return [redact_text(line)[:1500] for line in rows]


def identity(serial, user, package, artifact=None):
    try:
        out = adb(serial, "shell", "pm", "path", "--user", str(user), package)
        return "confirmed" if "package:" in out else "unknown"
    except ValidationError:
        return "unknown"


def build_key(repo, task, package, entries):
    return canonical_sha256([task, package, [(e["id"], sha256_file(repo / e["path"])) for e in entries if e["state"] == "APPLIED"]])


def minifier_warning(repo, task):
    module = repo.joinpath(*task.strip(":").split(":")[:-1])
    config = "\n".join(p.read_text(encoding="utf-8", errors="replace") for p in module.glob("build.gradle*"))
    if not re.search(r"(?:minifyEnabled|isMinifyEnabled)\s*(?:=\s*)?true", config):
        return None
    rules = [*module.glob("*.pro"), *repo.glob("*.pro")]
    if any(re.search(r"-assumenosideeffects\s+class\s+android\.util\.Log\b",
                     path.read_text(encoding="utf-8", errors="replace")) for path in rules):
        return "R8 rules may remove android.util.Log calls. Use a non-minified diagnostic variant."
    return None


def install(repo, serial, user, package, book, previous, args, directory):
    from _variants import apk_relative, resolve_assemble_task
    from run_gradle_task import diagnostic_assemble
    task = resolve_assemble_task(repo)
    key = build_key(repo, task, package, book["entries"])
    warning = minifier_warning(repo, task)
    if warning:
        import sys
        print(warning, file=sys.stderr)
    apk_cand = (repo / apk_relative()).resolve()
    if key != previous.get("build_key") or not apk_cand.is_file():
        diagnostic_assemble(repo, task)
        if not apk_cand.is_file():
            raise ValidationError(f"Expected built APK missing at {apk_cand}")
    device_hash = sha256_bytes(serial.encode())
    reused = (previous.get("serial_hash") == device_hash and previous.get("build_key") == key
              and previous.get("user") == user and identity(serial, user, package) == "confirmed")
    if not reused:
        flags = ["install", "-r", "--user", user]
        if args.allow_downgrade:
            flags.append("-d")
        try:
            result = adb(serial, *flags, str(apk_cand), timeout=120)
        except ValidationError as exc:
            if "VERSION_DOWNGRADE" in str(exc):
                raise ValidationError("Device contains a newer build. Keep it or obtain developer approval for --allow-downgrade.") from exc
            raise
        if "Success" not in result or "Failure" in result:
            raise ValidationError(f"Diagnostic install failed: {redact_text(result)}")
    artifact = {"application_id": package, "members": [{"path": apk_cand.relative_to(repo).as_posix(), "sha256": sha256_file(apk_cand)}]}
    receipt = {"warning": warning, "artifact_set": artifact, "build_key": key, "serial_hash": device_hash, "user": user,
               "install_skipped": reused}
    atomic_write_json(directory / "install.json", receipt)
    return receipt


def device_action(repo, plan, args):
    from _product import APPLICATION_ID, DEVICE_TARGET_POLICY
    from _repo_files import matching_adb_serials
    from debug_instrumentation import ledger, ledger_path, reconcile
    from run_device import resolve_target_user
    choices = matching_adb_serials(policy=DEVICE_TARGET_POLICY)
    serial = args.device or (choices[0] if len(choices) == 1 else None)
    if serial not in choices:
        raise ValidationError("Select one connected policy-compatible device using --device")
    user = resolve_target_user(serial, None)
    serial_hash = sha256_bytes(serial.encode())
    directory = ledger_path(repo, plan).parent
    directory.mkdir(parents=True, exist_ok=True)
    book = ledger(repo, plan)
    reconcile(repo, book)
    if book["entries"]:
        atomic_write_json(ledger_path(repo, plan), book)
    lost = [e["path"] for e in book["entries"] if e["state"] == "LOST"]
    previous = read_json(directory / "install.json") if (directory / "install.json").exists() else {}
    attempt = book["attempts"][-1]["id"] if book["attempts"] else "observation"
    if args.action == "install" and lost:
        raise ValidationError(f"LOST: strip or re-add diagnostics for {lost}")
    if args.action == "install":
        previous = install(repo, serial, user, APPLICATION_ID, book, previous, args, directory)
    artifact = previous.get("artifact_set", {})
    package = artifact.get("application_id") or APPLICATION_ID
    if args.action in {"arm", "install"}:
        session = arm(serial, user, package, attempt)
        atomic_write_json(directory / "session.json", session)
        if args.action == "install":
            output = adb(serial, "shell", "cmd", "package", "resolve-activity", "--brief", "--user", user,
                         "-a", "android.intent.action.MAIN", "-c", "android.intent.category.LAUNCHER", package)
            component = output.splitlines()[-1] if output else ""
            if not component.startswith(package + "/") or not re.fullmatch(r"[\w.$/]+", component):
                raise ValidationError("No launcher activity resolved for diagnostic package")
            result = adb(serial, "shell", "am", "start", "--user", user, "-n", component)
            if "Error" in result:
                raise ValidationError(redact_text(result))
        return {**session, "lost_sources": lost, **({"install_skipped": previous["install_skipped"]} if args.action == "install" else {})}

    session_path = directory / "session.json"
    session = read_json(session_path) if session_path.exists() else {}
    if session and (session.get("serial_hash"), session.get("user"), session.get("package"), session.get("attempt")) != (
            serial_hash, user, package, attempt) and book["entries"]:
        raise ValidationError("Diagnostic session changed; run debug arm on the current device/build")
    if book["entries"] and not session:
        raise ValidationError("Run debug arm before reproducing this attempt")
    start = session.get("start_epoch")
    window_spec = getattr(args, "window", None)
    if window_spec:
        secs = _parse_window_seconds(window_spec)
        try:
            dev_sec = adb(serial, "shell", "date", "+%s")
            now_epoch = int(dev_sec) if dev_sec.isdecimal() else int(time.time())
        except ValidationError:
            now_epoch = int(time.time())
        start = f"{max(0, now_epoch - secs)}.000"
    raw, fallback = read_window(serial, start)
    ids = [e["id"] for e in book["entries"] if e["state"] == "APPLIED"]
    limit = args.max_lines or (400 if args.all else 150)
    if not 1 <= limit <= 5000:
        raise ValidationError("Expected --max-lines between 1 and 5000")
    try:
        current_pids = adb(serial, "shell", "pidof", package).split()
    except ValidationError:
        current_pids = []
    lines = summarize(raw, package, start, ids, bool(args.all or not ids), limit, args.grep, current_pids)
    result = {"attempt": attempt, "start_epoch": start, "serial_hash": serial_hash, "package": package,
              "identity": identity(serial, user, package, artifact), "fallback": fallback,
              "lost_sources": lost, "lines": lines, "matched": bool(lines)}
    if not lines:
        result["message"] = f"No matching events for {attempt} on {package} since {start or 'recent device logs'}."
    if book["attempts"]:
        book["attempts"][-1]["read_at"] = utc_now()
        atomic_write_json(ledger_path(repo, plan), book)
    return result
