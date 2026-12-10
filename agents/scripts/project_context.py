"""Project-derived architectural context engine and fact extraction library.

Zero-dependency standard library Python engine providing deterministic, evidence-backed
extraction of Android and KMP project architecture (DI, BaseViewModel, Navigation,
Persistence, Theming, Capabilities, Architecture Families). Renders reproducible
markdown views and computes normalized architectural fingerprints.
"""
from __future__ import annotations

import hashlib
import fnmatch
import json
import os
import re
import shutil
import subprocess
import uuid
from pathlib import Path
from typing import Any

from _repo_files import repo_glob

SCHEMA_VERSION = 2
EXTRACTOR_VERSION = "2.1.0"
ADVISORY_SCHEMA_VERSION = 1

SKIP_PARTS = {
    ".git", ".gradle", "build", ".harness-backup", ".harness-recovery",
    "node_modules", "__pycache__", ".idea", ".agents", "dist", "out",
    "Pods", "DerivedData", ".kotlin",
}

TEST_AND_SAMPLE_PARTS = {
    "test", "androidtest", "testfixtures", "sharedtest", "instrumentationtest",
    "sample", "samples", "demo", "fixtures",
}

TECHNICAL_CAPABILITIES: dict[str, dict[str, tuple[str, ...]]] = {
    "networking": {
        "signatures": ("retrofit", "retrofit2", "io.ktor", "ktor-client", "okhttp3", "com.apollographql"),
    },
    "location": {
        "signatures": ("play-services-location", "ACCESS_FINE_LOCATION", "ACCESS_COARSE_LOCATION", "com.mapbox"),
    },
    "maps": {
        "signatures": ("play-services-maps", "com.google.android.gms.maps", "com.mapbox.maps"),
    },
    "sensors": {
        "signatures": ("SensorEventListener", "SensorManager", "TYPE_STEP_COUNTER", "TYPE_ACCELEROMETER", "TYPE_HEART_RATE"),
    },
    "health_connect": {
        "signatures": ("androidx.health.connect", "HealthConnectClient", "health-connect-client"),
    },
    "billing": {
        "signatures": ("com.android.billingclient", "billing-ktx", "com.stripe", "revenuecat"),
    },
    "audio": {
        "signatures": ("androidx.media3", "exoplayer", "SoundPool", "MediaPlayer"),
    },
    "camera": {
        "signatures": (
            "androidx.camera",
            "camera-camera2",
            "camera-lifecycle",
            "camera-view",
            "KScan",
            "BarcodeScanner",
            "QrScanner",
            "com.google.mlkit.vision.barcode",
            "com.google.mlkit",
            "com.journeyapps.barcodescanner",
            "android.hardware.camera2",
        ),
    },
    "bluetooth": {
        "signatures": ("android.bluetooth", "BluetoothAdapter", "BluetoothDevice", "BluetoothGatt", "BLUETOOTH_CONNECT"),
    },
}


def _skip_path(path: Path, repo: Path) -> bool:
    try:
        rel = path.relative_to(repo)
        parts = set(rel.parts)
    except ValueError:
        return True
    return bool(parts & SKIP_PARTS)


def classify_source_path(rel_path: str) -> str:
    """Classifies a relative path into source categories:

    MAIN_SOURCE, TEST_SOURCE, SAMPLE_SOURCE, BUILD_CONFIG, MANIFEST.
    """
    from _modules import is_test_source_set_name

    norm = rel_path.replace("\\", "/").lower()
    parts_list = [p for p in norm.split("/") if p]
    parts = set(parts_list)
    if "src" in parts_list:
        for idx, part in enumerate(parts_list):
            if part == "src" and idx + 1 < len(parts_list) and is_test_source_set_name(parts_list[idx + 1]):
                return "TEST_SOURCE"
    elif parts & {"test", "tests", "testfixtures", "sharedtest", "androidtest", "instrumentationtest", "commontest", "iostest", "androidunittest", "androidhosttest"}:
        return "TEST_SOURCE"
    if parts & {"sample", "samples", "demo", "fixtures"} or re.search(r"/(?:sample|samples|demo|fixtures)(?:/|$)", f"/{norm}"):
        return "SAMPLE_SOURCE"
    if norm.endswith("build.gradle") or norm.endswith("build.gradle.kts") or norm.endswith("libs.versions.toml") or norm.endswith("settings.gradle") or norm.endswith("settings.gradle.kts"):
        return "BUILD_CONFIG"
    if norm.endswith("androidmanifest.xml"):
        return "MANIFEST"
    return "MAIN_SOURCE"


def resolve_feature_scope(rel_path: str) -> str:
    """Deterministically resolves a feature/locality scope prefix from a relative file path.

    Precedence:
    1. Known module + explicit feature path (/feature/<name>/, /features/<name>/)
    2. Package/path locality under ui/<feature>, presentation/<feature>, screens/<feature>
    3. Screen / ViewModel sibling directory (parent directory)
    4. Module-level fallback
    """
    norm = rel_path.replace("\\", "/").strip("/")
    if not norm:
        return ""
    parts = norm.split("/")
    # 1. Feature module: feature/<name> or features/<name>
    if len(parts) >= 2 and parts[0].lower() in ("feature", "features"):
        return f"{parts[0]}/{parts[1]}"
    for i, part in enumerate(parts[:-1]):
        if part.lower() in ("feature", "features") and i + 1 < len(parts):
            return "/".join(parts[: i + 2])
    # 2. Package/path locality under ui/<feature>, presentation/<feature>, etc.
    for i, part in enumerate(parts[:-1]):
        if part.lower() in ("ui", "presentation", "screens", "screen", "view", "views") and i + 1 < len(parts) - 1:
            return "/".join(parts[: i + 2])
        elif part.lower() in ("ui", "presentation", "screens", "screen", "view", "views") and i > 0:
            return "/".join(parts[:i])
    # 3. Screen / ViewModel sibling directory (parent directory)
    if len(parts) > 1:
        return "/".join(parts[:-1])
    # 4. Module fallback
    return parts[0]


def parse_settings_modules(settings_text: str) -> list[str]:
    """Deterministically extracts module paths from settings.gradle / settings.gradle.kts.

    Supports:
      include(":app")
      include(":app", ":core", ":feature:home")
      include ":app", ":core"
      multiline include statements
    """
    clean_text = re.sub(r'//.*', '', settings_text)
    clean_text = re.sub(r'/\*.*?\*/', '', clean_text, flags=re.DOTALL)
    modules: list[str] = []
    for stmt in re.finditer(r'include\s*\(?([^;)\n]+(?:\n\s*[^;)\n]+)*)\)?', clean_text):
        block = stmt.group(1)
        for m in re.finditer(r'["\'](:[A-Za-z0-9_:\-\.]+)["\']', block):
            modules.append(m.group(1))
    return sorted(set(modules))


def _safe_read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return ""


def _canonical_json(data: Any) -> str:
    return json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _rel_path(path: Path, repo: Path) -> str:
    try:
        return path.relative_to(repo).as_posix()
    except ValueError:
        return path.name


def _strip_comments_and_strings(text: str) -> str:
    """Strip //, /* */, and string literals from Kotlin code."""
    res: list[str] = []
    i = 0
    n = len(text)
    in_block = False
    in_triple = None
    while i < n:
        if in_block:
            end = text.find("*/", i)
            if end != -1:
                in_block = False
                i = end + 2
            else:
                break
        elif in_triple:
            end = text.find(in_triple, i)
            if end != -1:
                q_len = len(in_triple)
                in_triple = None
                i = end + q_len
            else:
                break
        elif text[i:i+2] == "/*":
            in_block = True
            i += 2
        elif text[i:i+2] == "//":
            end = text.find("\n", i)
            if end != -1:
                i = end
            else:
                break
        elif text[i:i+3] in ('"""', "'''"):
            in_triple = text[i:i+3]
            i += 3
        elif text[i] in ('"', "'"):
            q = text[i]
            i += 1
            while i < n:
                if text[i] == "\\" and i + 1 < n:
                    i += 2
                    continue
                if text[i] == q:
                    i += 1
                    break
                if text[i] == "\n":
                    break
                i += 1
        else:
            res.append(text[i])
            i += 1
    return "".join(res)


def scan_base_viewmodel_candidates(text: str) -> list[tuple[str, str]]:
    """Detect abstract/open base ViewModel classes handling multiline generics and primary constructors."""
    if "ViewModel" not in text and "ScreenModel" not in text:
        return []
    clean = _strip_comments_and_strings(text)
    candidates: list[tuple[str, str]] = []
    for m in re.finditer(r"\b(?:abstract|open)\s+(?:sealed\s+)?class\s+([A-Za-z0-9_]+)", clean):
        cls_name = m.group(1)
        idx = m.end()
        n = len(clean)
        generics = ""
        while idx < n and clean[idx].isspace():
            idx += 1
        if idx < n and clean[idx] == "<":
            g_start = idx
            depth = 0
            while idx < n:
                if clean[idx] == "<":
                    depth += 1
                elif clean[idx] == ">":
                    depth -= 1
                    if depth == 0:
                        idx += 1
                        generics = clean[g_start:idx].strip()
                        break
                idx += 1
        # Skip annotations / visibility / constructor keyword / primary constructor (...)
        while idx < n:
            while idx < n and clean[idx].isspace():
                idx += 1
            if idx >= n:
                break
            if clean[idx] == "@":
                idx += 1
                while idx < n and (clean[idx].isalnum() or clean[idx] in "._"):
                    idx += 1
                if idx < n and clean[idx] == "(":
                    d = 0
                    while idx < n:
                        if clean[idx] == "(":
                            d += 1
                        elif clean[idx] == ")":
                            d -= 1
                            if d == 0:
                                idx += 1
                                break
                        idx += 1
                continue
            matched_kw = False
            for kw in ("private", "protected", "internal", "public", "constructor"):
                if clean[idx:].startswith(kw) and (idx + len(kw) >= n or not (clean[idx + len(kw)].isalnum() or clean[idx + len(kw)] == "_")):
                    idx += len(kw)
                    matched_kw = True
                    break
            if matched_kw:
                continue
            if clean[idx] == "(":
                d = 0
                while idx < n:
                    if clean[idx] == "(":
                        d += 1
                    elif clean[idx] == ")":
                        d -= 1
                        if d == 0:
                            idx += 1
                            break
                    idx += 1
                continue
            break
        if idx < n and clean[idx] == ":":
            idx += 1
            brace_or_where = len(clean)
            for ch in ("{", " where "):
                pos = clean.find(ch, idx)
                if pos != -1 and pos < brace_or_where:
                    brace_or_where = pos
            inherit_clause = clean[idx:brace_or_where]
            if re.search(r"\b(?:androidx\.lifecycle\.)?(?:Android)?ViewModel\b|\bScreenModel\b", inherit_clause):
                candidates.append((cls_name, generics))
    return candidates


