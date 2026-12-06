"""Unit-test delivery gate with baseline-aware regression classification.

Usage:
  python .agents/scripts/run_tests_gate.py

Runs the configured unit-test Gradle task, parses the JUnit XML reports, and
classifies every failure:

  NEW_REGRESSION    failed now and is absent from the baseline -> BLOCK (exit 1)
  BASELINE_IGNORED  failed now and is recorded in the baseline -> tolerated
                    (pre-existing debt, never reported as a regression)
  TASK_START_IGNORED failed the same way in this task's run before its first edit
                    (`--record-start` or `--capture-red`) and is not the
                    task's reproduction -> tolerated and named (O64)

Writes the `unit_tests` gate artifact consumed by final_verdict.py. When the
Gradle run fails environmentally, the exit-30 protocol applies unchanged.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import xml.etree.ElementTree as ET
from _vnext_common import ValidationError
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from baseline_capture import (  # noqa: E402
    load_baseline,
    parse_report,
)
from _env_codes import EXIT_ENV  # noqa: E402
from _gate_results import current_head_sha, write_gate_result  # noqa: E402
from _live_process import enable_line_buffered_stdio, live_print, step_progress  # noqa: E402
from _repo_files import REPO, repo_glob  # noqa: E402


def report_paths(repo: Path, task: str | list[str]) -> list[Path]:
    if isinstance(task, (list, tuple)):
        return sorted({path for item in task for path in report_paths(repo, item)})
    parts = [item for item in task.strip().split(":") if item]
    if len(parts) >= 1:
        module = repo.joinpath(*parts[:-1])
        from _graph_core import parse_gradle_modules
        nodes, _ = parse_gradle_modules(repo)
        node = nodes.get(":" + ":".join(parts[:-1]))
        if node and node.file_path:
            module = (repo / node.file_path).parent
        exact = module / "build" / "test-results" / parts[-1]
        found = sorted(path for path in exact.rglob("*.xml") if path.is_file())
        if found or parts[-1] not in {"allTests", "check"}:
            return found
        test_results_dir = module / "build" / "test-results"
        if test_results_dir.is_dir():
            return sorted(
                path for path in test_results_dir.rglob("*.xml")
                if path.is_file() and "androidtest" not in path.as_posix().lower()
            )
        return []
    return sorted(path for path in repo_glob(repo, "**/build/test-results/**/*.xml") if path.is_file() and "androidtest" not in path.as_posix().lower())


def collect_test_summary(repo: Path, task: str | list[str]) -> dict[str, int]:
    totals = {"executed": 0, "skipped": 0, "failed": 0, "reports": 0}
    for report in report_paths(repo, task):
        try:
            root = ET.parse(report).getroot()
        except (OSError, ET.ParseError):
            continue
        suites = [root] if root.tag.endswith("testsuite") else list(root.findall(".//testsuite"))
        for suite in suites:
            tests = int(float(suite.attrib.get("tests", "0") or 0))
            skipped = int(float(suite.attrib.get("skipped", "0") or 0))
            failures = int(float(suite.attrib.get("failures", "0") or 0))
            errors = int(float(suite.attrib.get("errors", "0") or 0))
            totals["executed"] += max(0, tests - skipped)
            totals["skipped"] += skipped
            totals["failed"] += failures + errors
            totals["reports"] += 1
    return totals


def collect_executed_tests(repo: Path, task: str | list[str]) -> list[str]:
    names: set[str] = set()
    for report in report_paths(repo, task):
        try:
            root = ET.fromstring(report.read_text(encoding="utf-8", errors="replace"))
        except Exception:
            continue
        for case in root.iter("testcase"):
            classname = str(case.get("classname") or "").strip()
            name = str(case.get("name") or "").strip()
            if classname and name:
                names.add(f"{classname}#{name}")
                names.add(f"{classname}.{name}")
                names.add(name)
            elif name:
                names.add(name)
            elif classname:
                names.add(classname)
    return sorted(names)


def collect_test_outcomes(repo: Path, task, reports_before=None) -> dict[str, str]:
    """Exact fully qualified case outcomes; skipped or stale cases cannot prove coverage."""
    outcomes: dict[str, str] = {}
    priority = {"PASS": 0, "SKIPPED": 1, "FAIL": 2}
    for path in report_paths(repo, task):
        if reports_before is not None:
            stat = path.stat()
            if reports_before.get(path.resolve().as_posix()) == (stat.st_mtime_ns, stat.st_size):
                continue
        root = ET.fromstring(path.read_text(encoding="utf-8"))
        for case in root.iter("testcase"):
            classname, name = case.get("classname"), case.get("name")
            if not classname or not name:
                continue
            identity = f"{classname}#{name}"
            status = "FAIL" if case.find("failure") is not None or case.find("error") is not None else "SKIPPED" if case.find("skipped") is not None else "PASS"
            if priority[status] >= priority.get(outcomes.get(identity, "PASS"), 0):
                outcomes[identity] = status
            if len(outcomes) > 50000:
                raise ValidationError("too many test outcomes for acceptance coverage")
    return outcomes


def collect_task_failures(repo: Path, task: str | list[str]) -> list[dict]:
    entries: dict[str, dict] = {}
    for report in report_paths(repo, task):
        for item in parse_report(report):
            entries[item["fingerprint"]] = item
    return sorted(entries.values(), key=lambda item: item["test_name"])


def report_signatures(repo: Path, task: str | list[str]) -> dict[str, tuple[int, int]]:
    result: dict[str, tuple[int, int]] = {}
    for path in report_paths(repo, task):
        try:
            stat = path.stat()
            result[path.resolve().as_posix()] = (stat.st_mtime_ns, stat.st_size)
        except OSError:
            continue
    return result


def baseline_advisory(baseline: dict | None, head: str) -> str:
    if not baseline:
        return ""
    baseline_commit = str(baseline.get("baseline_commit") or "")
    if not baseline_commit or not head:
        return ""
    if baseline_commit == head:
        return ""
    return (
        f"[!] BASELINE ADVISORY: baseline was captured at {baseline_commit[:12]}, "
        f"current HEAD is {head[:12]}. Pre-existing debt is still honored; "
        "refresh the baseline (clean tree + --approve) only when the developer asks."
    )


def classify_failures(failed: list[dict], baseline: dict | None) -> tuple[list[dict], list[dict], int]:
    if not baseline:
        return list(failed), [], 0
    unit_tests = baseline.get("unit_tests") or []
    known = {str(item.get("fingerprint") or "") for item in unit_tests if item.get("fingerprint")}
    # If baseline was captured before enhanced fingerprinting, allow fallback to legacy_fingerprint
    has_enhanced_schema = any(item.get("error_type") is not None for item in unit_tests)

    new_regressions: list[dict] = []
    ignored: list[dict] = []
    for item in failed:
        fp = item.get("fingerprint")
        leg_fp = item.get("legacy_fingerprint") or fp
        if fp in known:
            ignored.append(item)
        elif not has_enhanced_schema and leg_fp in known:
            ignored.append(item)
        else:
            new_regressions.append(item)
    return new_regressions, ignored, len(known)


TASK_START_FAILURES = "task-start-failures.json"


def _task_directory(repo: Path, task_id: str) -> Path:
    state = repo / ".agents/state" if (repo / ".agents").is_dir() else repo / "agents/state"
    return state / "tasks" / task_id


def load_task_start_failures(repo: Path, task_id: str | None = None) -> dict:
    """Failures recorded before the task's fix, minus its RED reproduction.

    Returns {test_name: fingerprint}. A reproduction test must turn green, so it is never tolerated.
    """
    try:
        from _vnext_common import read_json

        if not task_id:
            from mutation_guard import active_plan

            task_id = str(active_plan(repo).get("task_id") or "")
        if not task_id:
            return {}
        directory = _task_directory(repo, task_id)
        path = directory / TASK_START_FAILURES
        if not path.is_file():
            return {}
        data = read_json(path)
        if str(data.get("task_id") or "") != task_id:
            return {}
        recorded = {
            str(item.get("test_name") or ""): str(item.get("fingerprint") or "")
            for item in data.get("failures") or []
            if item.get("test_name") and item.get("fingerprint")
        }
        red_path = directory / "red-evidence.json"
        if red_path.is_file():
            for item in read_json(red_path).get("failed_tests") or []:
                recorded.pop(str(item.get("test_id") or ""), None)
        return recorded
    except Exception:
        return {}


def split_task_start_failures(failed: list[dict], task_start: dict | None) -> tuple[list[dict], list[dict]]:
    """(still failing, predating the task): a match needs the same test and the same failure."""
    if not task_start:
        return list(failed), []
    remaining: list[dict] = []
    predating: list[dict] = []
    for item in failed:
        if task_start.get(str(item.get("test_name") or "")) == str(item.get("fingerprint") or ""):
            predating.append(item)
        else:
            remaining.append(item)
    return remaining, predating


def _kmp_or_module_test_suffix(repo: Path, module: str, build: str, catalog_ids: dict[str, str], default_suffix: str) -> str:
    from _modules import detect_kmp_build_script
    from wizard.discovery import _resolve_catalog_aliases

    resolved = _resolve_catalog_aliases(build, catalog_ids)
    kmp_info = detect_kmp_build_script(build, resolved)
    if kmp_info["has_agp_kmp_library"]:
        return "testAndroidHostTest"
    if kmp_info["has_kmp_plugin"]:
        mod_rel = module.lstrip(":").replace(":", "/")
        mod_dir = repo / mod_rel if mod_rel else repo
        if kmp_info["has_android_target"] or (mod_dir / "src" / "androidMain").is_dir():
            return default_suffix
        if kmp_info["has_jvm_target"] or (mod_dir / "src" / "jvmMain").is_dir() or (mod_dir / "src" / "desktopMain").is_dir():
            return "jvmTest"
        if kmp_info["has_ios_target"] and sys.platform == "darwin":
            import platform
            return "iosX64Test" if platform.machine().lower() in {"x86_64", "amd64"} else "iosSimulatorArm64Test"
        return "allTests"
    jvm = bool(re.search(r'''kotlin\s*\(\s*["']jvm["']|["'](?:org\.jetbrains\.kotlin\.jvm|java|java-library)["']''', resolved))
    android = bool(re.search(r"com\.android\.|org\.jetbrains\.kotlin\.multiplatform", resolved))
    return "test" if jvm and not android else default_suffix


def resolve_target_task(repo: Path, requested_task: str | None) -> str:
    if requested_task:
        return requested_task
    from baseline_capture import _unit_test_task
    default_task = _unit_test_task()
    try:
        from _repo_files import changed_paths
        changed = changed_paths(repo=repo)
        if not changed:
            return default_task
        root_build_names = {"build.gradle", "build.gradle.kts", "settings.gradle", "settings.gradle.kts", "gradle.properties", "libs.versions.toml"}
        if any(p.name in root_build_names or p.parent == repo for p in changed if p.suffix in {".gradle", ".kts", ".toml", ".properties"}):
            return default_task
        mods = set()
        for p in changed:
            rel = p.relative_to(repo).as_posix()
            if "/src/" in rel:
                mod_path = rel.split("/src/")[0]
                mod_name = ":" + mod_path.replace("/", ":") if mod_path and mod_path != "." else ":app"
                mods.add(mod_name)
        if len(mods) == 1 and ":app" not in mods:
            single_mod = list(mods)[0]
            task_suffix = default_task.split(":")[-1] if ":" in default_task else "testDebugUnitTest"
            mod_rel = single_mod.lstrip(":").replace(":", "/")
            mod_dir = repo / mod_rel
            build_text = ""
            for bf in (mod_dir / "build.gradle.kts", mod_dir / "build.gradle"):
                if bf.is_file():
                    build_text += bf.read_text(encoding="utf-8", errors="replace")
            if build_text:
                from wizard.discovery import _catalog_plugin_ids
                task_suffix = _kmp_or_module_test_suffix(repo, single_mod, build_text, _catalog_plugin_ids(repo), task_suffix)
                if sys.platform == "darwin" and any(
                    re.search(r"/src/(?:ios|apple|native)[^/]*/", p.relative_to(repo).as_posix())
                    for p in changed
                ):
                    from _modules import detect_kmp_build_script
                    from wizard.discovery import _resolve_catalog_aliases
                    kmp_info = detect_kmp_build_script(build_text, _resolve_catalog_aliases(build_text, _catalog_plugin_ids(repo)))
                    if kmp_info["has_ios_target"] or (mod_dir / "src" / "iosMain").is_dir() or (mod_dir / "src" / "appleMain").is_dir():
                        import platform
                        task_suffix = "iosX64Test" if platform.machine().lower() in {"x86_64", "amd64"} else "iosSimulatorArm64Test"
            return f"{single_mod}:{task_suffix}"
    except (OSError, ValueError, ImportError, ValidationError):
        pass
    return default_task


def _unit_test_scope() -> str:
    try:
        import _product
        return str(getattr(_product, "UNIT_TEST_SCOPE", "legacy") or "legacy").strip().lower()
    except Exception:
        return "legacy"


def _asset_pack_without_test_plugin(build: str, catalog_ids: dict[str, str]) -> bool:
    """Exclude only an explicitly applied asset-pack plugin with no unknown plugin logic.

    Unknown/convention plugins keep the conservative selection. A plugin mentioned
    in a comment or declared with apply false cannot exclude a module's tests.
    """
    from wizard.discovery import _resolve_catalog_aliases
    # Preserve quoted literals while removing comments, including URLs in strings.
    clean = re.sub(r'''("(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*')|//[^\n]*|/\*.*?\*/''',
                   lambda match: match.group(1) or " ", build, flags=re.S)
    clean = _resolve_catalog_aliases(clean, catalog_ids)
    literal_plugin = re.compile(r'''\bid\s*(?:\(\s*)?["']([^"']+)["']|\bapply\s+plugin\s*:\s*["']([^"']+)["']''')
    plugins = {match.group(1) or match.group(2) for match in literal_plugin.finditer(clean)}
    # A dynamic id/apply call can supply tests even though its plugin name is not
    # statically visible. Remove only recognized literals, then keep all unknown
    # plugin logic conservative, including multiline apply and apply false.
    remaining = literal_plugin.sub(" ", clean)
    return plugins == {"com.android.asset-pack"} and not re.search(r'\b(?:id|apply|alias|kotlin)\b', remaining)



def _inspect_composite_and_convention_builds(
    repo: Path,
    changed_rel_paths: set[str],
    settings_texts: list[str],
    known_modules: set[str],
) -> tuple[bool, list[tuple[str, str]]]:
    """Inspect `buildSrc`, `build-logic`, and `includeBuild(...)` composite builds without blindly forcing broad runs.

    Returns `(force_broad, extra_module_edges)` where `extra_module_edges` are `(consumer_mod, dependency_mod)` pairs
    injected by static convention plugins (e.g. `implementation(project(":core:ui"))` inside `build-logic/`).
    Falls back conservatively to `force_broad=True` whenever:
    - Any changed file lies inside `buildSrc/` or an included composite build directory;
    - `includeBuild(...)` uses a non-literal expression or points outside `repo`; or
    - Convention build sources use dynamic `project(variable)` or `apply from` wiring.
    """
    composite_dirs: set[str] = set()
    for name in ("buildSrc", "build-logic"):
        if (repo / name).is_dir():
            composite_dirs.add(name)

    for st_txt in settings_texts:
        clean_st = re.sub(
            r"""("(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*')|//[^\n]*|/\*.*?\*/""",
            lambda m: m.group(1) or " ",
            st_txt,
            flags=re.S,
        )
        for m_inc in re.finditer(r"\bincludeBuild\s*(?:\(\s*([^)]+?)\s*\)|[ \t]+([^\r\n;{]+))", clean_st):
            raw_arg = (m_inc.group(1) or m_inc.group(2) or "").strip()
            m_lit = re.fullmatch(r"""(?:file\s*\(\s*)?["']([^"'$]+)["']\s*\)?""", raw_arg)
            if not m_lit:
                return True, []
            inc_rel = m_lit.group(1).strip().replace("\\", "/").strip("/")
            if not inc_rel:
                return True, []
            try:
                inc_abs = (repo / inc_rel).resolve()
                inc_norm = inc_abs.relative_to(repo.resolve()).as_posix()
            except ValueError:
                return True, []
            if not inc_abs.is_dir():
                return True, []
            composite_dirs.add(inc_norm)

    if not composite_dirs:
        return False, []

    for c_rel in changed_rel_paths:
        for comp_dir in composite_dirs:
            if c_rel == comp_dir or c_rel.startswith(f"{comp_dir}/"):
                return True, []

    injected_targets: set[str] = set()
    norm_known = {re.sub(r"[-_]", "", km.lower()): km for km in known_modules}
    lit_proj_re = re.compile(r"""\bproject\s*\(\s*(?:path\s*[:=]\s*)?["'](:[a-zA-Z0-9_:\-]+)["']\s*\)""")
    typesafe_proj_re = re.compile(r"\bprojects\.([a-zA-Z0-9_.]+)")

    for comp_dir in sorted(composite_dirs):
        comp_root = repo / comp_dir
        for src_file in comp_root.rglob("*"):
            if not src_file.is_file() or "build" in src_file.relative_to(comp_root).parts:
                continue
            if src_file.suffix.lower() not in {".kt", ".kts", ".groovy", ".gradle", ".java", ".toml", ".properties"}:
                continue
            try:
                raw = src_file.read_text(encoding="utf-8", errors="replace")
            except OSError:
                return True, []
            clean = re.sub(
                r"""("(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*')|//[^\n]*|/\*.*?\*/""",
                lambda m: m.group(1) or " ",
                raw,
                flags=re.S,
            )
            if re.search(r"apply\s*(?:\(|\s).*from", clean):
                return True, []
            spans: list[tuple[int, int]] = []
            for mp in lit_proj_re.finditer(clean):
                target_m = mp.group(1).strip()
                if target_m not in known_modules:
                    return True, []
                spans.append(mp.span())
                injected_targets.add(target_m)
            for mp in typesafe_proj_re.finditer(clean):
                cand = ":" + mp.group(1).strip().replace(".", ":")
                resolved_m = cand if cand in known_modules else norm_known.get(re.sub(r"[-_]", "", cand.lower()), "")
                if not resolved_m:
                    return True, []
                spans.append(mp.span())
                injected_targets.add(resolved_m)
            for mp_any in re.finditer(r"\bproject\s*\(", clean):
                if not any(s <= mp_any.start() < e for s, e in spans):
                    return True, []

    extra_edges: list[tuple[str, str]] = []
    if injected_targets:
        builtin_prefixes = (
            "com.android.", "org.jetbrains.", "kotlin", "java", "jacoco",
            "maven-publish", "signing", "com.google.devtools.ksp", "com.google.dagger.hilt",
        )
        for mod in sorted(known_modules):
            mod_rel = mod.lstrip(":").replace(":", "/")
            mod_dir = repo / mod_rel if mod_rel else repo
            b_txt = ""
            for b_name in ("build.gradle.kts", "build.gradle"):
                bf = mod_dir / b_name
                if bf.is_file():
                    b_txt += bf.read_text(encoding="utf-8", errors="replace") + "\n"
            if not b_txt:
                continue
            has_custom_plugin = False
            for pid in re.findall(r"""\bid\s*(?:\(\s*)?["']([^"']+)["']""", b_txt):
                if not pid.startswith(builtin_prefixes):
                    has_custom_plugin = True
                    break
            if not has_custom_plugin and "alias(libs.plugins." in b_txt:
                has_custom_plugin = True
            if has_custom_plugin:
                for inj in sorted(injected_targets):
                    if mod != inj:
                        extra_edges.append((mod, inj))

    return False, extra_edges


