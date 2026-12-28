"""Static UI, Navigation, Overlay, Component, State & Preview Extractor for UI Neural Map.

Zero external dependencies (Python 3.10+ stdlib only). Extracts a deterministic,
code-grounded neural topology of an Android/KMP repository:
  - Screens (Compose *Screen/*Page/*Route, NavHost targets, Activity/Fragment/XML)
  - Overlays (Dialog, AlertDialog, ModalBottomSheet, DropdownMenu, Popup, *Dialog/*Sheet)
  - Reusable Components (non-primitive @Composable functions used by screens/overlays)
  - UI States (sealed interface/class UiState variants + state data class flags)
  - Navigation edges (Compose Nav2, Nav3, Voyager, Decompose, XML nav graphs)
  - Overlay trigger edges (OPENS_OVERLAY) & component composition edges (USES_COMPONENT)
  - @Preview & @PreviewParameter mappings + MISSING_PREVIEW / MISSING_STATE_PREVIEW gaps
  - 1-hop visual dependency fingerprints (own_sha256 + visual_sha256)
"""
from __future__ import annotations

import hashlib
import os
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from _graph_core import strip_comments_and_strings  # noqa: E402
from _repo_files import repo_glob  # noqa: E402

SCHEMA_VERSION = 1

_SKIP_PARTS = frozenset({
    ".git", ".gradle", "build", ".harness-backup", ".harness-recovery",
    "node_modules", "__pycache__", ".idea", ".agents", "dist", "out",
    "Pods", "DerivedData", ".kotlin",
})
_TEST_SOURCE_PARTS = frozenset({
    "test", "tests", "androidtest", "commontest", "iostest", "jvmtest",
    "testfixtures", "sharedtest", "instrumentationtest", "androidunittest",
    "androidhosttest",
})

# Standard Jetpack Compose / Material / Foundation primitives excluded from project COMPONENT nodes.
_COMPOSE_PRIMITIVES = frozenset({
    "Box", "BoxWithConstraints", "Column", "Row", "Spacer", "Surface", "Scaffold",
    "LazyColumn", "LazyRow", "LazyVerticalGrid", "LazyHorizontalGrid",
    "LazyVerticalStaggeredGrid", "FlowRow", "FlowColumn", "HorizontalPager", "VerticalPager",
    "Text", "BasicText", "BasicTextField", "TextField", "OutlinedTextField",
    "Icon", "IconButton", "FilledIconButton", "OutlinedIconButton", "IconToggleButton",
    "Image", "AsyncImage", "SubcomposeAsyncImage", "Canvas",
    "Button", "ElevatedButton", "FilledTonalButton", "OutlinedButton", "TextButton",
    "FloatingActionButton", "ExtendedFloatingActionButton", "SmallFloatingActionButton",
    "LargeFloatingActionButton", "Card", "ElevatedCard", "OutlinedCard",
    "TopAppBar", "CenterAlignedTopAppBar", "MediumTopAppBar", "LargeTopAppBar",
    "BottomAppBar", "NavigationBar", "NavigationBarItem", "NavigationRail", "NavigationRailItem",
    "NavigationDrawerItem", "ModalNavigationDrawer", "PermanentNavigationDrawer",
    "Tab", "TabRow", "ScrollableTabRow", "PrimaryTabRow", "SecondaryTabRow",
    "Divider", "HorizontalDivider", "VerticalDivider",
    "Checkbox", "TriStateCheckbox", "Switch", "RadioButton", "Slider", "RangeSlider",
    "AssistChip", "FilterChip", "InputChip", "SuggestionChip", "ElevatedAssistChip",
    "ElevatedFilterChip", "ElevatedSuggestionChip", "Badge", "BadgedBox",
    "CircularProgressIndicator", "LinearProgressIndicator", "PullToRefreshBox",
    "Snackbar", "SnackbarHost", "ListItem", "AnimatedVisibility", "AnimatedContent",
    "Crossfade", "CompositionLocalProvider", "ProvideTextStyle", "LaunchedEffect",
    "DisposableEffect", "SideEffect", "ProduceState", "Key", "MovableContentOf",
    "AndroidView", "AndroidViewBinding", "NavHost", "NavDisplay", "BackHandler",
    "SwipeToDismissBox", "TooltipBox", "PlainTooltip", "RichTooltip",
    "DatePicker", "TimePicker", "SearchBar", "DockedSearchBar", "SegmentedButton",
    "SingleChoiceSegmentedButtonRow", "MultiChoiceSegmentedButtonRow",
    "AlertDialog", "Dialog", "BasicAlertDialog", "ModalBottomSheet", "BottomSheetScaffold",
    "DropdownMenu", "DropdownMenuItem", "ExposedDropdownMenuBox", "Popup",
})

_INLINE_OVERLAY_CALLS = (
    "ModalBottomSheet",
    "AlertDialog",
    "BasicAlertDialog",
    "Dialog",
    "DropdownMenu",
    "Popup",
)

_SCREEN_SUFFIXES = ("Screen", "Page", "Route", "Destination", "Activity", "Fragment")
_OVERLAY_SUFFIXES = ("Dialog", "AlertDialog", "BottomSheet", "Sheet", "Popup", "Modal", "Overlay", "Drawer")
_NON_NODE_SUFFIXES = (
    "Preview", "Previews", "PreviewProvider", "Provider", "State", "UiState",
    "Event", "Intent", "Effect", "Action", "ViewModel", "ScreenModel", "Theme",
    "Colors", "Typography", "Shapes", "Tokens", "Style", "Defaults", "Mapper",
)

_PACKAGE_RE = re.compile(r"^\s*package\s+([A-Za-z0-9_.]+)", re.MULTILINE)
_IMPORT_RE = re.compile(r"^\s*import\s+([A-Za-z0-9_.*]+)", re.MULTILINE)
_KOTLIN_FUN_MODIFIERS = frozenset({
    "public", "private", "internal", "protected", "expect", "actual",
    "inline", "open", "override", "final", "operator", "infix", "suspend", "tailrec",
})
_FUN_SIG_AFTER_KEYWORD_RE = re.compile(
    r"(?:<[^>\r\n]+>\s+)?(?:[A-Za-z0-9_.<>?]+\.)?([A-Za-z0-9_]+)\s*\("
)
_TYPE_IDENT_RE = re.compile(r"\b([A-Z][A-Za-z0-9_]{1,})\b")
_PREVIEW_PARAM_RE = re.compile(
    r"@PreviewParameter\s*\(\s*([A-Za-z0-9_.]+)::class",
)
_CLASS_HOST_RE = re.compile(
    r"\bclass\s+([A-Za-z0-9_]+)\b[^{;\n]*:\s*([^\n{=]+)",
)
_JAVA_CLASS_HOST_RE = re.compile(
    r"\bclass\s+([A-Za-z0-9_]+)\b[^{;\n]*\bextends\s+([A-Za-z0-9_.<>]+)",
)
_XML_LAYOUT_REF_RE = re.compile(r"\bR\.layout\.([a-z][a-z0-9_]*)\b")
_VIEW_BINDING_RE = re.compile(r"\b((?:Activity|Fragment|Dialog|BottomSheet|Layout|Item|View|Include)[A-Z][A-Za-z0-9_]*)Binding\b")
_INTENT_TARGET_RE = re.compile(r"\bIntent\s*\([^)\n]{0,120}\b([A-Z][A-Za-z0-9_]*Activity)(?:::class(?:\.java)?|\.class)\b")
_DIALOG_SHOW_RE = re.compile(r"\b([A-Z][A-Za-z0-9_]*(?:DialogFragment|BottomSheetDialogFragment|Dialog|Sheet))\s*\([^)\n]{0,80}\)\s*\.show\s*\(")
_XML_STRING_REF_RE = re.compile(r"@string/([A-Za-z0-9_]+)")
_XML_LAYOUT_ATTR_RE = re.compile(r"@layout/([a-z][a-z0-9_]*)")
_XML_SCROLLABLE_TAGS = frozenset({"ScrollView", "NestedScrollView", "RecyclerView", "ListView", "ViewPager2"})
_XML_STANDARD_PREFIXES = (
    "android.", "androidx.", "com.google.", "com.airbnb.", "com.facebook.",
    "io.", "org.", "kotlin.", "kotlinx.", "java.", "javax.",
)
_SEALED_STATE_RE = re.compile(
    r"\bsealed\s+(?:interface|class)\s+([A-Za-z0-9_]*(?:UiState|ViewState|State))\b",
)
_DATA_STATE_HEAD_RE = re.compile(
    r"\bdata\s+class\s+([A-Za-z0-9_]*(?:UiState|ViewState|State))\s*\(",
)
_NAV_COMPOSABLE_STR_RE = re.compile(
    r'\bcomposable\s*\(\s*(?:route\s*=\s*)?(?:"([^"]+)"|([A-Za-z0-9_.]+))',
)
_NAV_COMPOSABLE_TYPED_RE = re.compile(
    r"\b(?:composable|dialog|bottomSheet|entry)\s*<\s*([A-Za-z0-9_.]+)\s*>",
)
_NAV_CALL_RE = re.compile(
    r'\b(?:navigate|push|replace|replaceAll|bringToFront)\s*\(\s*(?:"([^"]+)"|([A-Za-z0-9_.]+))',
)
_VM_BIND_RE = re.compile(
    r"\b([A-Za-z0-9_]+(?:ViewModel|ScreenModel))\b",
)
_STRING_REF_RE = re.compile(r"\b(?:R\.string|Res\.string)\.([A-Za-z0-9_]+)")
_CALL_IDENT_RE = re.compile(r"\b([A-Z][A-Za-z0-9_]{1,})\s*(?:<[^>\n]+>)?\s*\(")
_SAFE_SLUG_RE = re.compile(r"[^a-z0-9]+")


def slugify(raw: str, max_len: int = 44) -> str:
    cleaned = _SAFE_SLUG_RE.sub("-", str(raw or "").strip().lower()).strip("-")
    if not cleaned:
        cleaned = "node"
    if len(cleaned) <= max_len:
        return cleaned
    return cleaned[:max_len].rstrip("-")