def scan_viewmodel_declarations(text: str) -> list[tuple[str, str]]:
    """Deterministically scan for ViewModel class declarations and their base classes.
    Handles annotations, constructor injection, multiline declarations, generic classes/bases,
    and balanced parentheses.
    Returns list of (class_name, base_class_name).
    """
    # With no removable tokens the scanner cannot synthesize a ViewModel name.
    if "ViewModel" not in text and not any(marker in text for marker in ("/", '"', "'")):
        return []
    clean = _strip_comments_and_strings(text)
    results: list[tuple[str, str]] = []
    class_iter = re.finditer(r"\bclass\s+([A-Za-z0-9_]+)", clean)
    for m in class_iter:
        cls_name = m.group(1)
        idx = m.end()
        n = len(clean)

        # Skip generic parameters on class: class Foo<T : Bar>
        while idx < n and clean[idx].isspace():
            idx += 1
        if idx < n and clean[idx] == '<':
            depth = 0
            while idx < n:
                if clean[idx] == '<':
                    depth += 1
                elif clean[idx] == '>':
                    depth -= 1
                    if depth == 0:
                        idx += 1
                        break
                idx += 1

        # Skip annotations, visibility modifiers, constructor keyword, and primary constructor parameters (...)
        while idx < n:
            while idx < n and clean[idx].isspace():
                idx += 1
            if idx >= n:
                break
            if clean[idx] == '@':
                idx += 1
                while idx < n and (clean[idx].isalnum() or clean[idx] in "._"):
                    idx += 1
                while idx < n and clean[idx].isspace():
                    idx += 1
                if idx < n and clean[idx] == '(':
                    p_depth = 0
                    while idx < n:
                        if clean[idx] == '(':
                            p_depth += 1
                        elif clean[idx] == ')':
                            p_depth -= 1
                            if p_depth == 0:
                                idx += 1
                                break
                        idx += 1
                continue
            if clean[idx:idx+11] == "constructor":
                idx += 11
                continue
            word_match = re.match(r"(?:internal|public|private|protected|actual|expect|open|sealed)\b", clean[idx:])
            if word_match:
                idx += len(word_match.group(0))
                continue
            if clean[idx] == '(':
                p_depth = 0
                while idx < n:
                    if clean[idx] == '(':
                        p_depth += 1
                    elif clean[idx] == ')':
                        p_depth -= 1
                        if p_depth == 0:
                            idx += 1
                            break
                    idx += 1
                continue
            break

        # Check for colon ':'
        while idx < n and clean[idx].isspace():
            idx += 1
        if idx < n and clean[idx] == ':':
            idx += 1
            while idx < n and clean[idx].isspace():
                idx += 1
            base_match = re.match(r"([A-Za-z0-9_.]+)", clean[idx:])
            if base_match:
                full_base = base_match.group(1)
                base_name = full_base.split(".")[-1]
                if cls_name.endswith("ViewModel") or base_name.endswith("ViewModel") or base_name == "ViewModel":
                    results.append((cls_name, base_name))
            elif cls_name.endswith("ViewModel"):
                results.append((cls_name, "ViewModel"))
        elif cls_name.endswith("ViewModel"):
            results.append((cls_name, "ViewModel"))
    return results


def source_identity(rel_path: str, modules: list[str] | None = None) -> dict[str, str]:
    """Return deterministic module/source-set identity for an Android/KMP path."""
    norm = rel_path.replace("\\", "/").strip("/")
    parts = norm.split("/") if norm else []
    module = ":"
    candidates: list[tuple[int, str]] = []
    for item in modules or []:
        prefix = str(item).strip(":").replace(":", "/")
        if prefix and (norm == prefix or norm.startswith(prefix + "/")):
            candidates.append((len(prefix.split("/")), str(item)))
    if candidates:
        module = max(candidates)[1]
    elif "src" in parts:
        prefix_parts = parts[: parts.index("src")]
        module = ":" + ":".join(prefix_parts) if prefix_parts else ":"
    elif parts:
        module = f":{parts[0]}"

    source_set = "unknown"
    if "src" in parts:
        idx = parts.index("src")
        if idx + 1 < len(parts):
            source_set = parts[idx + 1]
    return {"module": module, "source_set": source_set}


def _logical_scope(rel_path: str, package_name: str) -> str:
    package_name = package_name.strip(".")
    if package_name:
        pieces = package_name.split(".")
        if pieces[-1].lower() in {"ui", "view", "views", "screen", "screens", "presentation"} and len(pieces) > 1:
            pieces = pieces[:-1]
        return ".".join(pieces)
    return resolve_feature_scope(rel_path)


def _confidence(evidence_count: int, *, relationship: bool, conflicted: bool = False) -> str:
    if conflicted:
        return "CONFLICTED"
    if evidence_count <= 0:
        return "UNKNOWN"
    if evidence_count == 1:
        return "LOW"
    if evidence_count >= 3 and relationship:
        return "HIGH"
    return "MEDIUM"


def _bounded_sorted_dicts(items: list[dict[str, Any]], limit: int = 5) -> list[dict[str, Any]]:
    unique: dict[str, dict[str, Any]] = {}
    for item in items:
        key = _canonical_json(item)
        unique[key] = item
    return [unique[key] for key in sorted(unique)[:limit]]


def build_advisory_knowledge(repo: Path, facts: dict[str, Any], source_fingerprint_sha256: str) -> dict[str, Any]:
    """Build bounded advisory profiles without changing authoritative architecture facts."""
    repo = repo.resolve()
    modules = list(facts.get("modules") or [])
    groups: dict[tuple[str, str, str], list[dict[str, Any]]] = {}
    supported = {".kt": "kotlin", ".java": "java"}

    for root, dirs, files in os.walk(repo, followlinks=False):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_PARTS)
        for filename in sorted(files):
            path = Path(root) / filename
            language = supported.get(path.suffix.lower())
            if not language or _skip_path(path, repo):
                continue
            rel = _rel_path(path, repo)
            if classify_source_path(rel) in {"TEST_SOURCE", "SAMPLE_SOURCE"}:
                continue
            text = _safe_read(path)
            if not text:
                continue
            package_match = re.search(r"\bpackage\s+([A-Za-z0-9_.]+)\s*;?", text)
            package_name = package_match.group(1) if package_match else ""
            identity = source_identity(rel, modules)
            scope = _logical_scope(rel, package_name)
            key = (identity["module"], identity["source_set"], scope)

            declarations = sorted(set(re.findall(r"\b(?:class|interface|object|fun)\s+([A-Za-z_][A-Za-z0-9_]*)", text)))[:20]
            signals: set[str] = set()
            lower = text.lower()
            if "@composable" in lower or "composeview" in lower or "setcontent" in lower:
                signals.add("compose")
            if any(token in text for token in ("R.layout.", "ViewBinding", "DataBinding", "inflate(")) or "Fragment" in text:
                signals.add("xml")
            if "ComposeView" in text and ("Fragment" in text or "R.layout." in text or "ViewBinding" in text):
                signals.add("xml_hosts_compose")
            if any(name.endswith("Presenter") for name in declarations):
                signals.add("presenter")
            if any(name.endswith("Contract") for name in declarations) or re.search(r"\binterface\s+\w*View\b", text):
                signals.add("view_contract")
            if any(name.endswith("ViewModel") for name in declarations) or "ViewModel" in text:
                signals.add("viewmodel")
            if "StateFlow" in text or "MutableStateFlow" in text:
                signals.add("stateflow")
            if "LiveData" in text or "MutableLiveData" in text:
                signals.add("livedata")
            if any(token in text for token in ("Observable<", "BehaviorSubject", "Flowable", "Single<")):
                signals.add("rxjava")
            if re.search(r"\b(?:Callback|Listener)\b|\bonSuccess\s*\(|\bonFailure\s*\(", text):
                signals.add("callbacks")
            if re.search(r"\b(?:onAction|handleAction|processIntent|dispatch|onIntent|onEvent|handleEvent)\s*\(", text):
                signals.add("event_dispatch")
            if "@HiltViewModel" in text or "@Inject" in text:
                signals.add("hilt")
            if "org.koin" in text or "viewModel(" in text:
                signals.add("koin")
            if "Repository" in text:
                signals.add("repository")
            if "UseCase" in text or "Interactor" in text:
                signals.add("usecase")

            try:
                content_sha256 = hashlib.sha256(path.read_bytes()).hexdigest()
            except OSError:
                # A concurrent edit is handled by the bounded extraction retry.
                # Skipping the vanished file keeps this scan read-only and lets
                # the surrounding fingerprint comparison detect the mismatch.
                continue
            groups.setdefault(key, []).append({
                "path": rel,
                "sha256": content_sha256,
                "language": language,
                "package": package_name,
                "declarations": declarations,
                "signals": sorted(signals),
            })

    local_profiles: list[dict[str, Any]] = []
    convention_profiles: list[dict[str, Any]] = []
    families = ((facts.get("architecture") or {}).get("families") or [])
    for (module, source_set, scope), entries in sorted(groups.items()):
        paths = sorted(entry["path"] for entry in entries)
        signals = {signal for entry in entries for signal in entry["signals"]}
        if not signals:
            # Profiles without an architectural or convention signal add size
            # but cannot improve task routing or local convention selection.
            continue
        languages = sorted({entry["language"] for entry in entries})
        toolkits = [name for name in ("xml", "compose") if name in signals]
        interop = ["XML_HOSTS_COMPOSE"] if "xml_hosts_compose" in signals else []
        relationship = False
        if {"presenter", "view_contract"} <= signals:
            presentation = "presenter_contract"
            relationship = True
        elif {"viewmodel", "stateflow", "event_dispatch"} <= signals:
            presentation = "unidirectional_state"
            relationship = True
        elif "viewmodel" in signals:
            presentation = "viewmodel"
        else:
            presentation = "unknown"
        async_models = [name for name in ("callbacks", "livedata", "rxjava", "stateflow") if name in signals]
        di_frameworks = [name for name in ("hilt", "koin") if name in signals]
        evidence = [
            {"path": entry["path"], "sha256": entry["sha256"], "signals": entry["signals"]}
            for entry in entries if entry["signals"]
        ]
        profile_key = {
            "module": module,
            "source_set": source_set,
            "logical_scope": scope,
            "paths": paths,
        }
        profile_id = "lp-" + _sha256_text(_canonical_json(profile_key))[:12]
        family_id = None
        for family in families:
            if any(scope and (scope.replace(".", "/") in str(candidate) or str(candidate) in paths) for candidate in family.get("scopes") or []):
                family_id = family.get("id")
                break
        local_profiles.append({
            "profile_id": profile_id,
            "module": module,
            "source_set": source_set,
            "logical_scope": scope,
            "paths": paths[:20],
            "languages": languages,
            "ui_toolkits": toolkits,
            "interop": interop,
            "presentation_pattern": presentation,
            "async_models": async_models,
            "di_frameworks": di_frameworks,
            "family_id": family_id,
            "confidence": _confidence(len(evidence), relationship=relationship),
            "evidence": _bounded_sorted_dicts(evidence),
            "exemplars": paths[:5],
        })

        patterns: dict[str, str] = {}
        if "event_dispatch" in signals:
            patterns["event_dispatch"] = "action_or_event_handler"
        if "stateflow" in signals:
            patterns["state_holder"] = "StateFlow"
        elif "livedata" in signals:
            patterns["state_holder"] = "LiveData"
        elif "callbacks" in signals:
            patterns["state_holder"] = "callbacks"
        if {"repository", "usecase"} <= signals:
            patterns["repository_shape"] = "usecase_repository"
        elif "repository" in signals:
            patterns["repository_shape"] = "repository"
        if patterns:
            repeated = max((sum(1 for entry in entries if signal in entry["signals"]) for signal in signals), default=0)
            convention_profiles.append({
                "profile_id": "cp-" + _sha256_text(_canonical_json({"key": profile_key, "patterns": patterns}))[:12],
                "scope": scope,
                "module": module,
                "source_set": source_set,
                "family_id": family_id,
                "patterns": patterns,
                "confidence": _confidence(repeated, relationship=relationship),
                "evidence": _bounded_sorted_dicts(evidence),
                "exemplars": paths[:5],
            })

    advisory = {
        "schema_version": ADVISORY_SCHEMA_VERSION,
        "extractor_version": EXTRACTOR_VERSION,
        "local_profiles": sorted(local_profiles, key=lambda item: item["profile_id"]),
        "convention_profiles": sorted(convention_profiles, key=lambda item: item["profile_id"]),
        "generated_from": {"source_fingerprint_sha256": source_fingerprint_sha256},
    }
    advisory["knowledge_fingerprint_sha256"] = _sha256_text(_canonical_json(advisory))
    return advisory


