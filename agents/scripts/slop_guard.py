"""Zero-token Kotlin/Java AI-slop detector complementing fast_kt_lint.py.

Detects high-signal structural slop that fast_kt_lint does not already cover:
1. UNUSED_PRIVATE_VAL — file/class-scoped `private [const] val/var` with 0 references
2. COMMENTED_OUT_CODE — contiguous runs of >=4 `//` lines containing code syntax (excludes KDoc)
3. DUPLICATE_FUNCTION_BODY — normalized function bodies (>=8 non-blank lines, >=180 chars)
   copy-pasted across production Kotlin files

Advisory by default in `harness.py check` (zero false-positive friction); promotes to
blocking under `--strict-slop` or `HARNESS_STRICT_SLOP=1`, and feeds `harness.py health score`.
"""
from __future__ import annotations

import argparse
import difflib
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from _modules import SKIP_PARTS, is_kmp_or_android_test_path  # noqa: E402
from _repo_files import REPO, changed_paths, repo_glob  # noqa: E402
from _source_outline import outline  # noqa: E402
from _source_text import mask_comments_and_strings, strip_kotlin_comments_preserving_strings  # noqa: E402

_PRIVATE_PROP_RE = re.compile(
    r"^[ \t]*(?:@[\w.:]+(?:\([^)]*\))?[ \t]+)*private[ \t]+"
    r"(?:(?:const|lateinit|override|final|open)[ \t]+)*"
    r"(?:val|var)[ \t]+([A-Za-z_][A-Za-z0-9_]*)\b",
    re.MULTILINE,
)
_PROP_SKIP_ANNOTATIONS_RE = re.compile(
    r"@(?:Keep|Preview\w*|Inject|JvmField|SerializedName|SerialName|Suppress\s*\([^)]*unused)",
    re.IGNORECASE,
)
_PROP_SKIP_NAMES = frozenset({"TAG", "serialVersionUID"})

_CODE_COMMENT_TOKEN_RE = re.compile(
    r"\b(?:fun|val|var)\s+[A-Za-z_][A-Za-z0-9_]*\s*(?:[:=(<]|by\b)|"
    r"\b(?:(?:data|sealed|enum|inner|annotation|value)\s+)?(?:class|interface|object)\s+[A-Z][A-Za-z0-9_]*\b|"
    r"\b(?:if|when|for|while|catch)\s*\(|"
    r"^\s*(?:import|package)\s+[a-z][a-z0-9_.]+\b|"
    r"^\s*(?:override|private|internal|public|protected|suspend)\s+(?:fun|val|var|class|override|suspend)\b|"
    r"^\s*@[A-Z][A-Za-z0-9_]*(?:\s*\(|$)|"
    r"\bModifier\s*\.\w+|"
    r"^\s*return(?:\s+[@A-Za-z0-9_(\"]|\s*$)|"
    r"^\s*[}\])]+(?:\s*(?:else|catch|finally)\b.*)?$|"
    r"^\s*[A-Za-z_][A-Za-z0-9_.]*\s*=\s*[^=\s]|"
    r"[A-Za-z_][A-Za-z0-9_.]*\s*\([^)]*\)\s*(?:\{|=)\s*$"
)
_COMMENTED_BLOCK_MIN_LINES = 4
_COMMENTED_BLOCK_MIN_CODE_LINES = 3

_DUP_MIN_LINES = 8
_DUP_MIN_CHARS = 180
_DUP_SKIP_NAMES = frozenset({
    "equals",
    "hashCode",
    "toString",
    "copy",
    "compareTo",
    "describeContents",
    "writeToParcel",
    "onCreate",
    "onDestroy",
})
_PREVIEW_ANN_RE = re.compile(r"@(?:[A-Za-z0-9_.]+\.)?[A-Za-z0-9_]*Preview[A-Za-z0-9_]*\b")


def _git_head_text(repo: Path, rel: str) -> str | None:
    try:
        proc = subprocess.run(
            ["git", "show", f"HEAD:{rel}"],
            cwd=str(repo),
            capture_output=True,
            check=False,
        )
        return proc.stdout.decode("utf-8", errors="replace") if proc.returncode == 0 else None
    except OSError:
        return None


def _git_staged_text(repo: Path, rel: str) -> str | None:
    try:
        proc = subprocess.run(
            ["git", "show", f":{rel}"],
            cwd=str(repo),
            capture_output=True,
            check=False,
        )
        return proc.stdout.decode("utf-8", errors="replace") if proc.returncode == 0 else None
    except OSError:
        return None