def safe_artifact_stem(node_id: str, state_name: str, mode_id: str, extra: str = "") -> str:
    """Windows MAX_PATH-safe deterministic filename stem (<slug>__<state>__<mode>__<hash8>)."""
    material = f"{node_id}|{state_name}|{mode_id}|{extra}"
    digest8 = hashlib.sha256(material.encode("utf-8")).hexdigest()[:8]
    s_node = slugify(node_id.split(".")[-1], max_len=28)
    s_state = slugify(state_name or "default", max_len=16)
    s_mode = slugify(mode_id or "default", max_len=16)
    return f"{s_node}__{s_state}__{s_mode}__{digest8}"


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _sha256_file(path: Path) -> str:
    try:
        return _sha256_bytes(path.read_bytes())
    except OSError:
        return ""


def _is_skipped_or_test(path: Path, repo: Path) -> bool:
    try:
        rel = path.relative_to(repo)
    except ValueError:
        return True
    parts_low = [p.lower() for p in rel.parts]
    if any(p in _SKIP_PARTS for p in rel.parts):
        return True
    for idx, part in enumerate(parts_low):
        if part == "src" and idx + 1 < len(parts_low) and parts_low[idx + 1] in _TEST_SOURCE_PARTS:
            return True
    return False


def _module_for_rel(rel_posix: str) -> str:
    parts = [p for p in rel_posix.split("/") if p]
    if "src" in parts:
        idx = parts.index("src")
        if idx == 0:
            return ":"
        return ":" + ":".join(parts[:idx])
    return ":app"


def _find_matching_delim(text: str, start: int, open_ch: str, close_ch: str) -> int:
    """Return index of matching closing delimiter (or -1) skipping strings/comments."""
    n = len(text)
    if start < 0 or start >= n or text[start] != open_ch:
        return -1
    depth = 0
    i = start
    while i < n:
        ch = text[i]
        if ch == "/" and i + 1 < n and text[i + 1] == "/":
            nl = text.find("\n", i)
            i = n if nl == -1 else nl + 1
            continue
        if ch == "/" and i + 1 < n and text[i + 1] == "*":
            end = text.find("*/", i + 2)
            i = n if end == -1 else end + 2
            continue
        if text[i : i + 3] == '"""':
            end = text.find('"""', i + 3)
            i = n if end == -1 else end + 3
            continue
        if ch == '"':
            i += 1
            while i < n:
                if text[i] == "\\" and i + 1 < n:
                    i += 2
                    continue
                if text[i] == '"' or text[i] == "\n":
                    i += 1
                    break
                i += 1
            continue
        if ch == open_ch:
            depth += 1
        elif ch == close_ch:
            depth -= 1
            if depth == 0:
                return i
        i += 1
    return -1


def _extract_func_signature_and_body(text: str, open_paren_idx: int) -> tuple[str, str, int]:
    """Return `(params_text, body_text, end_idx)` for a Kotlin function starting at `(`."""
    close_paren = _find_matching_delim(text, open_paren_idx, "(", ")")
    if close_paren == -1:
        return "", "", open_paren_idx
    params = text[open_paren_idx + 1 : close_paren]
    i = close_paren + 1
    n = len(text)
    # Skip optional return type `: ReturnType` until `{` or `=`
    while i < n and text[i] not in "{=\n":
        i += 1
    while i < n and text[i] in " \t\r\n":
        i += 1
    if i < n and text[i] == "{":
        close_brace = _find_matching_delim(text, i, "{", "}")
        if close_brace != -1:
            return params, text[i + 1 : close_brace], close_brace
    if i < n and text[i] == "=":
        # Expression-body function until blank line or next top-level annotation/fun
        end_m = re.search(r"\n(?=@|fun\b|private\b|internal\b|public\b|class\b|object\b|sealed\b|data\b)", text[i:])
        end_idx = i + end_m.start() if end_m else min(n, i + 1200)
        return params, text[i + 1 : end_idx], end_idx
    return params, "", close_paren


def _walk_repo_ui_files(repo: Path) -> tuple[list[Path], list[Path], list[Path], list[Path], bool]:
    """Single-pass pruned os.walk collecting non-test .kt/.java files, XML nav/layout graphs, and RTL marker."""
    kt_files: list[Path] = []
    java_files: list[Path] = []
    nav_xmls: list[Path] = []
    layout_xmls: list[Path] = []
    has_rtl = False
    repo_str = str(repo)

    for root, dirs, files in os.walk(repo_str):
        root_name = os.path.basename(root).lower()
        # Prune skipped/build/VCS/test directories IN PLACE so os.walk never descends into build/ or .gradle/
        if root_name == "src":
            dirs[:] = [
                d for d in dirs
                if d not in _SKIP_PARTS and d.lower() not in _TEST_SOURCE_PARTS
            ]
        else:
            dirs[:] = [d for d in dirs if d not in _SKIP_PARTS]

        if not has_rtl and (
            root_name.startswith("values-ar")
            or root_name.startswith("values-iw")
            or root_name.startswith("values-he")
        ):
            if any(f.endswith(".xml") for f in files):
                has_rtl = True

        parent_name = os.path.basename(os.path.dirname(root)).lower()
        is_nav_dir = root_name == "navigation" and parent_name == "res"
        is_layout_dir = (root_name == "layout" or root_name.startswith("layout-")) and parent_name == "res"
        for fname in files:
            if fname.endswith(".kt"):
                kt_files.append(Path(root) / fname)
            elif fname.endswith(".java"):
                java_files.append(Path(root) / fname)
            elif is_nav_dir and fname.endswith(".xml"):
                nav_xmls.append(Path(root) / fname)
            elif is_layout_dir and fname.endswith(".xml"):
                layout_xmls.append(Path(root) / fname)

    kt_files.sort()
    java_files.sort()
    nav_xmls.sort()
    layout_xmls.sort()
    return kt_files, java_files, nav_xmls, layout_xmls, has_rtl


def detect_rtl_support(repo: Path) -> bool:
    """Detect Arabic/RTL resources across Android `res/values-ar*` and KMP `composeResources/values-ar*`."""
    _kts, _javas, _navs, _layouts, has_rtl = _walk_repo_ui_files(Path(repo).resolve())
    return has_rtl


def detect_theme_files(repo: Path) -> list[str]:
    """Locate Compose Theme / Color / Typography / Design System token files for visual dependency hashing."""
    repo = Path(repo).resolve()
    kt_files, _javas, _navs, _layouts, _rtl = _walk_repo_ui_files(repo)
    hits: list[str] = []
    for path in kt_files:
        low = path.name.lower()
        rel = path.relative_to(repo).as_posix()
        if (
            low.endswith(("theme.kt", "color.kt", "colors.kt", "typography.kt", "type.kt", "tokens.kt", "palette.kt"))
            or "/theme/" in rel.lower()
            or "/designsystem/theme/" in rel.lower()
        ):
            hits.append(rel)
    return sorted(set(hits))[:30]


def detect_ui_packages(repo: Path) -> list[str]:
    """Detect minimal root package prefixes containing `@Composable`, `@Preview`, or Activity/Fragment hosts."""
    repo = Path(repo).resolve()
    kt_files, java_files, _navs, _layouts, _rtl = _walk_repo_ui_files(repo)
    pkgs: set[str] = set()
    for path in kt_files:
        try:
            txt = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        if "@Composable" not in txt and "@Preview" not in txt and "Activity" not in txt and "Fragment" not in txt:
            continue
        m = _PACKAGE_RE.search(txt)
        if m:
            parts = m.group(1).split(".")
            pkgs.add(".".join(parts[:3]) if len(parts) >= 3 else m.group(1))
    if not pkgs:
        for path in java_files:
            try:
                txt = path.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            if "Activity" not in txt and "Fragment" not in txt:
                continue
            m = _PACKAGE_RE.search(txt)
            if m:
                parts = m.group(1).split(".")
                pkgs.add(".".join(parts[:3]) if len(parts) >= 3 else m.group(1))
    return sorted(pkgs)


def _classify_composable(name: str, rel_path: str, body: str) -> str:
    """Classify a non-preview `@Composable` into SCREEN, OVERLAY, or COMPONENT."""
    if name.endswith(_OVERLAY_SUFFIXES):
        return "OVERLAY"
    if name.endswith(("Screen", "Page", "Route", "Destination")):
        return "SCREEN"
    rel_low = rel_path.replace("\\", "/").lower()
    if "/dialog" in rel_low or "/sheet" in rel_low or "/modal" in rel_low:
        if any(tok in name for tok in ("Dialog", "Sheet", "Modal", "Popup")):
            return "OVERLAY"
    # If the composable directly wraps ModalBottomSheet/AlertDialog/Dialog as its top construct
    body_stripped = strip_comments_and_strings(body).lstrip()
    if re.match(r"^(?:AlertDialog|BasicAlertDialog|Dialog|ModalBottomSheet|Popup)\s*\(", body_stripped):
        return "OVERLAY"
    return "COMPONENT"