def validate_advisory_knowledge(payload: dict[str, Any]) -> tuple[bool, str]:
    """Validate the optional advisory block without making it authoritative."""
    advisory = payload.get("advisory_knowledge")
    if advisory is None:
        return False, "MISSING"
    if not isinstance(advisory, dict):
        return False, "MALFORMED"
    if advisory.get("schema_version") != ADVISORY_SCHEMA_VERSION:
        return False, "UNSUPPORTED_VERSION"
    expected = advisory.get("knowledge_fingerprint_sha256")
    body = dict(advisory)
    body.pop("knowledge_fingerprint_sha256", None)
    if not isinstance(expected, str) or expected != _sha256_text(_canonical_json(body)):
        return False, "FINGERPRINT_MISMATCH"
    for collection in ("local_profiles", "convention_profiles"):
        if not isinstance(advisory.get(collection), list):
            return False, "MALFORMED"
        for profile in advisory[collection]:
            if not isinstance(profile, dict):
                return False, "MALFORMED"
            if len(profile.get("evidence") or []) > 5 or len(profile.get("exemplars") or []) > 5 or len(profile.get("paths") or []) > 20:
                return False, "UNBOUNDED"
            for evidence in profile.get("evidence") or []:
                path = str((evidence or {}).get("path") or "")
                if not path or Path(path).is_absolute() or ".." in Path(path).parts:
                    return False, "UNSAFE_EVIDENCE_PATH"
    return True, "PASS"