def resolve_impacted_test_patterns(repo: Path, changed_files: list[Path] | None = None) -> list[str]:
    """Resolve graph-impacted JUnit test class patterns (`--tests`) for fast inner-loop iteration.

    Follows `DEPENDS_ON` and `BINDS` (Hilt/Dagger/Koin/interface) edges up to 2 hops from changed files.
    Returns an empty list when build configs or XML resources changed or when no specific test classes match,
    allowing callers to fall back safely to module-level unit-test tasks without empty-filter failures.
    """
    from _modules import is_kmp_or_android_test_path
    from _repo_files import changed_paths

    paths = list(changed_files) if changed_files is not None else list(changed_paths(repo=repo))
    if not paths:
        return []

    rel_paths: list[str] = []
    for p in paths:
        try:
            rel = p.relative_to(repo).as_posix() if p.is_absolute() else p.as_posix()
        except ValueError:
            continue
        rel_paths.append(rel)
        if not rel.endswith((".kt", ".java", ".swift")):
            return []

    try:
        from _graph_core import EdgeKind, EntityType, GraphEngine
        ge = GraphEngine(repo)
        ge.sync(trust_stat=True, persist=False)
    except (ImportError, OSError, ValueError, KeyError, TypeError, ValidationError):
        return []

    binds_in: dict[str, set[str]] = {}
    for edge in ge.graph.edges:
        if edge.kind == EdgeKind.BINDS.value:
            binds_in.setdefault(edge.target, set()).add(edge.source)

    seed_ids: set[str] = set()
    direct_test_fqns: set[str] = set()
    changed_stems: set[str] = set()
    for rel in rel_paths:
        stem = Path(rel).stem
        if is_kmp_or_android_test_path(rel):
            for nid in ge.file_to_node_ids.get(rel, []):
                n = ge.graph.nodes.get(nid)
                if n:
                    direct_test_fqns.add(f"{n.package}.{n.name}" if n.package else n.name)
            if not ge.file_to_node_ids.get(rel):
                direct_test_fqns.add(f"*{stem}")
        else:
            changed_stems.add(stem)
            for nid in ge.file_to_node_ids.get(rel, []):
                seed_ids.add(nid)
                for contract_id in binds_in.get(nid, ()):
                    seed_ids.add(contract_id)
                    c_node = ge.graph.nodes.get(contract_id)
                    if c_node and c_node.name:
                        changed_stems.add(c_node.name)

    visited = set(seed_ids)
    frontier = set(seed_ids)
    for _ in range(2):
        nxt_frontier: set[str] = set()
        for nid in frontier:
            for src_id in ge.graph.get_sources(nid):
                if src_id not in visited:
                    visited.add(src_id)
                    nxt_frontier.add(src_id)
                    for contract_id in binds_in.get(src_id, ()):
                        if contract_id not in visited:
                            visited.add(contract_id)
                            nxt_frontier.add(contract_id)
        frontier = nxt_frontier
        if not frontier:
            break

    matched_patterns: set[str] = set(direct_test_fqns)
    for nid, node in ge.graph.nodes.items():
        if not node.file_path or not is_kmp_or_android_test_path(node.file_path):
            continue
        t_stem = Path(node.file_path).stem
        if nid in visited or (
            node.type == EntityType.TEST.value
            and any(
                t_stem.lower() in {f"{s.lower()}test", f"{s.lower()}tests", f"{s.lower()}spec"}
                or t_stem.lower().startswith(f"{s.lower()}test")
                for s in changed_stems
            )
        ):
            fqn = f"{node.package}.{node.name}" if node.package else node.name
            if _SAFE_TEST_FILTER_RE.fullmatch(fqn):
                matched_patterns.add(fqn)

    return sorted(matched_patterns)[:24]