def _iter_annotated_functions(raw: str) -> list[tuple[int, str, int, str, set[str]]]:
    """Strictly O(n) single-pass scanner for annotated Kotlin `fun` declarations (zero regex backtracking).

    Skips comments and string literals, handles arbitrary nested parentheses in `@Preview(...)` /
    `@OptIn(...)` / `@Suppress(...)`, and yields `(decl_start, fn_name, open_paren_idx, ann_block, modifiers)`.
    """
    n = len(raw)
    i = 0
    results: list[tuple[int, str, int, str, set[str]]] = []
    ann_start = -1
    ann_end = -1
    modifiers: set[str] = set()

    while i < n:
        ch = raw[i]
        # Skip whitespace (preserves current annotation/modifier chain)
        if ch in " \t\r\n":
            i += 1
            continue
        # Skip line comments
        if ch == "/" and i + 1 < n and raw[i + 1] == "/":
            nl = raw.find("\n", i + 2)
            i = n if nl == -1 else nl + 1
            continue
        # Skip block comments
        if ch == "/" and i + 1 < n and raw[i + 1] == "*":
            end = raw.find("*/", i + 2)
            i = n if end == -1 else end + 2
            continue
        # Skip triple-quoted strings (resets annotation chain)
        if raw[i : i + 3] == '"""':
            end = raw.find('"""', i + 3)
            i = n if end == -1 else end + 3
            ann_start = -1
            modifiers.clear()
            continue
        # Skip double-quoted strings (resets annotation chain)
        if ch == '"':
            i += 1
            while i < n:
                if raw[i] == "\\" and i + 1 < n:
                    i += 2
                    continue
                if raw[i] == '"' or raw[i] == "\n":
                    i += 1
                    break
                i += 1
            ann_start = -1
            modifiers.clear()
            continue
        # Skip char literals
        if ch == "'":
            i += 1
            while i < n:
                if raw[i] == "\\" and i + 1 < n:
                    i += 2
                    continue
                if raw[i] == "'" or raw[i] == "\n":
                    i += 1
                    break
                i += 1
            ann_start = -1
            modifiers.clear()
            continue

        # Annotation `@Target` or `@useSite:Target(...)`
        if ch == "@":
            start_this = i
            j = i + 1
            while j < n and (raw[j].isalnum() or raw[j] in "_.:"):
                j += 1
            if j == i + 1:
                i += 1
                continue
            # Optional balanced annotation argument list `(...)`
            k = j
            while k < n and raw[k] in " \t":
                k += 1
            if k < n and raw[k] == "(":
                close_p = _find_matching_delim(raw, k, "(", ")")
                j = (close_p + 1) if close_p != -1 else (k + 1)
            if ann_start == -1:
                ann_start = start_this
                modifiers.clear()
            ann_end = j
            i = j
            continue

        # Identifier / keyword
        if ch.isalpha() or ch == "_":
            j = i + 1
            while j < n and (raw[j].isalnum() or raw[j] == "_"):
                j += 1
            word = raw[i:j]
            if ann_start != -1:
                if word in _KOTLIN_FUN_MODIFIERS:
                    modifiers.add(word)
                    i = j
                    continue
                if word == "fun":
                    k = j
                    while k < n and raw[k] in " \t\r\n":
                        k += 1
                    sig_m = _FUN_SIG_AFTER_KEYWORD_RE.match(raw, k)
                    if sig_m:
                        fn_name = sig_m.group(1)
                        open_paren = sig_m.end() - 1
                        ann_block = raw[ann_start:ann_end]
                        results.append((ann_start, fn_name, open_paren, ann_block, set(modifiers)))
                        i = sig_m.end()
                    else:
                        i = j
                    ann_start = -1
                    modifiers.clear()
                    continue
                # Any other keyword/identifier breaks the annotation chain (e.g. @Serializable class / @Inject val)
                ann_start = -1
                modifiers.clear()
            i = j
            continue

        # Any other punctuation breaks the annotation chain
        ann_start = -1
        modifiers.clear()
        i += 1

    return results


def _parse_preview_annotations(ann_block: str) -> list[dict[str, Any]]:
    """Linear O(n) parser for all `@Preview(...)` and custom `*Preview*` annotations on a function."""
    results: list[dict[str, Any]] = []
    n = len(ann_block)
    i = 0
    while i < n:
        at_idx = ann_block.find("@", i)
        if at_idx == -1:
            break
        j = at_idx + 1
        while j < n and (ann_block[j].isalnum() or ann_block[j] in "_.:"):
            j += 1
        full_ann = ann_block[at_idx + 1 : j]
        ann_name = full_ann.split(":")[-1].split(".")[-1]
        k = j
        while k < n and ann_block[k] in " \t":
            k += 1
        args_raw = ""
        if k < n and ann_block[k] == "(":
            close_p = _find_matching_delim(ann_block, k, "(", ")")
            if close_p != -1:
                args_raw = ann_block[k + 1 : close_p]
                i = close_p + 1
            else:
                i = k + 1
        else:
            i = j

        if "Preview" not in ann_name and "preview" not in ann_name.lower():
            continue

        info: dict[str, Any] = {
            "annotation": ann_name,
            "name": "",
            "group": "",
            "locale": "",
            "ui_mode": "",
            "font_scale": None,
            "width_dp": None,
            "height_dp": None,
            "device": "",
        }
        name_m = re.search(r'\bname\s*=\s*"((?:\\.|[^"\\])*)"', args_raw)
        if name_m:
            info["name"] = name_m.group(1)
        grp_m = re.search(r'\bgroup\s*=\s*"((?:\\.|[^"\\])*)"', args_raw)
        if grp_m:
            info["group"] = grp_m.group(1)
        loc_m = re.search(r'\blocale\s*=\s*"((?:\\.|[^"\\])*)"', args_raw)
        if loc_m:
            info["locale"] = loc_m.group(1)
        if "UI_MODE_NIGHT_YES" in args_raw or "Dark" in ann_name:
            info["ui_mode"] = "dark"
        elif "UI_MODE_NIGHT_NO" in args_raw or "Light" in ann_name:
            info["ui_mode"] = "light"
        fs_m = re.search(r"\bfontScale\s*=\s*([0-9.]+)f?", args_raw)
        if fs_m:
            try:
                info["font_scale"] = float(fs_m.group(1))
            except ValueError:
                pass
        w_m = re.search(r"\bwidthDp\s*=\s*(\d+)", args_raw)
        if w_m:
            info["width_dp"] = int(w_m.group(1))
        h_m = re.search(r"\bheightDp\s*=\s*(\d+)", args_raw)
        if h_m:
            info["height_dp"] = int(h_m.group(1))
        dev_m = re.search(r'\bdevice\s*=\s*(?:"((?:\\.|[^"\\])*)"|([A-Za-z0-9_.]+))', args_raw)
        if dev_m:
            info["device"] = dev_m.group(1) or dev_m.group(2) or ""
        results.append(info)
    return results


def _infer_state_from_preview(fn_name: str, body: str, known_states: list[str]) -> str:
    """Infer rendered UI state name from preview function name and body."""
    low_name = fn_name.lower()
    for st in known_states:
        st_low = st.lower()
        if st_low and (st_low in low_name or re.search(rf"\b{re.escape(st)}\b", body)):
            return st
    for token, label in (
        ("loading", "Loading"),
        ("shimmer", "Loading"),
        ("skeleton", "Loading"),
        ("empty", "Empty"),
        ("error", "Error"),
        ("offline", "Offline"),
        ("failure", "Error"),
        ("success", "Content"),
        ("content", "Content"),
        ("loaded", "Content"),
        ("populated", "Content"),
        ("disabled", "Disabled"),
        ("selected", "Selected"),
        ("expanded", "Expanded"),
        ("collapsed", "Collapsed"),
    ):
        if token in low_name:
            return label
    if re.search(r"\bisLoading\s*=\s*true\b", body):
        return "Loading"
    if re.search(r"\bisEmpty\s*=\s*true\b", body):
        return "Empty"
    if re.search(r"\berror(?:Message)?\s*=\s*(?!null\b)\S+", body):
        return "Error"
    return "Default"


def _extract_state_types(clean_text: str, raw_text: str, rel_path: str, pkg: str) -> dict[str, dict[str, Any]]:
    """Extract sealed UiState hierarchies and data-class state flags from Kotlin source."""
    states: dict[str, dict[str, Any]] = {}
    for m in _SEALED_STATE_RE.finditer(clean_text):
        st_name = m.group(1)
        brace_idx = clean_text.find("{", m.end())
        variants: list[str] = []
        if brace_idx != -1 and brace_idx - m.end() < 120:
            close_idx = _find_matching_delim(clean_text, brace_idx, "{", "}")
            if close_idx != -1:
                block = clean_text[brace_idx + 1 : close_idx]
                for vm in re.finditer(
                    r"\b(?:data\s+object|object|data\s+class|class)\s+([A-Z][A-Za-z0-9_]*)\b",
                    block,
                ):
                    vname = vm.group(1)
                    if vname not in variants and vname != st_name:
                        variants.append(vname)
        # Also detect top-level subclasses `data object Loading : FooUiState`
        for ext_m in re.finditer(
            rf"\b(?:data\s+object|object|data\s+class|class)\s+([A-Z][A-Za-z0-9_]*)\b[^{{\n]*:\s*{re.escape(st_name)}\b",
            clean_text,
        ):
            vname = ext_m.group(1)
            if vname not in variants:
                variants.append(vname)
        states[st_name] = {
            "name": st_name,
            "kind": "sealed",
            "package": pkg,
            "file_path": rel_path,
            "variants": variants,
            "flags": [],
        }

    for m in _DATA_STATE_HEAD_RE.finditer(clean_text):
        st_name = m.group(1)
        if st_name in states:
            continue
        close_p = _find_matching_delim(clean_text, m.end() - 1, "(", ")")
        if close_p == -1:
            continue
        params_block = clean_text[m.end() : close_p]
        flags: list[str] = []
        variants: list[str] = []
        for pm in re.finditer(r"\b(?:val|var)\s+([a-zA-Z_][A-Za-z0-9_]*)\s*:\s*([A-Za-z0-9_<>?.,\s]+?)(?:=|,|\))", params_block):
            pname = pm.group(1)
            ptype = pm.group(2).strip()
            flags.append(f"{pname}: {ptype}")
            low = pname.lower()
            if "loading" in low and "Loading" not in variants:
                variants.append("Loading")
            elif "empty" in low and "Empty" not in variants:
                variants.append("Empty")
            elif "error" in low and "Error" not in variants:
                variants.append("Error")
        if flags and "Content" not in variants:
            variants.insert(0, "Content")
        states[st_name] = {
            "name": st_name,
            "kind": "data_class",
            "package": pkg,
            "file_path": rel_path,
            "variants": variants,
            "flags": flags[:20],
        }
    return states


def _extract_inline_overlay_triggers(body: str) -> list[tuple[str, str]]:
    """Find inline AlertDialog / ModalBottomSheet / Dialog / DropdownMenu / Popup calls and enclosing condition."""
    clean = strip_comments_and_strings(body)
    found: list[tuple[str, str]] = []
    seen: set[tuple[str, str]] = set()
    for ov_name in _INLINE_OVERLAY_CALLS:
        for m in re.finditer(rf"\b{ov_name}\s*\(", clean):
            prefix = clean[max(0, m.start() - 220) : m.start()]
            cond = ""
            if_matches = list(re.finditer(r"\bif\s*\(([^)\n]{1,80})\)", prefix))
            if if_matches:
                cond = " ".join(if_matches[-1].group(1).split())
            else:
                exp_m = re.search(r"\bexpanded\s*=\s*([A-Za-z0-9_.!]+)", clean[m.start() : m.start() + 200])
                if exp_m:
                    cond = f"expanded={exp_m.group(1)}"
            key = (ov_name, cond)
            if key not in seen:
                seen.add(key)
                found.append(key)
    return found


def _extract_overlay_call_trigger(body: str, overlay_name: str) -> str:
    clean = strip_comments_and_strings(body)
    m = re.search(rf"\b{re.escape(overlay_name)}\s*\(", clean)
    if not m:
        return ""
    prefix = clean[max(0, m.start() - 220) : m.start()]
    if_matches = list(re.finditer(r"\bif\s*\(([^)\n]{1,80})\)", prefix))
    if if_matches:
        return " ".join(if_matches[-1].group(1).split())
    return ""


