"""Deterministic check for components a task newly exports without a permission.

A receiver, service or provider with android:exported="true" and no permission can be
invoked by any app on the device. A task that adds one, or turns an existing one into
one, fails preflight until it gets a permission, stops being exported, or the developer
accepts the public exposure from their own terminal:

    python .agents/scripts/exported_component_guard.py --accept <android:name> \
        --source developer_terminal --proof-reference "<why it must be public>"

The acceptance is stored with the active task. tools:ignore="ExportedReceiver" (and the
service/provider ids) only silences Android Lint; it is not a waiver, because the agent
could add it to the diff on its own (certification N7). The safety hook denies the
acceptance command to agents.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path

ANDROID = "{http://schemas.android.com/apk/res/android}"
COMPONENT_TAGS = ("receiver", "service", "provider")
PERMISSION_ATTRS = ("permission", "readPermission", "writePermission")
ACCEPTANCE_FILE = "exported-components-accepted.json"


def partially_protected_providers(text: str) -> list[str]:
    """Return exported `<provider>` names that guard only one direction (`readPermission` XOR `writePermission`)."""
    try:
        root = ET.fromstring(text)
    except ET.ParseError:
        return []
    partial: list[str] = []
    for element in root.iter("provider"):
        name = element.get(f"{ANDROID}name") or ""
        raw_exported = (element.get(f"{ANDROID}exported") or "").strip().lower()
        has_intent_filter = element.find("intent-filter") is not None
        exported = (raw_exported == "true") or (raw_exported == "" and has_intent_filter)
        if not exported:
            continue
        full_perm = bool((element.get(f"{ANDROID}permission") or "").strip())
        read_perm = bool((element.get(f"{ANDROID}readPermission") or "").strip())
        write_perm = bool((element.get(f"{ANDROID}writePermission") or "").strip())
        if not full_perm and (read_perm != write_perm):
            missing_attr = "android:writePermission" if read_perm else "android:readPermission"
            partial.append(f"{name} (missing {missing_attr})")
    return partial


def open_components(text: str) -> dict[tuple[str, str], bool]:
    """(tag, name) -> True when the component is exported (explicitly or implicitly via intent-filter) without any non-blank permission."""
    try:
        root = ET.fromstring(text)
    except ET.ParseError:
        return {}
    result: dict[tuple[str, str], bool] = {}
    for tag in COMPONENT_TAGS:
        for element in root.iter(tag):
            name = element.get(f"{ANDROID}name") or ""
            raw_exported = (element.get(f"{ANDROID}exported") or "").strip().lower()
            has_intent_filter = element.find("intent-filter") is not None
            exported = (raw_exported == "true") or (raw_exported == "" and has_intent_filter)
            if tag == "provider":
                permitted = any(bool((element.get(f"{ANDROID}{attr}") or "").strip()) for attr in PERMISSION_ATTRS)
            else:
                permitted = bool((element.get(f"{ANDROID}permission") or "").strip())
            result[(tag, name)] = exported and not permitted
    return result


def _head_text(repo: Path, rel: str) -> str:
    proc = subprocess.run(["git", "show", f"HEAD:{rel}"], cwd=str(repo), capture_output=True, text=True, encoding="utf-8", errors="replace", check=False)
    return proc.stdout if proc.returncode == 0 else ""


def _staged_text(repo: Path, rel: str) -> str | None:
    proc = subprocess.run(["git", "show", f":{rel}"], cwd=str(repo), capture_output=True, text=True, encoding="utf-8", errors="replace", check=False)
    return proc.stdout if proc.returncode == 0 else None


def newly_open_components(repo: Path, paths: list[str], accepted: set[str] | None = None, *, staged: bool = False) -> list[str]:
    findings: list[str] = []
    for rel in sorted(p for p in paths if p.endswith("AndroidManifest.xml")):
        path = repo / rel
        if staged:
            now_text = _staged_text(repo, rel)
            if now_text is None:
                if not path.is_file():
                    continue
                now_text = path.read_text(encoding="utf-8", errors="replace")
        else:
            if not path.is_file():
                continue
            now_text = path.read_text(encoding="utf-8", errors="replace")
        now = open_components(now_text)
        before = open_components(_head_text(repo, rel))
        for (tag, name), is_open in sorted(now.items()):
            if is_open and not before.get((tag, name)) and name not in (accepted or set()):
                findings.append(f"{rel}: <{tag} android:name=\"{name}\">")
    return findings


def accepted_names(task_directory: Path) -> set[str]:
    path = task_directory / ACCEPTANCE_FILE
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return set()
    return {
        str(item.get("name"))
        for item in data.get("accepted") or []
        if isinstance(item, dict) and item.get("source") == "developer_terminal" and item.get("name")
    }


def record_acceptance(task_directory: Path, names: list[str], *, source: str, proof_reference: str) -> None:
    if source != "developer_terminal":
        raise ValueError("public exposure of an exported component is accepted only with --source developer_terminal")
    if not proof_reference.strip():
        raise ValueError("--proof-reference must say why the component must be public")
    path = task_directory / ACCEPTANCE_FILE
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {"schema_version": 1, "accepted": []}
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    proof_sha = hashlib.sha256(proof_reference.encode("utf-8")).hexdigest()
    for name in names:
        data["accepted"].append({"name": name, "source": source, "proof_reference_sha256": proof_sha, "accepted_at": now})
    task_directory.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def _active_task_directory(repo: Path) -> Path:
    return Path(repo).resolve() / ".agents" / "project-context"


def _foreground_service_issues(now_text: str, before_text: str) -> list[str]:
    """Detect Android 14+ foreground-service manifest errors newly introduced in the diff."""
    try:
        now_root = ET.fromstring(now_text)
    except ET.ParseError:
        return []
    try:
        before_root = ET.fromstring(before_text) if before_text.strip() else None
    except ET.ParseError:
        before_root = None

    def _uses_permissions(root: ET.Element | None) -> set[str]:
        if root is None:
            return set()
        return {
            (el.get(f"{ANDROID}name") or "").strip()
            for el in root.iter("uses-permission")
            if (el.get(f"{ANDROID}name") or "").strip()
        }

    def _blank_fgs_services(root: ET.Element | None) -> set[str]:
        if root is None:
            return set()
        bad: set[str] = set()
        for el in root.iter("service"):
            fgs_attr = el.get(f"{ANDROID}foregroundServiceType")
            if fgs_attr is not None and not fgs_attr.strip():
                bad.add((el.get(f"{ANDROID}name") or "<unnamed-service>").strip())
        return bad

    issues: list[str] = []
    now_perms = _uses_permissions(now_root)
    before_perms = _uses_permissions(before_root)
    has_base_fgs_now = "android.permission.FOREGROUND_SERVICE" in now_perms
    has_base_fgs_before = "android.permission.FOREGROUND_SERVICE" in before_perms
    has_typed_fgs_now = any(p.startswith("android.permission.FOREGROUND_SERVICE_") for p in now_perms)
    if has_base_fgs_now and not has_base_fgs_before and not has_typed_fgs_now:
        issues.append(
            "FOREGROUND_SERVICE_TYPE_PERMISSION_MISSING: newly added android.permission.FOREGROUND_SERVICE "
            "without a specific android.permission.FOREGROUND_SERVICE_<TYPE> permission (crashes with SecurityException on Android 14+ API 34+)"
        )
    newly_blank = sorted(_blank_fgs_services(now_root) - _blank_fgs_services(before_root))
    for svc_name in newly_blank:
        issues.append(
            f"BLANK_FOREGROUND_SERVICE_TYPE: <service android:name=\"{svc_name}\"> declares empty android:foregroundServiceType"
        )
    return issues


def _android16_orientation_lock_advisories(now_text: str, before_text: str) -> list[str]:
    """Return non-blocking advisories for newly added orientation/resizeable locks ignored on Android 16 large screens."""
    try:
        now_root = ET.fromstring(now_text)
    except ET.ParseError:
        return []
    try:
        before_root = ET.fromstring(before_text) if before_text.strip() else None
    except ET.ParseError:
        before_root = None

    def _locked_activities(root: ET.Element | None) -> dict[str, str]:
        if root is None:
            return {}
        locked: dict[str, str] = {}
        for el in root.iter("activity"):
            name = (el.get(f"{ANDROID}name") or "").strip()
            if not name:
                continue
            orient = (el.get(f"{ANDROID}screenOrientation") or "").strip().lower()
            resizeable = (el.get(f"{ANDROID}resizeableActivity") or "").strip().lower()
            reasons = []
            if orient and orient not in ("unspecified", "fulluser", "fullsensor", "user"):
                reasons.append(f"screenOrientation={orient}")
            if resizeable == "false":
                reasons.append("resizeableActivity=false")
            if reasons:
                locked[name] = ", ".join(reasons)
        return locked

    now_locked = _locked_activities(now_root)
    before_locked = _locked_activities(before_root)
    return [
        f"<activity {name} ({detail})>"
        for name, detail in sorted(now_locked.items())
        if before_locked.get(name) != detail
    ]


def check(repo: Path, paths: list[str], accepted: set[str] | None = None, *, staged: bool = False) -> tuple[bool, str]:
    if accepted is None:
        directory = _active_task_directory(repo)
        accepted = accepted_names(directory) if directory else set()
    findings = newly_open_components(repo, paths, accepted, staged=staged)
    fgs_findings: list[str] = []
    advisories: list[str] = []
    for rel in sorted(p for p in paths if p.endswith("AndroidManifest.xml")):
        mf = repo / rel
        if staged:
            staged_body = _staged_text(repo, rel)
            if staged_body is None:
                if not mf.is_file():
                    continue
                now_text = mf.read_text(encoding="utf-8", errors="replace")
            else:
                now_text = staged_body
        else:
            if not mf.is_file():
                continue
            now_text = mf.read_text(encoding="utf-8", errors="replace")
        before_text = _head_text(repo, rel)
        for item in _foreground_service_issues(now_text, before_text):
            fgs_findings.append(f"{rel}: {item}")
        for item in partially_protected_providers(now_text):
            advisories.append(f"{rel}: <provider {item}>")
        for item in _android16_orientation_lock_advisories(now_text, before_text):
            advisories.append(
                f"{rel}: {item} (Android 16 API 36 ignores orientation/resizability locks on large screens >=600dp; ensure adaptive layout)"
            )
    if fgs_findings and not findings:
        return False, "; ".join(fgs_findings)
    if not findings:
        if advisories:
            return True, (
                "no newly exported component without a permission "
                "(ADVISORY — " + "; ".join(advisories) + ")"
            )
        return True, "no newly exported component without a permission"
    receiver_note = ""
    if any("<receiver " in item for item in findings):
        # Short certification O51: nobody mentioned that a manifest receiver does not get implicit broadcasts.
        receiver_note = (
            " Note for receivers: since Android 8 a receiver declared in the manifest does not get implicit broadcasts; "
            "other apps must target the package (Intent.setPackage or an explicit component), so tell the developer "
            "and put it in the phone checks."
        )
    extra_fgs = ("; " + "; ".join(fgs_findings)) if fgs_findings else ""
    return False, (
        "EXPORTED_COMPONENT_WITHOUT_PERMISSION: " + "; ".join(findings) + extra_fgs
        + ". Any app can invoke these. Add android:permission (a signature-level permission for internal callers) "
        "or set android:exported=\"false\". If public access is intended, that is the developer's decision: stop and ask "
        "the developer to run, in their own terminal, `python .agents/scripts/exported_component_guard.py --accept "
        "<android:name> --source developer_terminal --proof-reference \"<why it must be public>\"`, leaving the reason "
        "for the developer to write. The agent must not run it, and tools:ignore does not waive this check."
        + receiver_note
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Developer acceptance of a publicly exported component")
    parser.add_argument("--repo", default=".")
    parser.add_argument("--accept", action="append", required=True, help="android:name of the component, e.g. .RefreshReceiver")
    parser.add_argument("--source", required=True)
    parser.add_argument("--proof-reference", required=True)
    args = parser.parse_args(argv)
    repo = Path(args.repo).resolve()
    directory = _active_task_directory(repo)
    if directory is None:
        print("[FAIL] no active task to record the acceptance for", file=sys.stderr)
        return 1
    try:
        record_acceptance(directory, args.accept, source=args.source, proof_reference=args.proof_reference)
    except ValueError as exc:
        print(f"[FAIL] {exc}", file=sys.stderr)
        return 1
    print(f"[OK] Public exposure accepted by the developer for: {', '.join(args.accept)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