def resolve_target_tasks(repo: Path, requested_task: str | None) -> list[str]:
    """Unit-test tasks for this run.

    Opted-in installs test changed modules and their transitive consumers.
    Build configuration and unresolved dependencies broaden selection to declared modules.
    Other installs keep the single-task behaviour of resolve_target_task.
    """
    if requested_task or _unit_test_scope() != "changed_modules":
        return [resolve_target_task(repo, requested_task)]
    from baseline_capture import _unit_test_task
    default_task = _unit_test_task()
    from _repo_files import changed_paths
    from _graph_core import parse_gradle_modules
    changed = changed_paths(repo=repo)
    if not changed:
        return [default_task]
    nodes, edges = parse_gradle_modules(repo)
    known = {name for name, node in nodes.items() if node.file_path}
    declared = {name for name, node in nodes.items() if node.metadata.get("declared")}
    default_module = default_task.rsplit(":", 1)[0] or ":app"
    task_suffix = default_task.split(":")[-1]
    selected = set()
    prod_selected = set()
    broad = False
    changed_rels: set[str] = set()
    for path in changed:
        rel = path.relative_to(repo).as_posix()
        changed_rels.add(rel)
        if rel.startswith(("buildSrc/", "build-logic/")):
            broad = True
            continue
        if "/src/" in rel:
            prefix = rel.split("/src/", 1)[0]
            mapped = {name for name, node in nodes.items() if node.file_path and Path(node.file_path).parent.as_posix() == prefix}
            mod_targets = mapped or {":" + prefix.replace("/", ":") if prefix else default_module}
            selected.update(mod_targets)
            if not re.search(r"/src/[^/]*test[^/]*/", rel, re.I):
                prod_selected.update(mod_targets)
        if (path.suffix in {".gradle", ".kts", ".toml", ".properties"} and "/src/" not in rel) or path.name in {"gradlew", "gradlew.bat"}:
            broad = True
    # Dynamic/custom build logic cannot justify excluding a declared consumer,
    # whereas root repository/resolutionStrategy-only allprojects blocks and static build-logic convention plugins are analyzed safely.
    settings_texts: list[str] = []
    for name in ("settings.gradle", "settings.gradle.kts", "build.gradle", "build.gradle.kts"):
        path = repo / name
        if path.is_file():
            root_txt = path.read_text(encoding="utf-8", errors="replace")
            if name.startswith("settings."):
                settings_texts.append(root_txt)
            if re.search(r"projectDir|apply\s*(?:\(|\s).*from", root_txt):
                broad = True
            elif not name.startswith("settings.") and re.search(r"\bincludeBuild\b", root_txt):
                broad = True
            elif re.search(r"\b(?:subprojects|allprojects)\b", root_txt) and re.search(
                r"\bproject\s*\(|\bprojects\.|\bdependencies\s*\{", root_txt
            ):
                broad = True
    comp_broad, comp_extra_edges = _inspect_composite_and_convention_builds(
        repo, changed_rels, settings_texts, known | declared
    )
    broad = broad or comp_broad
    broad = broad or any(node.metadata.get("unresolved_dependencies") for node in nodes.values())
    if known and selected - known:
        broad = True
    if broad:
        selected = known | declared if known or declared else selected
        selected.add(default_module)
    else:
        pending = list(prod_selected)
        consumers: dict[str, set[str]] = {}
        for edge in edges:
            consumers.setdefault(edge.target, set()).add(edge.source)
        for src_m, tgt_m in comp_extra_edges:
            consumers.setdefault(tgt_m, set()).add(src_m)
        while pending:
            for consumer in consumers.get(pending.pop(), ()):
                if consumer not in selected:
                    selected.add(consumer)
                    pending.append(consumer)
    from wizard.discovery import _catalog_plugin_ids, _resolve_catalog_aliases
    from _modules import detect_kmp_build_script
    catalog_ids = _catalog_plugin_ids(repo)
    tasks = set()
    for module in selected:
        if module == default_module:
            tasks.add(default_task)
            continue
        node = nodes.get(module)
        build = (repo / node.file_path).read_text(encoding="utf-8", errors="replace") if node and node.file_path else ""
        if _asset_pack_without_test_plugin(build, catalog_ids):
            continue
        if sys.platform != "darwin" and build:
            resolved_b = _resolve_catalog_aliases(build, catalog_ids)
            ki = detect_kmp_build_script(build, resolved_b)
            mod_rel_chk = module.lstrip(":").replace(":", "/")
            mod_dir_chk = repo / mod_rel_chk if mod_rel_chk else repo
            if (
                ki["has_kmp_plugin"]
                and ki["has_ios_target"]
                and not ki["has_android_target"]
                and not ki["has_jvm_target"]
                and not ki["has_agp_kmp_library"]
                and not (mod_dir_chk / "src" / "androidMain").is_dir()
                and not (mod_dir_chk / "src" / "jvmMain").is_dir()
                and not re.search(r"\b(?:wasmJs|js|mingwX64|linuxX64|linuxArm64)\s*(?:\(|\{)", resolved_b)
            ):
                continue
        suffix = _kmp_or_module_test_suffix(repo, module, build, catalog_ids, task_suffix)
        tasks.add(f"{module}:{suffix}")
        if sys.platform == "darwin" and build:
            mod_rel = module.lstrip(":").replace(":", "/")
            if any(
                p.relative_to(repo).as_posix().startswith(f"{mod_rel}/src/")
                and re.search(r"/src/(?:ios|apple|native)[^/]*/", p.relative_to(repo).as_posix())
                for p in changed
            ):
                from _modules import detect_kmp_build_script
                from wizard.discovery import _resolve_catalog_aliases
                kmp_info = detect_kmp_build_script(build, _resolve_catalog_aliases(build, catalog_ids))
                mod_dir = repo / mod_rel if mod_rel else repo
                if kmp_info["has_ios_target"] or (mod_dir / "src" / "iosMain").is_dir() or (mod_dir / "src" / "appleMain").is_dir():
                    import platform
                    ios_suffix = "iosX64Test" if platform.machine().lower() in {"x86_64", "amd64"} else "iosSimulatorArm64Test"
                    tasks.add(f"{module}:{ios_suffix}")
    return sorted(tasks) or [default_task]


def _failures_with_freshness(
    repo: Path,
    task: str,
    reports_before: dict[str, tuple[int, int]] | None,
) -> tuple[list[dict], bool]:
    """Failing tests in the reports, and whether every failing report was written by this run."""
    failed = collect_task_failures(repo, task)
    reports_after = report_signatures(repo, task)
    failing_paths = [path.resolve().as_posix() for path in report_paths(repo, task) if parse_report(path)]
    fresh = bool(failing_paths) and (
        reports_before is None or all(
            path in reports_after and reports_before.get(path) != reports_after[path]
            for path in failing_paths
        )
    )
    return failed, fresh


def _test_class_simple_name(test_name: str) -> str:
    return test_name.partition("#")[0].rpartition(".")[2].partition("$")[0]


def select_red_reproduction(
    failed: list[dict],
    baseline: dict | None,
    task_test_paths: list[str],
    planned_classes: set[str] | None = None,
) -> list[dict]:
    """Failing tests that reproduce this task's defect.

    Known baseline failures are never a reproduction. When the task added or changed
    test files, only failures from those files count; otherwise an existing failing
    test of a planned file may itself be the reproduction. A failure in another
    feature's test is not this defect (O64: a real app's unrelated failures were
    recorded as the reproduction and later blocked the gate as regressions).
    """
    candidates, _ignored, _known = classify_failures(failed, baseline)
    task_test_classes = {Path(p).stem for p in task_test_paths}
    if not task_test_classes:
        if planned_classes is None:
            return candidates
        task_test_classes = set(planned_classes)
    return [item for item in candidates if _test_class_simple_name(str(item.get("test_name") or "")) in task_test_classes]