def _camel_to_snake(name: str) -> str:
    s1 = re.sub(r"(.)([A-Z][a-z]+)", r"\1_\2", name)
    return re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", s1).lower()


def _classify_xml_layout(layout_name: str) -> str:
    low = layout_name.lower()
    if (
        low.startswith(("dialog_", "bottom_sheet_", "sheet_", "popup_", "modal_", "overlay_", "drawer_"))
        or low.endswith(("_dialog", "_sheet", "_bottom_sheet", "_popup", "_modal"))
    ):
        return "OVERLAY"
    if (
        low.startswith(("activity_", "fragment_", "screen_", "page_"))
        or low.endswith(("_activity", "_fragment", "_screen", "_page"))
    ):
        return "SCREEN"
    return "COMPONENT"


def _parse_xml_layouts(
    repo: Path,
    layout_files: list[Path],
    file_hashes: dict[str, str],
) -> dict[tuple[str, str], dict[str, Any]]:
    """Parse `res/layout*/*.xml` into deduplicated per-(module, layout_name) metadata records."""
    grouped: dict[tuple[str, str], list[Path]] = {}
    for lf in layout_files:
        rel = lf.relative_to(repo).as_posix()
        mod = _module_for_rel(rel)
        grouped.setdefault((mod, lf.stem), []).append(lf)

    records: dict[tuple[str, str], dict[str, Any]] = {}
    for (mod, layout_name), paths in sorted(grouped.items()):
        # Prefer base `res/layout/<name>.xml` over qualifier variants (`res/layout-land/...`)
        paths_sorted = sorted(paths, key=lambda p: (0 if p.parent.name.lower() == "layout" else 1, p.as_posix()))
        primary = paths_sorted[0]
        primary_rel = primary.relative_to(repo).as_posix()
        variant_rels: list[str] = []
        includes: set[str] = set()
        hosted_fragments: set[str] = set()
        custom_views: set[str] = set()
        string_refs: set[str] = set()
        tools_context = ""
        has_compose_view = False
        is_scrollable = False
        is_merge_root = False

        for p in paths_sorted:
            rel = p.relative_to(repo).as_posix()
            variant_rels.append(rel)
            try:
                raw_bytes = p.read_bytes()
            except OSError:
                continue
            file_hashes[rel] = _sha256_bytes(raw_bytes)
            raw_txt = raw_bytes.decode("utf-8", errors="ignore")
            string_refs.update(_XML_STRING_REF_RE.findall(raw_txt))
            try:
                root = ET.fromstring(raw_txt)
            except ET.ParseError:
                continue
            root_tag = root.tag.split("}")[-1]
            if root_tag == "merge":
                is_merge_root = True
            for elem in root.iter():
                tag = elem.tag.split("}")[-1]
                if tag in _XML_SCROLLABLE_TAGS or tag.endswith(("ScrollView", "RecyclerView")):
                    is_scrollable = True
                if tag == "androidx.compose.ui.platform.ComposeView":
                    has_compose_view = True
                elif tag == "include":
                    inc_raw = next((v for k, v in elem.attrib.items() if k == "layout" or k.endswith("}layout")), "")
                    inc_m = _XML_LAYOUT_ATTR_RE.search(inc_raw)
                    if inc_m:
                        includes.add(inc_m.group(1))
                elif tag in ("fragment", "androidx.fragment.app.FragmentContainerView"):
                    fname = next((v for k, v in elem.attrib.items() if k.endswith("}name") or k == "name"), "")
                    if fname:
                        hosted_fragments.add(fname.split(".")[-1])
                elif "." in tag and not tag.startswith(_XML_STANDARD_PREFIXES):
                    custom_views.add(tag)

                if not tools_context:
                    ctx = next((v for k, v in elem.attrib.items() if k.endswith("}context")), "")
                    if ctx:
                        tools_context = ctx.strip().split(".")[-1]

        records[(mod, layout_name)] = {
            "layout_name": layout_name,
            "module": mod,
            "file_path": primary_rel,
            "variant_files": variant_rels,
            "kind": _classify_xml_layout(layout_name),
            "includes": sorted(includes),
            "hosted_fragments": sorted(hosted_fragments),
            "custom_views": sorted(custom_views),
            "string_refs": sorted(string_refs),
            "tools_context": tools_context,
            "has_compose_view": has_compose_view,
            "is_scrollable": is_scrollable,
            "is_merge_root": is_merge_root,
        }
    return records