def extract_project_facts(repo: Path, *, in_memory_graph: bool = True, cache_dir: Path | None = None, include_advisory: bool = True) -> dict:
    """Deterministically extracts architectural facts from repo with zero PII and zero secrets."""
    repo = repo.resolve()

    modules: list[str] = []
    for s_name in ("settings.gradle.kts", "settings.gradle"):
        s_path = repo / s_name
        if s_path.is_file():
            modules.extend(parse_settings_modules(_safe_read(s_path)))

    build_texts: dict[str, str] = {}
    for build_file in repo_glob(repo, "**/build.gradle*"):
        if not _skip_path(build_file, repo):
            rel = _rel_path(build_file, repo)
            build_texts[rel] = _safe_read(build_file)

    toml_text = ""
    toml_path = repo / "gradle" / "libs.versions.toml"
    if toml_path.is_file():
        toml_text = _safe_read(toml_path)

    corpus_gradle = "\n".join(build_texts.values()) + "\n" + toml_text

    # --- 1. DI Framework Detection (multi-framework aware) ---
    di_frameworks: list[str] = []
    di_evidence: list[dict] = []
    di_modules: list[dict] = []

    has_hilt = "dagger.hilt" in corpus_gradle or "hilt-android" in corpus_gradle or "com.google.dagger.hilt.android" in corpus_gradle
    has_koin = any(marker in corpus_gradle for marker in ("org.koin", "koin-android", "koin-core", "koin-compose"))
    has_anvil = "com.squareup.anvil" in corpus_gradle

    if has_hilt:
        di_frameworks.append("hilt")
        di_evidence.append({"type": "build_file", "evidence": "dagger.hilt / hilt-android dependency declared", "confidence": "HIGH"})
    if has_koin:
        di_frameworks.append("koin")
        di_evidence.append({"type": "build_file", "evidence": "koin dependency declared", "confidence": "HIGH"})
    if has_anvil:
        di_frameworks.append("anvil")
        di_evidence.append({"type": "build_file", "evidence": "anvil dependency declared", "confidence": "HIGH"})

    if len(di_frameworks) == 1:
        di_framework = di_frameworks[0]
    elif len(di_frameworks) > 1:
        di_framework = "multiple"
    else:
        di_framework = "unknown"

    # --- 2. Codebase Scan for Bases, Theme, and Modules ---
    vm_candidates: list[dict] = []
    room_databases: list[dict] = []
    room_daos: list[dict] = []
    datastore_preferences: list[dict] = []
    compose_themes: list[dict] = []
    result_wrappers: list[dict] = []
    nav_elements: list[dict] = []

    all_kt_files: list[tuple[str, Path, str]] = []
    for p in repo_glob(repo, "**/*.kt"):
        if _skip_path(p, repo) or ".agents" in p.parts:
            continue
        rel = _rel_path(p, repo)
        kind = classify_source_path(rel)
        all_kt_files.append((rel, p, kind))
    all_kt_files.sort(key=lambda item: item[0])

    manifest_files: list[Path] = []
    for m in repo_glob(repo, "**/AndroidManifest.xml"):
        if not _skip_path(m, repo):
            rel = _rel_path(m, repo)
            if classify_source_path(rel) == "MANIFEST":
                manifest_files.append(m)

    # Capability scanning per-file (streaming, no 2000-char truncation, production only)
    matched_sigs_by_cap: dict[str, set[str]] = {cap: set() for cap in TECHNICAL_CAPABILITIES}

    def _scan_text_for_caps(text: str) -> None:
        if not text:
            return
        text_lower = text.lower()
        for cap_name, config in TECHNICAL_CAPABILITIES.items():
            for sig in config["signatures"]:
                if sig.lower() in text_lower:
                    matched_sigs_by_cap[cap_name].add(sig)

    _scan_text_for_caps(corpus_gradle)
    for m_path in manifest_files:
        _scan_text_for_caps(_safe_read(m_path))

    # Detailed production symbols
    discovered_screens: list[dict] = []
    discovered_viewmodels: list[dict] = []

    for rel, p, kind in all_kt_files:
        txt = _safe_read(p)
        if not txt:
            continue

        # Capabilities: scan full production text
        if kind == "MAIN_SOURCE":
            _scan_text_for_caps(txt)

        # Exclude tests/samples from production architecture facts
        if kind in ("TEST_SOURCE", "SAMPLE_SOURCE"):
            continue

        # DI Modules
        if ("hilt" in di_frameworks or di_framework == "hilt") and "@Module" in txt and ("@InstallIn" in txt or "@Provides" in txt or "@Binds" in txt):
            m_cls = re.search(r"(?:abstract\s+)?(?:class|object|interface)\s+([A-Za-z0-9_]+)", txt)
            if m_cls:
                di_modules.append({"name": m_cls.group(1), "path": rel, "framework": "hilt"})
        if ("koin" in di_frameworks or di_framework == "koin") and re.search(r"module\s*(?:\([^)]*\))?\s*\{", txt):
            seen_koin_names: set[str] = set()
            for m_koin in re.finditer(
                r"(?:val|var|fun)\s+([A-Za-z0-9_]+)\s*(?:\([^)]*\))?\s*(?::\s*[A-Za-z0-9_.<>?\s,*]+)?\s*(?:=|get\s*\(\s*\)\s*=)\s*(?:org\.koin\.dsl\.)?module\s*(?:\([^)]*\))?\s*\{",
                txt,
            ):
                k_name = m_koin.group(1)
                if k_name not in seen_koin_names:
                    seen_koin_names.add(k_name)
                    di_modules.append({"name": k_name, "path": rel, "framework": "koin"})

        # ViewModel Candidates (handles BaseMviViewModel<...>(initialState) : ViewModel())
        pkg_m = re.search(r"package\s+([a-zA-Z0-9_.]+)", txt)
        pkg = pkg_m.group(1) if pkg_m else ""
        for cls_name, generics in scan_base_viewmodel_candidates(txt):
            vm_candidates.append({
                "symbol": cls_name,
                "package": pkg,
                "generics": generics,
                "path": rel,
            })

        # Concrete ViewModel detection for family resolution
        vm_decls = scan_viewmodel_declarations(txt)
        for vm_name, vm_base in vm_decls:
            has_stateflow = "StateFlow" in txt or "MutableStateFlow" in txt
            has_livedata = "LiveData" in txt or "MutableLiveData" in txt
            has_rx = any(rx in txt for rx in ("Observable<", "BehaviorSubject", "Flowable", "Single<"))
            has_flow = "Flow<" in txt or "SharedFlow" in txt

            state_stream = (
                "stateflow" if has_stateflow
                else "livedata" if has_livedata
                else "rxjava" if has_rx
                else "flow" if has_flow
                else "unknown"
            )

            # Unidirectional flow signals
            action_match = re.search(r"sealed\s+(?:class|interface)\s+([A-Za-z0-9_]*(?:Action|Intent|UiAction|UiIntent|Event|UiEvent))\b", txt)
            effect_match = re.search(r"sealed\s+(?:class|interface)\s+([A-Za-z0-9_]*(?:Effect|Event|UiEffect|UiEvent|SideEffect))\b", txt)
            has_action_handler = bool(re.search(r"fun\s+(?:onAction|handleAction|processIntent|dispatch|sendAction|onIntent|onEvent|handleEvent|processEvent)\s*\(", txt))

            # If contract not declared in same file, check companion contract files in the same directory
            if not action_match and p.parent.is_dir():
                try:
                    for sibling in p.parent.glob("*.kt"):
                        if sibling != p and any(k in sibling.stem.lower() for k in ("contract", "action", "intent", "event", "state")):
                            sib_txt = _safe_read(sibling)
                            if not action_match:
                                action_match = re.search(r"sealed\s+(?:class|interface)\s+([A-Za-z0-9_]*(?:Action|Intent|UiAction|UiIntent|Event|UiEvent))\b", sib_txt)
                            if not effect_match:
                                effect_match = re.search(r"sealed\s+(?:class|interface)\s+([A-Za-z0-9_]*(?:Effect|Event|UiEffect|UiEvent|SideEffect))\b", sib_txt)
                except (OSError, ValueError):
                    pass

            if has_stateflow and (action_match or has_action_handler):
                presentation_flow = "unidirectional"
                input_contract = action_match.group(1) if action_match else "UiAction"
                effect_contract = effect_match.group(1) if effect_match else "none"
            else:
                presentation_flow = "unknown"
                input_contract = "unknown"
                effect_contract = "unknown"

            # Domain boundary
            domain_boundary = "usecase" if ("UseCase" in txt or "Interactor" in txt) else "repository" if "Repository" in txt else "unknown"
            data_boundary = "repository" if "Repository" in txt else "datasource" if "DataSource" in txt else "dao" if "Dao" in txt else "unknown"
            di_type = "hilt" if ("@HiltViewModel" in txt or "@Inject" in txt) else "koin" if "viewModel(" in txt else (di_frameworks[0] if di_frameworks else "unknown")

            discovered_viewmodels.append({
                "name": vm_name,
                "base": vm_base,
                "path": rel,
                "state_stream": state_stream,
                "presentation_flow": presentation_flow,
                "input_contract": input_contract,
                "effect_contract": effect_contract,
                "domain_boundary": domain_boundary,
                "data_boundary": data_boundary,
                "di": di_type,
            })

        # Screen detection
        is_screen = False
        screen_name = ""
        screen_host = "unknown"
        ui_toolkit = "unknown"

        # Composable screen
        comp_match = re.search(r"@Composable\s+fun\s+([A-Za-z0-9_]+Screen|[A-Za-z0-9_]+Content)\s*\(", txt)
        if comp_match or (rel.endswith("Screen.kt") and "@Composable" in txt):
            is_screen = True
            screen_name = comp_match.group(1) if comp_match else p.stem
            screen_host = "composable"
            ui_toolkit = "compose"
        elif re.search(r"class\s+([A-Za-z0-9_]+)\s*:\s*(?:Fragment|BaseFragment)\b", txt):
            frag_match = re.search(r"class\s+([A-Za-z0-9_]+)\s*:\s*(?:Fragment|BaseFragment)\b", txt)
            is_screen = True
            screen_name = frag_match.group(1) if frag_match else p.stem
            screen_host = "fragment"
            ui_toolkit = "compose" if ("ComposeView" in txt or "setContent" in txt) else "xml"
        elif re.search(r"class\s+([A-Za-z0-9_]+)\s*:\s*(?:ComponentActivity|AppCompatActivity|Activity)\b", txt):
            act_match = re.search(r"class\s+([A-Za-z0-9_]+)\s*:\s*(?:ComponentActivity|AppCompatActivity|Activity)\b", txt)
            is_screen = True
            screen_name = act_match.group(1) if act_match else p.stem
            screen_host = "activity"
            ui_toolkit = "compose" if "setContent" in txt else "xml"

        if is_screen:
            # Check for navigation inside screen
            nav_type = (
                "compose_navigation" if ("NavHost" in txt or "rememberNavController" in txt or "composable<" in txt)
                else "xml_navigation" if "findNavController" in txt
                else "voyager" if "Voyager" in txt
                else "unknown"
            )
            discovered_screens.append({
                "name": screen_name,
                "path": rel,
                "screen_host": screen_host,
                "ui_toolkit": ui_toolkit,
                "nav_type": nav_type,
                "text": txt,
            })

        # Room Database
        if "@Database" in txt and "RoomDatabase" in txt:
            m_db = re.search(r"(?:abstract\s+)?class\s+([A-Za-z0-9_]+)\s*:\s*(?:androidx\.room\.)?RoomDatabase\s*\(\s*\)", txt)
            m_ver = re.search(r"@Database\s*\([^)]*version\s*=\s*(\d+)", txt)
            m_ent = re.search(r"@Database\s*\([^)]*entities\s*=\s*\[([^\]]+)\]", txt)
            db_name = m_db.group(1) if m_db else p.stem
            version = int(m_ver.group(1)) if m_ver else 1
            entities = [e.strip().replace("::class", "") for e in m_ent.group(1).split(",") if e.strip()] if m_ent else []
            room_databases.append({
                "symbol": db_name,
                "version": version,
                "entities_count": len(entities),
                "entities": sorted(entities),
                "path": rel,
            })

        # Room DAOs
        if "@Dao" in txt:
            m_dao = re.search(r"interface\s+([A-Za-z0-9_]+)", txt)
            if m_dao:
                room_daos.append({"symbol": m_dao.group(1), "path": rel})

        # DataStore Preferences
        if "preferencesDataStore" in txt or "DataStore<Preferences>" in txt:
            datastore_preferences.append({"file": rel})

        # Compose Theme
        m_theme = re.finditer(r"@Composable\s+fun\s+([A-Za-z0-9_]+Theme)\s*\(", txt)
        for th in m_theme:
            compose_themes.append({"symbol": th.group(1), "path": rel})

        # Result / Resource Wrappers
        m_res = re.search(r"sealed\s+(?:class|interface)\s+(Result|Resource|NetworkResult|ApiResponse|UiState)(<[^>]+>)?", txt)
        if m_res:
            result_wrappers.append({"symbol": m_res.group(1), "path": rel})

        # Navigation
        if "NavHost" in txt or "rememberNavController" in txt or "composable<" in txt or "NavGraphBuilder" in txt:
            nav_elements.append({"type": "compose_nav", "path": rel})
        elif "Voyager" in txt or "Navigator(" in txt:
            nav_elements.append({"type": "voyager", "path": rel})

    # XML Navigation graphs
    for nav_xml in repo_glob(repo, "**/res/navigation/*.xml"):
        if not _skip_path(nav_xml, repo):
            rel_xml = _rel_path(nav_xml, repo)
            if classify_source_path(rel_xml) == "MAIN_SOURCE":
                nav_elements.append({"type": "xml_nav_graph", "path": rel_xml})

    # UI Framework classification (legacy summary)
    has_compose = "androidx.compose" in corpus_gradle or bool(compose_themes) or any(s.get("ui_toolkit") == "compose" for s in discovered_screens)
    has_xml_views = any(s.get("ui_toolkit") == "xml" for s in discovered_screens) or any(
        not _skip_path(xml_p, repo) and classify_source_path(_rel_path(xml_p, repo)) == "MAIN_SOURCE"
        for xml_p in repo_glob(repo, "**/res/layout/*.xml")
    )
    if has_compose and has_xml_views:
        ui_framework = "hybrid"
    elif has_compose:
        ui_framework = "compose"
    elif has_xml_views:
        ui_framework = "xml"
    else:
        ui_framework = "unknown"

    # Resolve ViewModel Primary Base (legacy summary)
    primary_vm = None
    vm_resolution = "NONE"
    if len(vm_candidates) == 1:
        primary_vm = vm_candidates[0]
        vm_resolution = "RESOLVED"
    elif len(vm_candidates) > 1:
        primary_vm = None
        vm_resolution = "UNRESOLVED"

    # Complete Capabilities dictionary
    capabilities: dict[str, dict] = {}
    for cap_name, matched_set in matched_sigs_by_cap.items():
        if matched_set:
            capabilities[cap_name] = {
                "detected": True,
                "confidence": "HIGH",
                "evidence_signatures": sorted(matched_set),
            }
        else:
            capabilities[cap_name] = {
                "detected": False,
                "confidence": "LOW",
                "evidence_signatures": [],
            }

    # --- 3. Architecture Families Extraction ---
    from _project_architecture import resolve_architecture_families
    final_families, scope_assignments = resolve_architecture_families(
        discovered_screens, discovered_viewmodels, di_frameworks, nav_elements, vm_candidates, has_compose, has_xml_views
    )

    facts = {
        "modules": sorted(set(modules)),
        "di": {
            "framework": di_framework,
            "frameworks": sorted(di_frameworks),
            "evidence": di_evidence,
            "modules": sorted(di_modules, key=lambda m: (m.get("name", ""), m.get("path", ""))),
        },
        "view_models": {
            "resolution": vm_resolution,
            "primary": primary_vm,
            "candidates": sorted(vm_candidates, key=lambda c: (c.get("symbol", ""), c.get("path", ""))),
        },
        "persistence": {
            "room_databases": sorted(room_databases, key=lambda d: (d.get("symbol", ""), d.get("path", ""))),
            "room_daos": sorted(room_daos, key=lambda d: (d.get("symbol", ""), d.get("path", ""))),
            "datastore_preferences": sorted(datastore_preferences, key=lambda d: d.get("file", "")),
        },
        "ui": {
            "framework": ui_framework,
            "themes": sorted(compose_themes, key=lambda t: (t.get("symbol", ""), t.get("path", ""))),
            "screens": sorted(
                [
                    {
                        "name": item.get("name"),
                        "path": item.get("path"),
                        "ui_toolkit": item.get("ui_toolkit"),
                        "screen_host": item.get("screen_host"),
                        "navigation": item.get("nav_type"),
                    }
                    for item in discovered_screens
                ],
                key=lambda item: (str(item.get("path") or ""), str(item.get("name") or "")),
            )[:40],
        },
        "navigation": {
            "elements": sorted(nav_elements, key=lambda n: (n.get("type", ""), n.get("path", ""))),
        },
        "conventions": {
            "result_wrappers": sorted(result_wrappers, key=lambda r: (r.get("symbol", ""), r.get("path", ""))),
        },
        "capabilities": capabilities,
        "architecture": {
            "technologies": {
                "ui_framework": ui_framework,
                "di_frameworks": sorted(di_frameworks),
                "has_compose": has_compose,
                "has_xml_views": has_xml_views,
            },
            "families": final_families,
            "scope_assignments": sorted(scope_assignments, key=lambda s: (s.get("scope", ""), s.get("family_id", ""))),
        },
    }

    normalized = normalize_project_facts(facts)
    fingerprint = project_context_fingerprint(normalized)

    sfp_info = compute_source_fingerprint(repo)
    advisory = build_advisory_knowledge(repo, normalized, sfp_info["source_fingerprint_sha256"]) if include_advisory else None

    return {
        "schema_version": SCHEMA_VERSION,
        "extractor_version": EXTRACTOR_VERSION,
        "context_fingerprint_sha256": fingerprint,
        "source_fingerprint_version": sfp_info["source_fingerprint_version"],
        "source_fingerprint_sha256": sfp_info["source_fingerprint_sha256"],
        "source_fingerprint": sfp_info["source_fingerprint"],
        "facts": normalized,
        "advisory_knowledge": advisory,
    }


