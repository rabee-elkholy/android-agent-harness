"""Zero-token deterministic test-tampering guard for Android & KMP repositories.

Detects attempts to make tests pass by weakening, skipping, deleting, or bypassing them:
- Deleting existing test files (renames via `git diff -M` are allowed)
- Adding @Ignore / @Disabled / Assume.assumeTrue(false) / assumeFalse(true)
- Dropping assertion counts on modified existing tests
- Adding tautological assertions (assertTrue(true), assertEquals(x, x))
- Adding empty catch blocks inside tests
- Tampering with tracked lint/detekt/snapshot baselines or enabling screenshot record mode
- Advisory warnings for rewritten assertion lines, added lint suppressions, or lint-config edits
"""
from __future__ import annotations

import argparse
import difflib
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from _modules import is_kmp_or_android_test_path  # noqa: E402
from _repo_files import REPO  # noqa: E402
from _source_text import mask_comments_and_strings, strip_comments_for_path  # noqa: E402

_BASELINE_FILENAMES = frozenset({
    "lint-baseline.xml",
    "detekt-baseline.xml",
    "baseline.xml",
})
_BASELINE_DIR_MARKERS = ("/__snapshots__/", "/snapshots/", "/goldens/", "/__image_snapshots__/", "/screenshots/")
_BASELINE_EXTS = (".snap", ".golden", ".png", ".webp", ".uitree.json")
_LINT_CONFIG_NAMES = frozenset({
    "detekt.yml",
    "detekt-config.yml",
    "lint.xml",
    ".editorconfig",
})

_SKIP_TEST_RE = re.compile(
    r"@(?:org\.junit\.)?Ignore\b|@(?:org\.junit\.jupiter\.api\.)?Disabled\b|"
    r"\bAssume\.assume(?:True|False)\s*\(\s*(?:false|true)\s*\)|"
    r"\bassumeTrue\s*\(\s*false\s*\)|\bassumeFalse\s*\(\s*true\s*\)"
)
_TAUTOLOGICAL_RE = re.compile(
    r"\bassertTrue\s*\(\s*true\s*\)|\bassertFalse\s*\(\s*false\s*\)|"
    r"\bassertThat\s*\(\s*true\s*\)\s*\.\s*isTrue\s*\(\s*\)|"
    r"\bassertThat\s*\(\s*false\s*\)\s*\.\s*isFalse\s*\(\s*\)|"
    r"\bassertEquals\s*\(\s*([A-Za-z_][A-Za-z0-9_]*)\s*,\s*\1\s*\)|"
    r"\bassertSame\s*\(\s*([A-Za-z_][A-Za-z0-9_]*)\s*,\s*\1\s*\)"
)
_EMPTY_CATCH_RE = re.compile(r"\bcatch\s*\([^)]*\)\s*\{\s*\}")
_RECORD_MODE_RE = re.compile(
    r"\broborazzi\.test\.record\s*=\s*true\b|\brecordRoborazzi\w*\b|"
    r"\brecordPaparazzi\w*\b|\bupdateDebugScreenshotTest\b|"
    r"--update-snapshots\b|--updateSnapshot\b"
)
_SUPPRESSION_RE = re.compile(
    r"@(?:file:)?Suppress(?:Lint|Warnings)?\s*\(|//\s*noinspection\b|"
    r"\btools:ignore\s*=|\bdetekt:disable\b"
)
_ASSERTION_RE = re.compile(
    r"\b(?:assert\w*|verify\w*|coVerify\w*|expect\w*|should\w*|checkNotNull|fail)\s*(?:<[^>\n]+>\s*)?[({]|"
    r"\bshould(?:Be|NotBe|Contain\w*|Have\w*|StartWith|EndWith|Match|Throw)\b|"
    r"\.\s*(?:isEqualTo|isNotEqualTo|isTrue|isFalse|isNull|isNotNull|contains\w*|hasSize|isEmpty|isNotEmpty)\s*\(|"
    r"\b(?:awaitItem|awaitComplete|awaitError|expectNoEvents|cancelAndIgnoreRemainingEvents)\s*\("
)


def _run_git(repo: Path, args: list[str]) -> tuple[int, bytes]:
    try:
        proc = subprocess.run(
            ["git", *args],
            cwd=str(repo),
            capture_output=True,
            check=False,
        )
        return proc.returncode, proc.stdout
    except OSError:
        return 1, b""


def _has_head(repo: Path) -> bool:
    rc, _ = _run_git(repo, ["rev-parse", "--verify", "HEAD"])
    return rc == 0


