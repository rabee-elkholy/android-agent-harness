"""Bounded stateless diagnostic log insertion and cleanup helper."""
import argparse
import json
import os
from pathlib import Path
import re
import stat
import sys
import tempfile
import uuid

from _vnext_common import (HarnessError, ValidationError, atomic_write_json, git, read_json,
                           sha256_bytes, state_root, utc_now)
from debug_source import make_insertion


def ledger_path(repo, plan=None):
    return state_root(repo) / "debug" / "ledger.json"


def ledger(repo, plan=None):
    path = ledger_path(repo, plan)
    return read_json(path) if path.exists() else {"entries": [], "attempts": []}


def source(repo, plan, relative):
    from pre_tool_safety import check_write_safety

    lexical = repo / relative
    path = lexical.resolve()
    if any(part.is_symlink() for part in (lexical, *lexical.parents) if part != repo and part.is_relative_to(repo)):
        raise ValidationError("Diagnostic source through a symlink is unsupported")
    if not path.is_relative_to(repo) or path.suffix not in {".kt", ".java"}:
        raise ValidationError("Expected repository Kotlin or Java source")
    rel = path.relative_to(repo).as_posix()
    res = check_write_safety(repo, rel, tool_name="debug_instrumentation")
    if res.get("decision") != "ALLOW" or set(p.lower() for p in Path(rel).parts) & {".git", ".agents", "build", "generated"}:
        raise ValidationError(f"Protected diagnostic path: {rel} ({res.get('reason')})")
    return path


def replace_current(path, old, new):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as temp:
        tmp = Path(temp.name)
    try:
        tmp.write_bytes(new)
        tmp.chmod(stat.S_IMODE(path.stat().st_mode))
        if path.read_bytes() != old:
            raise ValidationError(f"Source changed during debug edit: save and retry {path.name}")
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def reconcile(repo, book):
    for entry in book["entries"]:
        if entry["state"] not in {"PENDING", "APPLIED"}:
            continue
        path = (repo / entry["path"]).resolve()
        if not path.is_relative_to(repo):
            raise ValidationError("Ledger path escapes repository")
        data = path.read_bytes() if path.is_file() else b""
        if entry["id"].encode() in data:
            entry["state"] = "APPLIED"
        else:
            entry["state"] = "REMOVED" if entry["state"] == "PENDING" else "LOST"


def add(repo, plan, relative, anchor, before, occurrence, label, values, hypothesis):
    dest = ledger_path(repo, plan)
    dest.parent.mkdir(parents=True, exist_ok=True)
    path = source(repo, plan, relative)
    book = ledger(repo, plan)
    reconcile(repo, book)
    attempts = book["attempts"]
    if not attempts or attempts[-1].get("read_at"):
        attempts.append({"id": f"a{len(attempts)+1}", "hypothesis": hypothesis, "opened_at": utc_now()})
    ident = uuid.uuid4().hex
    data = path.read_bytes()
    new, line, end = make_insertion(data, path, anchor, before, occurrence, label, values, ident)
    entry = {"id": ident, "attempt": attempts[-1]["id"], "path": path.relative_to(repo).as_posix(),
             "line_text": line, "eol": end, "state": "PENDING",
             "file_sha256_before": sha256_bytes(data), "file_sha256_after": sha256_bytes(new)}
    book["entries"].append(entry)
    atomic_write_json(dest, book)
    try:
        replace_current(path, data, new)
    except ValidationError:
        data = path.read_bytes()
        new, line, end = make_insertion(data, path, anchor, before, occurrence, label, values, ident)
        entry.update(line_text=line, eol=end, file_sha256_before=sha256_bytes(data), file_sha256_after=sha256_bytes(new))
        atomic_write_json(dest, book)
        replace_current(path, data, new)
    entry["state"] = "APPLIED"
    atomic_write_json(dest, book)
    return entry


def strip(repo, plan, attempt=None):
    dest = ledger_path(repo, plan)
    if not dest.is_file():
        return []
    book = ledger(repo, plan)
    for entry in book["entries"]:
        if entry["state"] == "REMOVED" or attempt and entry["attempt"] != attempt:
            continue
        path = source(repo, plan, entry["path"])
        data = path.read_bytes() if path.exists() else b""
        lines = data.splitlines(keepends=True)
        matches = [i for i, line in enumerate(lines) if entry["id"].encode() in line]
        if len(matches) == 1 and lines[matches[0]].strip() == entry["line_text"].encode().strip():
            del lines[matches[0]]
            replace_current(path, data, b"".join(lines))
        elif matches:
            entry["state"] = "CONFLICT"
            atomic_write_json(dest, book)
            continue
        entry["state"] = "REMOVED"
        atomic_write_json(dest, book)
    return [e["path"] for e in book["entries"] if e["state"] == "CONFLICT"]