def normalize_project_facts(facts: dict) -> dict:
    """Sorts and normalizes facts structure to guarantee deterministic hashing."""
    if not isinstance(facts, dict):
        return facts
    norm: dict = {}
    for k in sorted(facts.keys()):
        v = facts[k]
        if isinstance(v, dict):
            norm[k] = normalize_project_facts(v)
        elif isinstance(v, list):
            norm_list = []
            for item in v:
                norm_list.append(normalize_project_facts(item) if isinstance(item, dict) else item)
            try:
                norm[k] = sorted(norm_list, key=lambda x: _canonical_json(x))
            except TypeError:
                norm[k] = norm_list
        else:
            norm[k] = v
    return norm


def project_context_fingerprint(facts: dict) -> str:
    """Calculates canonical SHA-256 over normalized facts, strictly ignoring timestamps."""
    content = facts.get("facts") if "facts" in facts else facts
    canonical = _canonical_json(normalize_project_facts(content))
    return _sha256_text(canonical)


def render_project_context(facts_payload: dict) -> dict[str, str]:
    """Deterministically renders markdown documents from project facts."""
    facts = facts_payload.get("facts") or facts_payload

    # 1. architecture.md
    di = facts.get("di") or {}
    vm = facts.get("view_models") or {}
    nav = facts.get("navigation") or {}
    conv = facts.get("conventions") or {}
    arch = facts.get("architecture") or {}

    arch_lines = [
        "# Project Architecture & Component Contracts",
        "",
        "> Generated by Android Agent Harness from deterministic project static analysis.",
        "> Update via `android-harness context refresh` if architecture evolves.",
        "",
        "## 1. Dependency Injection",
        f"- **Framework**: `{di.get('framework', 'unknown').upper()}`",
    ]
    if di.get("frameworks"):
        arch_lines.append(f"- **Detected Frameworks**: `{', '.join(di['frameworks'])}`")
    if di.get("modules"):
        arch_lines.append("- **Discovered Modules**:")
        for mod in di["modules"]:
            arch_lines.append(f"  - `{mod['name']}` in `{mod['path']}`")
    else:
        arch_lines.append("- No explicit DI modules indexed in root scan.")

    arch_lines.extend([
        "",
        "## 2. ViewModel & State Management",
        f"- **Resolution Status**: `{vm.get('resolution', 'NONE')}`",
    ])
    primary = vm.get("primary")
    if primary:
        generics_str = f" `{primary['generics']}`" if primary.get("generics") else ""
        arch_lines.append(f"- **Primary Base**: `{primary['symbol']}`{generics_str} in `{primary['path']}`")
    elif vm.get("candidates"):
        arch_lines.append("- **Candidates (Unresolved Primary)**:")
        for cand in vm["candidates"]:
            arch_lines.append(f"  - `{cand['symbol']}` in `{cand['path']}`")
    else:
        arch_lines.append("- No custom BaseViewModel detected (NOT_DETECTED).")

    # Families rendering (v2)
    families = arch.get("families") or []
    if families:
        arch_lines.extend([
            "",
            "## 3. Discovered Architecture Families",
        ])
        for fam in families:
            arch_lines.append(f"### Family `{fam['id']}` ({fam.get('label', 'unnamed')})")
            arch_lines.append(f"- **Confidence**: `{fam.get('confidence', 'UNKNOWN')}`")
            dims = fam.get("dimensions") or {}
            arch_lines.append(f"- **UI Toolkit**: `{dims.get('ui_toolkit')}` | **Host**: `{dims.get('screen_host')}`")
            arch_lines.append(f"- **State Holder Base**: `{dims.get('state_holder_base')}` | **Stream**: `{dims.get('state_stream')}`")
            arch_lines.append(f"- **Presentation Flow**: `{dims.get('presentation_flow')}`")
            if fam.get("exemplars"):
                arch_lines.append("- **Exemplars**:")
                for ex in fam["exemplars"]:
                    arch_lines.append(f"  - `{ex}`")

    arch_lines.extend([
        "",
        "## 4. Navigation System",
    ])
    nav_elements = nav.get("elements") or []
    if nav_elements:
        for elem in nav_elements:
            arch_lines.append(f"- `{elem['type']}` in `{elem['path']}`")
    else:
        arch_lines.append("- No explicit navigation library detected (NOT_DETECTED).")

    if conv.get("result_wrappers"):
        arch_lines.extend([
            "",
            "## 5. Result & State Wrappers",
        ])
        for rw in conv["result_wrappers"]:
            arch_lines.append(f"- `{rw['symbol']}` in `{rw['path']}`")

    # 2. ui.md
    ui = facts.get("ui") or {}
    framework = ui.get("framework", "unknown")
    if framework == "unknown":
        ui_paradigm_str = "UNKNOWN / no UI framework evidence detected"
    else:
        ui_paradigm_str = f"`{framework.upper()}`"
    ui_lines = [
        "# Project UI, Theming & Layout Guidelines",
        "",
        "> Generated by Android Agent Harness from deterministic project static analysis.",
        "",
        f"- **UI Paradigm**: {ui_paradigm_str}",
    ]
    themes = ui.get("themes") or []
    if themes:
        ui_lines.append("- **Detected Themes**:")
        for th in themes:
            ui_lines.append(f"  - `{th['symbol']}` in `{th['path']}`")
    else:
        ui_lines.append("- No explicit custom theme detected (NOT_DETECTED).")
    screens = ui.get("screens") or []
    if screens:
        ui_lines.extend(["", "## Detected UI Hosts"])
        for screen in screens[:20]:
            ui_lines.append(
                f"- `{screen.get('name')}`: toolkit=`{screen.get('ui_toolkit')}`, "
                f"host=`{screen.get('screen_host')}`, navigation=`{screen.get('navigation')}` "
                f"in `{screen.get('path')}`"
            )
        if len(screens) > 20:
            ui_lines.append(f"- ... {len(screens) - 20} additional UI hosts are available in project-facts.json")

    # 3. persistence.md
    pers = facts.get("persistence") or {}
    pers_lines = [
        "# Project Persistence & Storage Architecture",
        "",
        "> Generated by Android Agent Harness from deterministic project static analysis.",
        "",
        "## Room Databases",
    ]
    dbs = pers.get("room_databases") or []
    if dbs:
        for db in dbs:
            pers_lines.append(f"- **Database**: `{db['symbol']}` (Version `{db['version']}`, Entities: `{db['entities_count']}`)")
            pers_lines.append(f"  - File: `{db['path']}`")
            if db.get("entities"):
                pers_lines.append(f"  - Entities: {', '.join(db['entities'])}")
    else:
        pers_lines.append("- No Room `@Database` classes detected (NOT_DETECTED).")

    daos = pers.get("room_daos") or []
    if daos:
        pers_lines.extend(["", "## Discovered DAOs"])
        for dao in daos:
            pers_lines.append(f"- `{dao['symbol']}` in `{dao['path']}`")

    ds = pers.get("datastore_preferences") or []
    if ds:
        pers_lines.extend(["", "## DataStore Preferences"])
        for pref in ds:
            pers_lines.append(f"- File: `{pref['file']}`")

    # 4. conventions.md
    conv_lines = [
        "# Project Engineering Conventions & Capabilities",
        "",
        "> Generated by Android Agent Harness from deterministic project static analysis.",
        "",
        "## Technical Capabilities",
    ]
    caps = facts.get("capabilities") or {}
    for cap_name in sorted(caps.keys()):
        cap_data = caps[cap_name]
        status_str = "DETECTED" if cap_data.get("detected") else "NOT DETECTED"
        sigs = cap_data.get("evidence_signatures") or []
        sig_str = f" (Evidence: `{', '.join(sigs)}`)" if sigs else ""
        conv_lines.append(f"- **{cap_name.replace('_', ' ').title()}**: `{status_str}`{sig_str}")

    return {
        "architecture.md": "\n".join(arch_lines) + "\n",
        "ui.md": "\n".join(ui_lines) + "\n",
        "persistence.md": "\n".join(pers_lines) + "\n",
        "conventions.md": "\n".join(conv_lines) + "\n",
    }


def project_context_diff(old_facts_payload: dict, new_facts_payload: dict) -> dict:
    """Computes deterministic diff between two project facts snapshots (PC-008)."""
    old_fp = old_facts_payload.get("context_fingerprint_sha256") or ""
    new_fp = new_facts_payload.get("context_fingerprint_sha256") or ""
    old_ext = old_facts_payload.get("extractor_version") or "1.0.0"
    new_ext = new_facts_payload.get("extractor_version") or EXTRACTOR_VERSION

    diff: dict[str, Any] = {
        "old_fingerprint": old_fp,
        "new_fingerprint": new_fp,
        "old_extractor": old_ext,
        "new_extractor": new_ext,
        "changed_sections": [],
    }

    if old_fp == new_fp:
        return {"kind": "NO_CHANGE", "has_drift": False, "details": []}

    if old_ext != new_ext and old_fp != new_fp:
        return {
            "kind": "EXTRACTOR_CHANGE",
            "has_drift": True,
            "details": [f"Extractor version changed from {old_ext} to {new_ext}"],
        }

    drifts = []
    old_f = old_facts_payload.get("facts") or {}
    new_f = new_facts_payload.get("facts") or {}

    # Comprehensive section coverage (PC-008)
    for section in ("modules", "di", "view_models", "persistence", "ui", "navigation", "conventions", "capabilities", "architecture"):
        if _canonical_json(old_f.get(section)) != _canonical_json(new_f.get(section)):
            drifts.append(f"Architectural drift in '{section}'")

    return {
        "kind": "SOURCE_DRIFT" if drifts else "RENDER_ONLY_CHANGE",
        "has_drift": bool(drifts),
        "details": drifts if drifts else ["Structural representation changed without source drift"],
    }


DEFAULT_PROJECT_NOTES_PLACEHOLDER = (
    "- Add specific team idioms, legacy constraints, or non-obvious architecture requirements here."
)

_NOTES_MEM_CACHE: dict[tuple[str, bytes, int], dict[str, Any]] = {}
_DEV_INST_MEM_CACHE: dict[tuple[str, bytes], list[dict[str, Any]]] = {}
_PM_SECTION_HEADER_RE = re.compile(
    r"^##\s+[^\n]*(?:zoho|pm\b|tracker|jira|atlassian|linear|monday|clickup|asana|trello|task\s*(?:&|and)\s*bug|description\s+standard)[^\n]*$",
    re.IGNORECASE,
)