def _parse_xml_nav_graphs(repo: Path, nav_files: list[Path] | None = None) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Parse res/navigation/*.xml into fallback screen nodes and NAVIGATES_TO edges."""
    xml_screens: list[dict[str, Any]] = []
    xml_edges: list[dict[str, Any]] = []
    files_to_scan = nav_files if nav_files is not None else [
        f for f in sorted(repo_glob(repo, "**/res/navigation/*.xml")) if not _is_skipped_or_test(f, repo)
    ]
    for nav_file in files_to_scan:
        rel = nav_file.relative_to(repo).as_posix()
        try:
            tree = ET.parse(nav_file)
            root = tree.getroot()
        except (ET.ParseError, OSError):
            continue
        id_to_name: dict[str, str] = {}
        for elem in root.iter():
            tag = elem.tag.split("}")[-1]
            if tag not in ("fragment", "activity", "dialog"):
                continue
            raw_id = next((v for k, v in elem.attrib.items() if k.endswith("}id") or k == "id"), "")
            raw_name = next((v for k, v in elem.attrib.items() if k.endswith("}name") or k == "name"), "")
            raw_layout = next((v for k, v in elem.attrib.items() if k.endswith("}layout")), "")
            layout_m = _XML_LAYOUT_ATTR_RE.search(raw_layout)
            dest_id = raw_id.split("/")[-1] if "/" in raw_id else raw_id
            short_name = raw_name.split(".")[-1] if "." in raw_name else (dest_id or "XmlDestination")
            if dest_id:
                id_to_name[dest_id] = short_name
            xml_screens.append({
                "name": short_name,
                "kind": "OVERLAY" if tag == "dialog" else "SCREEN",
                "file_path": rel,
                "module": _module_for_rel(rel),
                "xml_nav": True,
                "xml_layout": layout_m.group(1) if layout_m else "",
            })
        for elem in root.iter():
            tag = elem.tag.split("}")[-1]
            if tag not in ("fragment", "activity", "dialog"):
                continue
            raw_id = next((v for k, v in elem.attrib.items() if k.endswith("}id") or k == "id"), "")
            src_id = raw_id.split("/")[-1] if "/" in raw_id else raw_id
            src_name = id_to_name.get(src_id, src_id)
            for child in elem:
                ctag = child.tag.split("}")[-1]
                if ctag != "action":
                    continue
                dest = next((v for k, v in child.attrib.items() if k.endswith("}destination") or k == "destination"), "")
                act_id = next((v for k, v in child.attrib.items() if k.endswith("}id") or k == "id"), "")
                dest_clean = dest.split("/")[-1] if "/" in dest else dest
                if src_name and dest_clean:
                    xml_edges.append({
                        "source_name": src_name,
                        "target_name": id_to_name.get(dest_clean, dest_clean),
                        "kind": "NAVIGATES_TO",
                        "trigger": act_id.split("/")[-1] if "/" in act_id else act_id,
                        "route": dest_clean,
                        "source_file": rel,
                    })
    return xml_screens, xml_edges


def extract_ui_topology(repo: Path) -> dict[str, Any]:
    """Scan an Android/KMP repository (Compose + XML Views) and return the static UI neural topology."""
    repo = Path(repo).resolve()
    kt_files, java_files, nav_xml_files, layout_xml_files, has_rtl = _walk_repo_ui_files(repo)
    theme_files_set: set[str] = set()
    ui_packages_set: set[str] = set()
    file_hashes: dict[str, str] = {}

    # Pass 0: Parse res/layout*/*.xml files (screens, dialogs/sheets, includes, custom views, tools:context)
    xml_layouts = _parse_xml_layouts(repo, layout_xml_files, file_hashes)
    xml_layout_by_name: dict[str, list[tuple[str, str]]] = {}
    for lkey in xml_layouts:
        xml_layout_by_name.setdefault(lkey[1], []).append(lkey)

    # Pass 1: Collect all @Composable declarations, @Preview declarations, XML/Activity/Fragment hosts, and state types.
    composables: dict[str, dict[str, Any]] = {}  # id -> record
    name_to_ids: dict[str, list[str]] = {}
    previews: list[dict[str, Any]] = []
    state_types: dict[str, dict[str, Any]] = {}
    file_texts: dict[str, tuple[str, str, str, str, list[str]]] = {}  # rel -> (raw, clean, pkg, mod, imports)
    nav_host_files: list[str] = []

    # Collect Java Activity/Fragment/DialogFragment/CustomView hosts for legacy/hybrid XML Android projects
    for jpath in java_files:
        jrel = jpath.relative_to(repo).as_posix()
        try:
            jraw = jpath.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        if not any(k in jraw for k in ("Activity", "Fragment", "View", "R.layout.")):
            continue
        file_hashes[jrel] = _sha256_bytes(jraw.encode("utf-8"))
        jpkg_m = _PACKAGE_RE.search(jraw)
        jpkg = jpkg_m.group(1) if jpkg_m else ""
        jmod = _module_for_rel(jrel)
        jclean = strip_comments_and_strings(jraw)
        jimports = _IMPORT_RE.findall(jraw)
        file_texts[jrel] = (jraw, jclean, jpkg, jmod, jimports)
        for jm in _JAVA_CLASS_HOST_RE.finditer(jclean):
            cls_name = jm.group(1)
            sup_short = jm.group(2).split(".")[-1].split("<")[0]
            if cls_name.endswith(_NON_NODE_SUFFIXES):
                continue
            if sup_short in ("ComponentActivity", "AppCompatActivity", "FragmentActivity", "Activity", "Fragment", "DialogFragment", "BottomSheetDialogFragment"):
                kind = "OVERLAY" if sup_short in ("DialogFragment", "BottomSheetDialogFragment") else "SCREEN"
            elif sup_short in ("View", "ViewGroup", "FrameLayout", "LinearLayout", "ConstraintLayout", "RelativeLayout", "MaterialCardView"):
                kind = "COMPONENT"
            else:
                continue
            node_id = f"{jpkg}.{cls_name}" if jpkg else cls_name
            if node_id not in composables:
                line_no = jraw[: jm.start()].count("\n") + 1
                composables[node_id] = {
                    "id": node_id,
                    "name": cls_name,
                    "kind": kind,
                    "file_path": jrel,
                    "line": line_no,
                    "module": jmod,
                    "package": jpkg,
                    "params": "",
                    "body": jraw,
                    "string_refs": sorted(set(_STRING_REF_RE.findall(jraw))),
                    "view_models": sorted(set(_VM_BIND_RE.findall(jclean))),
                    "is_host_class": True,
                    "ui_framework": "xml",
                }
                name_to_ids.setdefault(cls_name, []).append(node_id)
                if jpkg:
                    jparts = jpkg.split(".")
                    ui_packages_set.add(".".join(jparts[:3]) if len(jparts) >= 3 else jpkg)

    for path in kt_files:
        rel = path.relative_to(repo).as_posix()
        low_name = path.name.lower()
        rel_low = rel.lower()
        if (
            low_name.endswith(("theme.kt", "color.kt", "colors.kt", "typography.kt", "type.kt", "tokens.kt", "palette.kt"))
            or "/theme/" in rel_low
            or "/designsystem/theme/" in rel_low
        ):
            theme_files_set.add(rel)
        try:
            raw = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        file_hashes[rel] = _sha256_bytes(raw.encode("utf-8"))
        pkg_m = _PACKAGE_RE.search(raw)
        pkg = pkg_m.group(1) if pkg_m else ""
        mod = _module_for_rel(rel)
        clean = strip_comments_and_strings(raw)
        imports = _IMPORT_RE.findall(raw)
        file_texts[rel] = (raw, clean, pkg, mod, imports)
        if pkg and ("@Composable" in raw or "@Preview" in raw):
            parts = pkg.split(".")
            ui_packages_set.add(".".join(parts[:3]) if len(parts) >= 3 else pkg)

        if any(k in raw for k in ("NavHost", "NavGraphBuilder", "NavDisplay", "composable<", "composable(", "Voyager")):
            nav_host_files.append(rel)

        # State definitions
        if "State" in raw:
            state_types.update(_extract_state_types(clean, raw, rel, pkg))

        # Activity / Fragment / Voyager Screen / Custom View class hosts
        if any(k in raw for k in ("Activity", "Fragment", ": Screen", "ScreenModel", "View(", "Layout(")):
            for cm in _CLASS_HOST_RE.finditer(clean):
                cls_name = cm.group(1)
                supers = cm.group(2)
                if cls_name.endswith(_NON_NODE_SUFFIXES):
                    continue
                is_voyager = bool(re.search(r"\bScreen\b", supers))
                is_host = bool(re.search(r"\b(?:ComponentActivity|AppCompatActivity|FragmentActivity|Activity|Fragment|DialogFragment|BottomSheetDialogFragment)\b", supers))
                is_custom_view = bool(re.search(r"\b(?:View|ViewGroup|FrameLayout|LinearLayout|ConstraintLayout|RelativeLayout|MaterialCardView)\b", supers))
                if not is_host and not is_voyager and not is_custom_view:
                    continue
                if is_host:
                    kind = "OVERLAY" if ("DialogFragment" in supers or "BottomSheetDialogFragment" in supers) else "SCREEN"
                elif is_voyager:
                    kind = "SCREEN"
                else:
                    kind = "COMPONENT"
                node_id = f"{pkg}.{cls_name}" if pkg else cls_name
                if node_id not in composables:
                    line_no = raw[: cm.start()].count("\n") + 1
                    composables[node_id] = {
                        "id": node_id,
                        "name": cls_name,
                        "kind": kind,
                        "file_path": rel,
                        "line": line_no,
                        "module": mod,
                        "package": pkg,
                        "params": "",
                        "body": raw,
                        "string_refs": sorted(set(_STRING_REF_RE.findall(raw))),
                        "view_models": sorted(set(_VM_BIND_RE.findall(clean))),
                        "is_host_class": True,
                        "ui_framework": "compose" if (is_voyager or bool(re.search(r"\bsetContent\s*(?:\{|\()", raw))) else "xml",
                    }
                    name_to_ids.setdefault(cls_name, []).append(node_id)

        if "@Composable" not in raw and "@Preview" not in raw:
            continue

        # Parse every @Composable / @Preview function using strictly O(n) scanner
        for decl_start, fn_name, open_paren, ann_block, modifiers in _iter_annotated_functions(raw):
            preview_anns = _parse_preview_annotations(ann_block)
            if "@Composable" not in ann_block and not preview_anns:
                continue
            params, body, _end_idx = _extract_func_signature_and_body(raw, open_paren)
            line_no = raw[:decl_start].count("\n") + 1
            is_preview = bool(preview_anns) or fn_name.endswith(("Preview", "Previews"))

            if is_preview:
                pp_m = _PREVIEW_PARAM_RE.search(params)
                previews.append({
                    "fqn": f"{pkg}.{path.stem}Kt.{fn_name}" if pkg else f"{path.stem}Kt.{fn_name}",
                    "function_name": fn_name,
                    "file_path": rel,
                    "line": line_no,
                    "module": mod,
                    "package": pkg,
                    "is_private": "private" in modifiers,
                    "annotations": preview_anns,
                    "preview_parameter": pp_m.group(1) if pp_m else "",
                    "body": body,
                })
                continue

            if fn_name in _COMPOSE_PRIMITIVES or fn_name.endswith(_NON_NODE_SUFFIXES):
                continue
            if not fn_name[0].isupper():
                continue

            kind = _classify_composable(fn_name, rel, body)
            node_id = f"{pkg}.{fn_name}" if pkg else fn_name
            # If duplicate overload in same file, keep the one with the larger body (stateful/full)
            if node_id in composables and len(composables[node_id].get("body", "")) >= len(body):
                continue
            composables[node_id] = {
                "id": node_id,
                "name": fn_name,
                "kind": kind,
                "file_path": rel,
                "line": line_no,
                "module": mod,
                "package": pkg,
                "params": params,
                "body": body,
                "string_refs": sorted(set(_STRING_REF_RE.findall(body))),
                "view_models": sorted(set(_VM_BIND_RE.findall(params + "\n" + body))),
                "is_host_class": False,
            }
            if node_id not in name_to_ids.setdefault(fn_name, []):
                name_to_ids[fn_name].append(node_id)

    def _resolve_symbol(sym_name: str, prefer_pkg: str = "", imports: list[str] | None = None) -> str | None:
        cands = name_to_ids.get(sym_name)
        if not cands:
            return None
        if len(cands) == 1:
            return cands[0]
        if imports:
            exact_imp = [imp for imp in imports if imp.endswith(f".{sym_name}")]
            for imp in exact_imp:
                if imp in cands:
                    return imp
            star_pkgs = {imp[:-2] for imp in imports if imp.endswith(".*")}
            if star_pkgs:
                star_hits = [c for c in cands if composables[c]["package"] in star_pkgs]
                if len(star_hits) == 1:
                    return star_hits[0]
        if prefer_pkg:
            same_pkg = [c for c in cands if composables[c]["package"] == prefer_pkg]
            if same_pkg:
                return same_pkg[0]
            prefix = ".".join(prefer_pkg.split(".")[:3])
            near = [c for c in cands if composables[c]["package"].startswith(prefix)]
            if near:
                return near[0]
        return sorted(cands)[0]

    # Pass 1.5: Fold stateless screen & overlay companion composables (e.g. HomeScreen -> HomeScreenContent,
    # GroceryListRouteEntry -> GroceryListContent, ContextualProUpsellSheet -> ContextualProUpsellSheetContent,
    # LogCardioAndSportsFullRoute + LogCardioAndSportsSheet -> LogCardioAndSportsSheetBody) onto every parent
    # SCREEN/OVERLAY so wrappers inherit UiState, child components, overlays, and @Previews cleanly.
    companion_to_parent: dict[str, str] = {}
    companion_parents: dict[str, list[str]] = {}
    _companion_suffixes = (
        "ScreenContent",
        "OverlayContent",
        "SheetContent",
        "SheetBody",
        "DialogContent",
        "DialogBody",
        "DrawerContent",
        "Content",
        "Body",
        "Stateless",
        "Ui",
        "View",
        "Panel",
    )
    _stem_strip_re = re.compile(
        r"(?:FullRoute|RouteEntry|ScreenRoute|ScreenEntry|ModalBottomSheet|BottomSheet|BottomBar|"
        r"Screen|Page|Route|Destination|Entry|Sheet|Dialog|Popup|Overlay|Drawer)$"
    )
    _comp_suffix_re = re.compile(
        r"(?:ScreenContent|OverlayContent|SheetContent|SheetBody|DialogContent|DialogBody|"
        r"DrawerContent|Content|Body|Stateless|Ui|View|Panel)$"
    )

    def _ui_base_stem(name: str) -> str:
        cur = name
        for _ in range(2):
            nxt = _stem_strip_re.sub("", cur)
            if not nxt or nxt == cur:
                break
            cur = nxt
        return cur

    for nid, rec in list(composables.items()):
        if rec["kind"] not in ("SCREEN", "OVERLAY"):
            continue
        base_stem = _ui_base_stem(rec["name"])
        if not base_stem or len(base_stem) < 3:
            continue
        clean_body = strip_comments_and_strings(rec.get("body") or "")
        for cal in _CALL_IDENT_RE.findall(clean_body):
            if cal == rec["name"] or not cal.endswith(_companion_suffixes):
                continue
            cal_stem = _ui_base_stem(_comp_suffix_re.sub("", cal))
            if not (cal.startswith(base_stem) or (cal_stem and (cal_stem == base_stem or cal_stem.startswith(base_stem) or base_stem.startswith(cal_stem)))):
                continue
            cid = _resolve_symbol(cal, prefer_pkg=rec["package"])
            if not cid or cid == nid or composables[cid]["kind"] != "COMPONENT":
                continue
            crec = composables[cid]
            if crec["file_path"] != rec["file_path"] and crec["package"] != rec["package"]:
                continue
            if cid not in companion_to_parent or rec["kind"] == "SCREEN":
                companion_to_parent[cid] = nid
            plist = companion_parents.setdefault(cid, [])
            if nid not in plist:
                plist.append(nid)
            rec["params"] = (rec.get("params") or "") + "\n" + (crec.get("params") or "")
            rec["body"] = (rec.get("body") or "") + "\n" + (crec.get("body") or "")
            rec["string_refs"] = sorted(set((rec.get("string_refs") or []) + (crec.get("string_refs") or [])))
            rec["companion_files"] = sorted(set((rec.get("companion_files") or []) + [crec["file_path"]]))

    # Pass 2: Extract Navigation route -> target screen mappings & NAVIGATES_TO edges.
    route_to_screen: dict[str, str] = {}
    edges: list[dict[str, Any]] = []
    seen_edges: set[tuple[str, str, str, str]] = set()

    def _add_edge(src: str, dst: str, kind: str, *, trigger: str = "", route: str = "", extra: dict[str, Any] | None = None) -> None:
        if not src or not dst or src == dst:
            return
        key = (src, dst, kind, trigger or route)
        if key in seen_edges:
            return
        seen_edges.add(key)
        edge: dict[str, Any] = {
            "source": src,
            "target": dst,
            "kind": kind,
        }
        if trigger:
            edge["trigger"] = trigger
        if route:
            edge["route"] = route
        if extra:
            edge.update(extra)
        edges.append(edge)

    # First pass over NavHost files: map route strings / typed route classes to screen node IDs.
    nav_blocks: list[tuple[str, str, str, str, list[str]]] = []  # (route_key, screen_id, block_body, pkg, imports)
    for rel in nav_host_files:
        raw, _clean, pkg, _mod, imports = file_texts[rel]
        for pattern in (_NAV_COMPOSABLE_TYPED_RE, _NAV_COMPOSABLE_STR_RE):
            for m in pattern.finditer(raw):
                route_key = (m.group(1) or (m.group(2) if m.lastindex and m.lastindex >= 2 else "") or "").strip()
                if not route_key:
                    continue
                brace_idx = raw.find("{", m.end())
                if brace_idx == -1 or brace_idx - m.end() > 160:
                    continue
                close_idx = _find_matching_delim(raw, brace_idx, "{", "}")
                if close_idx == -1:
                    continue
                block = raw[brace_idx + 1 : close_idx]
                called = _CALL_IDENT_RE.findall(strip_comments_and_strings(block))
                is_overlay_dest = m.group(0).lstrip().startswith(("dialog", "bottomSheet"))
                target_id = None
                fallback_comp = None
                for cal in called:
                    if cal in _COMPOSE_PRIMITIVES:
                        continue
                    rid = _resolve_symbol(cal, prefer_pkg=pkg, imports=imports)
                    if not rid:
                        continue
                    rid = companion_to_parent.get(rid, rid)
                    if composables[rid]["kind"] in ("SCREEN", "OVERLAY"):
                        target_id = rid
                        break
                    if fallback_comp is None and composables[rid]["kind"] == "COMPONENT":
                        fallback_comp = rid
                if target_id is None and fallback_comp is not None:
                    target_id = fallback_comp
                if target_id:
                    short_route = route_key.split(".")[-1]
                    route_to_screen[route_key] = target_id
                    route_to_screen[short_route] = target_id
                    if composables[target_id]["kind"] == "COMPONENT":
                        composables[target_id]["kind"] = "OVERLAY" if is_overlay_dest else "SCREEN"
                    composables[target_id]["route"] = short_route
                    nav_blocks.append((short_route, target_id, block, pkg, imports))

    # Extract callback-based NAVIGATES_TO edges inside NavHost destination blocks
    for _route_key, src_screen_id, block, pkg, imports in nav_blocks:
        clean_block = strip_comments_and_strings(block)
        for nav_m in _NAV_CALL_RE.finditer(block):
            dest_raw = (nav_m.group(1) or nav_m.group(2) or "").strip()
            if not dest_raw:
                continue
            dest_short = dest_raw.split(".")[-1].split("?")[0].split("/")[0]
            dst_id = route_to_screen.get(dest_raw) or route_to_screen.get(dest_short) or _resolve_symbol(dest_short, prefer_pkg=pkg, imports=imports)
            if not dst_id or dst_id == src_screen_id:
                continue
            # Look backward for enclosing callback parameter name `onNavigateToFoo = {`
            prefix = clean_block[max(0, nav_m.start() - 180) : nav_m.start()]
            cb_matches = list(re.finditer(r"\b(on[A-Z][A-Za-z0-9_]*)\s*=\s*\{", prefix))
            trigger = cb_matches[-1].group(1) if cb_matches else "navigate"
            _add_edge(src_screen_id, dst_id, "NAVIGATES_TO", trigger=trigger, route=dest_short)

    # Direct `navigate(...)` / `navigator.push(...)` calls inside Screen bodies themselves
    for node_id, rec in list(composables.items()):
        if rec["kind"] != "SCREEN":
            continue
        body = rec.get("body") or ""
        for nav_m in _NAV_CALL_RE.finditer(body):
            dest_raw = (nav_m.group(1) or nav_m.group(2) or "").strip()
            if not dest_raw:
                continue
            dest_short = dest_raw.split(".")[-1].split("?")[0].split("/")[0]
            dst_id = route_to_screen.get(dest_raw) or route_to_screen.get(dest_short) or _resolve_symbol(dest_short, prefer_pkg=rec["package"])
            if dst_id and dst_id != node_id:
                _add_edge(node_id, dst_id, "NAVIGATES_TO", trigger="navigate", route=dest_short)

    # XML Navigation graphs fallback (using pre-walked list, zero extra glob)
    xml_screens, xml_edges = _parse_xml_nav_graphs(repo, nav_xml_files)
    for xs in xml_screens:
        existing_xid = _resolve_symbol(xs["name"])
        if existing_xid:
            if xs.get("xml_layout") and not composables[existing_xid].get("xml_layout"):
                composables[existing_xid]["xml_layout"] = xs["xml_layout"]
        else:
            xid = f"xml.{xs['name']}"
            composables[xid] = {
                "id": xid,
                "name": xs["name"],
                "kind": xs["kind"],
                "file_path": xs["file_path"],
                "line": 1,
                "module": xs["module"],
                "package": "xml",
                "params": "",
                "body": "",
                "string_refs": [],
                "view_models": [],
                "is_host_class": True,
                "xml_nav": True,
                "xml_layout": xs.get("xml_layout", ""),
                "ui_framework": "xml",
            }
            name_to_ids.setdefault(xs["name"], []).append(xid)
    for xe in xml_edges:
        src_id = _resolve_symbol(xe["source_name"])
        dst_id = _resolve_symbol(xe["target_name"])
        if src_id and dst_id:
            _add_edge(src_id, dst_id, "NAVIGATES_TO", trigger=xe["trigger"], route=xe["route"])

    # Pass 2.5: Bind `res/layout*/*.xml` to Activity/Fragment hosts or register standalone XML layout nodes
    layout_key_to_node_id: dict[tuple[str, str], str] = {}
    folded_layout_keys: set[tuple[str, str]] = set()

    def _pick_layout_key(layout_name: str, prefer_mod: str) -> tuple[str, str] | None:
        cands = xml_layout_by_name.get(layout_name)
        if not cands:
            return None
        for lk in cands:
            if lk[0] == prefer_mod:
                return lk
        return cands[0]

    # Bind layouts declared via R.layout.*, *Binding, or nav tools:layout onto Activity/Fragment host classes
    for nid, rec in list(composables.items()):
        if not rec.get("is_host_class"):
            continue
        body = rec.get("body") or ""
        bound_layouts: list[str] = []
        if rec.get("xml_layout"):
            bound_layouts.append(str(rec["xml_layout"]))
        for lm in _XML_LAYOUT_REF_RE.findall(body):
            if lm not in bound_layouts:
                bound_layouts.append(lm)
        for bm in _VIEW_BINDING_RE.findall(body):
            sn = _camel_to_snake(bm)
            if sn in xml_layout_by_name and sn not in bound_layouts:
                bound_layouts.append(sn)

        # Intent(this, TargetActivity::class.java) & DialogFragment().show(...)
        for target_act in _INTENT_TARGET_RE.findall(body):
            dst_id = _resolve_symbol(target_act, prefer_pkg=rec["package"])
            if dst_id and dst_id != nid:
                _add_edge(nid, dst_id, "NAVIGATES_TO", trigger="startActivity", route=target_act)
        for target_dlg in _DIALOG_SHOW_RE.findall(body):
            dst_id = _resolve_symbol(target_dlg, prefer_pkg=rec["package"])
            if dst_id and dst_id != nid:
                _add_edge(nid, dst_id, "OPENS_OVERLAY", trigger="show")

        if bound_layouts:
            primary_key = _pick_layout_key(bound_layouts[0], rec["module"])
            if primary_key and primary_key not in folded_layout_keys:
                lrec = xml_layouts[primary_key]
                folded_layout_keys.add(primary_key)
                layout_key_to_node_id[primary_key] = nid
                rec["xml_layout"] = lrec["layout_name"]
                rec["xml_layout_file"] = lrec["file_path"]
                rec["xml_includes"] = list(lrec["includes"])
                rec["xml_custom_views"] = list(lrec["custom_views"])
                rec["xml_hosted_fragments"] = list(lrec["hosted_fragments"])
                rec["companion_files"] = sorted(set((rec.get("companion_files") or []) + lrec["variant_files"]))
                rec["string_refs"] = sorted(set((rec.get("string_refs") or []) + lrec["string_refs"]))
                has_compose_in_host = bool(re.search(r"\bsetContent\s*(?:\{|\()", body)) or lrec["has_compose_view"] or ("@Composable" in body)
                rec["ui_framework"] = "hybrid" if has_compose_in_host else "xml"
            for extra_lname in bound_layouts[1:]:
                ekey = _pick_layout_key(extra_lname, rec["module"])
                if ekey:
                    rec.setdefault("extra_xml_layouts", []).append(ekey)

    # Also bind layouts whose `tools:context=".SomeActivity"` points to a host class without explicit layout
    for lkey, lrec in sorted(xml_layouts.items()):
        if lkey in folded_layout_keys or not lrec.get("tools_context"):
            continue
        host_id = _resolve_symbol(lrec["tools_context"])
        if host_id and composables[host_id].get("is_host_class") and not composables[host_id].get("xml_layout"):
            hrec = composables[host_id]
            folded_layout_keys.add(lkey)
            layout_key_to_node_id[lkey] = host_id
            hrec["xml_layout"] = lrec["layout_name"]
            hrec["xml_layout_file"] = lrec["file_path"]
            hrec["xml_includes"] = list(lrec["includes"])
            hrec["xml_custom_views"] = list(lrec["custom_views"])
            hrec["xml_hosted_fragments"] = list(lrec["hosted_fragments"])
            hrec["companion_files"] = sorted(set((hrec.get("companion_files") or []) + lrec["variant_files"]))
            hrec["string_refs"] = sorted(set((hrec.get("string_refs") or []) + lrec["string_refs"]))
            has_compose_in_host = bool(re.search(r"\bsetContent\s*(?:\{|\()", hrec.get("body") or "")) or lrec["has_compose_view"]
            hrec["ui_framework"] = "hybrid" if has_compose_in_host else "xml"

    # Register all remaining standalone XML layouts (`item_*`, `view_*`, pure XML screens/dialogs, `<include>` partials)
    for lkey, lrec in sorted(xml_layouts.items()):
        if lkey in folded_layout_keys:
            continue
        mod, lname = lkey
        multi_mod = len(xml_layout_by_name.get(lname, [])) > 1
        mod_slug = slugify(mod, 24) if multi_mod else ""
        nid = f"xml.layout.{mod_slug}.{lname}" if mod_slug else f"xml.layout.{lname}"
        layout_key_to_node_id[lkey] = nid
        composables[nid] = {
            "id": nid,
            "name": lname,
            "kind": lrec["kind"],
            "file_path": lrec["file_path"],
            "line": 1,
            "module": mod,
            "package": "xml.layout",
            "params": "",
            "body": "",
            "string_refs": lrec["string_refs"],
            "view_models": [],
            "companion_files": list(lrec["variant_files"]),
            "xml_layout": lname,
            "xml_layout_file": lrec["file_path"],
            "xml_includes": list(lrec["includes"]),
            "xml_custom_views": list(lrec["custom_views"]),
            "xml_hosted_fragments": list(lrec["hosted_fragments"]),
            "ui_framework": "hybrid" if lrec["has_compose_view"] else "xml",
        }
        name_to_ids.setdefault(lname, []).append(nid)

    # Pass 3: Extract OPENS_OVERLAY and USES_COMPONENT edges from Screen & Overlay bodies (Compose + XML).
    used_component_ids: set[str] = set()
    inline_overlay_nodes: dict[str, dict[str, Any]] = {}

    # Wire XML `<include>`, `<FragmentContainerView>`, extra bound layouts, and Custom Views
    for node_id, rec in list(composables.items()):
        for inc_name in rec.get("xml_includes") or []:
            inc_key = _pick_layout_key(inc_name, rec["module"])
            if inc_key and inc_key in layout_key_to_node_id:
                dst_id = layout_key_to_node_id[inc_key]
                if dst_id != node_id:
                    if composables[dst_id]["kind"] == "COMPONENT":
                        used_component_ids.add(dst_id)
                        _add_edge(node_id, dst_id, "USES_COMPONENT", extra={"count": 1, "shared": True})
                    elif composables[dst_id]["kind"] == "OVERLAY":
                        _add_edge(node_id, dst_id, "OPENS_OVERLAY", trigger="include")
                    else:
                        _add_edge(node_id, dst_id, "USES_COMPONENT", extra={"count": 1, "shared": False})
        for ekey in rec.get("extra_xml_layouts") or []:
            if ekey in layout_key_to_node_id:
                dst_id = layout_key_to_node_id[ekey]
                if dst_id != node_id:
                    if composables[dst_id]["kind"] == "OVERLAY":
                        _add_edge(node_id, dst_id, "OPENS_OVERLAY", trigger="inflate")
                    else:
                        used_component_ids.add(dst_id)
                        _add_edge(node_id, dst_id, "USES_COMPONENT", extra={"count": 1, "shared": False})
        for frag_name in rec.get("xml_hosted_fragments") or []:
            frag_id = _resolve_symbol(frag_name, prefer_pkg=rec["package"])
            if frag_id and frag_id != node_id:
                _add_edge(node_id, frag_id, "NAVIGATES_TO", trigger="FragmentContainerView", route=frag_name)
        for cv_fqn in rec.get("xml_custom_views") or []:
            cv_short = cv_fqn.split(".")[-1]
            cv_id = cv_fqn if cv_fqn in composables else _resolve_symbol(cv_short, prefer_pkg=rec["package"])
            if cv_id and cv_id != node_id:
                used_component_ids.add(cv_id)
                _add_edge(node_id, cv_id, "USES_COMPONENT", extra={"count": 1, "shared": True})

    for node_id, rec in list(composables.items()):
        if rec["kind"] not in ("SCREEN", "OVERLAY"):
            continue
        body = rec.get("body") or ""
        clean_body = strip_comments_and_strings(body)
        rec_imports = file_texts.get(rec["file_path"], ("", "", "", "", []))[4]
        call_counts: dict[str, int] = {}
        for cal in _CALL_IDENT_RE.findall(clean_body):
            if cal == rec["name"] or cal in _COMPOSE_PRIMITIVES:
                continue
            target_id = _resolve_symbol(cal, prefer_pkg=rec["package"], imports=rec_imports)
            if not target_id or target_id == node_id or target_id in companion_to_parent:
                continue
            call_counts[target_id] = call_counts.get(target_id, 0) + 1

        for target_id, cnt in sorted(call_counts.items()):
            target_rec = composables[target_id]
            if target_rec["kind"] == "OVERLAY":
                trig = _extract_overlay_call_trigger(body, target_rec["name"])
                _add_edge(node_id, target_id, "OPENS_OVERLAY", trigger=trig)
            elif target_rec["kind"] == "COMPONENT":
                used_component_ids.add(target_id)
                is_shared = (
                    target_rec["module"] != rec["module"]
                    or "/designsystem/" in target_rec["file_path"].lower()
                    or "/core/" in target_rec["file_path"].lower()
                    or "/components/" in target_rec["file_path"].lower()
                )
                _add_edge(
                    node_id,
                    target_id,
                    "USES_COMPONENT",
                    extra={"count": cnt, "shared": is_shared},
                )

        # Inline Material3 AlertDialog / ModalBottomSheet / Dialog / DropdownMenu / Popup
        if rec["kind"] == "SCREEN":
            for ov_type, cond in _extract_inline_overlay_triggers(body):
                ov_id = f"{node_id}::{ov_type}" + (f"::{slugify(cond, 20)}" if cond else "")
                if ov_id not in inline_overlay_nodes:
                    inline_overlay_nodes[ov_id] = {
                        "id": ov_id,
                        "name": f"{rec['name']} {ov_type}",
                        "kind": "OVERLAY",
                        "overlay_type": ov_type,
                        "inline": True,
                        "parent_screen_id": node_id,
                        "file_path": rec["file_path"],
                        "line": rec["line"],
                        "module": rec["module"],
                        "package": rec["package"],
                        "params": "",
                        "body": "",
                        "string_refs": [],
                        "view_models": [],
                    }
                _add_edge(node_id, ov_id, "OPENS_OVERLAY", trigger=cond or ov_type)

    composables.update(inline_overlay_nodes)

    # Pass 4: Map @Preview functions to target Screen/Overlay/Component nodes + infer states.
    preview_targets: dict[str, list[dict[str, Any]]] = {}
    preview_component_ids: set[str] = set()

    for pv in previews:
        clean_body = strip_comments_and_strings(pv.get("body") or "")
        pv_imports = file_texts.get(pv["file_path"], ("", "", "", "", []))[4]
        calls = [c for c in _CALL_IDENT_RE.findall(clean_body) if c not in _COMPOSE_PRIMITIVES]
        # Prefer SCREEN/OVERLAY target over helper wrapper/Theme, then COMPONENT (preserving multi-parent companions!)
        resolved_cands: list[tuple[int, str, list[str]]] = []
        for cal in calls:
            raw_tid = _resolve_symbol(cal, prefer_pkg=pv["package"], imports=pv_imports)
            if not raw_tid:
                continue
            parent_ids = companion_parents.get(raw_tid) or [companion_to_parent.get(raw_tid, raw_tid)]
            best_prio = min(
                0 if composables[pid]["kind"] == "SCREEN" else (1 if composables[pid]["kind"] == "OVERLAY" else 2)
                for pid in parent_ids
            )
            resolved_cands.append((best_prio, parent_ids[0], parent_ids))
        target_ids: list[str] = []
        if resolved_cands:
            resolved_cands.sort(key=lambda x: x[0])
            target_ids = resolved_cands[0][2]
        else:
            # Fallback: match preview name prefix against known screen/overlay/component names
            stem = re.sub(r"(?:Previews?|Dark|Light|Rtl|Ltr|Ar|En|Loading|Empty|Error|Content)+$", "", pv["function_name"])
            if stem:
                raw_tid = _resolve_symbol(stem, prefer_pkg=pv["package"])
                if raw_tid:
                    target_ids = companion_parents.get(raw_tid) or [companion_to_parent.get(raw_tid, raw_tid)]

        for target_id in target_ids:
            if composables[target_id]["kind"] == "COMPONENT":
                preview_component_ids.add(target_id)
            known_states: list[str] = []
            if state_types:
                trec = composables[target_id]
                t_tokens = set(_TYPE_IDENT_RE.findall((trec.get("params") or "") + "\n" + (trec.get("body") or "")))
                for st_name in sorted(t_tokens & state_types.keys()):
                    known_states.extend(state_types[st_name].get("variants") or [])
            state_name = _infer_state_from_preview(pv["function_name"], pv.get("body") or "", known_states)
            pv_entry = {
                "fqn": pv["fqn"],
                "function_name": pv["function_name"],
                "file_path": pv["file_path"],
                "line": pv["line"],
                "module": pv["module"],
                "is_private": pv["is_private"],
                "preview_parameter": pv["preview_parameter"],
                "annotations": pv["annotations"],
                "state": state_name,
                "target_id": target_id,
            }
            existing_fqns = {p["fqn"] for p in preview_targets.get(target_id, [])}
            if pv["fqn"] not in existing_fqns:
                preview_targets.setdefault(target_id, []).append(pv_entry)

    # Pass 4b: Thin Route/Entry/Sheet delegate inheritance — when a SCREEN/OVERLAY wrapper (e.g. AnatomyExplorerRoute,
    # HealthSyncRouteEntry, CuraFitLegalDocumentSheet) directly calls a same-file/same-package SCREEN/OVERLAY/COMPONENT
    # that already has @Previews, inherit those previews so the Route/Sheet node displays its real PNGs with 0 false gaps.
    for nid, rec in list(composables.items()):
        if nid in companion_to_parent or rec["kind"] not in ("SCREEN", "OVERLAY"):
            continue
        if preview_targets.get(nid):
            continue
        base_stem = _ui_base_stem(rec["name"])
        is_route_wrapper = rec["name"].endswith(("Route", "RouteEntry", "FullRoute", "Entry"))
        clean_body = strip_comments_and_strings(rec.get("body") or "")
        rec_imports = file_texts.get(rec["file_path"], ("", "", "", "", []))[4]
        inherited: list[dict[str, Any]] = []
        seen_inh_fqns: set[str] = set()
        for cal in _CALL_IDENT_RE.findall(clean_body):
            if cal == rec["name"] or cal in _COMPOSE_PRIMITIVES:
                continue
            raw_cid = _resolve_symbol(cal, prefer_pkg=rec["package"], imports=rec_imports)
            if not raw_cid or raw_cid == nid:
                continue
            cid = companion_to_parent.get(raw_cid, raw_cid)
            if cid == nid or not preview_targets.get(cid):
                continue
            crec = composables[cid]
            same_file = crec["file_path"] == rec["file_path"]
            same_pkg = crec["package"] == rec["package"]
            if not same_file and not (is_route_wrapper and same_pkg):
                continue
            c_stem = _ui_base_stem(_comp_suffix_re.sub("", crec["name"]))
            stem_match = bool(
                base_stem
                and c_stem
                and (
                    c_stem == base_stem
                    or c_stem.startswith(base_stem)
                    or base_stem.startswith(c_stem)
                )
            )
            if crec["kind"] in ("SCREEN", "OVERLAY") or (same_file and stem_match):
                for pv_entry in preview_targets[cid]:
                    if pv_entry["fqn"] not in seen_inh_fqns:
                        seen_inh_fqns.add(pv_entry["fqn"])
                        inherited.append({**pv_entry, "target_id": nid})
        # Same-file exact-stem peer fallback (e.g. PainTriageSheet wraps PainTriageRouteScreen, or BarcodeNotFoundSheet <-> BarcodeNotFoundSheetContent)
        if not inherited and base_stem and len(base_stem) >= 4:
            for cid, pvs in preview_targets.items():
                if cid == nid or not pvs:
                    continue
                crec = composables.get(cid)
                if not crec or crec["file_path"] != rec["file_path"]:
                    continue
                c_stem = _ui_base_stem(_comp_suffix_re.sub("", crec["name"]))
                if c_stem == base_stem:
                    for pv_entry in pvs:
                        if pv_entry["fqn"] not in seen_inh_fqns:
                            seen_inh_fqns.add(pv_entry["fqn"])
                            inherited.append({**pv_entry, "target_id": nid})
        if inherited:
            preview_targets[nid] = inherited

    # Keep all SCREENS, OVERLAYS, standalone XML layouts, and non-folded COMPONENTS that are used OR have a @Preview.
    kept_ids: set[str] = set()
    for nid, rec in composables.items():
        if nid in companion_to_parent:
            continue
        if (
            rec["kind"] in ("SCREEN", "OVERLAY")
            or nid in used_component_ids
            or nid in preview_component_ids
            or bool(rec.get("xml_layout"))
        ):
            kept_ids.add(nid)

    # Filter edges to kept nodes only
    edges = [e for e in edges if e["source"] in kept_ids and e["target"] in kept_ids]

    theme_files = sorted(theme_files_set)[:30]
    ui_packages = sorted(ui_packages_set)

    # Pass 5: Assemble final normalized node records with states, coverage gaps, and 1-hop visual fingerprints.
    nodes: dict[str, dict[str, Any]] = {}
    coverage_gaps: list[dict[str, Any]] = []

    outgoing_by_src: dict[str, list[dict[str, Any]]] = {}
    for e in edges:
        outgoing_by_src.setdefault(e["source"], []).append(e)

    for nid in sorted(kept_ids):
        rec = composables[nid]
        # Match UiState types referenced by this node in O(1) via token set intersection
        node_states: list[str] = []
        state_flags: list[str] = []
        state_type_names: list[str] = []
        if state_types:
            search_tokens = set(_TYPE_IDENT_RE.findall((rec.get("params") or "") + "\n" + (rec.get("body") or "")))
            for st_name in sorted(search_tokens & state_types.keys()):
                st_info = state_types[st_name]
                state_type_names.append(st_name)
                for v in st_info.get("variants") or []:
                    if v not in node_states:
                        node_states.append(v)
                for fl in st_info.get("flags") or []:
                    if fl not in state_flags:
                        state_flags.append(fl)

        mapped_previews = preview_targets.get(nid, [])
        preview_states = sorted({p["state"] for p in mapped_previews if p.get("state")})
        for ps in preview_states:
            if ps not in node_states:
                node_states.append(ps)
        if not node_states:
            node_states = ["Default"]

        # Coverage gaps (XML layouts are directly inflatable by Roborazzi without needing a Compose @Preview!)
        node_gaps: list[dict[str, Any]] = []
        if not mapped_previews and not rec.get("inline") and not rec.get("xml_layout"):
            gap = {
                "code": "MISSING_PREVIEW",
                "severity": "high" if rec["kind"] == "SCREEN" else ("medium" if rec["kind"] == "OVERLAY" else "low"),
                "node_id": nid,
                "node_name": rec["name"],
                "node_kind": rec["kind"],
                "file_path": rec["file_path"],
                "detail": f"{rec['kind']} '{rec['name']}' has no @Preview function for Roborazzi capture.",
            }
            node_gaps.append(gap)
            coverage_gaps.append(gap)
        elif rec["kind"] == "SCREEN" and state_type_names:
            covered_low = {s.lower() for s in preview_states}
            for st_name in state_type_names:
                for variant in state_types[st_name].get("variants") or []:
                    if variant.lower() not in covered_low and not (variant == "Content" and "default" in covered_low):
                        gap = {
                            "code": "MISSING_STATE_PREVIEW",
                            "severity": "medium",
                            "node_id": nid,
                            "node_name": rec["name"],
                            "node_kind": rec["kind"],
                            "state": variant,
                            "file_path": rec["file_path"],
                            "detail": f"Screen '{rec['name']}' defines state '{variant}' ({st_name}) with no matching @Preview.",
                        }
                        node_gaps.append(gap)
                        coverage_gaps.append(gap)

        # Compute own_sha256 (node source file + folded companion files + any external preview files) and visual_sha256
        own_files = {rec["file_path"]}
        for cf in rec.get("companion_files") or []:
            own_files.add(cf)
        for pv in mapped_previews:
            if pv.get("file_path"):
                own_files.add(pv["file_path"])
        own_material = "|".join(f"{f}:{file_hashes.get(f, '')}" for f in sorted(own_files))
        own_sha = _sha256_bytes(own_material.encode("utf-8"))

        dep_files: set[str] = set(theme_files)
        for edge in outgoing_by_src.get(nid, []):
            if edge["kind"] in ("USES_COMPONENT", "OPENS_OVERLAY"):
                trec = composables.get(edge["target"], {})
                dep_fp = trec.get("file_path", "")
                if dep_fp and dep_fp not in own_files:
                    dep_files.add(dep_fp)
                for cf in trec.get("companion_files") or []:
                    if cf and cf not in own_files:
                        dep_files.add(cf)
        for st_name in state_type_names:
            sfp = state_types[st_name].get("file_path", "")
            if sfp and sfp not in own_files:
                dep_files.add(sfp)

        dep_material = "|".join(f"{f}:{file_hashes.get(f, '')}" for f in sorted(dep_files))
        visual_sha = _sha256_bytes(f"{own_sha}||{dep_material}".encode("utf-8"))

        nodes[nid] = {
            "id": nid,
            "name": rec["name"],
            "kind": rec["kind"],
            "file_path": rec["file_path"],
            "line": rec.get("line", 1),
            "module": rec["module"],
            "package": rec["package"],
            "route": rec.get("route", ""),
            "inline": bool(rec.get("inline", False)),
            "overlay_type": rec.get("overlay_type", ""),
            "parent_screen_id": rec.get("parent_screen_id", ""),
            "xml_nav": bool(rec.get("xml_nav", False)),
            "xml_layout": rec.get("xml_layout", ""),
            "xml_layout_file": rec.get("xml_layout_file", ""),
            "ui_framework": rec.get("ui_framework") or ("xml" if rec.get("xml_layout") else "compose"),
            "view_models": rec.get("view_models", []),
            "state_types": sorted(set(state_type_names)),
            "states": node_states,
            "state_flags": state_flags[:12],
            "string_refs": rec.get("string_refs", [])[:25],
            "previews": mapped_previews,
            "gaps": node_gaps,
            "own_sha256": own_sha,
            "visual_sha256": visual_sha,
            "visual_dep_files": sorted(dep_files)[:40],
        }

    # Topology-level hash for fast staleness checks
    topo_material = "|".join(
        f"{nid}:{n['visual_sha256']}" for nid, n in sorted(nodes.items())
    ) + "||" + "|".join(
        f"{e['source']}->{e['target']}:{e['kind']}:{e.get('trigger', '')}" for e in sorted(edges, key=lambda x: (x["source"], x["target"], x["kind"]))
    )

    return {
        "schema_version": SCHEMA_VERSION,
        "has_rtl": has_rtl,
        "ui_packages": ui_packages,
        "theme_files": theme_files,
        "topology_sha256": _sha256_bytes(topo_material.encode("utf-8")),
        "nodes": nodes,
        "edges": edges,
        "coverage_gaps": coverage_gaps,
        "counts": {
            "screens": sum(1 for n in nodes.values() if n["kind"] == "SCREEN"),
            "overlays": sum(1 for n in nodes.values() if n["kind"] == "OVERLAY"),
            "components": sum(1 for n in nodes.values() if n["kind"] == "COMPONENT"),
            "edges": len(edges),
            "previews": sum(len(n["previews"]) for n in nodes.values()),
            "xml_layouts": sum(1 for n in nodes.values() if n.get("xml_layout")),
            "gaps": len(coverage_gaps),
        },
        "has_compose": any(n.get("ui_framework") in ("compose", "hybrid") for n in nodes.values()),
        "has_xml": any(bool(n.get("xml_layout")) or bool(n.get("xml_nav")) for n in nodes.values()),
    }