def evaluate_unit_test_execution(
    repo: Path,
    task: str,
    code: int,
    reports_before: dict[str, tuple[int, int]] | None = None,
    outcome: dict | None = None,
    baseline: dict | None = None,
    task_start: dict | None = None,
    capture_cases: bool = False,
) -> tuple[bool, str, dict]:
    """Evaluate unit-test execution results with baseline-aware regression semantics.

    Returns:
        (passed: bool, detail: str, evidence_data: dict)
    """
    if code == EXIT_ENV:
        return False, f"unit-test Gradle run failed environmentally; exit code {code}", {
            "status": "ENV",
            "exit_code": code,
            "env_class": "ENV",
        }

    summary = collect_test_summary(repo, task)
    summary["executed_tests"] = collect_executed_tests(repo, task)
    if capture_cases:
        try:
            summary["test_outcomes"] = collect_test_outcomes(repo, task, reports_before)
        except (OSError, ValueError, ET.ParseError, ValidationError):
            return False, "exact acceptance test outcomes could not be validated", {"status": "FAIL", "exit_code": 1}
    failed, fresh_failures = _failures_with_freshness(repo, task, reports_before)

    if code == 0 and summary.get("executed", 0) == 0:
        return False, "Gradle succeeded but zero tests were executed; required test evidence is absent", {
            "status": "FAIL",
            "exit_code": 1,
            **summary,
        }

    test_failure_only = bool((outcome or {}).get("test_failure_only"))
    if code != 0 and (not failed or not fresh_failures or not test_failure_only):
        first_error = str((outcome or {}).get("first_error") or "")
        if first_error:
            # A live run: the verdict said only "not attributable ... to fresh failing-test reports".
            detail = f"the build failed before the tests ran: compile error at {first_error}"
        else:
            detail = (
                f"the Gradle run failed for a reason other than failing tests (exit code {code}); "
                "read the [ERROR] lines above"
            )
        return False, detail, {
            "status": "FAIL",
            "exit_code": code,
            **summary,
        }

    if baseline is None:
        try:
            baseline = load_baseline(repo)
        except Exception:
            baseline = None

    if not failed and not baseline:
        return True, "no failing tests in the parsed reports", {
            "status": "PASS",
            "exit_code": 0,
            **summary,
        }

    new_regressions, ignored, baseline_size = classify_failures(failed, baseline)
    new_regressions, predating = split_task_start_failures(new_regressions, task_start)
    predating_names = [item["test_name"] for item in predating]
    if new_regressions:
        names = [item["test_name"] for item in new_regressions]
        detail = f"{len(new_regressions)} NEW_REGRESSION failure(s): {', '.join(names[:5])}"
        if baseline is None:
            detail += (
                ". No pre-existing-failure baseline exists; if these failures predate the task, the developer "
                "captures one on a clean working tree: python .agents/scripts/baseline_capture.py --run-tests"
            )
        return False, detail, {
            "status": "FAIL",
            "exit_code": 1,
            "new_regressions": names,
            "baseline_ignored": len(ignored),
            "task_start_ignored": predating_names,
            "total_failed": len(failed),
            **summary,
        }

    detail = f"{len(ignored)} pre-existing failure(s) ignored via baseline ({baseline_size} known)"
    if predating_names:
        detail += f"; {len(predating_names)} failure(s) predate this task (same failure before the fix)"
    return True, detail, {
        "status": "PASS",
        "exit_code": 0,
        "baseline_ignored": len(ignored),
        "task_start_ignored": predating_names,
        "total_failed": len(failed),
        **summary,
    }


def _predating_lines(task_start_ignored: list | None) -> list[tuple[str, bool]]:
    if not task_start_ignored:
        return []
    lines = [(
        f"[*] {len(task_start_ignored)} test(s) already failed the same way before this task's fix (recorded before "
        "its first edit); they are not this task's and are not edited under it. Tell the developer:",
        False,
    )]
    lines += [(f"  - {item}", False) for item in task_start_ignored[:30]]
    return lines


_SAFE_TEST_FILTER_RE = re.compile(r"^[A-Za-z0-9_.*$#-]{1,256}$")


def _collect_xml_failure_causes(repo: Path, task: str | list[str]) -> dict[str, str]:
    causes: dict[str, str] = {}
    for report in report_paths(repo, task):
        try:
            root = ET.fromstring(report.read_text(encoding="utf-8", errors="replace"))
        except Exception:
            continue
        for case in root.iter("testcase"):
            cls_name = str(case.get("classname") or "").strip()
            meth_name = str(case.get("name") or "").strip()
            if not cls_name or not meth_name:
                continue
            f_el = case.find("failure")
            if f_el is None:
                f_el = case.find("error")
            if f_el is None:
                continue
            combined = f"{f_el.get('message') or f_el.get('type') or ''}\n{f_el.text or ''}"
            cause_str = _compact_failure_cause(combined)
            if cause_str:
                causes[f"{cls_name}#{meth_name}"] = cause_str
    return causes


def _compact_failure_cause(raw_msg: str) -> str:
    if not raw_msg:
        return ""
    cleaned_lines = [ln.strip() for ln in str(raw_msg).splitlines() if ln.strip()]
    if not cleaned_lines:
        return ""
    head = cleaned_lines[0]
    loc = ""
    for ln in cleaned_lines[1:12]:
        m = re.search(r"\(([A-Za-z0-9_$]+\.(?:kt|java):\d+)\)", ln)
        if m:
            loc = m.group(1)
            break
    summary = f"{head} [{loc}]" if loc and loc not in head else head
    return summary[:220]


def format_actionable_failure_excerpt(repo: Path, task: str | list[str], *, max_items: int = 5) -> str:
    """Return a compact, single-line summary of up to `max_items` JUnit XML failures with absolute report paths."""
    try:
        items: list[str] = []
        seen_reports: list[str] = []
        for report in report_paths(repo, task):
            try:
                root = ET.fromstring(report.read_text(encoding="utf-8", errors="replace"))
            except Exception:
                continue
            rep_abs = report.resolve().as_posix()
            for case in root.iter("testcase"):
                f_el = case.find("failure")
                if f_el is None:
                    f_el = case.find("error")
                if f_el is None:
                    continue
                if rep_abs not in seen_reports:
                    seen_reports.append(rep_abs)
                cls_name = str(case.get("classname") or "").strip()
                meth_name = str(case.get("name") or "").strip()
                short_cls = cls_name.rsplit(".", 1)[-1] if cls_name else "Test"
                combined = f"{f_el.get('message') or f_el.get('type') or ''}\n{f_el.text or ''}"
                cause = _compact_failure_cause(combined)
                items.append(f"{short_cls}.{meth_name}: {cause}")
                if len(items) >= max_items:
                    break
            if len(items) >= max_items:
                break
        if not items:
            return ""
        rep_hint = f" (JUnit XML: {seen_reports[0]})" if seen_reports else ""
        return "Failing test(s): " + "; ".join(items) + rep_hint
    except Exception:
        return ""


def _filter_tasks_for_test_patterns(repo: Path, tasks: list[str], patterns: list[str]) -> list[str]:
    if not patterns or len(tasks) <= 1:
        return tasks
    matched_tasks: list[str] = []
    stems = []
    for pat in patterns:
        core = pat.replace("#", ".").strip("*.")
        if not core:
            continue
        parts = [p for p in core.split(".") if p]
        for candidate in reversed(parts):
            if candidate[:1].isupper() or candidate.endswith(("Test", "Tests", "Spec")):
                stems.append(candidate.partition("$")[0])
                break
    matched_paths: list[str] = []
    for stem in stems:
        src = _test_source(repo, stem)
        if src:
            matched_paths.append(src.replace("\\", "/"))
    if not matched_paths:
        return tasks[:1]
    for task in tasks:
        t_parts = [p for p in task.strip().split(":") if p]
        if len(t_parts) >= 2:
            mod_prefix = "/".join(t_parts[:-1]) + "/"
            if any(mp.startswith(mod_prefix) for mp in matched_paths):
                matched_tasks.append(task)
    return matched_tasks or tasks[:1]


def _scope_hint_lines(repo: Path, plan: dict, new_regressions: list[str]) -> list[tuple[str, bool]]:
    if not plan or not new_regressions or str(plan.get("status") or "") != "IMPLEMENTING":
        return []
    expected_raw = list(plan.get("expected_files") or [])
    if not expected_raw:
        return []
    expected_norm = {str(p).replace("\\", "/").strip("/") for p in expected_raw if p}
    try:
        from change_decision import additional_files
        expected_norm |= {str(p).replace("\\", "/").strip("/") for p in additional_files(plan) if p}
    except (ImportError, OSError, ValueError, KeyError, ValidationError):
        _ignored = True
    from plan_authority import planned_test_classes
    owned_classes = planned_test_classes(expected_norm)
    tracked_cache: set[str] | None = None
    hints: list[tuple[str, bool]] = []
    seen_files: set[str] = set()
    for test_id in new_regressions[:15]:
        simple = str(test_id).partition("#")[0].rpartition(".")[2].partition("$")[0]
        if not simple or simple in owned_classes:
            continue
        src = _test_source(repo, simple)
        if not src:
            continue
        src_norm = src.replace("\\", "/").strip("/")
        if src_norm in expected_norm or src_norm in seen_files:
            continue
        if tracked_cache is None:
            from plan_authority import _tracked_paths
            tracked_cache = _tracked_paths(repo, [src_norm])
        else:
            from plan_authority import _tracked_paths
            tracked_cache |= _tracked_paths(repo, [src_norm])
        if src_norm in tracked_cache:
            seen_files.add(src_norm)
            hints.append((
                f"[SCOPE-HINT] Existing regression test '{src_norm}' is outside expected_files. "
                "If this task intentionally changed its asserted behavior, stop retrying and have the Lead Architect expand plan scope to update it.",
                True,
            ))
    return hints


def verdict_lines(
    ok: bool,
    detail: str,
    code: int,
    new_regressions: list,
    task_start_ignored: list | None = None,
    failure_causes: dict[str, str] | None = None,
    extra_hints: list[tuple[str, bool]] | None = None,
) -> list[tuple[str, bool]]:
    """The gate's closing lines as (text, is_error)."""
    if new_regressions:
        lines = [(f"[FAIL] NEW_REGRESSION: {len(new_regressions)} test(s) failed that are absent from the baseline:", True)]
        causes = failure_causes or {}
        for item in new_regressions[:30]:
            lines.append((f"  - {item}", True))
            cause = causes.get(str(item), "")
            if cause:
                lines.append((f"      cause: {cause}", True))
        if len(new_regressions) > 30:
            lines.append((f"  ... and {len(new_regressions) - 30} more", True))
        if extra_hints:
            lines.extend(extra_hints)
        return lines + _predating_lines(task_start_ignored)
    if not ok:
        return [(f"[FAIL] Unit-test gate blocked: {detail}", True)]
    lines = _predating_lines(task_start_ignored)
    if code != 0:
        # Short certification O48: the Gradle result line above says FAIL; say why the gate still passes.
        lines.append(("[*] Gradle's FAIL above comes only from tests that already failed before this task.", False))
    lines.append((f"[SUCCESS] Unit-test gate passed: {detail}", False))
    return lines