def load_project_notes(repo: Path, *, max_chars: int = 16000) -> dict[str, Any]:
    """Load human-authored project-notes.md metadata and content when customized."""
    notes_file = repo / ".agents" / "project-context" / "project-notes.md"
    if not notes_file.is_file():
        return {
            "path": ".agents/project-context/project-notes.md",
            "exists": False,
            "has_custom_notes": False,
            "sha256": "",
            "sections": [],
            "content": "",
        }
    try:
        raw_bytes = notes_file.read_bytes()
    except OSError:
        raw_bytes = b""
    digest_key = (str(notes_file.resolve()), hashlib.blake2b(raw_bytes, digest_size=16).digest(), int(max_chars))
    cached = _NOTES_MEM_CACHE.get(digest_key)
    if cached is not None:
        return {**cached, "sections": list(cached["sections"])}

    raw = raw_bytes.decode("utf-8", errors="ignore")
    norm = raw.replace("\r\n", "\n").strip()
    sha = _sha256_text(norm) if norm else ""
    stripped_lines = [
        line.strip()
        for line in norm.splitlines()
        if line.strip()
        and not line.strip().startswith("# Human-Authored Project Architectural Notes")
        and not line.strip().startswith("> This file is owned and maintained by the project engineering team.")
        and not line.strip().startswith("> When instructed by the developer, AI agents may append or update project notes and conventions here.")
        and line.strip() != "## Domain Conventions & Context"
        and line.strip() != DEFAULT_PROJECT_NOTES_PLACEHOLDER
    ]
    has_custom = bool(stripped_lines)
    sections: list[str] = []
    for line in norm.splitlines():
        m = re.match(r"^##\s+(.+?)\s*$", line.strip())
        if m:
            sec = m.group(1).replace(r"\.", ".").replace(r"\&", "&").replace(r"\*", "*").strip()
            if sec and (sec != "Domain Conventions & Context" or has_custom):
                sections.append(sec)
    content = norm[:max_chars] if has_custom else ""
    result = {
        "path": ".agents/project-context/project-notes.md",
        "exists": True,
        "has_custom_notes": has_custom,
        "sha256": sha,
        "sections": sections,
        "content": content,
    }
    if len(_NOTES_MEM_CACHE) >= 32:
        _NOTES_MEM_CACHE.clear()
    _NOTES_MEM_CACHE[digest_key] = result
    return {**result, "sections": list(sections)}


def filter_code_relevant_notes_dict(
    base: dict[str, Any],
    *,
    include_pm: bool = False,
    max_chars: int = 12000,
) -> dict[str, Any]:
    """Filter an already-loaded project_notes dict to omit pure PM/Zoho HTML template sections unless requested."""
    if not base.get("has_custom_notes") or not base.get("content"):
        return dict(base)
    if include_pm:
        return {**base, "content": str(base["content"])[:max_chars]}

    kept_lines: list[str] = []
    code_sections: list[str] = []
    skipping_pm_section = False
    omitted_pm_sections: list[str] = []
    for line in str(base["content"]).splitlines():
        stripped = line.strip()
        sec_match = re.match(r"^##\s+(.+?)\s*$", stripped)
        if sec_match:
            sec_title = sec_match.group(1).replace(r"\.", ".").replace(r"\&", "&").replace(r"\*", "*").strip()
            if _PM_SECTION_HEADER_RE.match(stripped):
                skipping_pm_section = True
                omitted_pm_sections.append(sec_title)
                continue
            skipping_pm_section = False
            if sec_title:
                code_sections.append(sec_title)
        if not skipping_pm_section:
            kept_lines.append(line)

    filtered_text = "\n".join(kept_lines).strip()
    filtered_text = re.sub(r"(?:\n+\\?---\s*)+\Z", "", filtered_text).strip()
    non_boilerplate = [
        ln.strip()
        for ln in filtered_text.splitlines()
        if ln.strip()
        and not ln.strip().startswith("# Human-Authored Project Architectural Notes")
        and not ln.strip().startswith("> This file is owned and maintained by the project engineering team.")
        and not ln.strip().startswith("> When instructed by the developer, AI agents may append or update project notes and conventions here.")
        and ln.strip() != "## Domain Conventions & Context"
        and ln.strip() != DEFAULT_PROJECT_NOTES_PLACEHOLDER
    ]
    return {
        **base,
        "has_code_notes": bool(non_boilerplate),
        "sections": list(base.get("sections") or []),
        "code_sections": code_sections,
        **({"omitted_pm_sections": omitted_pm_sections} if omitted_pm_sections else {}),
        "content": filtered_text[:max_chars] if non_boilerplate else "",
    }


def load_code_relevant_project_notes(
    repo: Path,
    *,
    include_pm: bool = False,
    max_chars: int = 12000,
) -> dict[str, Any]:
    """Return project-notes.md filtered for code/architecture reviewers (omitting pure PM/Zoho HTML templates unless requested)."""
    base = load_project_notes(repo, max_chars=max(max_chars, 16000))
    return filter_code_relevant_notes_dict(base, include_pm=include_pm, max_chars=max_chars)


def normalize_instruction_scope(raw_scope: Any) -> dict[str, str]:
    """Normalize dict or string shorthand instruction scope (`"global"`, `"MODULE::app"`, etc.) to `{"kind", "value"}`."""
    if isinstance(raw_scope, dict):
        return {
            "kind": str(raw_scope.get("kind") or "GLOBAL").upper(),
            "value": str(raw_scope.get("value") or "*").strip(),
        }
    if isinstance(raw_scope, str):
        s = raw_scope.strip()
        if not s or s.upper() in {"GLOBAL", "*", "ALL"}:
            return {"kind": "GLOBAL", "value": "*"}
        if ":" in s and not s.startswith(":"):
            prefix, _, rest = s.partition(":")
            if prefix.strip().upper() in {"GLOBAL", "MODULE", "PACKAGE", "PATH", "SOURCE_SET"}:
                return {"kind": prefix.strip().upper(), "value": rest.strip() or "*"}
        if s.startswith(":"):
            return {"kind": "MODULE", "value": s}
        return {"kind": "PATH", "value": s}
    return {"kind": "GLOBAL", "value": "*"}


def normalize_instruction_record(item: dict[str, Any]) -> dict[str, Any]:
    """Normalize status, scope, and deterministic fallback sha256 on CLI- or hand-authored instructions."""
    scope = normalize_instruction_scope(item.get("scope"))
    raw_status = item.get("status")
    if raw_status:
        status = str(raw_status).strip().upper()
    elif item.get("active") is False:
        status = "REVOKED"
    else:
        status = "ACTIVE"
    sha = str(item.get("sha256") or item.get("proof_reference_sha256") or "").strip()
    if not sha:
        canonical = f"{item.get('id', '')}|{item.get('text', '')}|{json.dumps(scope, sort_keys=True)}"
        sha = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    return {**item, "scope": scope, "status": status, "sha256": sha}


def load_developer_instructions_cached(repo: Path, *, active_only: bool = False) -> list[dict[str, Any]]:
    """Load `.agents/project-context/developer-instructions.json` with content-digest caching."""
    inst_file = repo / ".agents" / "project-context" / "developer-instructions.json"
    if not inst_file.is_file():
        return []
    try:
        raw_bytes = inst_file.read_bytes()
    except OSError:
        return []
    digest_key = (str(inst_file.resolve()), hashlib.blake2b(raw_bytes, digest_size=16).digest())
    cached = _DEV_INST_MEM_CACHE.get(digest_key)
    if cached is None:
        try:
            data = json.loads(raw_bytes.decode("utf-8"))
            raw_list = data.get("instructions") if isinstance(data, dict) else None
            cached = [normalize_instruction_record(item) for item in raw_list if isinstance(item, dict)] if isinstance(raw_list, list) else []
        except (UnicodeDecodeError, ValueError, TypeError):
            cached = []
        if len(_DEV_INST_MEM_CACHE) >= 32:
            _DEV_INST_MEM_CACHE.clear()
        _DEV_INST_MEM_CACHE[digest_key] = cached
    items = [dict(item) for item in cached]
    if active_only:
        return [item for item in items if item.get("status", "ACTIVE") == "ACTIVE"]
    return items


def extract_pm_notes_section(notes_text: str) -> str:
    """Extract the PM / Tracker (Zoho, Jira, Linear, Task & Bug Description Standard) rules from project-notes.md."""
    if not notes_text:
        return ""
    norm = notes_text.replace("\r\n", "\n")
    m = re.search(
        r"(^##\s+[^\n]*(?:zoho|pm\b|tracker|jira|atlassian|linear|monday|clickup|asana|trello|task\s*(?:&|and)\s*bug|description\s+standard)[^\n]*\n.*?)(?=^\\?---\s*\n+\s*^##\s+|^##\s+|\Z)",
        norm,
        flags=re.IGNORECASE | re.MULTILINE | re.DOTALL,
    )
    if m:
        return m.group(1).strip()
    matched_lines = [
        line.strip()
        for line in norm.splitlines()
        if re.search(
            r"(?:zoho|jira|linear|monday|clickup|asana|trello|5-section|dir=['\"]rtl['\"]|manual\s+qa|task/story\s+descriptions|bug\s+description)",
            line,
            flags=re.IGNORECASE,
        )
    ]
    if matched_lines:
        return "\n".join(matched_lines)[:4000].strip()
    return ""


extract_zoho_notes_section = extract_pm_notes_section


def project_context_status(repo: Path) -> dict:
    """Checks the status and freshness of project-context without modifying disk."""
    facts_file = repo / ".agents" / "project-context" / "project-facts.json"
    if not facts_file.is_file():
        return {"status": "MISSING", "message": "project-facts.json is missing; run context generate or init"}

    try:
        current_on_disk = json.loads(facts_file.read_text(encoding="utf-8"))
    except Exception as exc:
        return {"status": "CORRUPTED", "message": f"project-facts.json cannot be parsed: {exc}"}

    disk_fp = current_on_disk.get("context_fingerprint_sha256") or ""

    stored_sfp = current_on_disk.get("source_fingerprint_sha256")
    if stored_sfp:
        live_sfp_info = compute_source_fingerprint(repo)
        if stored_sfp == live_sfp_info["source_fingerprint_sha256"]:
            return {
                "status": "CURRENT",
                "fingerprint": disk_fp,
                "message": "Project context is up-to-date with codebase architecture.",
                "diff": {
                    "kind": "RENDER_ONLY_CHANGE",
                    "has_drift": False,
                    "details": [],
                },
            }

    fresh_payload = extract_project_facts(repo, in_memory_graph=True)
    fresh_fp = fresh_payload.get("context_fingerprint_sha256") or ""

    diff = project_context_diff(current_on_disk, fresh_payload)
    if disk_fp == fresh_fp:
        return {
            "status": "CURRENT",
            "fingerprint": disk_fp,
            "message": "Project context is up-to-date with codebase architecture.",
            "diff": diff,
        }
    return {
        "status": "STALE",
        "fingerprint": disk_fp,
        "fresh_fingerprint": fresh_fp,
        "message": "Project context is stale; run 'android-harness context refresh'.",
        "diff": diff,
    }