def _added_line_numbers(old_text: str | None, new_text: str) -> set[int] | None:
    if old_text is None:
        return None
    old_lines = old_text.splitlines()
    new_lines = new_text.splitlines()
    sm = difflib.SequenceMatcher(None, old_lines, new_lines, autojunk=False)
    added: set[int] = set()
    for tag, _i1, _i2, j1, j2 in sm.get_opcodes():
        if tag in ("insert", "replace"):
            added.update(range(j1 + 1, j2 + 1))
    return added


def _finding(rule: str, rel: str, line: int, message: str, *, severity: str = "WARNING") -> dict[str, Any]:
    return {
        "severity": severity,
        "rule": rule,
        "file": rel,
        "line": line,
        "message": message,
    }


def find_unused_private_vals(
    rel: str,
    raw_text: str,
    added_lines: set[int] | None = None,
    *,
    masked_text: str | None = None,
) -> list[dict[str, Any]]:
    """Detect unused `private [const] val/var` declarations in a Kotlin production file."""
    findings: list[dict[str, Any]] = []
    masked = masked_text if masked_text is not None else mask_comments_and_strings(raw_text, rel_path=rel)
    matches = list(_PRIVATE_PROP_RE.finditer(masked))
    if not matches:
        return findings

    # Keep string literals intact so `"$myVal"` and `"${myVal}"` count as references.
    no_comments = strip_kotlin_comments_preserving_strings(raw_text)
    raw_lines = raw_text.splitlines()
    masked_lines = masked.splitlines()

    for m in matches:
        name = m.group(1)
        if not name or name.startswith("_") or name in _PROP_SKIP_NAMES:
            continue
        decl_line = masked[: m.start(1)].count("\n") + 1
        if added_lines is not None and decl_line not in added_lines:
            continue
        ann_win = "\n".join(raw_lines[max(0, decl_line - 6) : decl_line])
        if _PROP_SKIP_ANNOTATIONS_RE.search(ann_win):
            continue
        if decl_line - 1 < len(masked_lines):
            prev_win = "\n".join(masked_lines[max(0, decl_line - 12) : decl_line])
            if re.search(r"\bdata\s+class\b", prev_win) and prev_win.count("(") > prev_win.count(")"):
                continue

        # Exact 1-to-1 offset blanking (both `masked` and `no_comments` preserve exact source offsets).
        start_i, end_i = m.start(1), m.end(1)
        rest_text = no_comments[:start_i] + (" " * (end_i - start_i)) + no_comments[end_i:]
        if not re.search(rf"(?:\b{re.escape(name)}\b|\${re.escape(name)}\b|`{re.escape(name)}`)", rest_text):
            findings.append(_finding(
                "UNUSED_PRIVATE_VAL",
                rel,
                decl_line,
                f"Unused private property '{name}' is never referenced in {Path(rel).name}. Wire it in or remove dead state.",
            ))
    return findings


def find_commented_out_code_blocks(rel: str, raw_text: str, added_lines: set[int] | None = None) -> list[dict[str, Any]]:
    """Detect contiguous runs of >=4 single-line `//` comments that look like commented-out code."""
    findings: list[dict[str, Any]] = []
    lines = raw_text.splitlines()
    run_start = 0
    run_lines: list[tuple[int, str]] = []

    def _flush() -> None:
        if len(run_lines) < _COMMENTED_BLOCK_MIN_LINES:
            return
        if added_lines is not None and not any(ln_no in added_lines for ln_no, _ in run_lines):
            return
        code_like = sum(1 for _, body in run_lines if _CODE_COMMENT_TOKEN_RE.search(body))
        if code_like >= _COMMENTED_BLOCK_MIN_CODE_LINES:
            findings.append(_finding(
                "COMMENTED_OUT_CODE",
                rel,
                run_start,
                f"Commented-out code block ({len(run_lines)} lines). Delete dead code instead of leaving it commented out (Git preserves history).",
            ))

    for idx, line in enumerate(lines, start=1):
        stripped = line.strip()
        if stripped.startswith("//") and not stripped.startswith("///"):
            body = stripped[2:].strip()
            if not run_lines:
                run_start = idx
            run_lines.append((idx, body))
        else:
            _flush()
            run_lines = []
    _flush()
    return findings