def _record_task_start(
    task_label: str, failed: list[dict], baseline: dict | None, code: int, outcome: dict,
    reports_before: dict, task: str | list[str],
) -> int:
    """`--record-start`: the same record `--capture-red` writes, for any task kind (O64)."""
    from delivery_manifest import build_manifest, build_task_manifest, load_task_baseline
    from mutation_guard import active_plan
    from _vnext_common import atomic_write_json, utc_now

    try:
        plan = active_plan(REPO)
    except Exception:
        plan = {}
    task_id = str(plan.get("task_id") or "")
    if not task_id or plan.get("status") != "IMPLEMENTING":
        live_print("[FAIL] --record-start needs an active task in IMPLEMENTING.", err=True)
        return 1
    try:
        live_manifest = build_manifest(REPO)
        task_manifest = build_task_manifest(REPO, load_task_baseline(REPO, task_id), expected_files=plan.get("expected_files"), live_manifest=live_manifest)
    except Exception as exc:
        live_print(f"[FAIL] --record-start cannot run while working tree has unresolved conflicts: {exc}", err=True)
        return 1
    if task_manifest.get("task_changes"):
        live_print(
            "[FAIL] --record-start runs only before the task's first edit: this task already changed files, so a "
            "failure now cannot be shown to predate it. Nothing was recorded; continue the task.",
            err=True,
        )
        return 1
    _failed, fresh = _failures_with_freshness(REPO, task, reports_before)
    attributable = code == 0 or (bool(failed) and bool(fresh) and bool(outcome.get("test_failure_only")))
    # A green run means every test passed now; reports left by older runs prove nothing.
    recordable = failed if attributable and code != 0 else []
    start_failures, _known, _size = classify_failures(recordable, baseline)
    atomic_write_json(_task_directory(REPO, task_id) / TASK_START_FAILURES, {
        "schema_version": 1,
        "task_id": task_id,
        "captured_at": utc_now(),
        "pre_fix_delivery_snapshot_sha256": live_manifest["delivery_snapshot_sha256"],
        "gradle_task": task_label,
        "status": "RECORDED" if attributable else "BUILD_FAILED",
        "failures": [
            {"test_name": str(item.get("test_name") or ""), "fingerprint": str(item.get("fingerprint") or "")}
            for item in start_failures
        ],
    })
    if not attributable:
        live_print(
            f"[!] The untouched project's unit tests did not run cleanly (exit {code}); nothing is recorded as "
            "failing before the task. Tell the developer the project does not build its tests before this change.",
            err=True,
        )
        return 0
    if start_failures:
        live_print(f"[*] {len(start_failures)} test(s) already fail before this task; they are recorded and are not this task's:")
        for item in start_failures[:30]:
            live_print(f"  - {item.get('test_name')}")
    else:
        live_print("[+] No unit test fails before this task (beyond the baseline).")
    return 0


def _test_source(repo: Path, simple: str) -> str:
    """The repository path of the test class `simple` (exactly one match), or ""."""
    import subprocess

    from plan_authority import is_test_path

    proc = subprocess.run(
        ["git", "-c", "core.quotepath=false", "ls-files", "--cached", "--others", "--exclude-standard", f"*{simple}.kt", f"*{simple}.java"],
        cwd=str(repo), capture_output=True, text=True, encoding="utf-8", errors="replace", check=False,
    )
    matches = [line for line in proc.stdout.splitlines() if Path(line).stem == simple and is_test_path(line)]
    return matches[0] if len(matches) == 1 else ""


def _unrelated_failures(repo: Path, plan: dict, task_id: str, failed: list[dict]) -> tuple[list[dict], list[str]]:
    """Failing tests this task cannot have caused as far as the source shows: (unrelated, refusals).

    Unrelated means the test is not a planned or changed test and its source names no type or
    top-level function declared in a production file the task changed. An indirect break (through a
    class the test does not name) cannot be seen this way, which is why the developer confirms.
    """
    from delivery_manifest import build_task_manifest, load_task_baseline
    from plan_authority import changed_file_paths, is_test_path, planned_test_classes
    from _source_outline import outline, reference_lines

    manifest = build_task_manifest(repo, load_task_baseline(repo, task_id), expected_files=plan.get("expected_files"))
    changed = changed_file_paths(manifest)
    owned = planned_test_classes(plan.get("expected_files") or []) | {Path(p).stem for p in changed if is_test_path(p)}
    names: set[str] = set()
    for rel in changed:
        if is_test_path(rel) or not rel.endswith((".kt", ".java")):
            continue
        names.add(Path(rel).stem)
        # Types, and functions a test can call by name (top level); a member named like a method the test
        # also calls (onCreate) says nothing about the test depending on this file.
        names |= {
            e["name"] for e in outline(repo / rel)
            if e["kind"] not in ("val", "var", "method", "fun") or (e["kind"] == "fun" and e.get("top_level"))
        }
    unrelated: list[dict] = []
    refusals: list[str] = []
    seen: dict[str, str] = {}
    for item in failed:
        name = str(item.get("test_name") or "")
        simple = name.partition("#")[0].rpartition(".")[2].partition("$")[0]
        if simple not in seen:
            source = _test_source(repo, simple) if simple else ""
            if not simple or simple in owned:
                seen[simple] = f"{simple or name}: a test of this task's own files"
            elif not source:
                seen[simple] = f"{simple}: its source file could not be found, so it cannot be shown to be unrelated"
            else:
                hits = reference_lines(repo / source, names)
                used = sorted(n for n in names if hits and reference_lines(repo / source, {n}))
                seen[simple] = f"{simple}: mentions {', '.join(used[:5])}, which this task changed" if hits else ""
        if seen[simple]:
            if seen[simple] not in refusals:
                refusals.append(seen[simple])
        else:
            unrelated.append(item)
    return unrelated, refusals


def _print_base_moved(plan: dict) -> None:
    """When the branch moved under the task, say so instead of letting the agent retry (TASK_BASE_MOVED)."""
    try:
        from task_base import base_moved, moved_message

        task_id = str((plan or {}).get("task_id") or "")
        moved = base_moved(REPO, task_id) if task_id else None
    except Exception:
        moved = None
    if moved:
        live_print(f"[!] {moved_message(moved, task_id)}", err=True)


def _record_unrelated(failed: list[dict], code: int, outcome: dict, reports_before: dict, task, proof: str) -> int:
    """`--record-unrelated`: after the developer confirms, tolerate failing tests the change cannot touch.

    Real app: a task began without `--record-start`, another feature's stale test failed at the gate,
    and the only advice was a baseline capture on a clean tree, which the task's own edits made
    impossible; the agent offered to rewrite that test under a revised plan instead.
    """
    from mutation_guard import active_plan
    from _vnext_common import atomic_write_json, read_json, utc_now

    try:
        plan = active_plan(REPO)
    except Exception:
        plan = {}
    task_id = str(plan.get("task_id") or "")
    if not task_id or plan.get("status") not in ("IMPLEMENTING", "VERIFYING"):
        live_print("[FAIL] --record-unrelated needs an active task in IMPLEMENTING or VERIFYING.", err=True)
        return 1
    if not proof.strip():
        live_print("[FAIL] --record-unrelated needs --proof-reference with the developer's confirmation.", err=True)
        return 1
    _failed, fresh = _failures_with_freshness(REPO, task, reports_before)
    if code == 0 or not failed:
        live_print("[+] No unit test fails; nothing to record.")
        return 0
    if not fresh or not outcome.get("test_failure_only"):
        live_print(f"[FAIL] The Gradle run failed for a reason other than failing tests (exit {code}); nothing was recorded.", err=True)
        return 1
    # Tests already recorded (at the start or earlier) are tolerated by the gate; they are not judged again.
    failed, _already = split_task_start_failures(failed, load_task_start_failures(REPO, task_id))
    if not failed:
        live_print("[+] Every failing test is already recorded as not this task's; nothing new to record.")
        return 0
    unrelated, refusals = _unrelated_failures(REPO, plan, task_id, failed)
    path = _task_directory(REPO, task_id) / TASK_START_FAILURES
    try:
        data = read_json(path) if path.is_file() else {}
    except Exception:
        data = {}
    if str(data.get("task_id") or "") != task_id:
        data = {"schema_version": 1, "task_id": task_id, "captured_at": utc_now(), "status": "RECORDED_LATE", "failures": []}
    known = {(str(i.get("test_name")), str(i.get("fingerprint"))) for i in data.get("failures") or []}
    for item in unrelated:
        key = (str(item.get("test_name") or ""), str(item.get("fingerprint") or ""))
        if key not in known:
            data.setdefault("failures", []).append({
                "test_name": key[0], "fingerprint": key[1], "source": "DEVELOPER_CONFIRMED_UNRELATED",
                "proof_reference": proof.strip()[:500], "recorded_at": utc_now(),
            })
            known.add(key)
    if unrelated:
        atomic_write_json(path, data)
        live_print(f"[*] {len(unrelated)} failing test(s) recorded as not this task's (the developer confirmed; they name nothing this task changed):")
        for item in unrelated[:30]:
            live_print(f"  - {item.get('test_name')}")
        live_print("[*] Run `python .agents/harness.py test` again; these no longer count against the task.")
    for line in refusals:
        live_print(f"[FAIL] Not recorded: {line}. Fix it within the plan, or ask the developer.", err=True)
    if refusals:
        _print_base_moved(plan)
    return 1 if refusals else 0


def execution_identity(repo: Path) -> dict:
    """Bind diagnostic attempts to one tree, change set and external input set."""
    from delivery_manifest import build_manifest
    try:
        manifest = build_manifest(repo)
        return {key: manifest[key] for key in (
            'delivery_snapshot_sha256', 'change_set_sha256', 'external_inputs_sha256')}
    except Exception:
        return {}


def run_test_tasks(tasks: list[str], extra: list[str]) -> tuple[int, dict]:
    from run_gradle_task import run_gradle
    if len(tasks) > 1 and "--tests" not in extra:
        batch_outcome: dict = {}
        cont_flag = [] if "--continue" in extra else ["--continue"]
        label = " ".join(tasks)
        with step_progress(f"Running unit tests ({len(tasks)} modules): {label}"):
            batch_code = run_gradle([*tasks, *cont_flag, *extra], outcome=batch_outcome)
        return batch_code, batch_outcome
    code, attributable, outcome = 0, True, {}
    for task in tasks:
        item_outcome: dict = {}
        with step_progress(f'Running unit tests: {task}'):
            item_code = run_gradle([task, *extra], outcome=item_outcome)
        if item_code == EXIT_ENV:
            return item_code, item_outcome
        if item_code:
            code = code or item_code
            attributable = attributable and bool(item_outcome.get('test_failure_only'))
            outcome.update(item_outcome)
    if code:
        outcome['test_failure_only'] = attributable
    return code, outcome