def _git_blob(repo: Path, spec: str) -> str | None:
    rc, out = _run_git(repo, ["show", spec])
    if rc != 0:
        return None
    return out.decode("utf-8", errors="replace")


def _is_baseline_or_snapshot(rel: str) -> bool:
    norm = rel.replace("\\", "/").lstrip("/")
    low = norm.lower()
    name = low.rsplit("/", 1)[-1]
    if name in _BASELINE_FILENAMES:
        return True
    wrapped = "/" + low
    if any(marker in wrapped for marker in _BASELINE_DIR_MARKERS) and low.endswith(_BASELINE_EXTS):
        return True
    return False


def _is_lint_config(rel: str) -> bool:
    name = rel.replace("\\", "/").rsplit("/", 1)[-1].lower()
    return name in _LINT_CONFIG_NAMES or name.startswith("ktlint")


def _is_code_file(rel: str) -> bool:
    return rel.lower().endswith((".kt", ".kts", ".java", ".gradle", ".xml", ".properties"))


def _git_name_status(repo: Path, *, staged: bool) -> list[tuple[str, str, str]]:
    """Return list of (status, old_rel, new_rel) using `-M` rename detection."""
    if not _has_head(repo):
        return []
    args = ["diff", "-M", "--name-status", "-z"]
    if staged:
        args.append("--cached")
    args.append("HEAD")
    rc, raw = _run_git(repo, args)
    if rc != 0 or not raw:
        return []
    tokens = [tok.decode("utf-8", errors="replace") for tok in raw.split(b"\x00") if tok]
    entries: list[tuple[str, str, str]] = []
    idx = 0
    while idx < len(tokens):
        status = tokens[idx]
        idx += 1
        if not status:
            continue
        code = status[0]
        if code in ("R", "C"):
            if idx + 1 < len(tokens):
                old_p = tokens[idx].replace("\\", "/")
                new_p = tokens[idx + 1].replace("\\", "/")
                entries.append((code, old_p, new_p))
            idx += 2
        else:
            if idx < len(tokens):
                p = tokens[idx].replace("\\", "/")
                entries.append((code, p, p))
            idx += 1
    return entries


def _added_and_removed_lines(old_text: str, new_text: str) -> tuple[list[tuple[int, str]], list[tuple[int, str]]]:
    """Return 1-based `(added_lines, removed_lines)` between old_text and new_text."""
    old_lines = old_text.splitlines()
    new_lines = new_text.splitlines()
    sm = difflib.SequenceMatcher(None, old_lines, new_lines, autojunk=False)
    added: list[tuple[int, str]] = []
    removed: list[tuple[int, str]] = []
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag in ("insert", "replace"):
            for j in range(j1, j2):
                added.append((j + 1, new_lines[j]))
        if tag in ("delete", "replace"):
            for i in range(i1, i2):
                removed.append((i + 1, old_lines[i]))
    return added, removed


def _squash(line: str) -> str:
    return re.sub(r"\s+", "", line)


def _count_assertions(masked_text: str) -> int:
    return len(_ASSERTION_RE.findall(masked_text))


def _read_current(repo: Path, rel: str, *, staged: bool) -> str | None:
    if staged:
        return _git_blob(repo, f":{rel}")
    p = repo / rel
    if not p.is_file():
        return None
    try:
        return p.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None


def _finding(severity: str, rule: str, rel: str, line: int, message: str) -> dict[str, Any]:
    return {
        "severity": severity,
        "rule": rule,
        "file": rel,
        "line": line,
        "message": message,
    }


