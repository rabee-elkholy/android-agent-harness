"""Project-local zero-token custom lint & architecture rules runner.

Reads `.agents/project-context/custom-lint-rules.json` (preserved across Harness kit
updates) and enforces regex and horizontal-feature-import rules over changed or
selected `.kt`, `.java`, and `.xml` files using Python stdlib only.
"""
from __future__ import annotations

import json
import re
from pathlib import Path, PurePosixPath
from typing import Any

RULES_REL_PATH = ".agents/project-context/custom-lint-rules.json"


def _glob_matches(rel_posix: str, pattern: str) -> bool:
    pat = str(pattern or "").replace("\\", "/").lstrip("./")
    if not pat:
        return False
    p = PurePosixPath(rel_posix)
    if p.match(pat):
        return True
    if pat.startswith("**/"):
        return p.match(pat[3:]) or rel_posix.endswith("/" + pat[3:].lstrip("*"))
    return False


def _matches_any(rel_posix: str, globs: list[str] | tuple[str, ...]) -> bool:
    return any(_glob_matches(rel_posix, g) for g in globs)


def _strip_kt_comments_and_strings(line: str) -> str:
    """Replace string literal contents and line comments cleanly while preserving indices."""
    out: list[str] = []
    i = 0
    n = len(line)
    in_str: str | None = None
    while i < n:
        ch = line[i]
        if in_str:
            if ch == "\\" and i + 1 < n:
                out.append("  ")
                i += 2
                continue
            if ch == in_str:
                in_str = None
                out.append(ch)
            else:
                out.append(" ")
            i += 1
            continue
        if ch == "/" and i + 1 < n and line[i + 1] == "/":
            out.append(" " * (n - i))
            break
        if ch in ('"', "'"):
            in_str = ch
        out.append(ch)
        i += 1
    return "".join(out)