def _regression_to_gradle_pattern(test_name: str) -> str | None:
    """Convert a JUnit `pkg.Class#method` identifier into a safe Gradle `--tests` filter pattern."""
    raw = str(test_name or "").strip()
    if not raw:
        return None
    cls_name, sep, method_name = raw.partition("#")
    cls_name = cls_name.strip()
    if not cls_name or cls_name.startswith("-") or not _SAFE_TEST_FILTER_RE.fullmatch(cls_name):
        return None
    if sep and method_name:
        if re.fullmatch(r"[A-Za-z0-9_$]+", method_name):
            cand = f"{cls_name}.{method_name}"
            if _SAFE_TEST_FILTER_RE.fullmatch(cand):
                return cand
        return cls_name
    return cls_name


def _collapse_retry_patterns(
    regressions: list[str],
    *,
    max_patterns: int = 12,
    max_chars: int = 2000,
) -> list[str] | None:
    """Deduplicate and bound failing test patterns, collapsing to classes before falling back to None."""
    if not regressions:
        return None
    mapped: list[str] = []
    seen: set[str] = set()
    class_level: set[str] = set()
    for reg in regressions:
        pat = _regression_to_gradle_pattern(reg)
        if pat is None:
            return None
        if "." in pat and "#" not in str(reg):
            class_level.add(pat)
        elif "#" in str(reg):
            cls_part = str(reg).partition("#")[0].strip()
            if pat == cls_part:
                class_level.add(cls_part)
    for reg in regressions:
        pat = _regression_to_gradle_pattern(reg)
        if pat is None:
            return None
        cls_part = str(reg).partition("#")[0].strip()
        if cls_part in class_level:
            pat = cls_part
        if pat not in seen:
            seen.add(pat)
            mapped.append(pat)
    if len(mapped) <= max_patterns and sum(len(p) for p in mapped) <= max_chars:
        return mapped
    cls_only: list[str] = []
    seen_cls: set[str] = set()
    for reg in regressions:
        cls_part = str(reg).partition("#")[0].strip()
        if not cls_part or cls_part.startswith("-") or not _SAFE_TEST_FILTER_RE.fullmatch(cls_part):
            return None
        if cls_part not in seen_cls:
            seen_cls.add(cls_part)
            cls_only.append(cls_part)
    if len(cls_only) <= max_patterns and sum(len(p) for p in cls_only) <= max_chars:
        return cls_only
    return None


def _build_targeted_retry_plan(
    repo: Path,
    tasks: list[str],
    regressions: list[str],
) -> list[tuple[str, list[str]]]:
    """Build per-task `--rerun-tasks` retry args scoped to failing `--tests` patterns (never `--no-build-cache`)."""
    if not tasks:
        return []
    if len(tasks) == 1:
        patterns = _collapse_retry_patterns(regressions)
        extra = ["--rerun-tasks"]
        if patterns:
            for pat in patterns:
                extra.extend(["--tests", pat])
        return [(tasks[0], extra)]
    reg_set = {str(r) for r in regressions if r}
    plan: list[tuple[str, list[str]]] = []
    for task_name in tasks:
        task_regs = [
            str(item.get("test_name") or "")
            for item in collect_task_failures(repo, task_name)
            if str(item.get("test_name") or "") in reg_set
        ]
        if not task_regs:
            continue
        patterns = _collapse_retry_patterns(task_regs)
        extra = ["--rerun-tasks"]
        if patterns:
            for pat in patterns:
                extra.extend(["--tests", pat])
        plan.append((task_name, extra))
    if not plan:
        return [(task_name, ["--rerun-tasks"]) for task_name in tasks]
    return plan


def _format_fast_retry_command(regressions: list[str], *, max_classes: int = 3) -> str:
    """Return a targeted `harness.py test --tests ...` command for quick iteration on failing classes."""
    classes: list[str] = []
    seen: set[str] = set()
    for reg in regressions:
        cls_name = str(reg or "").partition("#")[0].strip()
        if not cls_name or cls_name.startswith("-") or not _SAFE_TEST_FILTER_RE.fullmatch(cls_name):
            continue
        if cls_name not in seen:
            seen.add(cls_name)
            classes.append(cls_name)
            if len(classes) >= max_classes:
                break
    if not classes:
        return ""
    return "python .agents/harness.py test " + " ".join(f"--tests {c}" for c in classes)


def diagnose_new_failures(repo, tasks, detail, data, identity, baseline, task_start, head):
    """One fresh diagnostic retry scoped to failing tests. A recovered test is suspected flaky, never a clean PASS."""
    first = dict(data)
    first['failure_fingerprints'] = [
        {'test_name': item['test_name'], 'fingerprint': item['fingerprint']}
        for item in collect_task_failures(repo, tasks)]
    attempts = [first]
    common = {'schema_version': 2, 'producer': 'run_tests_gate', 'git_sha': head}
    # Persist before Gradle can replace the XML reports or the process can be interrupted.
    write_gate_result('unit_tests', {**common, **identity, **data, 'detail': detail, 'attempts': attempts})
    if not identity or execution_identity(repo) != identity:
        return False, 'Test execution inputs changed or are unavailable; diagnostic retry was not run', {
            **data, 'status': 'FAIL', 'exit_code': 1, 'attempts': attempts, 'suspected_flaky': []}

    regressions = list(data.get('new_regressions') or [])
    retry_plan = _build_targeted_retry_plan(repo, tasks, regressions)
    retry_tasks = [task_name for task_name, _ in retry_plan]
    reports_before = report_signatures(repo, retry_tasks)
    scoped_tests = [
        extra[i + 1]
        for _, extra in retry_plan
        for i, tok in enumerate(extra[:-1])
        if tok == "--tests"
    ]
    if scoped_tests:
        preview = ", ".join(scoped_tests[:4]) + (f" (+{len(scoped_tests) - 4} more)" if len(scoped_tests) > 4 else "")
        live_print(f"[*] Retrying {len(regressions)} failing test(s) once for diagnosis (--tests {preview}); the first failure remains blocking.")
    else:
        live_print('[*] Retrying the selected unit-test tasks once for diagnosis; the first failure remains blocking.')
    if len(retry_plan) == 1:
        retry_code, retry_outcome = run_test_tasks([retry_plan[0][0]], retry_plan[0][1])
    else:
        retry_code, retry_attributable, retry_outcome = 0, True, {}
        for retry_task, retry_extra in retry_plan:
            item_code, item_outcome = run_test_tasks([retry_task], retry_extra)
            if item_code == EXIT_ENV:
                retry_code, retry_outcome = item_code, item_outcome
                break
            if item_code:
                retry_code = retry_code or item_code
                retry_attributable = retry_attributable and bool(item_outcome.get('test_failure_only'))
                retry_outcome.update(item_outcome)
        if retry_code and retry_code != EXIT_ENV:
            retry_outcome['test_failure_only'] = retry_attributable
    _ok, retry_detail, retry_data = evaluate_unit_test_execution(
        repo, retry_tasks, retry_code, reports_before, retry_outcome, baseline, task_start, capture_cases=True)
    retry_data['failure_fingerprints'] = [
        {'test_name': item['test_name'], 'fingerprint': item['fingerprint']}
        for item in collect_task_failures(repo, retry_tasks)
        if retry_data.get('test_outcomes', {}).get(item['test_name']) == 'FAIL']
    attempts.append(dict(retry_data, detail=retry_detail))
    if execution_identity(repo) != identity:
        return False, 'Test execution inputs changed during the diagnostic retry; rerun verification', {
            **data, 'status': 'FAIL', 'exit_code': 1, 'attempts': attempts, 'suspected_flaky': []}
    recovered = sorted(name for name in data['new_regressions']
                       if retry_data.get('test_outcomes', {}).get(name) == 'PASS')
    if retry_code == EXIT_ENV:
        return False, 'Diagnostic retry failed environmentally; the first failure is preserved', {
            **data, 'status': 'ENV', 'exit_code': EXIT_ENV, 'env_class': 'ENV',
            'attempts': attempts, 'suspected_flaky': []}
    # Preserve original coverage and all failures, including any newly failing retry case.
    failures = sorted(set(data['new_regressions']) | set(retry_data.get('new_regressions', [])))
    suffix = ('; SUSPECTED_FLAKY: ' + ', '.join(recovered[:5]) +
              ' failed then passed; investigate before delivery') if recovered else '; diagnostic retry did not prove recovery'
    return False, detail + suffix, {**data, 'status': 'FAIL', 'exit_code': 1,
        'new_regressions': failures, 'suspected_flaky': recovered, 'attempts': attempts}


def main(argv=None) -> int:
    enable_line_buffered_stdio()
    parser = argparse.ArgumentParser(description="Baseline-aware unit-test delivery gate")
    parser.add_argument("task", nargs="?", default=None, help="Gradle unit-test task (default: _product UNIT_TEST_TASK)")
    parser.add_argument("--capture-red", action="store_true", help="Record failing test reproduction evidence as RED evidence for BUG tasks")
    parser.add_argument(
        "--record-start", action="store_true",
        help="Before the task's first edit, record which unit tests already fail (they never count as this task's regressions)",
    )
    parser.add_argument(
        "--record-unrelated", action="store_true",
        help="After the developer confirms, record failing tests that name nothing this task changed as not this task's",
    )
    parser.add_argument("--proof-reference", default="", help="The developer's confirmation (with --record-unrelated)")
    parser.add_argument("--rerun-tests", action="store_true", help="Explicitly rerun selected Gradle tasks when fresh exact-case evidence is needed")
    parser.add_argument(
        "--tests", action="append", default=[], metavar="PATTERN",
        help="Fast iteration filter: run only matching test class/method pattern(s) during IMPLEMENTING (does not record full-suite delivery evidence)",
    )
    parser.add_argument(
        "--impacted", action="store_true",
        help="Graph-assisted fast iteration: select only JUnit test classes impacted via DEPENDS_ON / DI BINDS edges (falls back to module scope when resources/configs change)",
    )
    parser.add_argument(
        "--diagnose-flaky", action="store_true",
        help="Force a second --rerun-tasks diagnostic retry scoped to failing tests even during IMPLEMENTING",
    )
    parser.add_argument("--repo", default=None, help="Optional repository root override")
    parser.add_argument("--task-id", "--task", dest="task_id_opt", default="", help="Optional task ID")
    parser.add_argument("--json", action="store_true", help="Emit JSON gate summary")
    args = parser.parse_args(argv)
    json_mode = bool(getattr(args, "json", False))

    def _emit_human(text: str, *, err: bool = False) -> None:
        live_print(text, err=(True if json_mode else err))

    def _emit_json_summary(payload: dict) -> None:
        if json_mode:
            print(json.dumps(payload, indent=2, ensure_ascii=False))

    global REPO
    _saved_repo = REPO
    if getattr(args, "repo", None):
        REPO = Path(args.repo).resolve()
    try:
        return _run_tests_gate_impl(args, json_mode=json_mode, _emit_human=_emit_human, _emit_json_summary=_emit_json_summary)
    finally:
        REPO = _saved_repo