def write_project_context(repo: Path, facts_payload: dict, rendered_views: dict[str, str] | None = None) -> Path:
    """Atomically writes project-facts.json and rendered markdown documents into .agents/project-context.

    Uses a temporary staging directory on the same filesystem, replaces rendered markdown views
    first, and replaces project-facts.json last as the authoritative commit point.
    Preserves project-notes.md and architecture-policy.json across refresh.
    """
    context_dir = repo / ".agents" / "project-context"
    context_dir.mkdir(parents=True, exist_ok=True)

    if rendered_views is None:
        rendered_views = render_project_context(facts_payload)

    stage_dir = context_dir / f".staging_{uuid.uuid4().hex}"
    stage_dir.mkdir(parents=True, exist_ok=True)
    replaced_views: list[tuple[Path, Path | None]] = []
    committed = False

    try:
        # 1. Write views to staging
        for name, content in rendered_views.items():
            stage_file = stage_dir / name
            stage_file.write_text(content, encoding="utf-8")

        # 2. Write the extraction-bound facts to staging. Never attach a later
        # repository fingerprint to facts extracted from an earlier state.
        if not facts_payload.get("source_fingerprint_sha256"):
            raise ValueError("project context payload is missing its extraction source fingerprint")
        facts_file_stage = stage_dir / "project-facts.json"
        facts_content = json.dumps(facts_payload, ensure_ascii=False, indent=2) + "\n"
        facts_file_stage.write_text(facts_content, encoding="utf-8")

        # 3. Validate staged files are present and non-empty
        required_views = ("architecture.md", "ui.md", "persistence.md", "conventions.md")
        for v in required_views:
            sf = stage_dir / v
            if not sf.is_file() or sf.stat().st_size == 0:
                raise IOError(f"Staging failed for view: {v}")
        if not facts_file_stage.is_file() or facts_file_stage.stat().st_size == 0:
            raise IOError("Staging failed for project-facts.json")

        # 4. Create initial project-notes.md before the commit sequence. This
        # ancillary file is never overwritten and cannot leave facts/views
        # split if its creation fails.
        notes_file = context_dir / "project-notes.md"
        if not notes_file.exists():
            notes_content = [
                "# Human-Authored Project Architectural Notes",
                "",
                "> This file is owned and maintained by the project engineering team.",
                "> When instructed by the developer, AI agents may append or update project notes and conventions here.",
                "",
                "## Domain Conventions & Context",
                "- Add specific team idioms, legacy constraints, or non-obvious architecture requirements here.",
                "",
            ]
            notes_file.write_text("\n".join(notes_content), encoding="utf-8")

        # 5. Atomically replace markdown views first. Keep same-filesystem
        # backups so any pre-commit failure restores the complete old snapshot.
        for name in rendered_views.keys():
            target = context_dir / name
            backup: Path | None = None
            if target.is_file():
                backup = stage_dir / f".backup_{name}"
                shutil.copy2(target, backup)
            os.replace(stage_dir / name, target)
            replaced_views.append((target, backup))

        # 6. Atomically replace project-facts.json LAST (the authoritative commit point)
        os.replace(facts_file_stage, context_dir / "project-facts.json")
        committed = True

    finally:
        if not committed:
            for target, backup in reversed(replaced_views):
                try:
                    if backup is not None and backup.is_file():
                        os.replace(backup, target)
                    elif target.exists():
                        target.unlink()
                except OSError:
                    # Preserve the original exception. Doctor's strict
                    # facts/view consistency check will surface restore faults.
                    pass
        if stage_dir.exists():
            shutil.rmtree(stage_dir, ignore_errors=True)

    return context_dir


class ContextSourceChangedDuringExtraction(RuntimeError):
    """Raised when a stable project snapshot cannot be extracted after one retry."""


def extract_consistent_project_context(
    repo: Path,
    *,
    max_attempts: int = 2,
    in_memory_graph: bool = True,
    include_advisory: bool = True,
) -> dict[str, Any]:
    """Extract facts from a stable source state, retrying once on concurrent edits."""
    root = repo.resolve()
    attempts = max(1, int(max_attempts))
    for _ in range(attempts):
        before = compute_source_fingerprint(root)
        payload = extract_project_facts(root, in_memory_graph=in_memory_graph, include_advisory=include_advisory)
        extracted_fingerprint = str(payload.get("source_fingerprint_sha256") or "")
        if before["source_fingerprint_sha256"] == extracted_fingerprint:
            payload["source_fingerprint_version"] = before["source_fingerprint_version"]
            payload["source_fingerprint_sha256"] = before["source_fingerprint_sha256"]
            payload["source_fingerprint"] = before["source_fingerprint"]
            advisory = payload.get("advisory_knowledge")
            if isinstance(advisory, dict):
                advisory["generated_from"] = {"source_fingerprint_sha256": before["source_fingerprint_sha256"]}
                body = dict(advisory)
                body.pop("knowledge_fingerprint_sha256", None)
                advisory["knowledge_fingerprint_sha256"] = _sha256_text(_canonical_json(body))
            return payload
    raise ContextSourceChangedDuringExtraction("CONTEXT_SOURCE_CHANGED_DURING_EXTRACTION")


def compute_context_fingerprint(repo: Path) -> str:
    """Computes a fast, lightweight structural fingerprint across build and config files."""
    repo = repo.resolve()
    items: list[tuple[str, int, int]] = []
    excluded = {".git", ".agents", ".gradle", "build"}

    def candidates():
        # Keep the explicit patterns: unlike **, */build.gradle* can cross a
        # first-level directory symlink. Preserve the existing input set/hash.
        for pattern in ("settings.gradle*", "build.gradle*", "gradle/libs.versions.toml"):
            yield from repo.glob(pattern)
        try:
            children = list(repo.iterdir())
        except OSError:
            children = []
        for child in children:
            if child.name not in excluded and child.is_dir():
                yield from child.glob("build.gradle*")
        # One traversal for both recursive patterns. Only ROOT exclusions are
        # pruned: app/build manifests and modules named buildLogic still count.
        for directory, dirs, files in os.walk(repo, followlinks=False):
            if Path(directory) == repo:
                dirs[:] = [name for name in dirs if name not in excluded]
            for name in files:
                if fnmatch.fnmatch(name, "build.gradle*") or fnmatch.fnmatch(name, "AndroidManifest.xml"):
                    yield Path(directory) / name

    seen: set[str] = set()
    for p in candidates():
        if not p.is_file():
            continue
        try:
            rel = p.resolve().relative_to(repo).as_posix()
        except ValueError:
            continue
        if rel.startswith((".git/", ".agents/", ".gradle/", "build/")) or rel in seen:
            continue
        seen.add(rel)
        try:
            st = p.stat()
            items.append((rel, st.st_size, getattr(st, "st_mtime_ns", int(st.st_mtime * 1e9))))
        except OSError:
            pass
    items.sort()
    import hashlib
    raw = ";".join(f"{rel}:{sz}:{mt}" for rel, sz, mt in items)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def compute_source_fingerprint(repo: Path) -> dict:
    """Computes a Git-aware, fast source fingerprint (version 2) without AST extraction."""
    root = repo.resolve()
    head_sha = "unknown"
    try:
        head_proc = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=str(root),
            capture_output=True,
            text=True, encoding="utf-8", errors="replace",
            check=False,
        )
        if head_proc.returncode == 0:
            head_sha = head_proc.stdout.strip()
    except (OSError, ValueError, subprocess.SubprocessError):
        pass

    config_fp = compute_context_fingerprint(root)

    dirty_items = []
    try:
        proc = subprocess.run(
            ["git", "-c", "core.quotepath=false", "status", "--porcelain=v1", "-uall"],
            cwd=str(root),
            capture_output=True,
            text=True, encoding="utf-8", errors="replace",
            check=False,
        )
        if proc.returncode == 0:
            for line in proc.stdout.splitlines():
                if len(line) > 3:
                    raw_status = line[:2]
                    raw_path = line[3:].strip()
                    if " -> " in raw_path:
                        parts = raw_path.split(" -> ")
                        old_path = parts[0].strip().strip('"').replace("\\", "/")
                        new_path = parts[1].strip().strip('"').replace("\\", "/")
                        fpath = new_path
                    else:
                        old_path = None
                        fpath = raw_path.strip('"').replace("\\", "/")

                    if fpath.startswith((".git/", ".agents/", ".gradle/", "build/")):
                        continue

                    if fpath.endswith((".gradle", ".gradle.kts", ".toml", ".xml", ".kt", ".java")):
                        clean_status = raw_status.strip()
                        is_deleted = "D" in raw_status or not (root / fpath).exists()
                        content_sha256 = None
                        if not is_deleted:
                            try:
                                content_sha256 = hashlib.sha256((root / fpath).read_bytes()).hexdigest()
                            except OSError:
                                content_sha256 = None

                        entry = {
                            "status": clean_status,
                            "path": fpath,
                            "content_sha256": content_sha256,
                        }
                        if old_path:
                            entry["old_path"] = old_path
                        dirty_items.append(entry)
    except (OSError, ValueError, subprocess.SubprocessError):
        pass
    dirty_items.sort(key=lambda x: x["path"])

    payload = {
        "version": 2,
        "head_sha": head_sha,
        "config_fingerprint": config_fp,
        "dirty_architecture_files": dirty_items,
    }
    canonical = _canonical_json(payload)
    return {
        "source_fingerprint_version": 2,
        "source_fingerprint": payload,
        "source_fingerprint_sha256": _sha256_text(canonical),
        "fingerprint_sha256": _sha256_text(canonical),
    }


def is_context_fresh(repo: Path) -> bool:
    """Cheap check to verify whether project-facts.json is still fresh without re-extracting."""
    facts_file = repo / ".agents" / "project-context" / "project-facts.json"
    if not facts_file.is_file():
        return False
    try:
        facts = json.loads(facts_file.read_text(encoding="utf-8"))
        stored_sfp = facts.get("source_fingerprint_sha256")
        if stored_sfp:
            live_sfp = compute_source_fingerprint(repo)
            return stored_sfp == live_sfp["source_fingerprint_sha256"]
        stored_fp = facts.get("source_fingerprint")
        if not stored_fp:
            return False
        curr_fp = compute_context_fingerprint(repo)
        return stored_fp == curr_fp
    except Exception:
        return False


_REPO_FILE_PATH_RE = re.compile(
    r"(?:(?<=`)|(?<=[\s\"'(]))(?<!://)"
    r"([A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)+\.(?:kt|java|swift|xml|gradle|kts|toml|json|md|sq|sqm|graphql|graphqls|proto))"
    r"(?:(?=`)|(?=[\s\"'),.:;]|$))"
)
_BACKTICK_MODULE_REF_RE = re.compile(r"`(:[A-Za-z0-9_-]+(?::[A-Za-z0-9_-]+)*)`")
_GRADLE_EXACT_TASKS = frozenset({
    "help", "tasks", "projects", "properties", "dependencies", "build", "clean", "check",
    "assemble", "bundle", "lint", "test", "connectedCheck", "connectedAndroidTest", "allTests",
    "detekt", "ktlintCheck", "ktlintFormat", "spotlessCheck", "spotlessApply",
})
_GRADLE_TASK_PREFIXES = (
    "assemble", "bundle", "compile", "test", "connected", "lint", "check", "publish",
    "install", "uninstall", "package", "merge", "process", "generate", "ksp", "kapt",
    "link", "pod", "sync", "embed", "sign", "archive", "verify", "jacoco", "kover", "ios",
)