def _extract_function_fingerprints(
    path: Path,
    rel: str,
    raw_text: str,
    *,
    masked_text: str | None = None,
    use_temp_for_outline: bool = False,
) -> list[dict[str, Any]]:
    """Extract normalized SHA-256 fingerprints for substantial functions (>=8 non-blank lines)."""
    if len(raw_text) < _DUP_MIN_CHARS or raw_text.count("\n") < _DUP_MIN_LINES or "fun " not in raw_text:
        return []
    try:
        if use_temp_for_outline:
            with tempfile.NamedTemporaryFile("w", suffix=path.suffix or ".kt", encoding="utf-8", delete=False) as tf:
                tf.write(raw_text)
                tmp_path = Path(tf.name)
            try:
                entries = outline(tmp_path)
            finally:
                try:
                    tmp_path.unlink()
                except OSError:
                    pass
        else:
            entries = outline(path)
    except Exception:
        return []
    if not entries:
        return []
    raw_lines = raw_text.splitlines()
    masked = masked_text if masked_text is not None else mask_comments_and_strings(raw_text, rel_path=rel)
    masked_lines = masked.splitlines()
    out: list[dict[str, Any]] = []
    for entry in entries:
        if entry.get("kind") not in ("fun", "method"):
            continue
        name = str(entry.get("name") or "")
        if not name or name in _DUP_SKIP_NAMES or name.endswith("Preview"):
            continue
        start = int(entry.get("line") or 0)
        end = int(entry.get("end_line") or 0)
        if start <= 0 or end <= start or (end - start + 1) < _DUP_MIN_LINES:
            continue
        ann_win = "\n".join(raw_lines[max(0, start - 6) : start])
        if _PREVIEW_ANN_RE.search(ann_win):
            continue
        body_slice = masked_lines[start:end]  # exclude declaration header line itself
        non_trivial = [ln.strip() for ln in body_slice if ln.strip() and ln.strip() not in ("{", "}", ");")]
        if len(non_trivial) < _DUP_MIN_LINES:
            continue
        canonical = re.sub(r"\s+", " ", " ".join(non_trivial)).strip()
        if len(canonical) < _DUP_MIN_CHARS:
            continue
        digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:16]
        out.append({
            "file": rel,
            "line": start,
            "name": name,
            "lines": len(non_trivial),
            "digest": digest,
        })
    return out


def _collect_prod_kotlin_files(repo: Path, scope_prefix: str = "") -> list[Path]:
    out: list[Path] = []
    prefix_norm = scope_prefix.replace("\\", "/").strip("/")
    walk_root = (repo / prefix_norm) if prefix_norm else repo
    if not walk_root.is_dir():
        return out
    for dirpath, dirnames, filenames in os.walk(walk_root):
        dirnames[:] = [d for d in dirnames if d not in SKIP_PARTS]
        for fname in filenames:
            if not fname.endswith(".kt"):
                continue
            p = Path(dirpath) / fname
            try:
                rel = p.relative_to(repo).as_posix()
            except ValueError:
                continue
            if is_kmp_or_android_test_path(rel):
                continue
            out.append(p)
    return sorted(out)