def load_custom_rules(repo: Path) -> tuple[list[dict[str, Any]], str | None]:
    rules_path = repo / RULES_REL_PATH
    if not rules_path.is_file():
        return [], None
    try:
        data = json.loads(rules_path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as exc:
        return [], f"Invalid JSON in {RULES_REL_PATH}: {exc}"
    if not isinstance(data, dict):
        return [], f"Invalid schema in {RULES_REL_PATH}: root must be an object"
    raw_rules = data.get("rules")
    if not isinstance(raw_rules, list):
        return [], f"Invalid schema in {RULES_REL_PATH}: 'rules' must be an array"
    return [r for r in raw_rules if isinstance(r, dict)], None


def _eval_regex_rule(
    rule: dict[str, Any],
    rel: str,
    raw_text: str,
    lines: list[str],
) -> list[dict[str, Any]]:
    rule_id = str(rule.get("id") or "custom-regex")
    severity = str(rule.get("severity") or "ERROR").strip().upper()
    pattern_src = str(rule.get("pattern") or "")
    if not pattern_src:
        return []
    try:
        regex = re.compile(pattern_src, re.MULTILINE if rule.get("multiline") else 0)
    except re.error as exc:
        return [{
            "rule_id": rule_id,
            "severity": "ERROR",
            "file": rel,
            "line": 1,
            "message": f"Invalid regex in custom rule '{rule_id}': {exc}",
        }]
    neg_src = str(rule.get("negative_pattern") or "").strip()
    neg_re = re.compile(neg_src) if neg_src else None
    is_kt = rel.endswith((".kt", ".kts", ".java"))
    strip_cs = bool(rule.get("skip_comments_and_strings", is_kt))
    message = str(rule.get("message") or f"Matched forbidden pattern `{pattern_src}`")
    findings: list[dict[str, Any]] = []

    if rule.get("multiline"):
        target = raw_text
        if regex.search(target) and not (neg_re and neg_re.search(target)):
            findings.append({
                "rule_id": rule_id,
                "severity": severity,
                "file": rel,
                "line": 1,
                "message": message,
            })
        return findings

    in_block_comment = False
    for idx, raw_ln in enumerate(lines, start=1):
        scan_ln = raw_ln
        if is_kt and strip_cs:
            stripped = raw_ln.strip()
            if in_block_comment:
                if "*/" in raw_ln:
                    in_block_comment = False
                    scan_ln = raw_ln.split("*/", 1)[1]
                else:
                    continue
            elif "/*" in raw_ln and "*/" not in raw_ln.split("/*", 1)[1]:
                in_block_comment = True
                scan_ln = raw_ln.split("/*", 1)[0]
            scan_ln = _strip_kt_comments_and_strings(scan_ln)
        if not regex.search(scan_ln):
            continue
        if neg_re and neg_re.search(raw_ln):
            continue
        if is_kt and re.search(rf"@Suppress\s*\([^)]*{re.escape(rule_id)}", raw_ln):
            continue
        findings.append({
            "rule_id": rule_id,
            "severity": severity,
            "file": rel,
            "line": idx,
            "message": message,
        })
    return findings


def _eval_horizontal_import_rule(
    rule: dict[str, Any],
    rel: str,
    lines: list[str],
) -> list[dict[str, Any]]:
    if not rel.endswith((".kt", ".java")):
        return []
    rule_id = str(rule.get("id") or "horizontal-feature-import")
    severity = str(rule.get("severity") or "ERROR").strip().upper()
    pkg_re_src = str(rule.get("feature_package_regex") or r"\.feature\.([A-Za-z0-9_]+)")
    try:
        pkg_re = re.compile(pkg_re_src)
    except re.error as exc:
        return [{
            "rule_id": rule_id,
            "severity": "ERROR",
            "file": rel,
            "line": 1,
            "message": f"Invalid feature_package_regex in '{rule_id}': {exc}",
        }]

    own_feature: str | None = None
    for raw_ln in lines[:25]:
        m_pkg = re.match(r"^\s*package\s+([A-Za-z0-9_.]+)", raw_ln)
        if m_pkg:
            m_feat = pkg_re.search(m_pkg.group(1))
            if m_feat and m_feat.lastindex:
                own_feature = m_feat.group(1).strip().lower()
            break
    if not own_feature:
        return []

    allowed = {str(x).strip().lower() for x in (rule.get("allow_cross_feature") or []) if str(x).strip()}
    message = str(rule.get("message") or "Horizontal feature-to-feature import violates module isolation.")
    findings: list[dict[str, Any]] = []
    for idx, raw_ln in enumerate(lines, start=1):
        m_imp = re.match(r"^\s*import\s+([A-Za-z0-9_.*]+)", raw_ln)
        if not m_imp:
            continue
        imp_path = m_imp.group(1)
        m_feat = pkg_re.search(imp_path)
        if not m_feat or not m_feat.lastindex:
            continue
        target_feat = m_feat.group(1).strip().lower()
        if target_feat and target_feat != own_feature and target_feat not in allowed:
            findings.append({
                "rule_id": rule_id,
                "severity": severity,
                "file": rel,
                "line": idx,
                "message": f"{message} ('{own_feature}' imports '{target_feat}' via `{imp_path}`)",
            })
    return findings


def run_custom_rules(repo: Path, rel_paths: list[str]) -> tuple[bool, str, dict[str, Any]]:
    """Run project-local custom lint rules against the given repo-relative paths."""
    rules, load_err = load_custom_rules(repo)
    if load_err:
        return False, load_err, {"active": True, "errors": 1, "warnings": 0, "findings": []}
    if not rules:
        return True, "no custom-lint-rules.json configured", {"active": False, "errors": 0, "warnings": 0, "findings": []}

    findings: list[dict[str, Any]] = []
    file_cache: dict[str, tuple[str, list[str]]] = {}

    for rule in rules:
        if rule.get("enabled", True) is False:
            continue
        kind = str(rule.get("kind") or "regex").strip().lower()
        include_globs = [str(g) for g in (rule.get("paths") or ["**/*.kt"])]
        exclude_globs = [str(g) for g in (rule.get("exclude_paths") or [])]

        for raw_rel in rel_paths:
            rel = str(raw_rel).replace("\\", "/").lstrip("./")
            if not _matches_any(rel, include_globs):
                continue
            if exclude_globs and _matches_any(rel, exclude_globs):
                continue
            target = repo / rel
            if not target.is_file():
                continue
            if rel not in file_cache:
                try:
                    raw_text = target.read_text(encoding="utf-8", errors="replace")
                except OSError:
                    continue
                file_cache[rel] = (raw_text, raw_text.splitlines())
            raw_text, lines = file_cache[rel]
            if kind == "regex":
                findings.extend(_eval_regex_rule(rule, rel, raw_text, lines))
            elif kind == "horizontal_import_isolation":
                findings.extend(_eval_horizontal_import_rule(rule, rel, lines))

    errors = [f for f in findings if f.get("severity") != "WARNING"]
    warnings = [f for f in findings if f.get("severity") == "WARNING"]
    ok = len(errors) == 0

    lines_out: list[str] = []
    for f in (errors + warnings)[:25]:
        lines_out.append(f"[{f['severity']}:{f['rule_id']}] {f['file']}:{f['line']} — {f['message']}")
    if len(findings) > 25:
        lines_out.append(f"... (+{len(findings) - 25} more custom rule finding(s))")

    detail = "\n".join(lines_out) if lines_out else f"0 violations across {len(rules)} custom rule(s)"
    return ok, detail, {
        "active": True,
        "rules_count": len(rules),
        "errors": len(errors),
        "warnings": len(warnings),
        "findings": findings,
    }


def scaffold_starter_custom_rules(repo: Path, *, package_prefix: str = "", force: bool = False) -> tuple[Path, bool]:
    """Create a starter `.agents/project-context/custom-lint-rules.json` file if absent."""
    target = repo / RULES_REL_PATH
    if target.exists() and not force:
        return target, False
    pkg_re = (
        re.escape(package_prefix.strip(".")) + r"\.feature\.([A-Za-z0-9_]+)"
        if package_prefix.strip(".")
        else r"\.feature\.([A-Za-z0-9_]+)"
    )
    starter = {
        "schema_version": 1,
        "rules": [
            {
                "id": "no-modifier-composed",
                "enabled": True,
                "kind": "regex",
                "severity": "ERROR",
                "paths": ["**/*.kt"],
                "exclude_paths": ["**/*Test.kt", "**/test/**"],
                "pattern": r"\bModifier\.composed\s*\{",
                "message": "Avoid deprecated Modifier.composed {}; use Modifier.Node for zero-allocation Compose modifiers.",
            },
            {
                "id": "no-double-percent-compose-resources",
                "enabled": True,
                "kind": "regex",
                "severity": "ERROR",
                "paths": ["**/composeResources/**/strings.xml"],
                "pattern": r"%%",
                "skip_comments_and_strings": False,
                "message": "Compose Multiplatform stringResource() treats '%' literally; use single '%' instead of '%%'.",
            },
            {
                "id": "no-horizontal-feature-imports",
                "enabled": True,
                "kind": "horizontal_import_isolation",
                "severity": "ERROR",
                "paths": ["**/*.kt"],
                "exclude_paths": ["**/*Test.kt", "**/test/**"],
                "feature_package_regex": pkg_re,
                "allow_cross_feature": [],
                "message": "Horizontal feature-to-feature imports are forbidden; depend on shared core/domain modules.",
            },
            {
                "id": "no-raw-m3-surface-or-hex-color",
                "enabled": False,
                "kind": "regex",
                "severity": "ERROR",
                "paths": ["**/*.kt"],
                "exclude_paths": ["**/core/designsystem/**", "**/designsystem/**", "**/theme/**", "**/*Test.kt"],
                "pattern": r"\bandroidx\.compose\.material3\.Surface\b|\bColor\s*\(\s*0x[0-9A-Fa-f]{6,8}\s*\)",
                "message": "Enable after adjusting exclude_paths: use your app Design System surfaces & tokens outside designsystem/.",
            },
            {
                "id": "no-hardcoded-dispatchers-io",
                "enabled": False,
                "kind": "regex",
                "severity": "WARNING",
                "paths": ["**/*.kt"],
                "exclude_paths": ["**/*Dispatchers*", "**/*Module.kt", "**/*Test.kt", "**/test/**"],
                "pattern": r"\bDispatchers\.(?:IO|Default)\b",
                "message": "Enable if using injected DispatchersProvider instead of Dispatchers.IO / Dispatchers.Default.",
            },
        ],
    }
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(starter, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    return target, True
