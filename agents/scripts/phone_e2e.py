"""Live, agent-driven stateless phone E2E session over ADB.

Drives interactive flows directly against the connected Android device:
observe hierarchy/screenshot (with zero-token A11Y audit), switch/restore
device QA profiles safely, act (tap/type/key/swipe/restart), log structured
issues, record scenarios, and run logcat/LeakCanary checks on finish.
Zero task-state or plan-gate coupling.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _vnext_common import ValidationError, atomic_write_json, read_json, state_root, utc_now, validate_id  # noqa: E402

STATUSES = ("PASS", "FAIL", "BLOCKED", "SKIPPED")
KEYS = {"BACK": "4", "ENTER": "66", "DEL": "67", "TAB": "61", "HOME": "3", "ESCAPE": "111", "APP_SWITCH": "187"}
SAFE_TEXT = re.compile(r"[A-Za-z0-9 @._+\-]{1,256}")
ISSUE_SEVERITIES = ("BLOCKER", "MAJOR", "MINOR")
ISSUE_CATEGORIES = ("CRASH", "RTL", "LAYOUT", "A11Y", "FLOW", "LOGIC", "PERF", "UX", "GOAL")
PROFILE_THEMES = ("light", "dark", "auto")
PROFILE_HIGH_CONTRAST = ("on", "off")
LOCALE_TAG_RE = re.compile(r"^[A-Za-z]{2,3}(?:-[A-Za-z0-9]{2,8})*$")
PACKAGE_NAME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_]*(?:\.[A-Za-z][A-Za-z0-9_]*)+$")
ISO_TIMESTAMP_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?(?:Z|[+-]\d{2}:\d{2})$")
MAX_NODES = 250
MAX_SCENARIOS = 40
MAX_A11Y_WARNINGS = 25
MIN_TOUCH_TARGET_DP = 48.0
_LEAF_INTERACTIVE_CLASSES = frozenset({
    "ImageButton",
    "ImageView",
    "EditText",
    "Switch",
    "CheckBox",
    "RadioButton",
    "Button",
    "ToggleButton",
})
DEVICE_HUB_PILL = "[Android Device Hub](sidecar://android-cli-plugin/device-hub/)"


def _ensure_utf8_streams() -> None:
    os.environ.setdefault("PYTHONIOENCODING", "utf-8")
    for stream in (sys.stdout, sys.stderr):
        reconf = getattr(stream, "reconfigure", None)
        if callable(reconf):
            try:
                reconf(encoding="utf-8", errors="replace")
            except (OSError, ValueError):
                pass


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
        out = self.call(["shell", "wm", "size"], 10)
        lines = [ln.strip() for ln in out.splitlines() if ln.strip()]
        for ln in reversed(lines):
            if "override size" in ln.lower():
                match = re.search(r"(\d+)\s*x\s*(\d+)", ln)
                if match:
                    return int(match.group(1)), int(match.group(2))
        for ln in reversed(lines):
            match = re.search(r"(\d+)\s*x\s*(\d+)", ln)
            if match:
                return int(match.group(1)), int(match.group(2))
        return (1080, 2340)

    def density_dpi(self) -> int:
        out = self.call(["shell", "wm", "density"], 10)
        override = re.search(r"Override density:\s*(\d+)", out, re.IGNORECASE)
        if override:
            return max(120, int(override.group(1)))
        physical = re.search(r"Physical density:\s*(\d+)", out, re.IGNORECASE)
        if physical:
            return max(120, int(physical.group(1)))
        nums = re.findall(r"\b(\d{2,4})\b", out)
        return max(120, int(nums[-1])) if nums else 420

    def api_level(self) -> int:
        try:
            raw = self.call(["shell", "getprop", "ro.build.version.sdk"], 8).strip()
            return int(raw) if raw.isdigit() else 0
        except ValidationError:
            return 0

    def device_model(self) -> str:
        try:
            mfg = self.call(["shell", "getprop", "ro.product.manufacturer"], 8).strip()
            model = self.call(["shell", "getprop", "ro.product.model"], 8).strip()
        except ValidationError:
            return ""
        if mfg and model:
            if model.lower().startswith(mfg.lower()):
                return model
            return f"{mfg} {model}"
        return model or mfg

    def device_timestamp(self) -> str:
        try:
            raw = self.call(["shell", "date", "+%m-%d %H:%M:%S.000"], 8).strip()
            if re.fullmatch(r"\d{2}-\d{2} \d{2}:\d{2}:\d{2}\.\d{3}", raw):
                return raw
        except ValidationError:
            pass
        return ""

    def adb_keyboard_state(self) -> str:
        """Return 'enabled', 'installed_disabled', or 'missing' for ADBKeyboard IME."""
        try:
            enabled = self.call(["shell", "ime", "list", "-s"], 10)
            if "adbkeyboard" in enabled.lower():
                return "enabled"
            all_imes = self.call(["shell", "ime", "list", "-a"], 10)
            if "adbkeyboard" in all_imes.lower():
                return "installed_disabled"
        except ValidationError:
            pass
        return "missing"

    def has_adb_keyboard(self) -> bool:
        return self.adb_keyboard_state() == "enabled"

    def is_flag_secure(self) -> bool:
        """Detect FLAG_SECURE on focused/active window when UI hierarchy is shielded."""
        try:
            out = self.call(["shell", "dumpsys", "window", "windows"], 10)
        except ValidationError:
            return False
        pkg = str(getattr(self, "package", "") or "")
        for block in out.split("Window #"):
            if (pkg and pkg in block) or "mCurrentFocus" in block or "isFocused=true" in block:
                if "FLAG_SECURE" in block or "isSecure=true" in block:
                    return True
        return "FLAG_SECURE" in out and (not pkg or pkg in out)

    def get_device_profile(self, api_level: int | None = None) -> dict[str, str]:
        api = api_level if api_level is not None else self.api_level()
        if api >= 33:
            cmd = ["shell", "cmd", "locale", "get-app-locales", self.package]
            if self.user != "0":
                cmd.extend(["--user", self.user])
            try:
                loc_out = self.call(cmd, 10)
                match = re.search(r"\[([^\]]*)\]", loc_out)
                raw_loc = match.group(1).strip() if match else ""
                locale = raw_loc.split(",")[0].strip() if raw_loc else "default"
                if not locale or locale.lower() == "empty":
                    locale = "default"
            except ValidationError:
                locale = "default"
        else:
            locale = "UNSUPPORTED_API_LEVEL"

        theme = "auto"
        try:
            night_out = self.call(["shell", "cmd", "uimode", "night"], 10)
            m_night = re.search(r"\b(yes|no|auto)\b", night_out, re.IGNORECASE)
            if m_night:
                token = m_night.group(1).lower()
                theme = {"yes": "dark", "no": "light", "auto": "auto"}[token]
        except ValidationError:
            pass

        font_scale = "null"
        try:
            fs_out = self.call(["shell", "settings", "get", "system", "font_scale"], 10).strip()
            if fs_out and fs_out.lower() != "null":
                font_scale = fs_out
        except ValidationError:
            pass

        high_contrast = "null"
        try:
            hc_out = self.call(["shell", "settings", "get", "secure", "high_text_contrast_enabled"], 10).strip()
            if hc_out == "1":
                high_contrast = "on"
            elif hc_out == "0":
                high_contrast = "off"
        except ValidationError:
            pass

        return {
            "locale": locale,
            "theme": theme,
            "font_scale": font_scale,
            "high_contrast": high_contrast,
        }


def _flatten(nodes) -> list:
    flat = []

    def walk(items):
        for node in items:
            flat.append(node)
            walk(node.children)
    walk(nodes)
    return flat


def _meaningful(nodes, limit: int = MAX_NODES) -> list[dict]:
    limit = max(1, min(500, int(limit or MAX_NODES)))
    interactive: list[dict] = []
    labeled: list[dict] = []
    structural: list[dict] = []
    for n in _flatten(nodes):
        if n.width <= 0 or n.height <= 0:
            continue
        if not (n.text or n.content_desc or n.resource_id or n.clickable):
            continue
        entry = {
            "id": n.resource_id,
            "text": n.text[:80],
            "desc": n.content_desc[:80],
            "class": n.class_name.rsplit(".", 1)[-1],
            "clickable": n.clickable,
            "enabled": n.enabled,
            "bounds": list(n.bounds),
        }
        if n.clickable or getattr(n, "focusable", False):
            interactive.append(entry)
        elif n.text or n.content_desc:
            labeled.append(entry)
        else:
            structural.append(entry)
    return (interactive + labeled + structural)[:limit]


def _has_accessible_label(node) -> bool:
    if getattr(node, "text", "") or getattr(node, "content_desc", ""):
        return True
    for child in getattr(node, "children", ()) or ():
        if _has_accessible_label(child):
            return True
    return False


def _is_system_chrome(node, density_dpi: int, screen_h: int) -> bool:
    pkg = str(getattr(node, "package", "") or "")
    rid = str(getattr(node, "resource_id", "") or "")
    if pkg in {"com.android.systemui", "android"}:
        return True
    if rid.startswith(("android:id/statusBarBackground", "android:id/navigationBarBackground", "com.android.systemui:")):
        return True
    _, y1, _, y2 = node.bounds
    status_bar_px = int(28 * density_dpi / 160.0)
    nav_bar_px = int(24 * density_dpi / 160.0)
    h_dp = ((y2 - y1) * 160.0 / density_dpi) if y2 >= y1 else 0.0
    if 0 <= y1 and 0 < y2 <= status_bar_px:
        return True
    if screen_h > 0 and y1 >= screen_h - nav_bar_px and y1 < screen_h and h_dp < 24.0:
        return True
    return False


_ARABIC_CHAR_RE = re.compile(r"[\u0600-\u06FF]")
_IGNORED_LATIN_TOKENS = frozenset({
    "kg", "kcal", "ml", "cm", "mm", "km", "lbs", "bmi", "bmr", "bpm",
    "pdf", "am", "pm", "ok", "id", "ai", "qa", "gps", "usd", "sar",
    "egp", "aed", "rtl", "ltr", "api", "app", "http", "https", "www", "com",
    "google", "apple", "visa", "mastercard", "stripe", "paypal",
    "whatsapp", "youtube", "android", "ios",
})


def _extra_ignored_brand_tokens() -> set[str]:
    try:
        from _product import PRODUCT_NAME
        return {w.lower() for w in re.findall(r"[A-Za-z]{3,}", str(PRODUCT_NAME or ""))}
    except ImportError:
        return set()


def _is_untranslated_arabic_text(raw: str, extra_ignored: set[str] | None = None) -> bool:
    text = str(raw or "").strip()
    if not text or _ARABIC_CHAR_RE.search(text):
        return False
    # Strip URLs, emails, and version numbers (e.g., v2.0.1)
    cleaned = re.sub(r"https?://\S+|\S+@\S+|\bv?\d+(?:\.\d+)+\b", " ", text)
    for word in re.findall(r"\b[A-Za-z]{3,}\b", cleaned):
        low_w = word.lower()
        if low_w in _IGNORED_LATIN_TOKENS or (extra_ignored and low_w in extra_ignored):
            continue
        if word.isupper() and len(word) <= 4:
            continue
        return True
    return False


def audit_a11y_nodes(
    nodes: list,
    *,
    density_dpi: int,
    screen_size: tuple[int, int],
    app_package: str = "",
    active_locale: str = "",
) -> tuple[list[dict], int]:
    """Deterministically inspect parsed UI nodes for touch target, label, overlap, RTL, and bounds anomalies."""
    del app_package
    dpi = max(120, int(density_dpi or 420))
    screen_w = int(screen_size[0] or 1080)
    screen_h = int(screen_size[1] or 2340)
    check_ar = str(active_locale or "").lower().startswith("ar")
    extra_ignored = _extra_ignored_brand_tokens() if check_ar else None
    warnings: list[dict] = []
    seen: set[tuple] = set()
    leaf_text_nodes: list = []
    app_meaningful_count = 0

    def _emit(code: str, node, detail: str, extra: dict | None = None) -> None:
        rid = str(getattr(node, "resource_id", "") or "") if node is not None else ""
        text = str(getattr(node, "text", "") or "")[:40] if node is not None else ""
        desc = str(getattr(node, "content_desc", "") or "")[:40] if node is not None else ""
        bounds = list(node.bounds) if node is not None else [0, 0, 0, 0]
        sig = (code, rid, text[:30], desc[:30], tuple(bounds))
        if sig in seen:
            return
        seen.add(sig)
        entry = {
            "code": code,
            "detail": detail,
            "id": rid,
            "text": text,
            "desc": desc,
            "class": str(getattr(node, "class_name", "") or "").rsplit(".", 1)[-1] if node is not None else "",
            "bounds": bounds,
        }
        if extra:
            entry.update(extra)
        warnings.append(entry)

    for node in _flatten(nodes):
        if _is_system_chrome(node, dpi, screen_h):
            continue
        x1, y1, x2, y2 = node.bounds
        cls_short = str(getattr(node, "class_name", "") or "").rsplit(".", 1)[-1]
        if node.width > 0 and node.height > 0 and (node.text or node.content_desc or node.resource_id or node.clickable):
            app_meaningful_count += 1

        if x1 < 0 or y1 < 0 or x2 < x1 or y2 < y1:
            _emit("BOUNDS_ANOMALY", node, "negative_or_inverted_bounds")
        elif (node.width == 0 or node.height == 0) and (node.text or node.content_desc or node.clickable or node.resource_id):
            _emit("BOUNDS_ANOMALY", node, "zero_area")
        elif x2 > screen_w or y2 > screen_h:
            _emit("BOUNDS_ANOMALY", node, "out_of_screen_bounds", {"screen_size": [screen_w, screen_h]})

        is_touch_target = bool(node.clickable or (node.focusable and not node.scrollable))
        if is_touch_target and node.width > 0 and node.height > 0:
            w_dp = round(node.width * 160.0 / dpi, 1)
            h_dp = round(node.height * 160.0 / dpi, 1)
            if w_dp < MIN_TOUCH_TARGET_DP or h_dp < MIN_TOUCH_TARGET_DP:
                _emit(
                    "SMALL_TOUCH_TARGET",
                    node,
                    f"{w_dp}dp x {h_dp}dp < 48dp minimum",
                    {"width_dp": w_dp, "height_dp": h_dp},
                )

        needs_label = bool(
            node.clickable
            or (node.focusable and not node.scrollable and cls_short in _LEAF_INTERACTIVE_CLASSES)
        )
        if needs_label and node.width > 0 and node.height > 0 and not _has_accessible_label(node):
            _emit("MISSING_A11Y_LABEL", node, "missing text and content-desc on interactive element")

        if node.text and node.width > 0 and node.height > 0:
            if check_ar and cls_short != "EditText" and _is_untranslated_arabic_text(node.text, extra_ignored):
                _emit("UNTRANSLATED_TEXT", node, f"Latin text visible under '{active_locale}' locale")
            if x1 >= 0 and y1 >= 0 and not any(getattr(c, "text", "") for c in getattr(node, "children", ()) or ()):
                leaf_text_nodes.append(node)

    # Pairwise overlap detection among visible non-system leaf text nodes
    capped_text_nodes = leaf_text_nodes[:80]
    for idx_a, node_a in enumerate(capped_text_nodes):
        ax1, ay1, ax2, ay2 = node_a.bounds
        area_a = (ax2 - ax1) * (ay2 - ay1)
        for node_b in capped_text_nodes[idx_a + 1 :]:
            bx1, by1, bx2, by2 = node_b.bounds
            if (ax1 <= bx1 and ay1 <= by1 and ax2 >= bx2 and ay2 >= by2) or (
                bx1 <= ax1 and by1 <= ay1 and bx2 >= ax2 and by2 >= ay2
            ):
                continue
            ix = min(ax2, bx2) - max(ax1, bx1)
            iy = min(ay2, by2) - max(ay1, by1)
            if ix > 4 and iy > 4:
                area_b = (bx2 - bx1) * (by2 - by1)
                min_area = min(area_a, area_b)
                if min_area > 0:
                    ratio = (ix * iy) / float(min_area)
                    if ratio >= 0.15:
                        _emit(
                            "TEXT_OVERLAP",
                            node_a,
                            f"overlaps '{node_b.text[:25]}' ({round(ratio * 100)}%)",
                            {"overlap_with": node_b.text[:40], "overlap_bounds": [bx1, by1, bx2, by2]},
                        )

    if nodes and app_meaningful_count == 0:
        _emit("EMPTY_UI_TREE", None, "no visible non-system app nodes found")

    return warnings[:MAX_A11Y_WARNINGS], len(warnings)


def _format_font_scale(raw: str | float) -> str:
    try:
        val = float(raw)
    except (TypeError, ValueError) as exc:
        raise ValidationError(f"invalid --font-scale '{raw}'; expected numeric value in 0.85..2.0") from exc
    if not math.isfinite(val) or val < 0.85 or val > 2.0:
        raise ValidationError(f"--font-scale {val} out of safe bounds (0.85..2.0)")
    text = f"{val:.2f}".rstrip("0").rstrip(".")
    return text if "." in text else f"{text}.0"


def _validate_locale(raw: str) -> str:
    cleaned = str(raw or "").strip()
    if not cleaned:
        raise ValidationError("--locale cannot be empty")
    if cleaned.lower() in {"default", "clear", "system"}:
        return "default"
    if not LOCALE_TAG_RE.fullmatch(cleaned):
        raise ValidationError(f"invalid --locale '{cleaned}'; expected BCP-47 tag (e.g. ar, en, en-US) or default")
    return cleaned


def _validate_iso_timestamp(raw: str) -> str:
    cleaned = str(raw or "").strip()
    if not cleaned or not ISO_TIMESTAMP_RE.fullmatch(cleaned):
        raise ValidationError(
            f"invalid --iso timestamp '{raw}'; expected ISO-8601 UTC timestamp like 2027-02-08T04:00:00Z"
        )
    normalized = cleaned[:-1] + "+00:00" if cleaned.endswith("Z") else cleaned
    try:
        datetime.fromisoformat(normalized)
    except ValueError as exc:
        raise ValidationError(
            f"invalid --iso timestamp '{raw}'; expected valid calendar date/time like 2027-02-08T04:00:00Z"
        ) from exc
    return cleaned


def _validate_package_name(raw: str) -> str:
    cleaned = str(raw or "").strip()
    if not cleaned or not PACKAGE_NAME_RE.fullmatch(cleaned):
        raise ValidationError(f"invalid --package '{raw}'; expected Android package name like com.example.app")
    return cleaned


def _profile_label(profile: dict | None) -> str:
    if not isinstance(profile, dict) or not profile:
        return "default"
    loc = str(profile.get("locale") or "default")
    if loc == "UNSUPPORTED_API_LEVEL":
        loc = "default"
    theme = str(profile.get("theme") or "auto")
    scale = str(profile.get("font_scale") or "1.0")
    if scale in ("", "null", "None"):
        scale = "1.0"
    hc = str(profile.get("high_contrast") or "off")
    label = f"{loc}/{theme}/{scale}"
    if hc == "on":
        label += "+hc"
    return label


def _active_profile_label(session: dict) -> str:
    active = session.get("active_device_profile")
    if isinstance(active, dict) and active:
        return _profile_label(active)
    orig = session.get("original_device_profile")
    if isinstance(orig, dict) and orig:
        return _profile_label(orig)
    return "default"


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
    "Drive the phone directly: (1) optionally switch profile via `e2e profile set`; "
    "(2) `e2e observe [--screenshot]` (includes 0-token a11y_warnings); (3) act via `e2e tap|type|key|swipe|wait|restart`; "
    "(4) log defects via `e2e issue` and record scenarios via `e2e add` / `e2e step`; "
    "(5) complete with `e2e finish` (auto-restores phone settings + runs logcat & LeakCanary checks)."
)


def cmd_start(repo: Path, args) -> dict:
    sid = _session_id(args)
    serial, app = _bound_device(repo, serial_arg=getattr(args, "serial", None))
    directory = session_dir(repo, sid)
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / "session.json"
    phone = Phone(serial, app["application_id"], app["target_user"])
    existing = read_json(path) if path.is_file() else None
    if existing and existing.get("state") != "FINISHED" and not args.restart:
        session = existing
        session["state"] = "RUNNING"
        session.setdefault("a11y_summary", {})
        session.setdefault("screenshots", [])
        session.setdefault("montages", [])
        session.setdefault("last_ui_hash", None)
        session.setdefault("profiles_tested", [])
        session.setdefault("issue_count", 0)
        session.setdefault("virtual_clock", None)
    else:
        api = phone.api_level()
        model = phone.device_model()
        dpi = phone.density_dpi()
        wh = phone.screen_size()
        dev_ts = phone.device_timestamp()
        session = {
            "schema_version": 2,
            "session_id": sid,
            "serial_sha256": hashlib.sha256(serial.encode()).hexdigest(),
            "application_id": app["application_id"],
            "target_user": app["target_user"],
            "device_model": model,
            "api_level": api,
            "density_dpi": dpi,
            "screen_size": [wh[0], wh[1]],
            "state": "RUNNING",
            "started_at": utc_now(),
            "started_epoch": time.time(),
            "device_started_at": dev_ts,
            "active_device_profile": None,
            "original_device_profile": None,
            "profile_restored": False,
            "profiles_tested": [],
            "virtual_clock": None,
            "a11y_summary": {},
            "screenshots": [],
            "montages": [],
            "last_ui_hash": None,
            "issue_count": 0,
            "scenarios": [],
            "pending_developer": None,
            "actions": [],
        }
    session["foreground"] = phone.foreground()
    _save(path, session)
    return {
        "status": "RUNNING",
        "session_id": sid,
        "application_id": app["application_id"],
        "device_model": session.get("device_model") or "",
        "api_level": session.get("api_level") or 0,
        "foreground": session["foreground"],
        "tools": _tools(),
        "scenarios": session["scenarios"],
        "session": str(path),
        "protocol": PROTOCOL,
    }


def _try_bound_phone(session: dict) -> Phone | None:
    from _repo_files import matching_adb_serials
    try:
        from _product import DEVICE_TARGET_POLICY
    except ImportError:
        DEVICE_TARGET_POLICY = "allow"
    phones = [
        s for s in matching_adb_serials(policy=DEVICE_TARGET_POLICY)
        if hashlib.sha256(s.encode()).hexdigest() == session.get("serial_sha256")
    ]
    if len(phones) != 1:
        return None
    return Phone(phones[0], session["application_id"], session.get("target_user") or "0")


def _phone_for(repo: Path, args) -> tuple[dict, Path, Phone, str]:
    sid = _session_id(args)
    try:
        session, path = _load_session(repo, sid)
    except ValidationError as exc:
        if "no phone E2E session" not in str(exc) or args.action not in {"observe", "screenshot"}:
            raise
        cmd_start(repo, args)
        session, path = _load_session(repo, sid)
    allow_when_finished = (
        args.action in {"observe", "screenshot"}
        or (args.action == "profile" and getattr(args, "subaction", None) in {"restore", "status"})
        or (args.action == "clock" and getattr(args, "subaction", None) in {"reset", "status"})
    )
    if session.get("state") == "FINISHED" and not allow_when_finished:
        raise ValidationError(f"E2E session '{sid}' already finished; restart with: python .agents/harness.py e2e start --restart")
    phone = _try_bound_phone(session)
    if phone is None:
        raise ValidationError("ENV_BLOCKED: the bound phone disconnected; reconnect it and retry.")
    return session, path, phone, sid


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


def _restore_device_profile(phone: Phone, session: dict) -> dict:
    orig = session.get("original_device_profile")
    if not isinstance(orig, dict) or not orig:
        return {"status": "NOOP", "note": "No device profile snapshot recorded."}
    api = int(session.get("api_level") or phone.api_level() or 0)
    restored: dict[str, str] = {}
    errors: dict[str, str] = {}

    orig_loc = orig.get("locale")
    if api >= 33 and orig_loc and orig_loc != "UNSUPPORTED_API_LEVEL":
        loc_val = str(orig_loc)
        cmd = ["shell", "cmd", "locale", "set-app-locales", phone.package, "--locales", "empty" if loc_val == "default" else loc_val]
        if phone.user != "0":
            cmd.extend(["--user", phone.user])
        try:
            phone.call(cmd)
            restored["locale"] = loc_val
        except ValidationError as exc:
            errors["locale"] = str(exc)

    orig_theme = orig.get("theme")
    if orig_theme in PROFILE_THEMES:
        mode = {"light": "no", "dark": "yes", "auto": "auto"}[orig_theme]
        try:
            phone.call(["shell", "cmd", "uimode", "night", mode])
            restored["theme"] = orig_theme
        except ValidationError as exc:
            errors["theme"] = str(exc)

    if "font_scale" in orig:
        fs = str(orig["font_scale"] or "")
        try:
            if fs in ("", "null", "None"):
                try:
                    phone.call(["shell", "settings", "delete", "system", "font_scale"])
                except ValidationError:
                    phone.call(["shell", "settings", "put", "system", "font_scale", "1.0"])
            else:
                phone.call(["shell", "settings", "put", "system", "font_scale", fs])
            restored["font_scale"] = fs or "default"
        except ValidationError as exc:
            errors["font_scale"] = str(exc)

    if "high_contrast" in orig:
        hc = str(orig["high_contrast"] or "")
        try:
            if hc in ("", "null", "None"):
                try:
                    phone.call(["shell", "settings", "delete", "secure", "high_text_contrast_enabled"])
                except ValidationError:
                    phone.call(["shell", "settings", "put", "secure", "high_text_contrast_enabled", "0"])
            else:
                phone.call(["shell", "settings", "put", "secure", "high_text_contrast_enabled", "1" if hc == "on" else "0"])
            restored["high_contrast"] = hc or "off"
        except ValidationError as exc:
            errors["high_contrast"] = str(exc)

    session["profile_restored"] = not bool(errors)
    if not errors:
        session["active_device_profile"] = None
    _log(session, "profile_restore", {"restored": restored, **({"errors": errors} if errors else {})})
    status = "PARTIAL_RESTORE" if (errors and restored) else ("ERROR" if errors else "RESTORED")
    out: dict = {"status": status, "restored": restored}
    if errors:
        out["errors"] = errors
    return out


def _is_oem_permission_denial(exc: ValidationError) -> bool:
    low = str(exc).lower()
    return any(tok in low for tok in ("securityexception", "permission denial", "not allowed", "android.permission.write"))


def _is_splash_or_transition(foreground: str, elements: list[dict]) -> bool:
    fg_low = str(foreground or "").lower()
    if any(tok in fg_low for tok in ("splash", "launcheractivity", "startingwindow")):
        return True
    if not elements:
        return True
    if len(elements) <= 2 and all(
        not el.get("clickable") and not el.get("text") and not el.get("desc")
        for el in elements
    ):
        return True
    return False


def _wait_for_ui_stable(phone: Phone, *, timeout_s: float = 5.0, poll_s: float = 0.4) -> dict:
    started = time.monotonic()
    deadline = started + max(0.5, float(timeout_s))
    polls = 0
    last_hash = ""
    last_fg = ""
    stable_streak = 0
    while True:
        polls += 1
        fg = ""
        els: list[dict] = []
        try:
            fg = phone.foreground()
            els = _meaningful(phone.nodes(), limit=MAX_NODES)
        except ValidationError:
            fg = ""
            els = []
        last_fg = fg
        cur_hash = hashlib.sha256(
            json.dumps({"fg": fg, "els": els}, sort_keys=True, ensure_ascii=False).encode("utf-8")
        ).hexdigest()[:12]
        if not _is_splash_or_transition(fg, els):
            if cur_hash == last_hash:
                stable_streak += 1
            else:
                stable_streak = 1
            last_hash = cur_hash
            if stable_streak >= 2:
                return {
                    "stabilized": True,
                    "polls": polls,
                    "elapsed_ms": int(round((time.monotonic() - started) * 1000)),
                    "ui_hash": cur_hash,
                    "foreground": fg,
                }
        else:
            last_hash = ""
            stable_streak = 0
        if time.monotonic() >= deadline:
            return {
                "stabilized": False,
                "polls": polls,
                "elapsed_ms": int(round((time.monotonic() - started) * 1000)),
                "ui_hash": last_hash,
                "foreground": last_fg,
            }
        time.sleep(poll_s)


def cmd_profile(repo: Path, args) -> dict:
    sub = str(getattr(args, "subaction", None) or "status").lower()
    sid = _session_id(args)
    if sub == "status":
        session, _ = _load_session(repo, sid)
        return {
            "status": "OK",
            "session_id": sid,
            "profile_label": _active_profile_label(session),
            "active_device_profile": session.get("active_device_profile"),
            "original_device_profile": session.get("original_device_profile"),
            "profile_restored": bool(session.get("profile_restored")),
            "profiles_tested": session.get("profiles_tested") or [],
        }

    if sub == "restore":
        session, path, phone, _ = _phone_for(repo, args)
        res = _restore_device_profile(phone, session)
        _save(path, session)
        return {"session_id": sid, **res}

    if sub != "set":
        raise ValidationError(f"unknown profile subcommand '{sub}'; expected set, restore, or status")

    has_changes = any(getattr(args, k, None) is not None for k in ("locale", "theme", "font_scale", "high_contrast"))
    if not has_changes:
        raise ValidationError("profile set requires at least one of --locale, --theme, --font-scale, --high-contrast")

    validated_locale = _validate_locale(args.locale) if args.locale is not None else None
    validated_scale = _format_font_scale(args.font_scale) if args.font_scale is not None else None
    settle_ms = int(getattr(args, "settle_ms", 0) or 0)
    if settle_ms < 0 or settle_ms > 15000:
        raise ValidationError("--settle-ms must be between 0 and 15000")
    wait_stable = bool(getattr(args, "wait_stable", False))

    session, path, phone, _ = _phone_for(repo, args)
    api = int(session.get("api_level") or 0)
    if not api:
        api = phone.api_level()
        session["api_level"] = api

    if not session.get("original_device_profile"):
        session["original_device_profile"] = phone.get_device_profile(api_level=api)
        session["profile_restored"] = False
        _save(path, session)

    orig = session.get("original_device_profile") or {}
    active = dict(session.get("active_device_profile") or {
        "locale": "default" if orig.get("locale") in (None, "", "UNSUPPORTED_API_LEVEL") else orig.get("locale"),
        "theme": orig.get("theme") if orig.get("theme") in PROFILE_THEMES else "auto",
        "font_scale": "1.0" if orig.get("font_scale") in (None, "", "null", "None") else str(orig.get("font_scale")),
        "high_contrast": "off" if orig.get("high_contrast") in (None, "", "null", "None") else str(orig.get("high_contrast")),
    })

    applied: dict[str, dict] = {}
    warnings: list[str] = []

    if validated_locale is not None:
        if api < 33:
            applied["locale"] = {"status": "UNSUPPORTED_API_LEVEL", "api_level": api, "requested": validated_locale}
            warnings.append(
                f"Per-app locale requires Android 13+ (API 33+); device is API {api}. "
                "Left system locale untouched (non-rooted safe)."
            )
        else:
            cmd = [
                "shell", "cmd", "locale", "set-app-locales", phone.package,
                "--locales", "empty" if validated_locale == "default" else validated_locale,
            ]
            if phone.user != "0":
                cmd.extend(["--user", phone.user])
            phone.call(cmd)
            active["locale"] = validated_locale
            applied["locale"] = {"status": "APPLIED", "value": validated_locale}

    if args.theme is not None:
        mode = {"light": "no", "dark": "yes", "auto": "auto"}[args.theme]
        phone.call(["shell", "cmd", "uimode", "night", mode])
        active["theme"] = args.theme
        applied["theme"] = {"status": "APPLIED", "value": args.theme}

    if validated_scale is not None:
        try:
            phone.call(["shell", "settings", "put", "system", "font_scale", validated_scale])
            active["font_scale"] = validated_scale
            applied["font_scale"] = {"status": "APPLIED", "value": validated_scale}
        except ValidationError as exc:
            if not _is_oem_permission_denial(exc):
                raise
            applied["font_scale"] = {"status": "PERMISSION_DENIED", "reason": str(exc)}
            warnings.append("Device OEM denied ADB WRITE_SETTINGS for font_scale; change font size manually or enable OEM USB Debugging (Security Settings).")

    if args.high_contrast is not None:
        hc_val = "1" if args.high_contrast == "on" else "0"
        try:
            phone.call(["shell", "settings", "put", "secure", "high_text_contrast_enabled", hc_val])
            active["high_contrast"] = args.high_contrast
            applied["high_contrast"] = {"status": "APPLIED", "value": args.high_contrast}
        except ValidationError as exc:
            if not _is_oem_permission_denial(exc):
                raise
            applied["high_contrast"] = {"status": "PERMISSION_DENIED", "reason": str(exc)}
            warnings.append("Device OEM denied ADB WRITE_SECURE_SETTINGS for high_text_contrast_enabled.")

    if settle_ms > 0:
        time.sleep(settle_ms / 1000.0)
    stability: dict | None = None
    if wait_stable:
        stability = _wait_for_ui_stable(phone)

    label = _profile_label(active)
    session["active_device_profile"] = active
    session["profile_restored"] = False
    tested = list(session.get("profiles_tested") or [])
    if label not in tested:
        tested.append(label)
    session["profiles_tested"] = tested
    log_detail: dict = {"profile": label, "applied": applied}
    if settle_ms > 0:
        log_detail["settle_ms"] = settle_ms
    if stability is not None:
        log_detail["stability"] = stability
    _log(session, "profile_set", log_detail)
    _save(path, session)

    statuses = {entry.get("status") for entry in applied.values()}
    if statuses == {"UNSUPPORTED_API_LEVEL"}:
        status = "UNSUPPORTED_API_LEVEL"
    elif statuses == {"PERMISSION_DENIED"}:
        status = "PERMISSION_DENIED"
    elif warnings:
        status = "PARTIAL"
    else:
        status = "APPLIED"
    out: dict = {
        "status": status,
        "session_id": sid,
        "profile_label": label,
        "active_device_profile": active,
        "original_device_profile": session["original_device_profile"],
        "applied": applied,
        "warnings": warnings,
        "profiles_tested": tested,
    }
    if settle_ms > 0:
        out["settle_ms"] = settle_ms
    if stability is not None:
        out["stability"] = stability
    return out


def _send_clock_reset(phone: Phone, package: str) -> str:
    cmd = ["shell", "am", "broadcast", "-a", f"{package}.DEV_CLOCK_RESET", "-p", package]
    if phone.user != "0":
        cmd.extend(["--user", phone.user])
    return phone.call(cmd, 15)


def _reset_virtual_clock(phone: Phone, session: dict, *, package: str | None = None) -> dict:
    vc = session.get("virtual_clock") if isinstance(session.get("virtual_clock"), dict) else {}
    pkg = package or str(vc.get("package") or session.get("application_id") or phone.package)
    out = _send_clock_reset(phone, pkg)
    session["virtual_clock"] = None
    _log(session, "clock_reset", {"package": pkg})
    return {
        "status": "RESET",
        "package": pkg,
        "broadcast_output": out.strip()[:200],
    }


def cmd_clock(repo: Path, args) -> dict:
    sub = str(getattr(args, "subaction", None) or "status").lower()
    sid = _session_id(args)
    if sub == "status":
        session, _ = _load_session(repo, sid)
        vc = session.get("virtual_clock")
        return {
            "status": "OK",
            "session_id": sid,
            "active": bool(isinstance(vc, dict) and vc.get("active")),
            "virtual_clock": vc,
        }

    pkg_override = _validate_package_name(args.package) if getattr(args, "package", None) else None

    if sub == "reset":
        session, path, phone, _ = _phone_for(repo, args)
        res = _reset_virtual_clock(phone, session, package=pkg_override)
        _save(path, session)
        return {"session_id": sid, "virtual_clock": None, **res}

    if sub != "set":
        raise ValidationError(f"unknown clock subcommand '{sub}'; expected set, reset, or status")

    offset_days = getattr(args, "offset_days", None)
    raw_iso = getattr(args, "iso", None)
    if (offset_days is None) == (raw_iso is None):
        raise ValidationError("clock set requires exactly one of --offset-days <int> or --iso <YYYY-MM-DDTHH:MM:SSZ>")

    iso_val = _validate_iso_timestamp(raw_iso) if raw_iso is not None else None
    session, path, phone, _ = _phone_for(repo, args)
    pkg = pkg_override or str(session.get("application_id") or phone.package)

    if offset_days is not None:
        cmd = [
            "shell", "am", "broadcast",
            "-a", f"{pkg}.DEV_CLOCK_SET",
            "-p", pkg,
            "--ei", "offset_days", str(int(offset_days)),
        ]
    else:
        cmd = [
            "shell", "am", "broadcast",
            "-a", f"{pkg}.DEV_CLOCK_SET",
            "-p", pkg,
            "--es", "iso", str(iso_val),
        ]
    if phone.user != "0":
        cmd.extend(["--user", phone.user])
    out = phone.call(cmd, 15)

    clock_state = {
        "active": True,
        "mode": "offset_days" if offset_days is not None else "iso",
        "offset_days": int(offset_days) if offset_days is not None else None,
        "iso": iso_val,
        "package": pkg,
        "set_at": utc_now(),
        "broadcast_action": f"{pkg}.DEV_CLOCK_SET",
    }
    session["virtual_clock"] = clock_state
    _log(
        session,
        "clock_set",
        {
            "package": pkg,
            "mode": clock_state["mode"],
            "offset_days": clock_state["offset_days"],
            "iso": iso_val,
        },
    )
    _save(path, session)
    return {
        "status": "APPLIED",
        "session_id": sid,
        "virtual_clock": clock_state,
        "broadcast_output": out.strip()[:200],
    }


def _record_a11y_observations(session: dict, profile_label: str, warnings: list[dict]) -> None:
    summary = session.setdefault("a11y_summary", {})
    bucket = summary.setdefault(profile_label, {"by_code": {}, "signatures": [], "total_unique": 0, "samples": []})
    sigs: list[str] = list(bucket.get("signatures") or [])
    sig_set = set(sigs)
    by_code: dict[str, int] = dict(bucket.get("by_code") or {})
    samples: list[dict] = list(bucket.get("samples") or [])
    for w in warnings:
        sig = f"{w['code']}|{w.get('id', '')}|{w.get('text', '')}|{w.get('bounds', [])}"
        if sig in sig_set:
            continue
        sig_set.add(sig)
        if len(sigs) < 200:
            sigs.append(sig)
        by_code[w["code"]] = int(by_code.get(w["code"], 0)) + 1
        if len(samples) < 10:
            samples.append(w)
    bucket["signatures"] = sigs
    bucket["by_code"] = by_code
    bucket["total_unique"] = len(sig_set)
    bucket["samples"] = samples


def _record_screenshot_entry(
    session: dict,
    shot_path: str,
    profile_label: str,
    *,
    label: str = "",
    foreground: str = "",
) -> None:
    entries = list(session.get("screenshots") or [])
    entries.append({
        "path": str(shot_path),
        "file": Path(shot_path).name,
        "profile": profile_label,
        "label": str(label or "").strip()[:60],
        "foreground": str(foreground or ""),
        "at": utc_now(),
    })
    session["screenshots"] = entries[-60:]


def _compact_elements(elements: list[dict]) -> list[dict]:
    return [
        el for el in elements
        if isinstance(el, dict) and (el.get("text") or el.get("desc") or el.get("clickable"))
    ]


def _compact_observe_payload(result: dict) -> dict:
    payload: dict = {
        "foreground": result.get("foreground", ""),
        "profile": result.get("profile", ""),
    }
    if "screenshot" in result:
        payload["screenshot"] = result["screenshot"]
    payload["a11y_warning_count"] = int(result.get("a11y_warning_count", 0) or 0)
    payload["a11y_warnings"] = list(result.get("a11y_warnings") or [])
    payload["elements"] = _compact_elements(list(result.get("elements") or []))
    return payload


def _format_compact_observe(result: dict) -> str:
    payload = _compact_observe_payload(result)
    lines = [
        f"foreground: {payload['foreground']}",
        f"profile: {payload['profile']}",
    ]
    if "screenshot" in payload:
        lines.append(f"screenshot: {payload['screenshot']}")
    lines.append(f"a11y_warning_count: {payload['a11y_warning_count']}")
    for w in payload["a11y_warnings"]:
        if not isinstance(w, dict):
            continue
        w_line = f"a11y: {w.get('code', '')} | {w.get('detail', '')} | bounds={w.get('bounds', [])}"
        if w.get("text"):
            w_line += f" | text={str(w['text']).replace(chr(10), ' ').replace(chr(13), ' ')}"
        lines.append(w_line)
    for el in payload["elements"]:
        b = el.get("bounds") or []
        b_str = f"[{b[0]},{b[1]},{b[2]},{b[3]}]" if isinstance(b, list) and len(b) == 4 else str(b)
        txt = re.sub(r"\s+", " ", str(el.get("text") or "")).strip()
        dsc = re.sub(r"\s+", " ", str(el.get("desc") or "")).strip()
        lines.append(f"{b_str} | click={bool(el.get('clickable'))} | text={txt} | desc={dsc}")
    return "\n".join(lines)


def cmd_observe(repo: Path, args) -> dict:
    _ensure_utf8_streams()
    session, path, phone, _ = _phone_for(repo, args)
    foreground = phone.foreground()
    flag_secure = False
    try:
        nodes = phone.nodes()
    except ValidationError as exc:
        if "UI hierarchy unavailable" in str(exc) and phone.is_flag_secure():
            nodes = []
            flag_secure = True
        else:
            raise
    max_nodes = getattr(args, "max_nodes", None) or MAX_NODES
    elements = _meaningful(nodes, limit=max_nodes)
    if not elements and not flag_secure:
        flag_secure = phone.is_flag_secure()
    dpi = int(session.get("density_dpi") or 0) or phone.density_dpi()
    session["density_dpi"] = dpi
    wh_raw = session.get("screen_size")
    if isinstance(wh_raw, list) and len(wh_raw) == 2 and wh_raw[0] > 0 and wh_raw[1] > 0:
        screen_wh = (int(wh_raw[0]), int(wh_raw[1]))
    else:
        screen_wh = phone.screen_size()
        session["screen_size"] = [screen_wh[0], screen_wh[1]]

    active_prof = session.get("active_device_profile")
    active_locale = str(active_prof.get("locale") or "") if isinstance(active_prof, dict) else ""
    a11y_warnings, a11y_total = audit_a11y_nodes(
        nodes,
        density_dpi=dpi,
        screen_size=screen_wh,
        app_package=str(session.get("application_id") or ""),
        active_locale=active_locale,
    )
    profile_label = _active_profile_label(session)
    _record_a11y_observations(session, profile_label, a11y_warnings)

    ui_hash = hashlib.sha256(
        json.dumps({"fg": foreground, "els": elements}, sort_keys=True, ensure_ascii=False).encode("utf-8")
    ).hexdigest()[:12]
    prev_hash = session.get("last_ui_hash")
    ui_changed = prev_hash is None or ui_hash != prev_hash
    session["last_ui_hash"] = ui_hash

    in_app = foreground.startswith(session["application_id"] + "/")
    result: dict = {
        "foreground": foreground,
        "in_app": in_app,
        "app_backgrounded": bool(foreground) and not in_app,
        "profile": profile_label,
        "ui_hash": ui_hash,
        "ui_changed": ui_changed,
        "density_dpi": dpi,
        "screen_size": [screen_wh[0], screen_wh[1]],
        "flag_secure_protected": flag_secure,
        "elements": elements,
        "a11y_warnings": a11y_warnings,
        "a11y_warning_count": a11y_total,
    }
    if flag_secure:
        result["flag_secure_note"] = (
            "Foreground window uses FLAG_SECURE; Android blocks uiautomator/screenshot inspection on protected surfaces."
        )
    prev_actions = session.get("actions") or []
    if not ui_changed and prev_actions and prev_actions[-1].get("action") in {"tap", "type", "key", "swipe"}:
        result["ui_freeze_hint"] = "UI hierarchy unchanged after previous interactive gesture"

    if args.screenshot:
        shot = _screenshot(phone, path.parent, len(session.get("actions") or []))
        result["screenshot"] = shot
        _record_screenshot_entry(
            session,
            shot,
            profile_label,
            label=str(getattr(args, "label", "") or ""),
            foreground=foreground,
        )
    _log(
        session,
        "observe",
        {
            "foreground": foreground,
            "profile": profile_label,
            "ui_hash": ui_hash,
            "elements": len(elements),
            "a11y_warnings": a11y_total,
        },
    )
    _save(path, session)
    return result


def cmd_tap(repo: Path, args) -> dict:
    session, path, phone, _ = _phone_for(repo, args)
    x, y, target = _select(phone, args)
    phone.call(["shell", "input", "tap", str(x), str(y)])
    time.sleep(0.6)
    _log(session, "tap", {"target": target, "profile": _active_profile_label(session)})
    _save(path, session)
    return {"status": "DONE", "tapped": target, "foreground": phone.foreground()}


def cmd_type(repo: Path, args) -> dict:
    session, path, phone, _ = _phone_for(repo, args)
    value = str(args.value or "")
    if not value or len(value) > 256:
        raise ValidationError("type requires 1..256 characters")
    if any(ord(ch) < 0x20 or ord(ch) == 0x7F for ch in value):
        raise ValidationError("type rejects ASCII control characters")

    if args.resource_id or args.text or args.desc or args.x is not None:
        x, y, _ = _select(phone, args)
        phone.call(["shell", "input", "tap", str(x), str(y)])
        time.sleep(0.4)

    if getattr(args, "clear", False):
        try:
            phone.call(["shell", "input", "keycombination", "KEYCODE_CTRL_LEFT", "KEYCODE_A"])
            phone.call(["shell", "input", "keyevent", "67"])
        except ValidationError:
            phone.call(["shell", "input", "keyevent", "123"])
            for _ in range(8):
                phone.call(["shell", "input", "keyevent", "67"])
        time.sleep(0.2)

    if SAFE_TEXT.fullmatch(value):
        phone.call(["shell", "input", "text", value.replace(" ", "%s")])
        method = "adb_input_text"
    else:
        ime_state = phone.adb_keyboard_state()
        if ime_state == "enabled":
            b64 = base64.b64encode(value.encode("utf-8")).decode("ascii")
            phone.call(["shell", "am", "broadcast", "-a", "ADB_INPUT_B64", "--es", "msg", b64])
            method = "adb_keyboard_b64"
        elif ime_state == "installed_disabled":
            raise ValidationError(
                "UNICODE_INPUT_UNSUPPORTED: ADBKeyboard is installed but disabled. Run: "
                "`adb shell ime enable com.android.adbkeyboard/.AdbIME && adb shell ime set com.android.adbkeyboard/.AdbIME` "
                "(or use Maestro `inputText` / `e2e need-developer`)."
            )
        else:
            raise ValidationError(
                "UNICODE_INPUT_UNSUPPORTED: Android `adb shell input text` only supports ASCII [A-Za-z0-9 @._+-]. "
                "For Arabic/Unicode input on a non-rooted phone, install & enable ADBKeyboard "
                "(`com.android.adbkeyboard/.AdbIME` via `ADB_INPUT_B64` / `ADB_INPUT_TEXT`), "
                "use a Maestro flow (`inputText`), or pause via `e2e need-developer`."
            )

    selector_hint = f"{args.resource_id or ''} {args.desc or ''} {args.text or ''}"
    is_sensitive = bool(re.search(r"pass|token|secret|key|otp|pin|cvv", selector_hint, re.I))
    log_meta: dict = {"length": len(value), "method": method, "profile": _active_profile_label(session)}
    if not is_sensitive:
        log_meta["text_preview"] = value[:120]
    _log(session, "type", log_meta)
    _save(path, session)
    return {"status": "DONE", "typed_length": len(value), "method": method}


def cmd_key(repo: Path, args) -> dict:
    session, path, phone, _ = _phone_for(repo, args)
    phone.call(["shell", "input", "keyevent", KEYS[args.name]])
    time.sleep(0.5)
    _log(session, "key", {"name": args.name, "profile": _active_profile_label(session)})
    _save(path, session)
    return {"status": "DONE", "key": args.name, "foreground": phone.foreground()}


def cmd_swipe(repo: Path, args) -> dict:
    session, path, phone, _ = _phone_for(repo, args)
    width, height = phone.screen_size()
    cx, cy = width // 2, height // 2
    dx, dy = {"up": (0, -height // 3), "down": (0, height // 3), "left": (-width // 3, 0), "right": (width // 3, 0)}[args.direction]
    phone.call(["shell", "input", "swipe", str(cx - dx // 2), str(cy - dy // 2), str(cx + dx // 2), str(cy + dy // 2), "300"])
    time.sleep(0.5)
    _log(session, "swipe", {"direction": args.direction, "profile": _active_profile_label(session)})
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
            _log(session, "wait", {"found": True, "query": query, "profile": _active_profile_label(session)})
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
    _log(session, "restart", {"profile": _active_profile_label(session)})
    _save(path, session)
    return {"status": "DONE", "foreground": phone.foreground(), "note": "App data kept; process restarted."}


def cmd_screenshot(repo: Path, args) -> dict:
    session, path, phone, _ = _phone_for(repo, args)
    profile_label = _active_profile_label(session)
    label = str(getattr(args, "label", "") or "").strip()
    shot = _screenshot(phone, path.parent, len(session.get("actions") or []))
    _record_screenshot_entry(
        session,
        shot,
        profile_label,
        label=label,
        foreground=str(session.get("foreground") or ""),
    )
    _log(session, "screenshot", {"file": Path(shot).name, "profile": profile_label, "label": label})
    _save(path, session)
    return {"status": "DONE", "screenshot": shot, "profile": profile_label, "label": label}


def cmd_montage(repo: Path, args) -> dict:
    from _png_montage import build_contact_sheet

    sid = _session_id(args)
    session, path = _load_session(repo, sid)
    filter_label = str(getattr(args, "label", "") or "").strip()
    cols_raw = getattr(args, "cols", None)
    if cols_raw is not None:
        cols_val = int(cols_raw)
        if cols_val < 1 or cols_val > 8:
            raise ValidationError("--cols must be between 1 and 8")
    else:
        cols_val = None

    max_tiles_raw = getattr(args, "max_tiles", None)
    if max_tiles_raw is not None:
        max_tiles = max(1, min(int(max_tiles_raw), 8))
    elif cols_val is not None:
        max_tiles = max(4, cols_val)
    else:
        max_tiles = 4
    effective_cols = cols_val if cols_val is not None else min(max_tiles, 4)
    tile_width = max(160, min(int(getattr(args, "tile_width", None) or 360), 720))
    tile_height = int(round(tile_width * 2.2))

    exclude_tokens = [
        tok.strip().lower()
        for raw in (getattr(args, "exclude", None) or [])
        for tok in str(raw).split(",")
        if tok.strip()
    ]

    def _is_excluded(p: Path) -> bool:
        if not exclude_tokens:
            return False
        name_l = p.name.lower()
        full_l = p.as_posix().lower()
        return any(tok in name_l or tok in full_l for tok in exclude_tokens)

    raw_shots = list(session.get("screenshots") or [])
    screens_dir = path.parent / "screens"
    if not raw_shots and screens_dir.is_dir():
        for png in sorted(screens_dir.glob("*.png")):
            raw_shots.append({"path": str(png), "file": png.name, "profile": "default", "label": ""})

    meta_by_path: dict[str, dict] = {}
    meta_by_name: dict[str, dict] = {}
    for item in raw_shots:
        if isinstance(item, dict) and item.get("path"):
            sp = Path(str(item["path"]))
            try:
                meta_by_path[str(sp.resolve())] = item
            except OSError:
                meta_by_path[str(sp)] = item
            meta_by_name[sp.name] = item

    explicit_files = list(getattr(args, "files", None) or [])
    candidates: list[dict] = []
    if explicit_files:
        for raw_f in explicit_files:
            cand_p = Path(str(raw_f))
            if not cand_p.is_absolute():
                for base in (screens_dir, path.parent, repo):
                    probe = base / cand_p
                    if probe.is_file():
                        cand_p = probe
                        break
            p = cand_p.resolve()
            if not p.is_file():
                raise ValidationError(f"montage --files entry not found: {raw_f}")
            if _is_excluded(p):
                continue
            rec = meta_by_path.get(str(p)) or meta_by_name.get(p.name)
            prof = str(rec.get("profile") or p.stem) if isinstance(rec, dict) else p.stem
            lbl = str(rec.get("label") or "").strip() if isinstance(rec, dict) else ""
            candidates.append({"path": p, "profile": prof, "label": lbl})
    else:
        for item in raw_shots:
            if not isinstance(item, dict) or not item.get("path"):
                continue
            p = Path(str(item["path"]))
            if not p.is_file() or _is_excluded(p):
                continue
            lbl = str(item.get("label") or "").strip()
            if filter_label and lbl.lower() != filter_label.lower():
                continue
            candidates.append({"path": p, "profile": str(item.get("profile") or "default"), "label": lbl})

    if not candidates:
        raise ValidationError(
            f"no captured screenshots found for session '{sid}'"
            + (f" matching --label '{filter_label}'" if filter_label else "")
            + (f" after --exclude {exclude_tokens}" if exclude_tokens else "")
        )

    groups: dict[str, list[dict]] = {}
    if explicit_files:
        groups[filter_label or "custom"] = candidates
    else:
        for cand in candidates:
            key = cand["label"] or "session"
            groups.setdefault(key, []).append(cand)

    montage_dir = path.parent / "montages"
    montage_dir.mkdir(parents=True, exist_ok=True)
    out_override = str(getattr(args, "out", "") or "").strip()

    created: list[dict] = []
    for group_name, items in groups.items():
        safe_group = re.sub(r"[^A-Za-z0-9._-]+", "-", group_name).strip("-") or "session"
        chunks = [items[i : i + max_tiles] for i in range(0, len(items), max_tiles)]
        for idx, chunk in enumerate(chunks, start=1):
            if out_override and len(groups) == 1 and len(chunks) == 1:
                cand_out = Path(out_override)
                out_path = (cand_out if cand_out.is_absolute() else (path.parent / cand_out)).resolve()
                repo_res = repo.resolve()
                if not out_path.is_relative_to(repo_res):
                    raise ValidationError(f"unsafe montage --out path '{out_override}': must stay inside repository")
                rel_out = out_path.relative_to(repo_res).as_posix().lower()
                if rel_out.startswith(".git/") or (
                    rel_out.startswith(".agents/") and not rel_out.startswith(".agents/state/e2e/")
                ):
                    raise ValidationError(f"unsafe montage --out path '{out_override}': protected harness path")
            else:
                suffix = f"-{idx}" if len(chunks) > 1 else ""
                out_path = montage_dir / f"montage-{safe_group}{suffix}.png"
            tiles = [
                (f"{it['label'] + ' | ' if it['label'] else ''}{it['profile']}", it["path"])
                for it in chunk
            ]
            meta = build_contact_sheet(
                tiles,
                out_path,
                max_cols=min(effective_cols, len(tiles)),
                tile_width=tile_width,
                tile_height=tile_height,
            )
            meta["group"] = group_name
            created.append(meta)

    session["montages"] = created[-30:]
    _log(session, "montage", {"count": len(created), "sources": len(candidates)})
    _save(path, session)
    return {
        "status": "CREATED",
        "session_id": sid,
        "montage_count": len(created),
        "total_source_screenshots": len(candidates),
        "montages": created,
        "orchestrator_hint": (
            "Delegate montage PNG inspection to a read-only `research` subagent "
            "(let the main model choose subagent model and effort for visual accuracy) "
            "so the main Orchestrator context stays free of image tokens."
        ),
    }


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
    item = {
        "id": f"S{len(session['scenarios']) + 1}",
        "title": str(args.title)[:300],
        "status": "PENDING",
        "profile": _active_profile_label(session),
    }
    session["scenarios"].append(item)
    _save(path, session)
    return {"status": "ADDED", "scenario": item}


def _resolve_screenshot_arg(session: dict, raw: str | None) -> str:
    if not raw:
        return ""
    if raw == "1":
        shots = session.get("screenshots") or []
        return str(shots[-1].get("path") or "")[:400] if shots else ""
    return str(raw)[:400]


def cmd_step(repo: Path, args) -> dict:
    sid = _session_id(args)
    session, path = _load_session(repo, sid)
    item = _scenario(session, args.scenario)
    profile_label = _active_profile_label(session)
    item.update(
        status=args.status,
        observed=str(args.observed or "")[:600],
        profile=profile_label,
        recorded_at=utc_now(),
    )
    resolved_shot = _resolve_screenshot_arg(session, args.screenshot)
    if resolved_shot:
        item["screenshot"] = resolved_shot
    _save(path, session)
    pending = [s["id"] for s in session["scenarios"] if s["status"] == "PENDING"]
    return {"status": "RECORDED", "scenario": item, "remaining": pending}


def cmd_issue(repo: Path, args) -> dict:
    sid = _session_id(args)
    session, path = _load_session(repo, sid)
    if args.scenario:
        _scenario(session, args.scenario)

    issues_path = path.parent / "issues.json"
    if issues_path.is_file():
        payload = read_json(issues_path)
        issues = list(payload.get("issues") or []) if isinstance(payload, dict) else []
    else:
        issues = []

    foreground = str(session.get("foreground") or "")
    phone = _try_bound_phone(session)
    if phone is not None:
        try:
            foreground = phone.foreground() or foreground
        except ValidationError:
            pass

    active_profile = session.get("active_device_profile")
    profile_label = _active_profile_label(session)
    issue_id = f"ISS-{len(issues) + 1}"
    entry = {
        "id": issue_id,
        "severity": args.severity,
        "category": args.category,
        "title": str(args.title)[:240],
        "repro": str(args.repro)[:1200],
        "expected": str(args.expected or "")[:600],
        "actual": str(args.actual or "")[:600],
        "screenshot": _resolve_screenshot_arg(session, args.screenshot),
        "scenario": str(args.scenario or ""),
        "profile": profile_label,
        "device_profile": dict(active_profile) if isinstance(active_profile, dict) else {"label": profile_label},
        "foreground": foreground,
        "logged_at": utc_now(),
    }
    issues.append(entry)
    atomic_write_json(issues_path, {"schema_version": 2, "session_id": sid, "issues": issues})
    session["issue_count"] = len(issues)
    _log(session, "issue", {"id": issue_id, "severity": args.severity, "category": args.category, "profile": profile_label})
    _save(path, session)
    return {"status": "LOGGED", "issue": entry, "issues_file": str(issues_path), "issue_count": len(issues)}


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
    return {
        "state": session["state"],
        "profile_label": _active_profile_label(session),
        "profiles_tested": session.get("profiles_tested") or [],
        "virtual_clock": session.get("virtual_clock"),
        "issue_count": session.get("issue_count", 0),
        "pending_developer": session.get("pending_developer"),
        "scenarios": session["scenarios"],
        "session": str(path),
    }


def _md_cell(val: str) -> str:
    return str(val or "").replace("|", "/").replace("\r", " ").replace("\n", " ").strip()


def _md_shot_link(raw_path: str) -> str:
    cleaned = str(raw_path or "").strip()
    if not cleaned:
        return "—"
    p = Path(cleaned)
    return f"[{p.name}](file:///{p.as_posix()})"


def _load_issues(session_folder: Path) -> list[dict]:
    issues_path = session_folder / "issues.json"
    if not issues_path.is_file():
        return []
    try:
        data = read_json(issues_path)
        return list(data.get("issues") or []) if isinstance(data, dict) else []
    except (OSError, ValueError, ValidationError):
        return []


def _render_report_md(
    sid: str,
    session: dict,
    verdict: str,
    counts: dict,
    issues: list[dict],
    logcat_summary: dict,
    leak_summary: dict,
    profile_restore: dict,
    clock_reset: dict | None = None,
) -> str:
    profiles_tested = session.get("profiles_tested") or ([_active_profile_label(session)] if session.get("scenarios") else [])
    profiles_str = ", ".join(f"`{p}`" for p in profiles_tested) if profiles_tested else "`default`"
    a11y_summary = session.get("a11y_summary") or {}
    a11y_total = sum(int(v.get("total_unique", 0)) for v in a11y_summary.values() if isinstance(v, dict))
    issue_counts = {sev: sum(1 for i in issues if i.get("severity") == sev) for sev in ISSUE_SEVERITIES}
    crash_n = int(logcat_summary.get("crash_count", 0) or 0)
    anr_n = int(logcat_summary.get("anr_count", 0) or 0)
    serial_short = str(session.get("serial_sha256") or "")[:12]
    dev_label = str(session.get("device_model") or "Android device")
    if serial_short:
        dev_label = f"{dev_label} (`{serial_short}`)"

    lines = [
        f"# Phone QA Report — `{sid}`",
        "",
        "## Summary",
        "",
        f"- **Verdict**: **{verdict}**",
        f"- **Device**: {dev_label} | **API Level**: {session.get('api_level') or 'unknown'} | **App ID**: `{session.get('application_id') or ''}`",
        f"- **Profiles Tested**: {profiles_str}",
        (
            f"- **Scenarios**: PASS={counts.get('PASS', 0)}, FAIL={counts.get('FAIL', 0)}, "
            f"BLOCKED={counts.get('BLOCKED', 0)}, SKIPPED={counts.get('SKIPPED', 0)}"
        ),
        (
            f"- **Issues Logged**: {len(issues)} "
            f"(BLOCKER={issue_counts['BLOCKER']}, MAJOR={issue_counts['MAJOR']}, MINOR={issue_counts['MINOR']})"
        ),
        f"- **Logcat Crashes / ANRs**: {crash_n} crash(es), {anr_n} ANR(s) (`{logcat_summary.get('status', 'SKIPPED')}`)",
        f"- **LeakCanary**: `{leak_summary.get('status', 'SKIPPED')}` (leaks={leak_summary.get('leaks_detected', 0)})",
        f"- **A11Y Warnings (unique)**: {a11y_total}",
        f"- **Device Profile Restore**: `{profile_restore.get('status', 'NOOP')}`",
        *(
            [f"- **Virtual Clock Reset**: `{clock_reset.get('status', 'NOOP')}`"]
            if isinstance(clock_reset, dict) and clock_reset.get("status") not in (None, "NOOP")
            else []
        ),
        "",
        "## Scenarios",
        "",
        "| # | Profile | Scenario | Verdict | Observed | Screenshot |",
        "|---|---|---|---|---|---|",
    ]
    for s in session.get("scenarios") or []:
        lines.append(
            f"| {_md_cell(s.get('id', ''))} "
            f"| `{_md_cell(s.get('profile') or 'default')}` "
            f"| {_md_cell(s.get('title', ''))} "
            f"| {_md_cell(s.get('status', ''))} "
            f"| {_md_cell(s.get('observed', ''))} "
            f"| {_md_shot_link(s.get('screenshot', ''))} |"
        )

    lines.extend(["", "## Issues Found", ""])
    if not issues:
        lines.append("_No defects logged._")
    else:
        for sev in ISSUE_SEVERITIES:
            grouped = [i for i in issues if i.get("severity") == sev]
            if not grouped:
                continue
            lines.extend([f"### {sev} ({len(grouped)})", ""])
            for iss in grouped:
                lines.append(f"#### {iss.get('id')}: {iss.get('title')} (`{iss.get('category')}`)")
                meta_parts = [f"Profile: `{iss.get('profile') or 'default'}`"]
                if iss.get("scenario"):
                    meta_parts.append(f"Scenario: `{iss['scenario']}`")
                if iss.get("foreground"):
                    meta_parts.append(f"Activity: `{iss['foreground']}`")
                if iss.get("logged_at"):
                    meta_parts.append(f"At: `{iss['logged_at']}`")
                lines.append("- " + " | ".join(meta_parts))
                lines.append(f"- **Repro**: {iss.get('repro', '')}")
                if iss.get("expected"):
                    lines.append(f"- **Expected**: {iss['expected']}")
                if iss.get("actual"):
                    lines.append(f"- **Actual**: {iss['actual']}")
                if iss.get("screenshot"):
                    lines.append(f"- **Screenshot**: {_md_shot_link(iss['screenshot'])}")
                lines.append("")

    if a11y_summary:
        lines.extend([
            "## Accessibility & Layout Audit Summary (Zero-Token)",
            "",
            "| Profile | Unique Warnings | Small Targets (<48dp) | Missing Labels | Bounds | Overlaps | Untranslated (AR) |",
            "|---|---|---|---|---|---|---|",
        ])
        for prof, bucket in a11y_summary.items():
            if not isinstance(bucket, dict):
                continue
            bc = bucket.get("by_code") or {}
            lines.append(
                f"| `{_md_cell(prof)}` | {bucket.get('total_unique', 0)} "
                f"| {bc.get('SMALL_TOUCH_TARGET', 0)} "
                f"| {bc.get('MISSING_A11Y_LABEL', 0)} "
                f"| {bc.get('BOUNDS_ANOMALY', 0)} "
                f"| {bc.get('TEXT_OVERLAP', 0)} "
                f"| {bc.get('UNTRANSLATED_TEXT', 0)} |"
            )
        lines.append("")

    montages = session.get("montages") or []
    if montages:
        lines.extend(["## Visual Montages (Contact Sheets)", ""])
        for m in montages:
            if not isinstance(m, dict) or not m.get("path"):
                continue
            lines.append(
                f"- `{_md_cell(m.get('group', 'session'))}` ({m.get('tile_count', 0)} tile(s), "
                f"{m.get('width', 0)}x{m.get('height', 0)}): {_md_shot_link(m['path'])}"
            )
        lines.append("")

    lines.extend(["## Runtime Diagnostics (Logcat & LeakCanary)", ""])
    lines.append(f"- **Logcat Window**: `{logcat_summary.get('window', 'N/A')}` (`{logcat_summary.get('status', 'SKIPPED')}`)")
    for idx, block in enumerate(logcat_summary.get("fatals") or [], start=1):
        lines.extend(["", f"### Crash / ANR #{idx}", "```text", block, "```"])
    if logcat_summary.get("warnings"):
        lines.extend(["", "Recent Logcat Warnings:"])
        for w in logcat_summary["warnings"][:5]:
            lines.append(f"- `{w}`")
    lines.append("")
    lines.append(
        f"- **LeakCanary**: `{leak_summary.get('status', 'SKIPPED')}`"
        + (f" — {leak_summary.get('reason')}" if leak_summary.get("reason") else "")
    )
    if leak_summary.get("summary"):
        lines.extend(["```text", *leak_summary["summary"][:8], "```"])
    lines.append("")
    return "\n".join(lines)


def cmd_finish(repo: Path, args) -> dict:
    sid = _session_id(args)
    session, path = _load_session(repo, sid)
    open_items = [s["id"] for s in session["scenarios"] if s["status"] in ("PENDING", "WAITING_DEVELOPER")]
    if open_items and not args.force:
        raise ValidationError(f"scenarios without a result: {', '.join(open_items)}; record them or pass --force")

    phone = _try_bound_phone(session)
    if getattr(args, "keep_profile", False):
        profile_restore = {"status": "KEPT", "reason": "Skipped profile restore due to --keep-profile."}
    elif session.get("original_device_profile") and not session.get("profile_restored"):
        if phone is not None:
            try:
                profile_restore = _restore_device_profile(phone, session)
            except ValidationError as exc:
                profile_restore = {"status": "ERROR", "reason": str(exc)}
        else:
            profile_restore = {"status": "SKIPPED", "reason": "Phone disconnected; reconnect and run `e2e profile restore`."}
    else:
        profile_restore = {"status": "ALREADY_RESTORED" if session.get("profile_restored") else "NOOP"}

    vc = session.get("virtual_clock")
    if isinstance(vc, dict) and vc.get("active"):
        if phone is not None:
            try:
                clock_reset = _reset_virtual_clock(phone, session)
            except ValidationError as exc:
                clock_reset = {"status": "ERROR", "reason": str(exc)}
        else:
            clock_reset = {"status": "SKIPPED", "reason": "Phone disconnected; reconnect and run `e2e clock reset`."}
    else:
        clock_reset = {"status": "NOOP"}

    logcat_summary: dict = {"status": "SKIPPED", "crash_count": 0, "anr_count": 0, "total_fatals": 0, "fatals": [], "warnings": []}
    if phone is not None:
        try:
            from logcat_doctor import check_session_logcat
            logcat_summary = check_session_logcat(
                phone.serial,
                app_id=str(session.get("application_id") or ""),
                since_timestamp=str(session.get("device_started_at") or ""),
                adb_bin=phone.adb,
            )
        except (ImportError, OSError, ValueError) as exc:
            logcat_summary["reason"] = str(exc)
    session["logcat_check"] = logcat_summary

    leak_summary: dict = {"status": "SKIPPED", "leaks_detected": 0}
    try:
        from static_health_bridge import check_device_leaks
        leak_summary = check_device_leaks(
            repo,
            serial=phone.serial if phone is not None else None,
            application_id=str(session.get("application_id") or ""),
        )
        session["leak_check"] = leak_summary
    except (ImportError, OSError, ValueError):
        pass

    issues = _load_issues(path.parent)
    issues_summary = {
        "total": len(issues),
        **{sev: sum(1 for i in issues if i.get("severity") == sev) for sev in ISSUE_SEVERITIES},
    }

    counts = {status: sum(1 for s in session["scenarios"] if s["status"] == status) for status in (*STATUSES, "PENDING", "WAITING_DEVELOPER")}
    has_failure = (
        counts["FAIL"] > 0
        or issues_summary["BLOCKER"] > 0
        or issues_summary["MAJOR"] > 0
        or int(logcat_summary.get("total_fatals", 0) or 0) > 0
        or leak_summary.get("status") == "LEAK_DETECTED"
    )
    verdict = (
        "FAIL" if has_failure
        else "BLOCKED" if (counts["BLOCKED"] or counts["PENDING"] or counts["WAITING_DEVELOPER"])
        else "PASS"
    )
    session.update(state="FINISHED", finished_at=utc_now(), verdict=verdict, counts=counts, issues_summary=issues_summary)

    report_text = _render_report_md(
        sid, session, verdict, counts, issues, logcat_summary, leak_summary, profile_restore, clock_reset=clock_reset
    )
    report = path.parent / "report.md"
    report.write_text(report_text, encoding="utf-8", newline="\n")
    _save(path, session)

    issues_file = path.parent / "issues.json"
    return {
        "status": verdict,
        "session_id": sid,
        "counts": counts,
        "issues_summary": issues_summary,
        "a11y_summary": session.get("a11y_summary") or {},
        "logcat_check": logcat_summary,
        "leak_check": leak_summary,
        "profile_restore": profile_restore,
        "clock_reset": clock_reset,
        "report": str(report),
        "issues_file": str(issues_file) if issues_file.is_file() else "",
        "export_maestro_command": f"python .agents/harness.py maestro export-e2e --session {sid}",
    }


def parse_gfxinfo_output(raw: str) -> dict:
    """Parse `adb shell dumpsys gfxinfo <pkg> framestats` summary metrics deterministically."""
    text = str(raw or "")
    total_m = re.search(r"Total frames rendered:\s*(\d+)", text)
    janky_m = re.search(r"Janky frames:\s*(\d+)\s*\(([0-9.]+)%\)", text)
    p50_m = re.search(r"50th percentile:\s*([0-9.]+)ms", text)
    p90_m = re.search(r"90th percentile:\s*([0-9.]+)ms", text)
    p95_m = re.search(r"95th percentile:\s*([0-9.]+)ms", text)
    p99_m = re.search(r"99th percentile:\s*([0-9.]+)ms", text)

    total_frames = int(total_m.group(1)) if total_m else 0
    janky_frames = int(janky_m.group(1)) if janky_m else 0
    janky_pct = round(float(janky_m.group(2)), 2) if janky_m else 0.0
    p50_ms = float(p50_m.group(1)) if p50_m else None
    p90_ms = float(p90_m.group(1)) if p90_m else None
    p95_ms = float(p95_m.group(1)) if p95_m else None
    p99_ms = float(p99_m.group(1)) if p99_m else None

    if total_frames <= 0:
        return {
            "status": "NO_FRAMES",
            "total_frames": 0,
            "janky_frames": 0,
            "janky_pct": 0.0,
            "p50_ms": p50_ms,
            "p90_ms": p90_ms,
            "p95_ms": p95_ms,
            "p99_ms": p99_ms,
            "jank_warning": False,
        }

    jank_warning = (janky_pct > 5.0) or (p95_ms is not None and p95_ms > 16.6)
    return {
        "status": "PERF_JANK_HIGH" if jank_warning else "OK",
        "total_frames": total_frames,
        "janky_frames": janky_frames,
        "janky_pct": janky_pct,
        "p50_ms": p50_ms,
        "p90_ms": p90_ms,
        "p95_ms": p95_ms,
        "p99_ms": p99_ms,
        "jank_warning": jank_warning,
    }


def cmd_perf(repo: Path, args) -> dict:
    sub = args.subaction or "capture"
    serial, info = _bound_device(repo, args.serial)
    phone = Phone(serial, info["application_id"], info["target_user"])
    if sub == "reset":
        phone.call(["shell", "dumpsys", "gfxinfo", phone.package, "reset"], 15)
        return {"status": "OK", "action": "reset", "package": phone.package, "serial": serial}

    raw = phone.call(["shell", "dumpsys", "gfxinfo", phone.package, "framestats"], 20)
    metrics = parse_gfxinfo_output(raw)
    label = str(args.label or "screen").strip() or "screen"
    metrics["label"] = label
    metrics["package"] = phone.package
    metrics["serial"] = serial

    sid = _session_id(args)
    spath = session_dir(repo, sid) / "session.json"
    if spath.is_file():
        session = read_json(spath)
        captures = list(session.get("perf_captures") or [])
        captures.append({"captured_at": utc_now(), **metrics})
        session["perf_captures"] = captures[-60:]
        _save(spath, session)

    if getattr(args, "record_ledger", False):
        import qa_ledger
        qa_ledger.record_perf_baseline(repo, label, metrics)
        metrics["ledger_recorded"] = True

    return metrics


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "action",
        choices=(
            "start", "profile", "clock", "observe", "tap", "type", "key", "swipe", "wait",
            "restart", "screenshot", "montage", "perf", "add", "step", "result", "issue",
            "need-developer", "resume", "status", "finish",
        ),
    )
    parser.add_argument(
        "subaction",
        nargs="?",
        default=None,
        help="Subcommand for `profile` (set|restore|status), `clock` (set|reset|status), or `perf` (reset|capture)",
    )
    parser.add_argument("--repo", type=Path, default=Path(os.environ.get("HARNESS_REPO") or Path(__file__).resolve().parents[2]))
    parser.add_argument("--session", default="default", help="E2E session name")
    parser.add_argument("--task-id", "--task", dest="task_id", default="")
    parser.add_argument("--serial", default=None)
    parser.add_argument("--restart", action="store_true")
    parser.add_argument("--screenshot", nargs="?", const="1", default=None)
    parser.add_argument("--compact", action="store_true", help="observe: concise UTF-8 output (or compact JSON with --json) keeping only interactive/text/desc elements")
    parser.add_argument("--max-nodes", dest="max_nodes", type=int, help=f"observe: max serialized UI nodes (default {MAX_NODES}, 1..500)")
    parser.add_argument("--label", help="observe/screenshot/montage: semantic screen tag (e.g. home, details)")
    parser.add_argument("--max-tiles", dest="max_tiles", type=int, default=None, help="montage: max tiles per sheet (1..8, default 4)")
    parser.add_argument("--files", dest="files", nargs="+", action="extend", default=None, help="montage: explicit PNG paths or session screens/ basenames in exact tile order")
    parser.add_argument("--exclude", dest="exclude", action="append", default=[], help="montage: filename or substring to exclude (repeatable or comma-separated)")
    parser.add_argument("--cols", dest="cols", type=int, default=None, help="montage: columns per sheet (1..8, default min(max_tiles, 4))")
    parser.add_argument("--tile-width", dest="tile_width", type=int, default=360, help="montage: tile width in px")
    parser.add_argument("--out", help="montage: optional output PNG path")
    parser.add_argument("--resource-id")
    parser.add_argument("--text")
    parser.add_argument("--desc")
    parser.add_argument("--index", type=int)
    parser.add_argument("--x", type=int)
    parser.add_argument("--y", type=int)
    parser.add_argument("--value", help="type: text to enter")
    parser.add_argument("--clear", action="store_true", help="type: select-all and clear focused field before typing")
    parser.add_argument("--name", choices=sorted(KEYS))
    parser.add_argument("--direction", choices=("up", "down", "left", "right"))
    parser.add_argument("--seconds", type=float)
    parser.add_argument("--until-text")
    parser.add_argument("--until-id")
    parser.add_argument("--scenario")
    parser.add_argument("--status", "--verdict", dest="status", choices=STATUSES)
    parser.add_argument("--observed", "--evidence", dest="observed")
    parser.add_argument("--title")
    parser.add_argument("--ask")
    parser.add_argument("--locale", help="profile set: BCP-47 locale tag (e.g. ar, en) or default")
    parser.add_argument("--theme", choices=PROFILE_THEMES, help="profile set: UI night mode")
    parser.add_argument("--font-scale", dest="font_scale", help="profile set: system font_scale (0.85..2.0)")
    parser.add_argument("--high-contrast", dest="high_contrast", choices=PROFILE_HIGH_CONTRAST, help="profile set: high text contrast")
    parser.add_argument("--settle-ms", dest="settle_ms", type=int, default=0, help="profile set: milliseconds to wait after applying profile changes (0..15000, default 0)")
    parser.add_argument("--wait-stable", dest="wait_stable", action="store_true", help="profile set: poll UI hierarchy briefly until ui_hash stabilizes on a non-splash screen")
    parser.add_argument("--offset-days", dest="offset_days", type=int, default=None, help="clock set: unbounded day offset from real time (e.g. 1, 7, 61, 280, 365, -7)")
    parser.add_argument("--iso", dest="iso", default=None, help="clock set: exact ISO-8601 UTC timestamp (e.g. 2027-02-08T04:00:00Z)")
    parser.add_argument("--package", dest="package", default=None, help="clock set/reset: optional Android package override")
    parser.add_argument("--keep-profile", action="store_true", help="finish: keep active device QA profile without auto-restore")
    parser.add_argument("--record-ledger", dest="record_ledger", action="store_true", help="perf capture: persist gfxinfo baseline into qa-ledger.json")
    parser.add_argument("--severity", choices=ISSUE_SEVERITIES, help="issue: defect severity")
    parser.add_argument("--category", choices=ISSUE_CATEGORIES, help="issue: defect category")
    parser.add_argument("--repro", help="issue: reproduction steps")
    parser.add_argument("--expected", help="issue: expected behavior")
    parser.add_argument("--actual", help="issue: actual behavior")
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--json", action="store_true")
    return parser


def main(argv=None) -> int:
    _ensure_utf8_streams()
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.action == "profile":
        if args.subaction not in (None, "set", "restore", "status"):
            parser.error(f"profile subcommand must be set, restore, or status (got '{args.subaction}')")
    elif args.action == "clock":
        if args.subaction not in (None, "set", "reset", "status"):
            parser.error(f"clock subcommand must be set, reset, or status (got '{args.subaction}')")
    elif args.action == "perf":
        if args.subaction not in (None, "reset", "capture"):
            parser.error(f"perf subcommand must be reset or capture (got '{args.subaction}')")
    elif args.subaction is not None:
        parser.error(f"unexpected positional argument '{args.subaction}' for action '{args.action}'")

    if args.action == "type" and args.value is None and args.text and not (args.resource_id or args.desc):
        args.value, args.text = args.text, None
    required = {
        "key": "name",
        "swipe": "direction",
        "step": "scenario",
        "result": "scenario",
        "need-developer": "scenario",
        "add": "title",
    }
    if args.action in required and not getattr(args, required[args.action]):
        parser.error(f"{args.action} requires --{required[args.action]}")
    if args.action in ("step", "result") and not args.status:
        parser.error(f"{args.action} requires --status/--verdict")
    if args.action == "need-developer" and not args.ask:
        parser.error("need-developer requires --ask")
    if args.action == "issue":
        for req in ("severity", "category", "title", "repro"):
            if not getattr(args, req):
                parser.error(f"issue requires --{req}")

    handlers = {
        "start": cmd_start,
        "profile": cmd_profile,
        "clock": cmd_clock,
        "observe": cmd_observe,
        "tap": cmd_tap,
        "type": cmd_type,
        "key": cmd_key,
        "swipe": cmd_swipe,
        "wait": cmd_wait,
        "restart": cmd_restart,
        "screenshot": cmd_screenshot,
        "montage": cmd_montage,
        "perf": cmd_perf,
        "add": cmd_add,
        "step": cmd_step,
        "result": cmd_step,
        "issue": cmd_issue,
        "need-developer": cmd_need_developer,
        "resume": cmd_resume,
        "status": cmd_status,
        "finish": cmd_finish,
    }
    repo = args.repo.resolve()
    try:
        result = handlers[args.action](repo, args)
        if args.action == "observe" and getattr(args, "compact", False):
            if getattr(args, "json", False):
                print(json.dumps(_compact_observe_payload(result), ensure_ascii=False, separators=(",", ":")))
            else:
                print(_format_compact_observe(result))
        else:
            print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    except (OSError, ValidationError) as exc:
        message = str(exc)
        print(json.dumps({"status": "ENV_BLOCKED" if message.startswith("ENV_BLOCKED") else "ERROR", "reason": message}, ensure_ascii=False))
        return 30 if message.startswith("ENV_BLOCKED") else 1


if __name__ == "__main__":
    raise SystemExit(main())