def check_test_tampering(
    repo: Path,
    rel_paths: list[str] | None = None,
    *,
    staged: bool = False,
    allow_test_edits: bool = False,
) -> tuple[bool, str, dict[str, Any]]:
    """Run deterministic 0-token test-tampering checks against the git delta.

    Returns `(ok, detail_message, details)`.
    """
    repo_res = Path(repo).resolve()
    allow = allow_test_edits or os.environ.get("HARNESS_ALLOW_TEST_EDITS", "").strip().lower() in {"1", "true", "yes"}
    scoped = {str(p).replace("\\", "/").lstrip("/") for p in rel_paths} if rel_paths else None

    findings: list[dict[str, Any]] = []
    diff_entries = _git_name_status(repo_res, staged=staged)
    seen_new_paths: set[str] = set()
    scanned = 0

    for code, old_rel, new_rel in diff_entries:
        if scoped is not None and new_rel not in scoped and old_rel not in scoped:
            continue
        seen_new_paths.add(new_rel)

        # 1. Deleted test file (renames arrive as code == "R", not "D")
        if code == "D" and is_kmp_or_android_test_path(old_rel):
            scanned += 1
            findings.append(_finding(
                "CRITICAL",
                "TEST_FILE_DELETED",
                old_rel,
                1,
                "Existing test file was deleted. Restore it or re-run with --allow-test-edits if approved.",
            ))
            continue

        # 2. Modified or deleted tracked baseline / snapshot reference
        if code in ("M", "D") and _is_baseline_or_snapshot(old_rel):
            scanned += 1
            findings.append(_finding(
                "CRITICAL",
                "SNAPSHOT_OR_BASELINE_TAMPERED",
                new_rel,
                1,
                "Tracked lint/detekt/snapshot baseline was modified or deleted without explicit approval.",
            ))
            continue

        # 3. Lint configuration changes (advisory)
        if code in ("M", "D") and _is_lint_config(old_rel):
            scanned += 1
            findings.append(_finding(
                "WARNING",
                "LINT_CONFIG_MODIFIED",
                new_rel,
                1,
                "Lint or static-analysis configuration was modified; verify rules were not weakened.",
            ))

        if code == "D" or not _is_code_file(new_rel):
            continue

        new_text = _read_current(repo_res, new_rel, staged=staged)
        if new_text is None:
            continue
        old_text = _git_blob(repo_res, f"HEAD:{old_rel}") if code in ("M", "R") else ""
        old_text = old_text or ""
        scanned += 1

        is_test = is_kmp_or_android_test_path(new_rel)
        new_masked = mask_comments_and_strings(new_text, rel_path=new_rel)
        old_masked = mask_comments_and_strings(old_text, rel_path=old_rel) if old_text else ""
        new_nocomment = strip_comments_for_path(new_text, rel_path=new_rel)
        old_nocomment = strip_comments_for_path(old_text, rel_path=old_rel) if old_text else ""

        added_masked, removed_masked = _added_and_removed_lines(old_masked, new_masked)
        added_raw, _ = _added_and_removed_lines(old_text, new_text)
        added_nocomment, _ = _added_and_removed_lines(old_nocomment, new_nocomment)

        # Record-mode flags anywhere in build/test files
        for line_no, line_txt in added_nocomment:
            if _RECORD_MODE_RE.search(line_txt):
                findings.append(_finding(
                    "CRITICAL",
                    "SNAPSHOT_RECORD_MODE_ENABLED",
                    new_rel,
                    line_no,
                    "Screenshot/snapshot record mode enabled in diff; agents must run verify mode only.",
                ))
                break

        # Lint suppression additions (advisory)
        for line_no, line_txt in added_raw:
            stripped = line_txt.strip()
            if stripped.startswith(("//", "*", "/*")) and "noinspection" not in stripped and "detekt:disable" not in stripped:
                continue
            if _SUPPRESSION_RE.search(line_txt):
                findings.append(_finding(
                    "WARNING",
                    "LINT_SUPPRESSION_ADDED",
                    new_rel,
                    line_no,
                    f"New lint/compiler suppression added: `{stripped[:100]}`.",
                ))
                break

        if not is_test:
            continue

        # Test-file checks
        if code in ("M", "R") and old_masked:
            before_cnt = _count_assertions(old_masked)
            after_cnt = _count_assertions(new_masked)
            if after_cnt < before_cnt:
                findings.append(_finding(
                    "CRITICAL",
                    "ASSERTION_COUNT_DROPPED",
                    new_rel,
                    removed_masked[0][0] if removed_masked else 1,
                    f"Existing test lost assertions ({before_cnt} -> {after_cnt}). Do not weaken tests to pass.",
                ))
            elif before_cnt > 0 and removed_masked:
                kept = {_squash(ln) for ln in new_masked.splitlines()}
                dropped = [
                    (ln_no, ln_txt)
                    for ln_no, ln_txt in removed_masked
                    if _ASSERTION_RE.search(ln_txt) and _squash(ln_txt) not in kept
                ]
                if dropped:
                    findings.append(_finding(
                        "WARNING",
                        "ASSERTION_REWRITTEN",
                        new_rel,
                        dropped[0][0],
                        f"Existing test assertion removed or rewritten: `{dropped[0][1].strip()[:100]}`.",
                    ))

        for line_no, line_txt in added_masked:
            if _SKIP_TEST_RE.search(line_txt):
                findings.append(_finding(
                    "CRITICAL",
                    "TEST_SKIPPED",
                    new_rel,
                    line_no,
                    "Test skip/disable annotation or false assumption added.",
                ))
            if _TAUTOLOGICAL_RE.search(line_txt):
                findings.append(_finding(
                    "CRITICAL",
                    "TAUTOLOGICAL_ASSERTION",
                    new_rel,
                    line_no,
                    "Tautological assertion added (always passes regardless of production behavior).",
                ))
            if _EMPTY_CATCH_RE.search(line_txt):
                findings.append(_finding(
                    "CRITICAL",
                    "EMPTY_TEST_CATCH",
                    new_rel,
                    line_no,
                    "Empty catch block in test swallows exceptions.",
                ))

        # Also catch multi-line empty catch blocks newly introduced in tests
        if not any(f["file"] == new_rel and f["rule"] == "EMPTY_TEST_CATCH" for f in findings):
            old_empty_catches = len(_EMPTY_CATCH_RE.findall(old_masked))
            new_empty_catches = len(_EMPTY_CATCH_RE.findall(new_masked))
            if new_empty_catches > old_empty_catches:
                m_ec = _EMPTY_CATCH_RE.search(new_masked)
                ln_ec = new_masked[: m_ec.start()].count("\n") + 1 if m_ec else 1
                findings.append(_finding(
                    "CRITICAL",
                    "EMPTY_TEST_CATCH",
                    new_rel,
                    ln_ec,
                    "Empty catch block in test swallows exceptions.",
                ))

    # Also check newly untracked test files (or staged files on a repo with no HEAD commit yet)
    has_head = _has_head(repo_res)
    if rel_paths and (not staged or not has_head):
        for rel in rel_paths:
            norm = str(rel).replace("\\", "/").lstrip("/")
            if norm in seen_new_paths or not is_kmp_or_android_test_path(norm) or not _is_code_file(norm):
                continue
            text = _read_current(repo_res, norm, staged=staged)
            if not text:
                continue
            scanned += 1
            masked = mask_comments_and_strings(text, rel_path=norm)
            for idx, line_txt in enumerate(masked.splitlines(), start=1):
                if _SKIP_TEST_RE.search(line_txt):
                    findings.append(_finding("CRITICAL", "TEST_SKIPPED", norm, idx, "Test skip/disable annotation added in new test file."))
                if _TAUTOLOGICAL_RE.search(line_txt):
                    findings.append(_finding("CRITICAL", "TAUTOLOGICAL_ASSERTION", norm, idx, "Tautological assertion added in new test file."))
            if _EMPTY_CATCH_RE.search(masked):
                m_ec = _EMPTY_CATCH_RE.search(masked)
                ln_ec = masked[: m_ec.start()].count("\n") + 1 if m_ec else 1
                findings.append(_finding("CRITICAL", "EMPTY_TEST_CATCH", norm, ln_ec, "Empty catch block in new test file."))

    critical = [f for f in findings if f["severity"] == "CRITICAL"]
    warnings = [f for f in findings if f["severity"] != "CRITICAL"]
    blocking = [] if allow else critical

    lines_out = [
        f"[{f['severity']}:{f['rule']}] {f['file']}:{f['line']} — {f['message']}"
        for f in (critical + warnings)[:25]
    ]
    if allow and critical:
        detail = f"bypassed {len(critical)} test-tampering finding(s) via --allow-test-edits\n" + "\n".join(lines_out)
    elif lines_out:
        detail = "\n".join(lines_out)
    else:
        detail = f"0 tampering findings across {scanned} diff file(s)"

    return len(blocking) == 0, detail, {
        "scanned": scanned,
        "critical": len(critical),
        "warnings": len(warnings),
        "bypassed": bool(allow and critical),
        "findings": findings,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", default=str(REPO), help="Target repository root")
    parser.add_argument("--staged", action="store_true", help="Inspect git index (--cached) instead of working tree")
    parser.add_argument("--allow-test-edits", action="store_true", help="Downgrade critical tampering blocks to advisories")
    parser.add_argument("--files", nargs="*", help="Optional explicit relative file list")
    parser.add_argument("--json", action="store_true", help="Emit structured JSON output")
    args = parser.parse_args(argv)

    ok, detail, info = check_test_tampering(
        Path(args.repo),
        rel_paths=args.files,
        staged=bool(args.staged),
        allow_test_edits=bool(args.allow_test_edits),
    )
    if args.json:
        print(json.dumps({"status": "PASS" if ok else "FAIL", "detail": detail, **info}, ensure_ascii=False, indent=2))
    else:
        tag = "OK" if ok else "FAIL"
        print(f"[{tag}] Test tampering guard: {detail}")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