def _run_tests_gate_impl(args, *, json_mode: bool, _emit_human, _emit_json_summary) -> int:
    if args.record_unrelated and not args.proof_reference.strip():
        msg = "[FAIL] --record-unrelated needs --proof-reference with the developer's confirmation."
        _emit_human(msg, err=True)
        _emit_json_summary({"status": "FAIL", "exit_code": 1, "detail": msg})
        return 1
    test_filters = [str(p or "").strip() for p in (args.tests or []) if str(p or "").strip()]
    for pat in test_filters:
        if not _SAFE_TEST_FILTER_RE.fullmatch(pat) or pat.startswith("-"):
            msg = f"[FAIL] Invalid --tests filter pattern: {pat!r}"
            _emit_human(msg, err=True)
            _emit_json_summary({"status": "FAIL", "exit_code": 1, "detail": msg})
            return 1
    if getattr(args, "impacted", False) and (args.capture_red or args.record_start or args.record_unrelated):
        msg = "[FAIL] --impacted cannot be combined with --capture-red, --record-start, or --record-unrelated."
        _emit_human(msg, err=True)
        _emit_json_summary({"status": "FAIL", "exit_code": 1, "detail": msg})
        return 1
    if getattr(args, "impacted", False) and not test_filters:
        impacted_patterns = resolve_impacted_test_patterns(REPO)
        if impacted_patterns:
            test_filters = impacted_patterns
            _emit_human(f"[*] Graph-impacted test filter ({len(test_filters)} class(es)): {', '.join(test_filters[:6])}")
    if test_filters and (args.record_start or args.record_unrelated):
        msg = "[FAIL] --tests cannot be combined with --record-start or --record-unrelated."
        _emit_human(msg, err=True)
        _emit_json_summary({"status": "FAIL", "exit_code": 1, "detail": msg})
        return 1

    raw_task_opt = str(getattr(args, "task_id_opt", "") or "").strip()
    gradle_task_arg = args.task
    if gradle_task_arg is None and raw_task_opt and not raw_task_opt.upper().startswith("T-"):
        if raw_task_opt.startswith(":") or ":" in raw_task_opt or re.search(r"(?:UnitTest|Tests|check)$", raw_task_opt):
            gradle_task_arg = raw_task_opt

    from mutation_guard import active_plan
    try:
        coverage_plan = active_plan(REPO) or {}
    except Exception:
        coverage_plan = {}
    capture_cases = "verification_contract" in coverage_plan and not test_filters
    extra_gradle = ["--rerun-tasks"] if args.rerun_tests else []
    diagnostic_mode = not (args.capture_red or args.record_start or args.record_unrelated)
    live_ui_surfaces: list[str] = []
    if diagnostic_mode:
        try:
            from change_classifier import classify as _cls_pre_ui
            from roborazzi_gate import detect_roborazzi as _detect_rb_pre
            live_ui_surfaces = list(_cls_pre_ui(REPO, include_type_index=False).get("surfaces") or [])
            if not live_ui_surfaces and isinstance(coverage_plan.get("expected_surfaces"), list):
                live_ui_surfaces = [str(s) for s in coverage_plan["expected_surfaces"]]
            if ({"COMPOSE_UI", "XML_UI"} & set(live_ui_surfaces)) and _detect_rb_pre(REPO).get("installed"):
                if "-Proborazzi.dumpUiTree=true" not in extra_gradle:
                    extra_gradle.append("-Proborazzi.dumpUiTree=true")
        except (ImportError, OSError, ValueError, ValidationError):
            live_ui_surfaces = []
    tasks = resolve_target_tasks(REPO, gradle_task_arg)
    if test_filters:
        if gradle_task_arg is None:
            tasks = _filter_tasks_for_test_patterns(REPO, tasks, test_filters)
        for pat in test_filters:
            extra_gradle.extend(["--tests", pat.replace("#", ".")])
    task: str | list[str] = tasks[0] if len(tasks) == 1 else tasks
    task_label = " ".join(tasks)
    identity = execution_identity(REPO) if diagnostic_mode else {}

    # Fail-fast pre-pass on multi-module runs: run impacted test classes (or directly changed module(s))
    # FIRST so compile errors or broken task tests fail in ~20s instead of waiting for all sibling modules.
    if (
        diagnostic_mode
        and not test_filters
        and len(tasks) > 1
        and os.environ.get("HARNESS_FAIL_FAST_TESTS", "1").strip() != "0"
    ):
        ff_patterns = resolve_impacted_test_patterns(REPO)
        ff_tasks: list[str] = []
        ff_extra = list(extra_gradle)
        if ff_patterns:
            ff_tasks = _filter_tasks_for_test_patterns(REPO, tasks, ff_patterns)
            for pat in ff_patterns:
                ff_extra.extend(["--tests", pat.replace("#", ".")])
        else:
            try:
                from _repo_files import changed_paths
                changed_rels = [p.relative_to(REPO).as_posix() for p in changed_paths(repo=REPO)]
                direct_mods = []
                for t in tasks:
                    parts = [seg for seg in t.strip().split(":") if seg]
                    if len(parts) >= 2:
                        mod_prefix = "/".join(parts[:-1]) + "/"
                        if any(rel.startswith(mod_prefix) for rel in changed_rels):
                            direct_mods.append(t)
                if direct_mods and len(direct_mods) < len(tasks):
                    ff_tasks = direct_mods
            except (ImportError, OSError, ValueError):
                ff_tasks = []
        if ff_tasks:
            ff_task_arg: str | list[str] = ff_tasks[0] if len(ff_tasks) == 1 else ff_tasks
            ff_label = " ".join(ff_tasks)
            ff_detail_hint = f" ({len(ff_patterns)} impacted class(es))" if ff_patterns else ""
            _emit_human(
                f"[FAIL-FAST] Pre-checking {ff_label}{ff_detail_hint} before full multi-module suite ({len(tasks)} modules)..."
            )
            ff_reports_before = report_signatures(REPO, ff_task_arg)
            ff_code, ff_outcome = run_test_tasks(ff_tasks, ff_extra)
            if ff_code == EXIT_ENV:
                env_payload = {
                    "schema_version": 2,
                    "producer": "run_tests_gate",
                    "status": "ENV",
                    "exit_code": ff_code,
                    "env_class": "ENV",
                    "git_sha": current_head_sha(),
                    "gradle_task": ff_label,
                    "fail_fast_precheck": True,
                    "detail": "unit-test fail-fast pre-check failed environmentally; see gradle log",
                }
                write_gate_result("unit_tests", env_payload)
                _emit_human(f"[FAIL] Unit-test gate blocked: gradle exited {ff_code} (ENV).", err=True)
                _emit_json_summary(env_payload)
                return ff_code
            if ff_code != 0:
                ff_baseline = load_baseline(REPO)
                ff_task_start = load_task_start_failures(REPO)
                ff_ok, ff_detail, ff_data = evaluate_unit_test_execution(
                    REPO,
                    ff_task_arg,
                    ff_code,
                    reports_before=ff_reports_before,
                    outcome=ff_outcome,
                    baseline=ff_baseline,
                    task_start=ff_task_start,
                    capture_cases=False,
                )
                if not ff_ok:
                    ff_payload = {
                        "schema_version": 2,
                        "producer": "run_tests_gate",
                        "status": "FAIL",
                        "exit_code": ff_code,
                        "git_sha": current_head_sha(),
                        "gradle_task": ff_label,
                        "full_gradle_tasks": tasks,
                        "fail_fast_precheck": True,
                        "detail": f"[FAIL-FAST] {ff_detail}",
                        **{k: v for k, v in ff_data.items() if k not in {"status", "exit_code"}},
                        **identity,
                    }
                    write_gate_result("unit_tests", ff_payload)
                    ff_causes = _collect_xml_failure_causes(REPO, ff_task_arg) if ff_data.get("new_regressions") else {}
                    ff_hints = _scope_hint_lines(REPO, coverage_plan, ff_data.get("new_regressions") or [])
                    for line, is_err in verdict_lines(
                        False,
                        f"[FAIL-FAST] {ff_detail}",
                        ff_code,
                        ff_data.get("new_regressions") or [],
                        ff_data.get("task_start_ignored"),
                        failure_causes=ff_causes,
                        extra_hints=ff_hints,
                    ):
                        _emit_human(line, err=is_err)
                    _emit_json_summary(ff_payload)
                    return 1
            else:
                _emit_human("[FAIL-FAST] Targeted pre-check passed; running full required module suite...")

    _emit_human(f"[*] Unit-test gate: {task_label}")
    reports_before = report_signatures(REPO, task)
    code, outcome = run_test_tasks(tasks, extra_gradle)
    if code == EXIT_ENV:
        env_payload = {
            "schema_version": 2,
            "producer": "run_tests_gate",
            "status": "ENV",
            "exit_code": code,
            "env_class": "ENV",
            "git_sha": current_head_sha(),
            "gradle_task": task_label,
            "detail": "unit-test Gradle run failed environmentally; see gradle log",
        }
        write_gate_result("unit_tests", env_payload)
        _emit_human(f"[FAIL] Unit-test gate blocked: gradle exited {code} (ENV).", err=True)
        _emit_json_summary(env_payload)
        return code

    head = current_head_sha()
    baseline = load_baseline(REPO)
    advisory = baseline_advisory(baseline, head)
    if advisory:
        live_print(advisory, err=True)

    failed = collect_task_failures(REPO, task)
    if getattr(args, "record_start", False):
        rc_s = _record_task_start(task_label, failed, baseline, code, outcome, reports_before, task)
        _emit_json_summary({"status": "PASS" if rc_s == 0 else "FAIL", "mode": "record_start", "gradle_task": task_label, "exit_code": rc_s})
        return rc_s
    if getattr(args, "record_unrelated", False):
        remaining, _known, _size = classify_failures(failed, baseline)
        rc_u = _record_unrelated(remaining, code, outcome, reports_before, task, args.proof_reference)
        _emit_json_summary({"status": "PASS" if rc_u == 0 else "FAIL", "mode": "record_unrelated", "gradle_task": task_label, "exit_code": rc_u})
        return rc_u
    if getattr(args, "capture_red", False):
        if not failed:
            live_print("[FAIL] --capture-red requested but no failing tests were detected.", err=True)
            return 1
        _failed, fresh = _failures_with_freshness(REPO, task, reports_before)
        if not fresh or (code != 0 and not outcome.get("test_failure_only")):
            live_print(
                f"[FAIL] Cannot capture RED evidence: Gradle failure (exit {code}) is not attributable exclusively to fresh failing-test reports from this run.",
                err=True,
            )
            return 1
        test_baseline = baseline
        try:
            from mutation_guard import active_plan
            from _vnext_common import atomic_write_json, canonical_sha256, read_json, utc_now
            from delivery_manifest import build_manifest, build_task_manifest, is_delivery_relevant, load_task_baseline

            plan = active_plan(REPO)
            task_id = str(plan.get("task_id") or "")
            if not task_id:
                live_print("[FAIL] --capture-red requires an active task plan.", err=True)
                return 1

            state = REPO / ".agents/state" if (REPO / ".agents").is_dir() else REPO / "agents/state"
            task_d = state / "tasks" / task_id
            task_d.mkdir(parents=True, exist_ok=True)

            baseline = load_task_baseline(REPO, task_id)
            live_manifest = build_manifest(REPO)
            task_manifest = build_task_manifest(REPO, baseline, expected_files=plan.get("expected_files"), live_manifest=live_manifest)
            pre_red_changes = task_manifest.get("task_changes") or []

            from _modules import is_kmp_or_android_test_path

            def is_test_repro_path(p: str) -> bool:
                return is_kmp_or_android_test_path(p)

            def _change_p(item: Any) -> str:
                return str(item.get("path", "") if isinstance(item, dict) else item or "")

            has_fix_code = any(
                is_delivery_relevant(_change_p(c)) and not is_test_repro_path(_change_p(c))
                for c in pre_red_changes
            )
            if has_fix_code:
                live_print("[FAIL] Cannot capture RED evidence: application source modifications already detected before capture.", err=True)
                _print_base_moved(plan)
                return 1

            # Only an unfiltered run on the untouched tree proves a failure predates the task: an edited shared
            # test helper could itself break other tests, and a `--tests` filtered run did not run the full suite.
            recorded_start = (not pre_red_changes) and (not test_filters)
            start_failures, _known_start, _size = classify_failures(failed, test_baseline)
            if recorded_start:
                atomic_write_json(task_d / TASK_START_FAILURES, {
                    "schema_version": 1,
                    "task_id": task_id,
                    "captured_at": utc_now(),
                    "pre_fix_delivery_snapshot_sha256": live_manifest["delivery_snapshot_sha256"],
                    "gradle_task": task_label,
                    "failures": [
                        {"test_name": str(item.get("test_name") or ""), "fingerprint": str(item.get("fingerprint") or "")}
                        for item in start_failures
                    ],
                })

            from plan_authority import planned_test_classes

            task_test_paths = [_change_p(c) for c in pre_red_changes if is_test_repro_path(_change_p(c))]
            all_failed = failed
            failed = select_red_reproduction(
                failed, test_baseline, task_test_paths, planned_test_classes(plan.get("expected_files") or [])
            )
            if not failed:
                outside = sorted({_test_class_simple_name(str(item.get("test_name") or "")) for item in all_failed})
                live_print(
                    "[FAIL] Cannot capture RED evidence: no failing test reproduces this task's defect. The failing "
                    f"tests ({', '.join(outside[:8]) or 'none'}) are known baseline debt or belong to files outside "
                    "this plan" + ("; they are recorded as failing before the task" if recorded_start else "")
                    + ". Write a test that fails because of the defect in the plan's test file, then run "
                    "--capture-red again.",
                    err=True,
                )
                return 1
            repro_entries = [
                {
                    "kind": "failing_test",
                    "test_name": item.get("test_name"),
                    "message": item.get("message"),
                    "fingerprint": item.get("fingerprint"),
                }
                for item in failed
            ]

            current_p = task_d / "current-run.json"
            current_run = read_json(current_p) if current_p.is_file() else {}
            pre_fix_snapshot = live_manifest["delivery_snapshot_sha256"]
            pre_fix_change_set = live_manifest["change_set_sha256"]
            pre_fix_task_change_set = task_manifest.get("task_change_set_sha256") or ""
            baseline_sha = str(baseline.get("baseline_sha256") or "") if baseline else ""
            plan_sha = str(plan.get("plan_sha256") or "")

            failed_records = [
                {
                    "test_id": str(item.get("test_name") or ""),
                    "failure_fingerprint": str(item.get("fingerprint") or ""),
                    "message_fingerprint": canonical_sha256({"message": item.get("message")}),
                }
                for item in failed
            ]
            red_payload = {
                "schema_version": 3,
                "task_id": task_id,
                "plan_sha256": plan_sha,
                "captured_at": utc_now(),
                "producer": "run_tests_gate",
                **({"filtered_tests": test_filters} if test_filters else {}),
                "pre_fix_delivery_snapshot_sha256": pre_fix_snapshot,
                "pre_fix_change_set_sha256": pre_fix_change_set,
                "pre_fix_task_change_set_sha256": pre_fix_task_change_set,
                "baseline_sha256": baseline_sha,
                "reproduction_kind": "FAILING_TEST",
                "gradle_task": task_label,
                "failed_tests": failed_records,
            }
            red_payload["red_sha256"] = canonical_sha256({k: v for k, v in red_payload.items() if k != "red_sha256"})
            atomic_write_json(task_d / "red-evidence.json", red_payload)
            atomic_write_json(task_d / "debug-evidence.json", {"schema_version": 1, "task_id": task_id, "entries": repro_entries})

            if current_run:
                from evidence_store import EvidenceStore
                store = EvidenceStore(state)
                store.write(
                    snapshot=pre_fix_snapshot,
                    run_id=str(current_run["run_id"]),
                    name="red_evidence",
                    producer="run_tests_gate",
                    harness_version=str(current_run.get("harness_version") or "1.0.0"),
                    change_set=pre_fix_change_set,
                    status="PASS",
                    evidence={
                        "plan_sha256": plan_sha,
                        "pre_fix_delivery_snapshot_sha256": pre_fix_snapshot,
                        "failed_tests": repro_entries,
                        "total_failed": len(failed),
                        "red_payload": red_payload,
                    },
                )
            _emit_human(f"[+] Recorded {len(repro_entries)} RED test reproduction entries (schema 3).")
            _emit_json_summary({"status": "PASS", "mode": "capture_red", "task_id": task_id, "recorded_failures": len(repro_entries), "gradle_task": task_label, "exit_code": 0})
            return 0
        except Exception as exc:
            _emit_human(f"[FAIL] Could not record RED evidence: {exc}", err=True)
            _emit_json_summary({"status": "FAIL", "mode": "capture_red", "detail": str(exc), "exit_code": 1})
            return 1

    task_start = load_task_start_failures(REPO)
    ok, detail, data = evaluate_unit_test_execution(
        repo=REPO,
        task=task,
        code=code,
        reports_before=reports_before,
        outcome=outcome,
        baseline=baseline,
        task_start=task_start,
        capture_cases=capture_cases,
    )
    should_diagnose_flaky = (
        not test_filters
        and (str(coverage_plan.get("status") or "") != "IMPLEMENTING" or bool(args.diagnose_flaky))
    )
    if should_diagnose_flaky and data.get('new_regressions') and code != 0 and outcome.get('test_failure_only'):
        ok, detail, data = diagnose_new_failures(
            REPO, tasks, detail, data, identity, baseline, task_start, head)
        live_print(('[ENV-FAILURE] ' if data.get('status') == 'ENV' else '[FAIL] ') + detail, err=True)
    if identity and not test_filters and not data.get('attempts') and execution_identity(REPO) != identity:
        ok, detail = False, 'Test execution inputs changed during the run; rerun verification'
        data = {**data, 'status': 'FAIL', 'exit_code': 1}
    failure_causes = _collect_xml_failure_causes(REPO, task)
    for item in failed:
        t_key = str(item.get("test_name") or "")
        if t_key and t_key not in failure_causes and item.get("message"):
            failure_causes[t_key] = _compact_failure_cause(str(item.get("message") or ""))
    scope_hints = _scope_hint_lines(REPO, coverage_plan, data.get("new_regressions") or [])
    if not ok and not test_filters and data.get("new_regressions"):
        fast_cmd = _format_fast_retry_command(data.get("new_regressions") or [])
        if fast_cmd:
            scope_hints.append((f"[FAST-RETRY] Iterate on failing test class(es) quickly with: {fast_cmd}", False))
    for text, is_error in verdict_lines(
        ok, detail, code, data.get("new_regressions", []), data.get("task_start_ignored"),
        failure_causes=failure_causes, extra_hints=scope_hints,
    ):
        _emit_human(text, err=is_error)

    gate_summary = {
        "schema_version": 2,
        "producer": "run_tests_gate",
        "git_sha": head,
        "gradle_task": task_label,
        "scoped_test_filters": list(test_filters),
        "detail": detail,
        **data,
    }
    if test_filters:
        if ok:
            _emit_human(
                "[FAST-ITERATION] Scoped --tests filter passed. Run full `python .agents/harness.py test` "
                "(without --tests) before checkpoint-phase or prepare-verification to record delivery gate evidence."
            )
    else:
        write_gate_result("unit_tests", {
            "schema_version": 2,
            "producer": "run_tests_gate",
            "git_sha": head,
            "detail": detail,
            **data,
        })
    if ok and diagnostic_mode:
        try:
            from change_classifier import classify as _cls_ui
            from roborazzi_gate import auto_collect_after_unit_tests
            live_surfaces = live_ui_surfaces or (_cls_ui(REPO, include_type_index=False).get("surfaces") or [])
            rb_res = auto_collect_after_unit_tests(REPO, live_surfaces)
            if isinstance(rb_res, dict) and rb_res.get("status") == "FAIL":
                rb_msg = f"[FAIL] Roborazzi UI bounds check failed: {rb_res.get('detail')}"
                _emit_human(rb_msg, err=True)
                _emit_json_summary({**gate_summary, "status": "FAIL", "exit_code": 1, "detail": rb_msg})
                return 1
        except (ImportError, OSError, ValueError, ValidationError):
            pass
    final_code = 0 if ok else int(data.get('exit_code') or code or 1)
    _emit_json_summary({**gate_summary, "status": "PASS" if ok else str(data.get("status") or "FAIL"), "exit_code": final_code})
    return final_code


if __name__ == "__main__":
    sys.exit(main())