def scan_slop(
    repo: Path,
    rel_paths: list[str],
    *,
    staged: bool = False,
    all_files: bool = False,
    strict: bool = False,
    scope_prefix: str = "",
) -> tuple[bool, str, dict[str, Any]]:
    """Run deterministic 0-token dead-code & duplication slop checks.

    Returns `(ok, detail_message, details)`. Advisory by default (`ok=True`), blocking when `strict=True`.
    """
    repo_res = Path(repo).resolve()
    strict_mode = strict or os.environ.get("HARNESS_STRICT_SLOP", "").strip().lower() in {"1", "true", "yes"}
    severity = "CRITICAL" if strict_mode else "WARNING"

    target_rels = [
        str(r).replace("\\", "/").lstrip("/")
        for r in rel_paths
        if str(r).replace("\\", "/").endswith(".kt")
        and not is_kmp_or_android_test_path(str(r))
        and not any(part in SKIP_PARTS for part in Path(str(r).replace("\\", "/")).parts)
    ]
    if not target_rels:
        return True, "0 Kotlin production files in scope", {
            "scanned": 0,
            "critical": 0,
            "warnings": 0,
            "findings": [],
        }

    findings: list[dict[str, Any]] = []
    target_fps: list[dict[str, Any]] = []
    target_set = set(target_rels)
    scanned = 0

    for rel in target_rels:
        p = repo_res / rel
        if staged and not all_files:
            raw_text = _git_staged_text(repo_res, rel)
        else:
            try:
                raw_text = p.read_text(encoding="utf-8", errors="replace") if p.is_file() else None
            except OSError:
                raw_text = None
        if raw_text is None:
            continue
        scanned += 1
        added_lines = None if all_files else _added_line_numbers(_git_head_text(repo_res, rel), raw_text)
        masked_text = mask_comments_and_strings(raw_text, rel_path=rel)

        for item in find_unused_private_vals(rel, raw_text, added_lines=added_lines, masked_text=masked_text):
            item["severity"] = severity
            findings.append(item)
        for item in find_commented_out_code_blocks(rel, raw_text, added_lines=added_lines):
            item["severity"] = severity
            findings.append(item)
        if p.is_file() or (staged and not all_files):
            target_fps.extend(
                _extract_function_fingerprints(
                    p,
                    rel,
                    raw_text,
                    masked_text=masked_text,
                    use_temp_for_outline=bool(staged and not all_files),
                )
            )

    # Cross-file duplicate function body check
    if target_fps:
        corpus_by_digest: dict[str, list[dict[str, Any]]] = {}
        for fp in target_fps:
            corpus_by_digest.setdefault(fp["digest"], []).append(fp)

        if not all_files:
            needed_digests = set(corpus_by_digest)
            for other_p in _collect_prod_kotlin_files(repo_res, scope_prefix=scope_prefix):
                try:
                    other_rel = other_p.relative_to(repo_res).as_posix()
                except ValueError:
                    continue
                if other_rel in target_set:
                    continue
                try:
                    if other_p.stat().st_size < _DUP_MIN_CHARS:
                        continue
                    other_txt = other_p.read_text(encoding="utf-8", errors="replace")
                except OSError:
                    continue
                for fp in _extract_function_fingerprints(other_p, other_rel, other_txt):
                    if fp["digest"] in needed_digests:
                        corpus_by_digest[fp["digest"]].append(fp)

        reported_pairs: set[tuple[str, int, str]] = set()
        for digest, group in corpus_by_digest.items():
            if len(group) < 2:
                continue
            # Prefer reporting against modified target files
            sorted_group = sorted(group, key=lambda x: (x["file"], x["line"]))
            canonical_ref = sorted_group[0]
            for item in sorted_group[1:]:
                if not all_files and item["file"] not in target_set and canonical_ref["file"] not in target_set:
                    continue
                owner = item if (all_files or item["file"] in target_set) else canonical_ref
                peer = canonical_ref if owner is item else item
                key = (owner["file"], owner["line"], digest)
                if key in reported_pairs:
                    continue
                reported_pairs.add(key)
                findings.append(_finding(
                    "DUPLICATE_FUNCTION_BODY",
                    owner["file"],
                    owner["line"],
                    (
                        f"Function '{owner['name']}' ({owner['lines']} lines) duplicates "
                        f"'{peer['name']}' at {peer['file']}:{peer['line']}. Reuse or extract a shared helper."
                    ),
                    severity=severity,
                ))

    critical = [f for f in findings if f["severity"] == "CRITICAL"]
    warnings = [f for f in findings if f["severity"] != "CRITICAL"]
    lines_out = [
        f"[{f['severity']}:{f['rule']}] {f['file']}:{f['line']} — {f['message']}"
        for f in (critical + warnings)[:25]
    ]
    detail = "\n".join(lines_out) if lines_out else f"0 slop findings across {scanned} Kotlin file(s)"
    return len(critical) == 0, detail, {
        "scanned": scanned,
        "critical": len(critical),
        "warnings": len(warnings),
        "strict": strict_mode,
        "findings": findings,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", default=str(REPO), help="Target repository root")
    parser.add_argument("--staged", action="store_true", help="Inspect staged changes only")
    parser.add_argument("--all", action="store_true", help="Inspect all production Kotlin files")
    parser.add_argument("--strict", action="store_true", help="Treat slop findings as blocking errors")
    parser.add_argument("--files", nargs="*", help="Explicit relative paths to inspect")
    parser.add_argument("--json", action="store_true", help="Emit structured JSON output")
    args = parser.parse_args(argv)

    repo = Path(args.repo).resolve()
    if args.files:
        rels = list(args.files)
    elif args.all:
        rels = [p.relative_to(repo).as_posix() for p in _collect_prod_kotlin_files(repo)]
    else:
        rels = sorted({p.relative_to(repo).as_posix() for p in changed_paths(repo=repo, staged_only=args.staged)})

    ok, detail, info = scan_slop(
        repo,
        rels,
        staged=bool(args.staged),
        all_files=bool(args.all),
        strict=bool(args.strict),
    )
    if args.json:
        print(json.dumps({"status": "PASS" if ok else "FAIL", "detail": detail, **info}, ensure_ascii=False, indent=2))
    else:
        tag = "OK" if ok else "FAIL"
        print(f"[{tag}] Slop guard: {detail}")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