def assert_clean(repo, plan=None):
    """Fail if any diagnostic instrumentation ledger entry or HARNESS-DEBUG marker remains."""
    dest = ledger_path(repo, plan)
    if dest.is_file():
        book = read_json(dest)
        for entry in book.get("entries") or []:
            if entry.get("state") in {"APPLIED", "CONFLICT"}:
                path = (repo / entry["path"]).resolve()
                if path.is_relative_to(repo) and (not path.is_file() or entry["id"].encode() not in path.read_bytes()):
                    continue
                raise ValidationError(f"DEBUG_INSTRUMENTATION_PRESENT: {entry['path']}. Clean up with `harness.py debug strip`.")
    specs = ["*.kt", "*.java"]
    diff = git(repo, "diff", "--no-ext-diff", "--no-textconv", "--no-color", "-U0", "--", *specs)
    marker = re.compile(rb"HARNESS-DEBUG|HarnessDbg")
    filename = ""
    number = 0
    for line in diff.splitlines():
        if line.startswith(b"+++ "):
            filename = line[4:].decode(errors="replace")
        elif line.startswith(b"@@"):
            number = int(re.match(rb"@@ -\d+(?:,\d+)? \+(\d+)", line)[1])
        elif line.startswith(b"+"):
            if marker.search(line):
                raise ValidationError(f"DEBUG_INSTRUMENTATION_PRESENT: {filename}:{number}. Remove manual marker.")
            number += 1
    for relative in git(repo, "ls-files", "--others", "--exclude-standard", "-z", "--", *specs).split(b"\0"):
        if relative:
            path = repo / os.fsdecode(relative)
            if path.is_symlink() or not path.is_file():
                continue
            for number, line in enumerate(path.read_bytes().splitlines(), 1):
                if marker.search(line):
                    raise ValidationError(f"DEBUG_INSTRUMENTATION_PRESENT: {os.fsdecode(relative)}:{number}. Remove manual marker.")


def main(argv=None):
    raw_argv = list(sys.argv[1:] if argv is None else argv)
    if not raw_argv or (raw_argv[0].startswith("-") and raw_argv[0] not in ("-h", "--help")):
        raw_argv = ["logs", *raw_argv]
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    sub.add_parser("status")
    s = sub.add_parser("add")
    s.add_argument("--file", required=True)
    direction = s.add_mutually_exclusive_group(required=True)
    for arg in ("--before", "--after"):
        direction.add_argument(arg)
    s.add_argument("--label", required=True)
    s.add_argument("--occurrence", type=int)
    s.add_argument("--value", action="append", default=[])
    s.add_argument("--hypothesis", default="")
    sub.add_parser("strip").add_argument("--attempt")
    for name in ("logs", "arm", "install"):
        s = sub.add_parser(name)
        s.add_argument("--device")
        if name == "logs":
            s.add_argument("--all", action="store_true")
            s.add_argument("--max-lines", "--lines", dest="max_lines", type=int)
            s.add_argument("--grep", "--filter", dest="grep")
            s.add_argument("--window", help="Recent logcat window such as 30s, 1m, 5m, 1h")
        if name == "install":
            s.add_argument("--allow-downgrade", action="store_true")
    args = parser.parse_args(raw_argv)
    repo = Path.cwd().resolve()
    plan = {}
    if args.action == "status":
        result = ledger(repo, plan)
        reconcile(repo, result)
        session = ledger_path(repo, plan).parent / "session.json"
        result["last_session"] = read_json(session) if session.exists() else None
    elif args.action == "add":
        result = add(repo, plan, args.file, args.before or args.after, args.before is not None,
                     args.occurrence, args.label, args.value, args.hypothesis)
    elif args.action == "strip":
        result = strip(repo, plan, args.attempt)
        if result:
            raise ValidationError(f"CONFLICT: edit manually: {result}")
    else:
        from debug_device import device_action
        result = device_action(repo, plan, args)
    print(json.dumps(result, ensure_ascii=True, indent=2))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (HarnessError, OSError, UnicodeError, ValueError) as exc:
        from _vnext_common import redact_text
        sys.exit(redact_text(str(exc)))