def _is_existing_or_non_repo_path(root: Path, norm_ref: str, known_modules: set[str]) -> bool:
    """Return True if norm_ref exists in the repo, exists under a known module's src/, or is a non-repo URL/artifact path."""
    if (
        norm_ref.startswith((".agents/", "build/", ".gradle/"))
        or "..." in norm_ref
        or "<" in norm_ref
        or ">" in norm_ref
    ):
        return True
    first_seg = norm_ref.split("/", 1)[0]
    if "." in first_seg and not first_seg.startswith(".") and not (root / first_seg).exists():
        # Domain-qualified URL path such as github.com/org/repo/blob/main/README.md
        return True
    if (root / norm_ref).exists():
        return True
    if norm_ref.startswith("src/"):
        candidate_mods = {m.lstrip(":").replace(":", "/") for m in known_modules} | {"app", "shared", "composeApp"}
        for mod_rel in candidate_mods:
            if mod_rel and (root / mod_rel / norm_ref).exists():
                return True
    return False


def _is_gradle_task_ref(mod_ref: str, known_modules: set[str], root: Path) -> bool:
    """Return True when a colon-prefixed reference like `:app:assembleDebug` is a Gradle task rather than a module."""
    parts = [p for p in mod_ref.split(":") if p]
    if not parts:
        return False
    last = parts[-1]
    is_task_name = (
        last in _GRADLE_EXACT_TASKS
        or (last.startswith(_GRADLE_TASK_PREFIXES) and any(ch.isupper() for ch in last))
    )
    if len(parts) == 1:
        return is_task_name
    parent_mod = ":" + ":".join(parts[:-1])
    parent_dir = "/".join(parts[:-1])
    parent_exists = parent_mod in known_modules or (root / parent_dir).is_dir()
    if not parent_exists:
        return False
    return is_task_name or any(ch.isupper() for ch in last)


def _suggest_healed_context_path(repo: Path, missing_rel: str, g_engine: Any) -> str | None:
    """Attempt to locate a moved/renamed file using GraphEngine or filename scan."""
    stem = Path(missing_rel).stem
    filename = Path(missing_rel).name
    if g_engine is not None and stem and len(stem) >= 3:
        try:
            res = g_engine.find_symbol(stem, limit=3)
            for match in res.get("matches") or []:
                cand = str(match.get("file_path") or "").replace("\\", "/").strip("/")
                if cand and cand != missing_rel and (repo / cand).is_file():
                    return cand
        except (OSError, ValueError, KeyError, TypeError):
            return None
    try:
        for cand_path in repo_glob(repo, f"**/{filename}"):
            if cand_path.is_file() and not _skip_path(cand_path, repo):
                rel = _rel_path(cand_path, repo)
                if rel and rel != missing_rel:
                    return rel
    except (OSError, ValueError):
        return None
    return None


def check_living_context_drift(repo: Path) -> dict[str, Any]:
    """Audit project-notes.md, developer-instructions.json, and project-facts.json for code-to-doc drift."""
    root = repo.resolve()
    context_dir = root / ".agents" / "project-context"
    facts_status = project_context_status(root)
    facts_fresh = facts_status.get("status") == "CURRENT"

    known_modules: set[str] = set()
    try:
        from wizard.discovery import discover_android_modules
        for m in discover_android_modules(root):
            m_clean = str(m or "").strip()
            if m_clean:
                known_modules.add(m_clean if m_clean.startswith(":") else f":{m_clean}")
    except (ImportError, OSError, ValueError):
        known_modules = set()
    facts_file = context_dir / "project-facts.json"
    if facts_file.is_file():
        try:
            f_data = json.loads(facts_file.read_text(encoding="utf-8"))
            for m in (f_data.get("facts") or f_data).get("modules") or []:
                m_clean = str(m or "").strip()
                if m_clean:
                    known_modules.add(m_clean if m_clean.startswith(":") else f":{m_clean}")
        except (OSError, ValueError, KeyError, TypeError):
            pass

    g_engine = None
    try:
        from _graph_core import GraphEngine
        eng = GraphEngine(root)
        if eng.ensure_loaded():
            g_engine = eng
    except (ImportError, OSError, ValueError):
        g_engine = None

    stale_instructions: list[dict[str, Any]] = []
    inst_file = context_dir / "developer-instructions.json"
    if inst_file.is_file():
        try:
            inst_data = json.loads(inst_file.read_text(encoding="utf-8-sig"))
            for inst in inst_data.get("instructions") or []:
                if not isinstance(inst, dict) or inst.get("status", "ACTIVE") != "ACTIVE":
                    continue
                inst_id = str(inst.get("id") or "unknown")
                raw_scope = inst.get("scope")
                if isinstance(raw_scope, dict):
                    s_kind = str(raw_scope.get("kind") or "GLOBAL").upper()
                    s_val = str(raw_scope.get("value") or "").strip()
                elif isinstance(raw_scope, str) and ":" in raw_scope:
                    prefix, _, rest = raw_scope.partition(":")
                    s_kind = prefix.strip().upper()
                    s_val = rest.strip()
                else:
                    s_kind = "GLOBAL"
                    s_val = ""

                if s_kind == "PATH" and s_val not in ("", "*"):
                    norm_p = s_val.replace("\\", "/").strip("/")
                    if not _is_existing_or_non_repo_path(root, norm_p, known_modules):
                        healed = _suggest_healed_context_path(root, norm_p, g_engine)
                        stale_instructions.append({
                            "id": inst_id,
                            "kind": "STALE_INSTRUCTION_SCOPE_PATH",
                            "reference": norm_p,
                            "suggested_replacement": healed,
                            "remediation": (
                                f'python .agents/harness.py context instruct --remove {inst_id} '
                                '--source developer_terminal --proof-reference "prune stale path"'
                            ),
                        })
                elif s_kind == "MODULE" and s_val not in ("", "*") and known_modules:
                    norm_m = s_val if s_val.startswith(":") else f":{s_val}"
                    mod_dir = norm_m.lstrip(":").replace(":", "/")
                    if norm_m not in known_modules and not (root / mod_dir).is_dir():
                        stale_instructions.append({
                            "id": inst_id,
                            "kind": "STALE_INSTRUCTION_SCOPE_MODULE",
                            "reference": norm_m,
                            "suggested_replacement": None,
                            "remediation": (
                                f'python .agents/harness.py context instruct --remove {inst_id} '
                                '--source developer_terminal --proof-reference "prune stale module"'
                            ),
                        })

                text = str(inst.get("text") or "")
                seen_refs: set[str] = set()
                for ref_path in _REPO_FILE_PATH_RE.findall(text):
                    norm_ref = ref_path.replace("\\", "/").strip("/")
                    if norm_ref in seen_refs or _is_existing_or_non_repo_path(root, norm_ref, known_modules):
                        continue
                    seen_refs.add(norm_ref)
                    healed = _suggest_healed_context_path(root, norm_ref, g_engine)
                    stale_instructions.append({
                        "id": inst_id,
                        "kind": "STALE_INSTRUCTION_FILE_REF",
                        "reference": norm_ref,
                        "suggested_replacement": healed,
                        "remediation": (
                            f'python .agents/harness.py context instruct --supersedes {inst_id} '
                            '--source developer_terminal --proof-reference "update moved file path" "<updated instruction>"'
                        ),
                    })
        except (OSError, ValueError, KeyError, TypeError):
            stale_instructions = []

    stale_notes: list[dict[str, Any]] = []
    notes_file = context_dir / "project-notes.md"
    if notes_file.is_file():
        try:
            notes_text = notes_file.read_text(encoding="utf-8", errors="replace")
            seen_note_refs: set[tuple[str, str]] = set()
            for raw_line in notes_text.splitlines():
                stripped = raw_line.strip()
                if not stripped or stripped.startswith("#") or stripped.startswith(">"):
                    continue
                for ref_path in _REPO_FILE_PATH_RE.findall(stripped):
                    norm_ref = ref_path.replace("\\", "/").strip("/")
                    if _is_existing_or_non_repo_path(root, norm_ref, known_modules):
                        continue
                    key = ("FILE", norm_ref)
                    if key in seen_note_refs:
                        continue
                    seen_note_refs.add(key)
                    healed = _suggest_healed_context_path(root, norm_ref, g_engine)
                    clean_bullet = stripped.lstrip("-* ").strip()
                    stale_notes.append({
                        "kind": "STALE_NOTE_FILE_REF",
                        "reference": norm_ref,
                        "line": stripped,
                        "suggested_replacement": healed,
                        "remediation": (
                            f'python .agents/harness.py context note --replace "{clean_bullet}" '
                            f'"{clean_bullet.replace(norm_ref, healed)}"'
                            if healed
                            else f'python .agents/harness.py context note --remove "{clean_bullet}"'
                        ),
                    })
                if known_modules:
                    for mod_ref in _BACKTICK_MODULE_REF_RE.findall(stripped):
                        if _is_gradle_task_ref(mod_ref, known_modules, root):
                            continue
                        key = ("MODULE", mod_ref)
                        if key in seen_note_refs:
                            continue
                        seen_note_refs.add(key)
                        mod_dir = mod_ref.lstrip(":").replace(":", "/")
                        if mod_ref not in known_modules and not (root / mod_dir).is_dir():
                            clean_bullet = stripped.lstrip("-* ").strip()
                            stale_notes.append({
                                "kind": "STALE_NOTE_MODULE_REF",
                                "reference": mod_ref,
                                "line": stripped,
                                "suggested_replacement": None,
                                "remediation": f'python .agents/harness.py context note --remove "{clean_bullet}"',
                            })
        except (OSError, ValueError):
            stale_notes = []

    remediation: list[str] = []
    if not facts_fresh and facts_status.get("status") != "MISSING":
        remediation.append("python .agents/harness.py context refresh")
    for item in stale_instructions + stale_notes:
        rem = item.get("remediation")
        if rem and rem not in remediation:
            remediation.append(rem)

    has_living_drift = bool(stale_instructions or stale_notes or (not facts_fresh and facts_status.get("status") != "MISSING"))
    return {
        "status": "DRIFT_DETECTED" if has_living_drift else "CLEAN",
        "facts_status": facts_status.get("status", "MISSING"),
        "facts_fresh": facts_fresh,
        "stale_instructions_count": len(stale_instructions),
        "stale_notes_count": len(stale_notes),
        "stale_instructions": stale_instructions,
        "stale_notes": stale_notes,
        "remediation": remediation,
    }

