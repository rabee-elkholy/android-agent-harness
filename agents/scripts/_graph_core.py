"""Universal Android Code Graph & Topology Engine.

Zero-dependency, multi-paradigm graph analysis for Android & KMP projects.
Supports:
- Multi-Module Gradle DAG (Groovy, Kotlin DSL, Version Catalogs, Type-Safe Accessors)
- Universal Android Components (Java & Kotlin, XML Layouts & Nav, Compose Screens)
- Clean Architecture Layer Classification (UI -> VM/Presenter -> UseCase -> Repo -> DataSource -> Tests)
- Content-validated incremental SHA-256 cache
- Self-Healing & Heuristic Path Resolution
- Multi-Format Serializers: Compact (LLM-optimized), Mermaid, Graphviz DOT, JSON
- Optional Graphviz CLI (dot) image rendering (SVG/PNG)
"""
from __future__ import annotations

import hashlib
import html
import json
import os
import re
import shutil
import subprocess
import sys
from dataclasses import asdict, dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any

# Resolve repo root relative to scripts location
SCRIPTS_DIR = Path(__file__).resolve().parent
_env_repo = os.environ.get("HARNESS_REPO", "").strip()
REPO = Path(_env_repo).resolve() if _env_repo else SCRIPTS_DIR.parent.parent


class EntityType(str, Enum):
    MODULE = "MODULE"
    SCREEN = "SCREEN"
    VIEW_MODEL = "VIEW_MODEL"
    USE_CASE = "USE_CASE"
    REPOSITORY = "REPOSITORY"
    DATA_SOURCE = "DATA_SOURCE"
    TEST = "TEST"
    XML_LAYOUT = "XML_LAYOUT"
    NAV_GRAPH = "NAV_GRAPH"
    COMPONENT = "COMPONENT"
    HARNESS_TOOL = "HARNESS_TOOL"
    SKILL_PLAYBOOK = "SKILL_PLAYBOOK"
    WORKFLOW_PLAYBOOK = "WORKFLOW_PLAYBOOK"
    SUBAGENT_ROSTER = "SUBAGENT_ROSTER"
    STRING_RESOURCE = "STRING_RESOURCE"
    UNKNOWN = "UNKNOWN"


class EdgeKind(str, Enum):
    DEPENDS_ON = "DEPENDS_ON"
    CONTAINS = "CONTAINS"
    RENDERS = "RENDERS"
    BINDS = "BINDS"
    NAVIGATES_TO = "NAVIGATES_TO"
    TESTS = "TESTS"


@dataclass
class GraphNode:
    id: str  # Unique identifier, e.g. ":core:network" or "com.app.ui.LoginScreen"
    name: str  # Short human-readable name, e.g. "LoginScreen"
    type: str  # EntityType value
    file_path: str = ""  # Relative path to repo
    module: str = ":app"  # Associated Gradle module
    package: str = ""  # Package name
    declarations: list[str] = field(default_factory=list)
    imports: list[str] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self, compact: bool = False) -> dict[str, Any]:
        if not compact:
            return asdict(self)
        meta = {k: v for k, v in (self.metadata or {}).items() if k not in ("same_package_refs", "xml_refs", "di_bindings", "supertypes", "is_interface")}
        out: dict[str, Any] = {
            "id": self.id,
            "name": self.name,
            "type": self.type,
            "file_path": self.file_path,
            "module": self.module,
            "package": self.package,
        }
        if self.declarations:
            out["declarations"] = self.declarations[:12]
        if meta:
            out["metadata"] = meta
        return out

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> GraphNode:
        return cls(**data)


@dataclass
class GraphEdge:
    source: str  # Source node ID
    target: str  # Target node ID
    kind: str = EdgeKind.DEPENDS_ON.value  # EdgeKind value
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> GraphEdge:
        return cls(**data)


# Standard Android Framework, Jetpack & Java/Kotlin root types across ANY Android codebase
FRAMEWORK_ROOT_TYPES = {
    # Android SDK & Jetpack Core
    "Activity",
    "Fragment",
    "ComponentActivity",
    "AppCompatActivity",
    "FragmentActivity",
    "DialogFragment",
    "BottomSheetDialogFragment",
    "Application",
    "Context",
    "ContextWrapper",
    "Service",
    "BroadcastReceiver",
    "ContentProvider",
    "View",
    "ViewGroup",
    "R",
    "BuildConfig",
    # Architecture Components
    "ViewModel",
    "AndroidViewModel",
    # Java/Kotlin standard roots
    "Object",
    "Any",
    "Throwable",
    "Exception",
    "Serializable",
    "Parcelable",
}


def is_hub_or_base_symbol(name: str, fan_in_count: int = 0) -> bool:
    """Universally detects framework roots, generic base classes (Base* / *Base / Abstract*), or high fan-in hubs."""
    if name in FRAMEWORK_ROOT_TYPES:
        return True
    if name.startswith("Base") or name.endswith("Base") or name.startswith("Abstract") or name.endswith("Abstract"):
        return True
    # High fan-in threshold: any symbol imported/depended on by >= 25 classes is a project-level hub
    if fan_in_count >= 25:
        return True
    return False


# Kotlin & Java language specification keywords to ignore in declarations
KOTLIN_RESERVED_DECLARATIONS = {
    "companion",
    "object",
    "val",
    "var",
    "fun",
    "class",
    "interface",
    "get",
    "set",
    "for",
    "in",
    "is",
    "as",
    "when",
    "if",
    "else",
    "return",
    "override",
    "private",
    "public",
    "internal",
    "protected",
    "import",
    "package",
    "where",
    "by",
    "constructor",
    "init",
    "typealias",
    "enum",
    "sealed",
    "data",
    "abstract",
    "open",
    "final",
    "annotation",
    "suspend",
    "inline",
    "value",
    "operator",
    "infix",
    "tailrec",
    "external",
    "const",
    "lateinit",
    "vararg",
    "reified",
    "crossinline",
    "noinline",
    "it",
    "this",
    "super",
    "null",
    "true",
    "false",
}


def strip_comments_and_strings(text: str) -> str:
    """Removes single-line comments, multi-line comments, and string literals for accurate symbol parsing."""
    # Remove multi-line comments /* ... */
    text = re.sub(r"/\*[\s\S]*?\*/", " ", text)
    # Remove single-line comments // ...
    text = re.sub(r"//.*$", " ", text, flags=re.MULTILINE)
    # Remove triple-quoted strings """ ... """
    text = re.sub(r'"""[\s\S]*?"""', '""', text)
    # Remove standard double-quoted strings " ... " (handling escaped quotes)
    text = re.sub(r'"(?:\\.|[^"\\])*"', '""', text)
    return text


# Regex patterns for static parsing
PACKAGE_PATTERN = re.compile(r"^\s*package\s+([a-zA-Z0-9_.]+)", re.MULTILINE)
IMPORT_PATTERN = re.compile(r"^\s*import\s+(?:static\s+)?([a-zA-Z0-9_.*]+)", re.MULTILINE)
TYPE_TOKEN_PATTERN = re.compile(r"\b([A-Z][a-zA-Z0-9_]{1,})\b")
DECLARATION_PATTERN = re.compile(
    r"\b(?:class|interface|enum\s+class|sealed\s+class|sealed\s+interface|data\s+class|value\s+class|annotation\s+class|record)\s+([a-zA-Z0-9_]+)\b"
)
SWIFT_DECLARATION_PATTERN = re.compile(
    r"\b(?:struct|class|enum|protocol|actor)\s+([a-zA-Z0-9_]+)\b"
)
SWIFT_FUNC_PATTERN = re.compile(r"\bfunc\s+([a-zA-Z0-9_]+)\s*(?:<[^>]+>)?\s*\(")
SWIFT_TYPE_REF_PATTERN = re.compile(r"(?::|\b)[ \t]*([A-Z][a-zA-Z0-9_]{2,})\b")
NAMED_OBJECT_PATTERN = re.compile(r"\bobject\s+([a-zA-Z0-9_]+)\b")
COMPOSABLE_FUNC_PATTERN = re.compile(
    r"@Composable\s+(?:@[a-zA-Z0-9_.]+\s*(?:\([^)]*\)\s*)?)*(?:(?:public|private|internal|protected|expect|actual|inline|open|override)\s+)*fun\s+(?:<[^>\r\n]+>\s+)?(?:[a-zA-Z0-9_.<>?]+\.)?([a-zA-Z0-9_]+)\s*\("
)
FUNCTION_PATTERN = re.compile(r"\b(?:fun|suspend\s+fun)\s+([a-zA-Z0-9_]+)\s*\(")
# Keep Java member discovery line-oriented. The previous expression had two
# adjacent, overlapping whitespace repetitions and could backtrack
# catastrophically on large legacy Java files.
JAVA_METHOD_PATTERN = re.compile(
    r"(?m)^[ \t]*(?:(?:public|protected|private|static|final|abstract|synchronized|native|default)\s+)*"
    r"(?:<[^>\r\n]+>\s+)?[\w.$?<>\[\],]+\s+([a-zA-Z_][a-zA-Z0-9_]*)\s*\("
)
PYTHON_FUNC_PATTERN = re.compile(r"^\s*def\s+([a-zA-Z0-9_]+)\s*\(", re.MULTILINE)
EXTENDS_PATTERN = re.compile(r"\b(?:class|interface)\s+[a-zA-Z0-9_]+\s*(?:\([^)]*\))?\s*:\s*([a-zA-Z0-9_,\s<>]+)")
JAVA_EXTENDS_PATTERN = re.compile(r"\bclass\s+[a-zA-Z0-9_]+\s+extends\s+([a-zA-Z0-9_]+)")
JAVA_IMPLEMENTS_PATTERN = re.compile(r"\bclass\s+[a-zA-Z0-9_]+\s+implements\s+([a-zA-Z0-9_,\s]+)")
SET_CONTENT_LAYOUT_PATTERN = re.compile(r"R\.layout\.([a-zA-Z0-9_]+)")
XML_INCLUDE_PATTERN = re.compile(r'@layout/([a-zA-Z0-9_]+)')
XML_FRAGMENT_CLASS_PATTERN = re.compile(r'(?:android:name|class)="([a-zA-Z0-9_.]+)"')

GRADLE_INCLUDE_PATTERN = re.compile(r'''include\s*\(?\s*['":]([a-zA-Z0-9_:\-./]+)['"]?\s*\)?''')
GRADLE_PROJECT_DEP_PATTERN = re.compile(r'''\bproject\s*\(\s*(?:path\s*[:=]\s*)?['"](:[a-zA-Z0-9_:\-]+)['"]''')
GRADLE_TYPE_SAFE_DEP_PATTERN = re.compile(r'''\bprojects\.([a-zA-Z0-9_.]+)''')

# Common boilerplate / lifecycle / framework functions to skip in declaration indexing
IGNORED_FUNCTION_NAMES = {
    "equals", "hashcode", "tostring", "clone", "copy", "get", "set", "invoke", "call", "run",
    "main", "init", "oncreate", "ondestroy", "onstart", "onstop", "onpause", "onresume",
    "onviewcreated", "onattach", "ondetach", "apply", "let", "also", "with", "takeif", "takeunless"
}


class DependencyGraph:
    """Directed graph representing Android modules, classes, screens, and relationships."""

    def __init__(self):
        self.nodes: dict[str, GraphNode] = {}
        self.edges: list[GraphEdge] = []
        self._edge_keys: set[tuple[str, str, str]] = set()
        self._adj: dict[str, set[str]] = {}
        self._rev_adj: dict[str, set[str]] = {}

    def add_node(self, node: GraphNode) -> None:
        existing = self.nodes.get(node.id)
        if existing is not None and existing.file_path != node.file_path:
            # Preserve legacy IDs for unique symbols while retaining collisions
            # across modules/source sets instead of overwriting the first node.
            base_id = node.id
            suffix = hashlib.sha256(node.file_path.encode("utf-8")).hexdigest()[:12]
            node.id = f"{base_id}@@{suffix}"
        self.nodes[node.id] = node
        if node.id not in self._adj:
            self._adj[node.id] = set()
        if node.id not in self._rev_adj:
            self._rev_adj[node.id] = set()

    def add_edge(self, source: str, target: str, kind: str = EdgeKind.DEPENDS_ON.value, metadata: dict | None = None) -> None:
        if source == target:
            return
        edge_key = (source, target, kind)
        if edge_key in self._edge_keys:
            return
        self._edge_keys.add(edge_key)
        edge = GraphEdge(source=source, target=target, kind=kind, metadata=metadata or {})
        self.edges.append(edge)
        if source not in self._adj:
            self._adj[source] = set()
        if target not in self._rev_adj:
            self._rev_adj[target] = set()
        self._adj[source].add(target)
        self._rev_adj[target].add(source)

    def remove_node(self, node_id: str) -> None:
        self.nodes.pop(node_id, None)
        targets = self._adj.pop(node_id, set())
        for t in targets:
            if t in self._rev_adj:
                self._rev_adj[t].discard(node_id)
        sources = self._rev_adj.pop(node_id, set())
        for s in sources:
            if s in self._adj:
                self._adj[s].discard(node_id)
        self.edges = [e for e in self.edges if e.source != node_id and e.target != node_id]
        self._edge_keys = {(e.source, e.target, e.kind) for e in self.edges}

    def remove_edges_by_kind(self, kind: str) -> None:
        if not any(e.kind == kind for e in self.edges):
            return
        self.edges = [e for e in self.edges if e.kind != kind]
        self._edge_keys = {(e.source, e.target, e.kind) for e in self.edges}
        self._adj = {nid: set() for nid in self.nodes}
        self._rev_adj = {nid: set() for nid in self.nodes}
        for e in self.edges:
            self._adj.setdefault(e.source, set()).add(e.target)
            self._rev_adj.setdefault(e.target, set()).add(e.source)

    def get_targets(self, node_id: str) -> set[str]:
        return self._adj.get(node_id, set())

    def get_sources(self, node_id: str) -> set[str]:
        return self._rev_adj.get(node_id, set())

    def find_node(self, query: str) -> GraphNode | None:
        """Find node by exact ID, or match name/symbol/filepath case-insensitively with priority."""
        if query in self.nodes:
            return self.nodes[query]
        q_lower = query.lower()
        # 1. Exact name match
        for node in self.nodes.values():
            if node.name.lower() == q_lower:
                return node
        # 2. Exact declaration match
        for node in self.nodes.values():
            if any(d.lower() == q_lower for d in node.declarations):
                return node
        # 3. File path exact stem / filename match
        for node in self.nodes.values():
            if node.file_path and Path(node.file_path).stem.lower() == q_lower:
                return node
        # 4. Prefix / Substring match on name
        for node in self.nodes.values():
            if q_lower in node.name.lower():
                return node
        return None

    def find_nodes_partitioned(
        self, query: str, limit: int = 15
    ) -> tuple[list[GraphNode], list[GraphNode]]:
        """Find nodes matching query partitioned into exact matches and ranked partial matches."""
        q_clean = query.strip()
        q_lower = q_clean.lower()
        if not q_lower:
            return [], []

        exact_matches: list[GraphNode] = []
        prefix_matches: list[GraphNode] = []
        substring_name_matches: list[GraphNode] = []
        decl_matches: list[GraphNode] = []
        path_matches: list[GraphNode] = []
        seen: set[str] = set()

        for node in self.nodes.values():
            if node.id in seen:
                continue

            # 1. Exact Match: node.name, node.id, or exact declaration matches query
            is_exact = False
            if node.name == q_clean or node.id == q_clean or any(d == q_clean for d in node.declarations):
                is_exact = True
            elif node.name.lower() == q_lower or node.id.lower() == q_lower or any(d.lower() == q_lower for d in node.declarations):
                is_exact = True

            if is_exact:
                exact_matches.append(node)
                seen.add(node.id)
                continue

            # 2. Prefix Match: node.name starts with query
            if node.name.lower().startswith(q_lower):
                prefix_matches.append(node)
                seen.add(node.id)
                continue

            # 3. Substring in node.name
            if q_lower in node.name.lower():
                substring_name_matches.append(node)
                seen.add(node.id)
                continue

            # 4. Match in declarations (methods, composables, member classes)
            if any(q_lower in d.lower() for d in node.declarations):
                decl_matches.append(node)
                seen.add(node.id)
                continue

            # 5. Match in file_path, package, or metadata
            meta = node.metadata or {}
            meta_desc = str(meta.get("description") or meta.get("title") or meta.get("role") or "").lower()
            meta_usage = str(meta.get("usage") or "").lower()
            flags = [str(f).lower() for f in meta.get("flags", [])]

            if node.file_path and q_lower in node.file_path.lower():
                path_matches.append(node)
                seen.add(node.id)
            elif node.package and q_lower in node.package.lower():
                path_matches.append(node)
                seen.add(node.id)
            elif q_lower in meta_desc or q_lower in meta_usage or any(q_lower in f for f in flags):
                path_matches.append(node)
                seen.add(node.id)

        exact_matches.sort(key=lambda n: (len(n.name), n.name.lower()))
        prefix_matches.sort(key=lambda n: (len(n.name), n.name.lower()))
        substring_name_matches.sort(key=lambda n: (len(n.name), n.name.lower()))
        decl_matches.sort(key=lambda n: (len(n.name), n.name.lower()))
        path_matches.sort(key=lambda n: (len(n.file_path or n.name), n.name.lower()))

        partial_matches = (prefix_matches + substring_name_matches + decl_matches + path_matches)[:limit]
        return exact_matches, partial_matches

    def find_nodes(self, query: str, limit: int = 60) -> list[GraphNode]:
        """Find all nodes matching query across ID, name, declarations, file path, or metadata."""
        exact_matches, partial_matches = self.find_nodes_partitioned(query, limit=limit)
        results = exact_matches + partial_matches
        return results[:limit]

    def format_symbol_match(self, node: GraphNode, query: str = "", match_badge: str = "") -> str:
        """Formats a single matching node with explicit language, path, and layer."""
        lines = []
        lang = node.metadata.get("language", "")
        composable = node.metadata.get("composable", False)
        badge_str = f" {match_badge}" if match_badge else ""

        if node.type == EntityType.HARNESS_TOOL.value:
            lines.append(f"  * {node.name} [HARNESS_TOOL]{badge_str}")
            lines.append(f"    Path: {node.file_path}")
            if node.metadata.get("description"):
                lines.append(f"    Description: {node.metadata.get('description')}")
            if node.metadata.get("usage"):
                lines.append(f"    Usage: {node.metadata.get('usage')}")
        elif node.type == EntityType.WORKFLOW_PLAYBOOK.value:
            lines.append(f"  * {node.name} [WORKFLOW_PLAYBOOK]{badge_str}")
            lines.append(f"    Path: {node.file_path}")
            if node.metadata.get("title"):
                lines.append(f"    Title: {node.metadata.get('title')}")
        elif node.type == EntityType.SUBAGENT_ROSTER.value:
            lines.append(f"  * {node.name} [SUBAGENT]{badge_str}")
            lines.append(f"    Path: {node.file_path}")
            if node.metadata.get("role"):
                lines.append(f"    Role: {node.metadata.get('role')}")
            if node.metadata.get("description"):
                lines.append(f"    Description: {node.metadata.get('description')}")
        elif node.type in (EntityType.XML_LAYOUT.value, EntityType.NAV_GRAPH.value):
            lines.append(f"  * {node.name} [{node.type}]{badge_str}")
            lines.append(f"    Path: {node.file_path}")
            lines.append(f"    Module: {node.module}")
        else:
            tag = f"[{lang.upper()}_{node.type}]" if lang else f"[{node.type}]"
            if composable:
                tag = f"[COMPOSE_{node.type}]"
            lines.append(f"  * {node.name} {tag}{badge_str}")
            lines.append(f"    Path: {node.file_path}")
            if node.module:
                lines.append(f"    Module: {node.module}")
            if node.package:
                lines.append(f"    Package: {node.package}")
            targets = [self.nodes[t].name for t in self.get_targets(node.id) if t in self.nodes]
            if targets:
                lines.append(f"    Dependencies: {', '.join(targets[:6])}")

        if query:
            q_lower = query.lower().strip()
            matched_decls = [
                d for d in node.declarations
                if q_lower in d.lower() and d.lower() != node.name.lower()
            ]
            if matched_decls:
                lines.append(f"    Matched Member/Function: {', '.join(matched_decls[:6])}")

        return "\n".join(lines)

    def to_harness_inventory(self) -> str:
        """Renders an organized directory of all Harness CLI tools, Zero-Hop skills, workflows, and subagents."""
        tools = [n for n in self.nodes.values() if n.type == EntityType.HARNESS_TOOL.value]
        skills = [n for n in self.nodes.values() if n.type == EntityType.SKILL_PLAYBOOK.value]
        workflows = [n for n in self.nodes.values() if n.type == EntityType.WORKFLOW_PLAYBOOK.value]
        subagents = [n for n in self.nodes.values() if n.type == EntityType.SUBAGENT_ROSTER.value]

        lines = [
            "=" * 78,
            f"  Android AI Harness Infrastructure Topology ({len(tools)} tools, {len(skills)} skills, {len(workflows)} workflows, {len(subagents)} subagents)",
            "=" * 78,
        ]

        if tools:
            lines.append(f"\n[*] Core Harness CLI & Automation Tools ({len(tools)}):")
            for t in sorted(tools, key=lambda x: x.name):
                desc = t.metadata.get("description", "")
                usage = t.metadata.get("usage", "")
                lines.append(f"  - {t.name} [HARNESS_TOOL] ({t.file_path})")
                if desc and desc != t.name:
                    lines.append(f"    -> {desc}")
                if usage:
                    first_usage = usage.splitlines()[0] if usage else ""
                    lines.append(f"    -> Usage: {first_usage}")

        if skills:
            lines.append(f"\n[*] Zero-Hop Domain & Lifecycle Skills ({len(skills)}):")
            for sk in sorted(skills, key=lambda x: x.name):
                desc = sk.metadata.get("description", "")
                lines.append(f"  - {sk.name} [SKILL_PLAYBOOK] ({sk.file_path})")
                if desc and desc != sk.name:
                    lines.append(f"    -> {desc}")

        if workflows:
            lines.append(f"\n[*] Workflows & Governance Playbooks ({len(workflows)}):")
            for w in sorted(workflows, key=lambda x: x.name):
                title = w.metadata.get("title", w.name)
                lines.append(f"  - {w.name} [WORKFLOW_PLAYBOOK] ({w.file_path})")
                if title and title != w.name:
                    lines.append(f"    -> {title}")

        if subagents:
            lines.append(f"\n[*] Specialized Subagent Roster ({len(subagents)}):")
            for a in sorted(subagents, key=lambda x: x.name):
                role = a.metadata.get("role", a.name)
                desc = a.metadata.get("description", "")
                lines.append(f"  - {a.name} [SUBAGENT] ({a.file_path})")
                lines.append(f"    -> Role: {role}")
                if desc:
                    lines.append(f"    -> {desc}")

        return "\n".join(lines)

    def extract_feature_graph(
        self,
        feature_name: str,
        max_depth: int = 1,
    ) -> tuple[dict[str, GraphNode], list[GraphEdge]]:
        """Finds all nodes belonging to a feature package/module across any standard Android project layout."""
        q_lower = feature_name.lower().strip()
        feature_nodes: list[GraphNode] = []
        seen: set[str] = set()

        # 1. Match standard Android module or package directory structures
        for node in self.nodes.values():
            if node.id in seen:
                continue
            fp = (node.file_path or "").lower()
            mod = (node.module or "").lower()
            pkg = (node.package or "").lower()

            is_feature_path = (
                f"/features/{q_lower}/" in fp
                or f"/feature/{q_lower}/" in fp
                or f"/feature_{q_lower}/" in fp
                or f"/features_{q_lower}/" in fp
                or f"/{q_lower}/" in fp
                or fp.endswith(f"/{q_lower}.kt")
                or fp.endswith(f"/{q_lower}.java")
                or mod == f":feature:{q_lower}"
                or mod == f":features:{q_lower}"
                or mod == f":{q_lower}"
                or f".feature.{q_lower}." in f".{pkg}."
                or f".features.{q_lower}." in f".{pkg}."
            )
            if is_feature_path:
                feature_nodes.append(node)
                seen.add(node.id)

        # 2. If no directory matched, match class names starting with or containing the feature name
        if not feature_nodes:
            for node in self.nodes.values():
                if node.id in seen:
                    continue
                if (
                    node.name.lower() == q_lower
                    or node.name.lower().startswith(q_lower)
                    or any(d.lower() == q_lower or d.lower().startswith(q_lower) for d in node.declarations)
                ):
                    feature_nodes.append(node)
                    seen.add(node.id)

        start_ids = [n.id for n in feature_nodes]
        if not start_ids:
            matched = self.find_nodes(feature_name)
            start_ids = [n.id for n in matched]

        return self.extract_subgraph(start_ids, max_depth=max_depth, direction="outgoing")

    def to_slice_summary(self, nodes: dict[str, GraphNode] | None = None) -> str:
        """Renders a high-signal Clean Architecture layer breakdown for a set of nodes."""
        target_nodes = list(nodes.values()) if nodes is not None else list(self.nodes.values())
        if not target_nodes:
            return "[Empty Architecture Slice]"

        from _modules import is_kmp_or_android_test_path
        screens = [n for n in target_nodes if n.type in (EntityType.SCREEN.value, EntityType.XML_LAYOUT.value)]
        view_models = [n for n in target_nodes if n.type == EntityType.VIEW_MODEL.value]
        domain = [n for n in target_nodes if n.type == EntityType.USE_CASE.value or (n.file_path and "/domain/" in n.file_path)]
        data = [n for n in target_nodes if n.type in (EntityType.REPOSITORY.value, EntityType.DATA_SOURCE.value) or (n.file_path and "/data/" in n.file_path)]
        tests = [n for n in target_nodes if n.type == EntityType.TEST.value or (n.file_path and is_kmp_or_android_test_path(n.file_path))]

        lines = [
            f"=== Feature Architecture Slice ({len(target_nodes)} components) ===",
        ]

        if screens:
            lines.append(f"\n[UI Screens & Layouts] ({len(screens)}):")
            for sc in sorted(screens, key=lambda x: x.name):
                tag = "[COMPOSE]" if sc.metadata.get("composable") else "[XML]"
                targets = [self.nodes[t].name for t in self.get_targets(sc.id) if t in self.nodes]
                deps = f" -> {', '.join(targets[:4])}" if targets else ""
                lines.append(f"  * {sc.name} {tag} ({sc.file_path or 'unknown'}){deps}")

        if view_models:
            lines.append(f"\n[ViewModels & State Holders] ({len(view_models)}):")
            for vm in sorted(view_models, key=lambda x: x.name):
                targets = [self.nodes[t].name for t in self.get_targets(vm.id) if t in self.nodes]
                deps = f" -> {', '.join(targets[:4])}" if targets else ""
                lines.append(f"  * {vm.name} ({vm.file_path or 'unknown'}){deps}")

        if domain:
            lines.append(f"\n[Domain Layer (UseCases & Contracts)] ({len(domain)}):")
            for dm in sorted(domain, key=lambda x: x.name):
                lines.append(f"  * {dm.name} ({dm.file_path or 'unknown'})")

        if data:
            lines.append(f"\n[Data Layer (Repositories & Sources)] ({len(data)}):")
            for dt in sorted(data, key=lambda x: x.name):
                lines.append(f"  * {dt.name} ({dt.file_path or 'unknown'})")

        if tests:
            lines.append(f"\n[Unit & UI Tests] ({len(tests)}):")
            for tst in sorted(tests, key=lambda x: x.name):
                lines.append(f"  * {tst.name} ({tst.file_path or 'unknown'})")

        return "\n".join(lines)

    def list_all_features(self) -> dict[str, dict[str, int]]:
        """Scans all nodes and extracts discovered features with component breakdown."""
        features: dict[str, dict[str, int]] = {}

        feature_patterns = [
            re.compile(r"/(?:features|feature)/([a-zA-Z0-9_]+)/", re.IGNORECASE),
            re.compile(r"\.(?:features|feature)\.([a-zA-Z0-9_]+)\.", re.IGNORECASE),
            re.compile(r"^:features?:([a-zA-Z0-9_]+)", re.IGNORECASE),
        ]

        for node in self.nodes.values():
            fp = node.file_path or ""
            pkg = node.package or ""
            mod = node.module or ""

            feat_name: str | None = None
            for pat in feature_patterns:
                m = pat.search(fp) or pat.search(f".{pkg}.") or pat.search(mod)
                if m:
                    candidate = m.group(1).lower().strip()
                    if candidate not in ("base", "common", "core", "model", "models", "util", "utils", "di", "app"):
                        feat_name = candidate
                        break

            if feat_name:
                if feat_name not in features:
                    features[feat_name] = {"screens": 0, "view_models": 0, "domain": 0, "data": 0, "total": 0}

                features[feat_name]["total"] += 1
                if node.type in (EntityType.SCREEN.value, EntityType.XML_LAYOUT.value):
                    features[feat_name]["screens"] += 1
                elif node.type == EntityType.VIEW_MODEL.value:
                    features[feat_name]["view_models"] += 1
                elif node.type == EntityType.USE_CASE.value or (fp and "/domain/" in fp):
                    features[feat_name]["domain"] += 1
                elif node.type in (EntityType.REPOSITORY.value, EntityType.DATA_SOURCE.value) or (fp and "/data/" in fp):
                    features[feat_name]["data"] += 1

        return features

    def to_features_summary(self) -> str:
        """Renders an aggregated summary of all detected project features."""
        features = self.list_all_features()
        if not features:
            return "[-] No modular or package-based features detected in project structure."

        lines = [
            f"[*] Discovered Project Features ({len(features)}):",
            "--------------------------------------------------",
        ]
        for name in sorted(features.keys()):
            counts = features[name]
            parts = []
            if counts["screens"]:
                parts.append(f"{counts['screens']} screen(s)")
            if counts["view_models"]:
                parts.append(f"{counts['view_models']} vm(s)")
            if counts["domain"]:
                parts.append(f"{counts['domain']} domain")
            if counts["data"]:
                parts.append(f"{counts['data']} data")
            comp_str = f" ({', '.join(parts)})" if parts else ""
            lines.append(f"  - {name} [{counts['total']} components]{comp_str}")

        lines.append("--------------------------------------------------")
        lines.append("Run 'python agents/scripts/project_graph.py --feature <name>' for Clean Architecture slice.")
        return "\n".join(lines)

    def find_shortest_path(self, from_id: str, to_id: str) -> list[str]:
        """BFS shortest path from from_id to to_id."""
        if from_id not in self.nodes or to_id not in self.nodes:
            n_from = self.find_node(from_id)
            n_to = self.find_node(to_id)
            if not n_from or not n_to:
                return []
            from_id, to_id = n_from.id, n_to.id

        if from_id == to_id:
            return [from_id]

        queue: list[list[str]] = [[from_id]]
        visited: set[str] = {from_id}

        while queue:
            path = queue.pop(0)
            curr = path[-1]
            for neighbor in self.get_targets(curr):
                if neighbor == to_id:
                    return path + [neighbor]
                if neighbor not in visited:
                    visited.add(neighbor)
                    queue.append(path + [neighbor])
        return []

    def extract_subgraph(
        self,
        start_ids: list[str],
        max_depth: int = 1,
        direction: str = "outgoing",
    ) -> tuple[dict[str, GraphNode], list[GraphEdge]]:
        """Extract nodes and edges within max_depth hops around start_ids with universal hub protection."""
        sub_nodes: dict[str, GraphNode] = {}
        visited: set[str] = set()
        frontier: set[str] = set()

        for sid in start_ids:
            node = self.find_node(sid)
            if node:
                sub_nodes[node.id] = node
                frontier.add(node.id)
                visited.add(node.id)

        for _ in range(max_depth):
            next_frontier: set[str] = set()
            for curr in frontier:
                curr_node = self.nodes.get(curr)
                # Universal check: never expand out of framework roots or generic base classes
                if curr_node and is_hub_or_base_symbol(curr_node.name, len(self.get_sources(curr))):
                    continue

                neighbors: set[str] = set()
                if direction in ("outgoing", "both"):
                    neighbors.update(self.get_targets(curr))
                if direction in ("incoming", "both"):
                    for src in self.get_sources(curr):
                        src_node = self.nodes.get(src)
                        if src_node and not is_hub_or_base_symbol(src_node.name, len(self.get_sources(src))):
                            neighbors.add(src)

                for nbr in neighbors:
                    if nbr not in visited and nbr in self.nodes:
                        visited.add(nbr)
                        sub_nodes[nbr] = self.nodes[nbr]
                        nbr_node = self.nodes[nbr]
                        if not is_hub_or_base_symbol(nbr_node.name, len(self.get_sources(nbr))):
                            next_frontier.add(nbr)
            frontier = next_frontier
            if not frontier:
                break

        sub_node_ids = set(sub_nodes.keys())
        sub_edges = [
            e for e in self.edges
            if e.source in sub_node_ids and e.target in sub_node_ids
        ]
        return sub_nodes, sub_edges

    def to_compact(self, focus_id: str | None = None, max_depth: int = 2) -> str:
        """Compact text representation optimized for minimal tokens."""
        if focus_id:
            sub_nodes, sub_edges = self.extract_subgraph([focus_id], max_depth=max_depth)
        else:
            sub_nodes, sub_edges = self.nodes, self.edges

        if not sub_nodes:
            return "[Empty Graph]"

        lines: list[str] = []
        by_type: dict[str, list[GraphNode]] = {}
        for n in sub_nodes.values():
            by_type.setdefault(n.type, []).append(n)

        lines.append(f"Graph Summary: {len(sub_nodes)} nodes, {len(sub_edges)} edges")
        for t, nodes in sorted(by_type.items()):
            lines.append(f"[{t}] ({len(nodes)}): " + ", ".join(sorted(n.name for n in nodes)[:15]))
            if len(nodes) > 15:
                lines[-1] += f" ... +{len(nodes)-15} more"

        lines.append("Topology:")
        for edge in sub_edges[:40]:
            s_name = sub_nodes[edge.source].name if edge.source in sub_nodes else edge.source
            t_name = sub_nodes[edge.target].name if edge.target in sub_nodes else edge.target
            lines.append(f"  {s_name} -> {t_name} [{edge.kind}]")
        if len(sub_edges) > 40:
            lines.append(f"  ... and {len(sub_edges) - 40} more edges")

        return "\n".join(lines)

    def to_mermaid(self, title: str = "Android Code Graph", direction: str = "TD") -> str:
        """Mermaid diagram format for Markdown / Artifacts."""
        lines = [f"```mermaid\ngraph {direction}"]
        if title:
            lines.append(f'    %% {title}')

        styles = {
            EntityType.MODULE.value: "fill:#e1f5fe,stroke:#0288d1,stroke-width:2px",
            EntityType.SCREEN.value: "fill:#e8f5e9,stroke:#388e3c,stroke-width:2px",
            EntityType.VIEW_MODEL.value: "fill:#fff3e0,stroke:#f57c00,stroke-width:2px",
            EntityType.USE_CASE.value: "fill:#ede7f6,stroke:#512da8,stroke-width:1px",
            EntityType.REPOSITORY.value: "fill:#fce4ec,stroke:#c2185b,stroke-width:2px",
            EntityType.DATA_SOURCE.value: "fill:#efebe9,stroke:#5d4037,stroke-width:1px",
            EntityType.TEST.value: "fill:#f3e5f5,stroke:#7b1fa2,stroke-dasharray: 5 5",
            EntityType.XML_LAYOUT.value: "fill:#f9fbe7,stroke:#afb42b,stroke-width:1px",
        }

        def safe_id(nid: str) -> str:
            return re.sub(r"[^a-zA-Z0-9_]", "_", nid)

        for nid, node in sorted(self.nodes.items()):
            sid = safe_id(nid)
            label = f"{node.name}\\n({node.type})"
            lines.append(f'    {sid}["{label}"]')

        for edge in self.edges:
            s_id = safe_id(edge.source)
            t_id = safe_id(edge.target)
            lines.append(f'    {s_id} --> {t_id}')

        for nid, node in self.nodes.items():
            st = styles.get(node.type)
            if st:
                lines.append(f'    style {safe_id(nid)} {st}')

        lines.append("```")
        return "\n".join(lines)

    def to_dot(self, title: str = "Android Code Graph") -> str:
        """Graphviz DOT format."""
        lines = ['digraph AndroidGraph {', f'    label="{title}";', '    rankdir=LR;', '    node [shape=box, style=rounded, fontname="Helvetica"];']

        colors = {
            EntityType.MODULE.value: 'fillcolor="#E1F5FE", color="#0288D1", style="filled,rounded,bold"',
            EntityType.SCREEN.value: 'fillcolor="#E8F5E9", color="#388E3C", style="filled,rounded"',
            EntityType.VIEW_MODEL.value: 'fillcolor="#FFF3E0", color="#F57C00", style="filled,rounded"',
            EntityType.USE_CASE.value: 'fillcolor="#EDE7F6", color="#512DA8", style="filled,rounded"',
            EntityType.REPOSITORY.value: 'fillcolor="#FCE4EC", color="#C2185B", style="filled,rounded"',
            EntityType.DATA_SOURCE.value: 'fillcolor="#EFEBE9", color="#5D4037", style="filled,rounded"',
            EntityType.TEST.value: 'fillcolor="#F3E5F5", color="#7B1FA2", style="filled,rounded,dashed"',
            EntityType.XML_LAYOUT.value: 'fillcolor="#F9FBE7", color="#AFB42B", style="filled,rounded"',
        }

        def dot_id(nid: str) -> str:
            return '"' + nid.replace('"', '\\"') + '"'

        for nid, node in self.nodes.items():
            color_attr = colors.get(node.type, 'fillcolor="#FFFFFF", style="filled,rounded"')
            label = f"{node.name}\\n[{node.type}]"
            lines.append(f'    {dot_id(nid)} [label="{label}", {color_attr}];')

        for edge in self.edges:
            lines.append(f'    {dot_id(edge.source)} -> {dot_id(edge.target)};')

        lines.append('}')
        return "\n".join(lines)

    def to_dict(self, compact: bool = False) -> dict[str, Any]:
        return {
            "nodes": [n.to_dict(compact=compact) for n in self.nodes.values()],
            "edges": [e.to_dict() for e in self.edges],
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> DependencyGraph:
        graph = cls()
        for nd in data.get("nodes", []):
            graph.add_node(GraphNode.from_dict(nd))
        for ed in data.get("edges", []):
            graph.add_edge(ed["source"], ed["target"], kind=ed.get("kind", EdgeKind.DEPENDS_ON.value), metadata=ed.get("metadata", {}))
        return graph


# =========================================================================
# Parsers & Analyzers
# =========================================================================

def classify_entity_type(name: str, file_path: str, declarations: list[str], text: str) -> EntityType:
    """Universal classification for Android components across legacy & modern paradigms."""
    from _modules import is_kmp_or_android_test_path

    lower_name = name.lower()

    if is_kmp_or_android_test_path(file_path) or lower_name.endswith("test") or lower_name.endswith("tests"):
        return EntityType.TEST

    is_swift = file_path.lower().endswith(".swift")
    if is_swift:
        if lower_name.endswith("viewmodel") or "observableobject" in text.lower() or "@observable" in text.lower():
            return EntityType.VIEW_MODEL
        if lower_name.endswith("view") or lower_name.endswith("screen") or bool(re.search(r":\s*[^{]*\bView\b", text)):
            return EntityType.SCREEN

    if lower_name.endswith("screen") or "@composable" in text.lower() or "activity" in lower_name or "fragment" in lower_name or "dialog" in lower_name:
        return EntityType.SCREEN

    if lower_name.endswith("viewmodel") or lower_name.endswith("presenter") or lower_name.endswith("controller") or "@hiltviewmodel" in text.lower() or "viewmodel" in text.lower():
        return EntityType.VIEW_MODEL

    if lower_name.endswith("usecase") or lower_name.endswith("interactor"):
        return EntityType.USE_CASE

    if lower_name.endswith("repository") or lower_name.endswith("repo"):
        return EntityType.REPOSITORY

    if (
        lower_name.endswith("datasource")
        or lower_name.endswith("dao")
        or lower_name.endswith("api")
        or lower_name.endswith("service")
        or lower_name.endswith("database")
        or lower_name.endswith("db")
        or "@dao" in text.lower()
        or "@entity" in text.lower()
        or "@database" in text.lower()
    ):
        return EntityType.DATA_SOURCE

    return EntityType.COMPONENT


def parse_gradle_modules(repo: Path) -> tuple[dict[str, GraphNode], list[GraphEdge]]:
    """Parse settings.gradle(.kts) and build.gradle(.kts) across multi-module projects."""
    nodes: dict[str, GraphNode] = {}
    edges: list[GraphEdge] = []

    settings_files = [repo / "settings.gradle.kts", repo / "settings.gradle"]
    found_modules: set[str] = set()
    declared_modules: set[str] = set()
    module_dirs: dict[str, str] = {}

    for sf in settings_files:
        if sf.is_file():
            try:
                content = sf.read_text(encoding="utf-8", errors="replace")
                include_statements = re.finditer(
                    r'''(?ms)\binclude(?!Build)\s*(?:\((.*?)\)|([^\r\n]*))''', content,
                )
                for statement in include_statements:
                    body = statement.group(1) if statement.group(1) is not None else statement.group(2)
                    for raw_mod in re.findall(r'''["'](:[a-zA-Z0-9_:\-./]+)["']''', body or ""):
                        mod = raw_mod.strip()
                        if not mod.startswith(":"):
                            mod = f":{mod}"
                        found_modules.add(mod)
                        declared_modules.add(mod)
                for m in GRADLE_INCLUDE_PATTERN.finditer(content):
                    mod = m.group(1).strip()
                    if not mod.startswith(":"):
                        mod = f":{mod}"
                    found_modules.add(mod)
                    declared_modules.add(mod)
                for m in re.finditer(r'''include\s*['":]([a-zA-Z0-9_:\-./]+)['"]?''', content):
                    mod = m.group(1).strip()
                    if not mod.startswith(":"):
                        mod = f":{mod}"
                    found_modules.add(mod)
                    declared_modules.add(mod)
                for match in re.finditer(r'''project\s*\(\s*["'](:[^"']+)["']\s*\)\s*\.projectDir\s*=\s*file\s*\(\s*["']([^"']+)["']\s*\)''', content):
                    module_dirs[match.group(1)] = match.group(2)
            except (OSError, ValueError):
                pass

    if not found_modules:
        if (repo / "composeApp").is_dir() and not (repo / "app").is_dir():
            found_modules.add(":composeApp")
        else:
            found_modules.add(":app")
    elif (repo / "app").is_dir():
        found_modules.add(":app")

    for mod in sorted(found_modules):
        nodes[mod] = GraphNode(
            id=mod,
            name=mod,
            type=EntityType.MODULE.value,
            module=mod,
            file_path="",
            metadata={"declared": mod in declared_modules},
        )

    for mod in found_modules:
        mod_rel_path = mod.lstrip(":").replace(":", "/")
        mod_dir = repo / module_dirs.get(mod, mod_rel_path) if mod_rel_path else repo
        try:
            mod_dir.resolve().relative_to(repo.resolve())
        except ValueError:
            nodes[mod].metadata["unresolved_dependencies"] = True
            continue
        for bg_name in ("build.gradle.kts", "build.gradle"):
            bg_file = mod_dir / bg_name
            if bg_file.is_file():
                nodes[mod].file_path = bg_file.relative_to(repo).as_posix()
                try:
                    text = bg_file.read_text(encoding="utf-8", errors="replace")
                    resolved_spans = []
                    for m in GRADLE_PROJECT_DEP_PATTERN.finditer(text):
                        target_mod = m.group(1).strip()
                        if target_mod in found_modules:
                            resolved_spans.append(m.span())
                            if target_mod != mod:
                                edges.append(GraphEdge(source=mod, target=target_mod, kind=EdgeKind.DEPENDS_ON.value))

                    norm_modules = {re.sub(r"[-_]", "", fm.lower()): fm for fm in found_modules}
                    for m in GRADLE_TYPE_SAFE_DEP_PATTERN.finditer(text):
                        raw_target = m.group(1).strip().replace(".", ":")
                        candidate = f":{raw_target}"
                        target_mod = candidate if candidate in found_modules else norm_modules.get(re.sub(r"[-_]", "", candidate.lower()), candidate)
                        if target_mod in found_modules:
                            resolved_spans.append(m.span())
                            if target_mod != mod:
                                edges.append(GraphEdge(source=mod, target=target_mod, kind=EdgeKind.DEPENDS_ON.value))
                    unresolved = any(not any(start <= match.start() < end for start, end in resolved_spans)
                                     for match in re.finditer(r"\bproject\s*\(|\bprojects\.", text))
                    nodes[mod].metadata["unresolved_dependencies"] = unresolved or bool(re.search(r"apply\s*(?:\(|\s).*from", text))
                except Exception:
                    nodes[mod].metadata["unresolved_dependencies"] = True

    return nodes, edges



_KT_BINDS_PATTERN = re.compile(
    r"@Binds\b[\s\S]{0,240}?\bfun\s+[A-Za-z0-9_]+\s*\(\s*(?:@[A-Za-z0-9_.]+(?:\([^)]*\))?\s*)*[A-Za-z0-9_]+\s*:\s*([A-Z][A-Za-z0-9_]*)[<>?A-Za-z0-9_,\s]*\)\s*:\s*([A-Z][A-Za-z0-9_]*)"
)
_JAVA_BINDS_PATTERN = re.compile(
    r"@Binds\b[\s\S]{0,240}?\b([A-Z][A-Za-z0-9_]*)(?:<[^>]+>)?\s+[a-zA-Z_][A-Za-z0-9_]*\s*\(\s*(?:@[A-Za-z0-9_.]+(?:\([^)]*\))?\s*)*([A-Z][A-Za-z0-9_]*)(?:<[^>]+>)?\s+[a-zA-Z_][A-Za-z0-9_]*\s*\)"
)
_KT_PROVIDES_PATTERN = re.compile(
    r"@Provides\b[\s\S]{0,260}?\bfun\s+[A-Za-z0-9_]+\s*\([^)]*\)\s*:\s*([A-Z][A-Za-z0-9_]*)(?:<[^>]+>)?\s*(?:=\s*([A-Z][A-Za-z0-9_]*)\s*\(|\{[\s\S]{0,360}?\breturn\s+([A-Z][A-Za-z0-9_]*)\s*\()"
)
_KOIN_GENERIC_DSL_PATTERN = re.compile(
    r"\b(?:single|factory|scoped|viewModel)\s*<\s*([A-Z][A-Za-z0-9_]*)\s*>\s*(?:\([^)]*\))?\s*\{\s*(?:[A-Za-z0-9_,\s]+->\s*)?([A-Z][A-Za-z0-9_]*)\s*\("
)
_KOIN_OF_DSL_PATTERN = re.compile(
    r"\b(?:singleOf|factoryOf|scopedOf|viewModelOf)\s*\(\s*::\s*([A-Z][A-Za-z0-9_]*)\s*\)\s*\{[^}]{0,200}?\bbind\s*<\s*([A-Z][A-Za-z0-9_]*)\s*>"
)
_KOIN_INFIX_BIND_PATTERN = re.compile(
    r"\b(?:single|factory|scoped)\s*(?:\([^)]*\))?\s*\{\s*([A-Z][A-Za-z0-9_]*)\s*\([^)]*\)\s*\}\s*bind\s+([A-Z][A-Za-z0-9_]*)\s*::\s*class"
)
_KT_CLASS_SUPERTYPES_PATTERN = re.compile(
    r"\b(?:class|object)\s+([A-Z][A-Za-z0-9_]*)\b(?:\s*<[^>\r\n]+>)?(?:\s*(?:internal|private|protected|public)?\s*(?:@[A-Za-z0-9_.]+(?:\([^)]*\))?\s*)*(?:constructor\s*)?\([^)]*\))?\s*:\s*([^{=\r\n]+)"
)
_KT_INTERFACE_DECL_PATTERN = re.compile(
    r"\b(?:sealed\s+)?interface\s+([A-Z][A-Za-z0-9_]*)\b"
)


def _extract_di_and_contract_metadata(clean_text: str, is_java: bool) -> tuple[list[list[str]], dict[str, list[str]], set[str]]:
    """Return (di_bindings [[contract, impl, via], ...], supertypes_by_decl {Impl: [Contract, ...]}, interface_names)."""
    di_bindings: list[list[str]] = []
    seen_di: set[tuple[str, str]] = set()

    def _add_di(contract: str, impl: str, via: str) -> None:
        if not contract or not impl or contract == impl:
            return
        if contract in FRAMEWORK_ROOT_TYPES or impl in FRAMEWORK_ROOT_TYPES:
            return
        if (contract, impl) not in seen_di:
            seen_di.add((contract, impl))
            di_bindings.append([contract, impl, via])

    for m in _KT_BINDS_PATTERN.finditer(clean_text):
        _add_di(m.group(2).strip(), m.group(1).strip(), "hilt_binds")
    if is_java:
        for m in _JAVA_BINDS_PATTERN.finditer(clean_text):
            _add_di(m.group(1).strip(), m.group(2).strip(), "dagger_binds")
    for m in _KT_PROVIDES_PATTERN.finditer(clean_text):
        contract = m.group(1).strip()
        impl = (m.group(2) or m.group(3) or "").strip()
        _add_di(contract, impl, "hilt_provides")
    for m in _KOIN_GENERIC_DSL_PATTERN.finditer(clean_text):
        _add_di(m.group(1).strip(), m.group(2).strip(), "koin_dsl")
    for m in _KOIN_OF_DSL_PATTERN.finditer(clean_text):
        _add_di(m.group(2).strip(), m.group(1).strip(), "koin_of")
    for m in _KOIN_INFIX_BIND_PATTERN.finditer(clean_text):
        _add_di(m.group(2).strip(), m.group(1).strip(), "koin_bind")

    interface_names = {m.group(1).strip() for m in _KT_INTERFACE_DECL_PATTERN.finditer(clean_text)}
    if is_java:
        interface_names.update(m.group(1).strip() for m in re.finditer(r"\binterface\s+([A-Z][A-Za-z0-9_]*)\b", clean_text))

    supertypes_by_decl: dict[str, list[str]] = {}
    if is_java:
        for m in re.finditer(r"\bclass\s+([A-Z][A-Za-z0-9_]*)\b[^{]*?\bimplements\s+([^{]+)", clean_text):
            cls_name = m.group(1).strip()
            supers = [
                tok for tok in re.findall(r"\b([A-Z][A-Za-z0-9_]*)\b", m.group(2))
                if tok != cls_name and tok not in FRAMEWORK_ROOT_TYPES
            ]
            if supers:
                supertypes_by_decl[cls_name] = list(dict.fromkeys(supers))
    else:
        for m in _KT_CLASS_SUPERTYPES_PATTERN.finditer(clean_text):
            cls_name = m.group(1).strip()
            clause = re.split(r"\bwhere\b", m.group(2), maxsplit=1)[0]
            clause = re.sub(r"\([^)]*\)", " ", clause)
            for _ in range(4):
                next_clause = re.sub(r"<[^<>]*>", " ", clause)
                if next_clause == clause:
                    break
                clause = next_clause
            clause = re.sub(r"\bby\s+[A-Za-z0-9_.]+", " ", clause)
            supers = [
                tok.split(".")[-1]
                for tok in re.findall(r"\b([A-Z][A-Za-z0-9_.]*)\b", clause)
                if tok.split(".")[-1] != cls_name and tok.split(".")[-1] not in FRAMEWORK_ROOT_TYPES
            ]
            if supers:
                supertypes_by_decl[cls_name] = list(dict.fromkeys(supers))

    return di_bindings, supertypes_by_decl, interface_names


def parse_code_file(path: Path, repo: Path) -> list[GraphNode]:
    """Extract classes, screens, viewmodels, and layers from a Java, Kotlin, or Swift source file."""
    try:
        rel_path = path.relative_to(repo).as_posix()
    except ValueError:
        rel_path = path.as_posix()

    is_swift = path.suffix.lower() == ".swift"
    if "/src/" in rel_path:
        mod_parts = rel_path.split("/src/")[0]
        module_id = ":" + mod_parts.replace("/", ":") if mod_parts and mod_parts != "." else ":app"
    elif is_swift and "/" in rel_path:
        top_dir = rel_path.split("/", 1)[0]
        module_id = f":{top_dir}"
    else:
        module_id = ":app"

    try:
        raw_text = path.read_text(encoding="utf-8", errors="replace")
    except Exception:
        return []

    # Strip comments and string literals to prevent phantom symbols and false positive regex hits
    clean_text = strip_comments_and_strings(raw_text)

    pkg = ""
    pkg_m = PACKAGE_PATTERN.search(clean_text)
    if pkg_m:
        pkg = pkg_m.group(1).strip()

    raw_imports = [m.group(1).strip() for m in IMPORT_PATTERN.finditer(clean_text)]
    if is_swift:
        raw_imports.extend(m.group(1).strip() for m in SWIFT_TYPE_REF_PATTERN.finditer(clean_text))
    imports = [
        imp for imp in dict.fromkeys(raw_imports)
        if not imp.endswith(".*") and imp.split(".")[-1].lower() not in KOTLIN_RESERVED_DECLARATIONS
    ]

    if is_swift:
        raw_decls = [m.group(1).strip() for m in SWIFT_DECLARATION_PATTERN.finditer(clean_text)]
    else:
        raw_decls = [m.group(1).strip() for m in DECLARATION_PATTERN.finditer(clean_text)]
        for m in NAMED_OBJECT_PATTERN.finditer(clean_text):
            obj_name = m.group(1).strip()
            if obj_name.lower() not in KOTLIN_RESERVED_DECLARATIONS:
                raw_decls.append(obj_name)
    declared_type_names = set(raw_decls)

    is_java = path.suffix.lower() == ".java"
    lang = "Swift" if is_swift else ("Java" if is_java else "Kotlin")
    same_package_refs: list[str] = []
    if pkg and not is_swift:
        same_package_refs = [
            tok for tok in dict.fromkeys(m.group(1) for m in TYPE_TOKEN_PATTERN.finditer(clean_text))
            if tok not in declared_type_names
            and tok not in FRAMEWORK_ROOT_TYPES
            and tok.lower() not in KOTLIN_RESERVED_DECLARATIONS
        ]

    # Extract member and top-level functions (Kotlin, Java & Swift)
    if is_swift:
        raw_funcs = [m.group(1).strip() for m in SWIFT_FUNC_PATTERN.finditer(clean_text)]
    else:
        raw_funcs = [m.group(1).strip() for m in FUNCTION_PATTERN.finditer(clean_text)]
        if is_java:
            raw_funcs.extend([m.group(1).strip() for m in JAVA_METHOD_PATTERN.finditer(clean_text)])
    function_names = set(raw_funcs)

    for fn in raw_funcs:
        fn_lower = fn.lower()
        if (
            fn_lower not in KOTLIN_RESERVED_DECLARATIONS
            and fn_lower not in IGNORED_FUNCTION_NAMES
            and not fn.startswith("_")
            and len(fn) > 2
        ):
            raw_decls.append(fn)

    declarations = [
        d for d in raw_decls
        if d.lower() not in KOTLIN_RESERVED_DECLARATIONS and not d.startswith("_") and len(d) > 1
    ]

    composable_funcs = [
        m.group(1).strip() for m in COMPOSABLE_FUNC_PATTERN.finditer(clean_text)
        if m.group(1).strip().lower() not in KOTLIN_RESERVED_DECLARATIONS
    ]

    di_bindings: list[list[str]] = []
    supertypes_by_decl: dict[str, list[str]] = {}
    interface_names: set[str] = set()
    if not is_swift:
        di_bindings, supertypes_by_decl, interface_names = _extract_di_and_contract_metadata(clean_text, is_java)

    nodes: list[GraphNode] = []

    for fn in composable_funcs:
        if fn.endswith("Screen") or fn.endswith("View") or fn.endswith("Dialog") or fn.endswith("BottomSheet"):
            node_id = f"{pkg}.{fn}" if pkg else fn
            nodes.append(
                GraphNode(
                    id=node_id,
                    name=fn,
                    type=EntityType.SCREEN.value,
                    file_path=rel_path,
                    module=module_id,
                    package=pkg,
                    declarations=[fn] + [f for f in declarations if f != fn],
                    imports=imports,
                    metadata={"composable": True, "language": lang, "same_package_refs": same_package_refs},
                )
            )

    attached_di = False
    for decl in declarations:
        if decl in function_names and decl not in declared_type_names:
            continue  # Don't create separate top-level node for functions, they are indexed within class/file declarations
        node_id = f"{pkg}.{decl}" if pkg else decl
        etype = classify_entity_type(decl, rel_path, declarations, raw_text)
        node_meta: dict[str, Any] = {"language": lang, "same_package_refs": same_package_refs}
        if decl in interface_names:
            node_meta["is_interface"] = True
        if decl in supertypes_by_decl:
            node_meta["supertypes"] = supertypes_by_decl[decl]
        if di_bindings and not attached_di:
            node_meta["di_bindings"] = di_bindings
            attached_di = True
        nodes.append(
            GraphNode(
                id=node_id,
                name=decl,
                type=etype.value,
                file_path=rel_path,
                module=module_id,
                package=pkg,
                declarations=declarations,
                imports=imports,
                metadata=node_meta,
            )
        )

    if not nodes:
        name = path.stem
        if name.lower() not in KOTLIN_RESERVED_DECLARATIONS:
            etype = classify_entity_type(name, rel_path, [], raw_text)
            node_id = f"{pkg}.{name}" if pkg else name
            fallback_meta: dict[str, Any] = {"language": lang, "same_package_refs": same_package_refs}
            if di_bindings:
                fallback_meta["di_bindings"] = di_bindings
            nodes.append(
                GraphNode(
                    id=node_id,
                    name=name,
                    type=etype.value,
                    file_path=rel_path,
                    module=module_id,
                    package=pkg,
                    declarations=[name],
                    imports=imports,
                    metadata=fallback_meta,
                )
            )
    elif di_bindings and not attached_di:
        nodes[0].metadata["di_bindings"] = di_bindings

    return nodes


def parse_xml_file(path: Path, repo: Path) -> list[tuple[GraphNode, list[str]]]:
    """Parse XML layout or navigation files and return node with layout dependencies."""
    try:
        rel_path = path.relative_to(repo).as_posix()
    except ValueError:
        rel_path = path.as_posix()

    mod_parts = rel_path.split("/src/")[0]
    module_id = ":" + mod_parts.replace("/", ":") if mod_parts and mod_parts != "." else ":app"

    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except Exception:
        return []

    name = path.stem
    is_nav = "/navigation" in rel_path
    etype = EntityType.NAV_GRAPH.value if is_nav else EntityType.XML_LAYOUT.value

    referenced_symbols: list[str] = []
    for inc in XML_INCLUDE_PATTERN.findall(text):
        referenced_symbols.append(inc)
    for frag in XML_FRAGMENT_CLASS_PATTERN.findall(text):
        referenced_symbols.append(frag)

    node = GraphNode(
        id=f"layout:{name}",
        name=f"layout/{name}",
        type=etype,
        file_path=rel_path,
        module=module_id,
        declarations=[name],
        metadata={"xml": True, "is_nav": is_nav, "language": "XML", "xml_refs": referenced_symbols},
    )
    return [(node, referenced_symbols)]


def parse_harness_script(path: Path, repo: Path) -> GraphNode | None:
    """Extract metadata and CLI usage from a Harness Python tool script."""
    try:
        rel_path = path.relative_to(repo).as_posix()
    except ValueError:
        rel_path = path.as_posix()

    try:
        text = path.read_text(encoding="utf-8", errors="replace")
        import ast
        tree = ast.parse(text)
        doc = ast.get_docstring(tree) or ""
        doc_lines = [l.strip() for l in doc.splitlines() if l.strip()]
        title = doc_lines[0] if doc_lines else path.name
        usage_lines = [l for l in doc_lines if "python " in l or l.startswith("Usage:")]
        usage = "\n".join(usage_lines) if usage_lines else f"python {rel_path}"
        flags = re.findall(r"(--[a-zA-Z0-9_\-]+)", text)
        py_funcs = [
            m.group(1).strip() for m in PYTHON_FUNC_PATTERN.finditer(text)
            if not m.group(1).startswith("_") and len(m.group(1)) > 2
        ]
    except Exception:
        title = path.name
        usage = f"python {rel_path}"
        flags = []
        py_funcs = []

    return GraphNode(
        id=f"harness:{path.name}",
        name=path.name,
        type=EntityType.HARNESS_TOOL.value,
        file_path=rel_path,
        module=":harness",
        declarations=[path.stem, path.name] + py_funcs,
        metadata={
            "description": title,
            "usage": usage,
            "flags": sorted(set(flags)),
            "harness": True,
            "language": "Python",
        },
    )


def parse_skill_file(path: Path, repo: Path) -> GraphNode | None:
    """Extract metadata from a Zero-Hop SKILL.md playbook."""
    try:
        rel_path = path.relative_to(repo).as_posix()
    except ValueError:
        rel_path = path.as_posix()
    skill_name = path.parent.name
    description = skill_name
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
        for line in text.splitlines()[:25]:
            ls = line.strip()
            if ls.lower().startswith("name:"):
                val = ls.split(":", 1)[1].strip().strip("\"'")
                if val:
                    skill_name = val
            elif ls.lower().startswith("description:"):
                val = ls.split(":", 1)[1].strip().strip("\"'")
                if val and val not in (">- ", ">-", "|"):
                    description = val
    except OSError:
        pass
    return GraphNode(
        id=f"skill:{skill_name}",
        name=skill_name,
        type=EntityType.SKILL_PLAYBOOK.value,
        file_path=rel_path,
        module=":harness",
        declarations=[skill_name, f"{skill_name}/SKILL.md"],
        metadata={
            "description": description,
            "harness": True,
            "language": "Markdown",
        },
    )


def parse_workflow_file(path: Path, repo: Path) -> GraphNode | None:
    """Extract metadata from a Harness workflow guide."""
    try:
        rel_path = path.relative_to(repo).as_posix()
    except ValueError:
        rel_path = path.as_posix()

    try:
        text = path.read_text(encoding="utf-8", errors="replace")
        title = path.stem
        for line in text.splitlines():
            line_s = line.strip()
            if line_s.startswith("# "):
                title = line_s.lstrip("# ").strip()
                break
    except Exception:
        title = path.stem

    return GraphNode(
        id=f"workflow:{path.name}",
        name=path.name,
        type=EntityType.WORKFLOW_PLAYBOOK.value,
        file_path=rel_path,
        module=":harness",
        declarations=[path.stem, path.name],
        metadata={
            "title": title,
            "harness": True,
            "language": "Markdown",
        },
    )


def parse_subagent_file(path: Path, repo: Path) -> GraphNode | None:
    """Extract metadata from a Harness subagent spec JSON."""
    try:
        rel_path = path.relative_to(repo).as_posix()
    except ValueError:
        rel_path = path.as_posix()

    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        role = data.get("role", path.stem)
        desc = data.get("description", "")
    except Exception:
        role = path.stem
        desc = ""

    return GraphNode(
        id=f"subagent:{path.stem}",
        name=path.stem,
        type=EntityType.SUBAGENT_ROSTER.value,
        file_path=rel_path,
        module=":harness",
        declarations=[path.stem],
        metadata={
            "role": role,
            "description": desc,
            "harness": True,
            "language": "JSON",
        },
    )


# =========================================================================
# Incremental Cache & Self-Healing Engine
# =========================================================================

def resolve_cache_file(repo: Path) -> Path:
    """Resolve cache location based on layout (raw kit vs installed app)."""
    if (repo / "agents" / "VERSION").is_file() and not (repo / ".agents" / "scripts").is_dir():
        return repo / "agents" / "cache" / "project_graph.json"
    return repo / ".agents" / "cache" / "project_graph.json"


class GraphEngine:
    """Manages full dependency graph caching, incremental synchronization, and self-healing."""

    def __init__(self, repo_dir: Path | None = None):
        self.repo = (repo_dir or REPO).resolve()
        self.cache_file = resolve_cache_file(self.repo)
        self.graph = DependencyGraph()
        self.file_hashes: dict[str, str] = {}
        self.file_metadata: dict[str, dict[str, Any]] = {}
        self.symbol_to_node_id: dict[str, str] = {}
        self.fqn_to_node_id: dict[str, str] = {}
        self.symbol_to_node_ids: dict[str, list[str]] = {}
        self.fqn_to_node_ids: dict[str, list[str]] = {}
        self.file_to_node_ids: dict[str, list[str]] = {}
        self.healed_log: list[str] = []

    @property
    def graph_fingerprint(self) -> str:
        material = "".join(f"{k}:{v};" for k, v in sorted(self.file_hashes.items()))
        return hashlib.sha256(material.encode("utf-8")).hexdigest()[:16] if material else "empty_graph"

    def compute_file_hash(self, path: Path) -> str:
        try:
            content = path.read_bytes()
            return hashlib.sha256(content).hexdigest()
        except Exception:
            return ""

    def load_cache(self) -> bool:
        if not self.cache_file.is_file():
            return False
        try:
            data = json.loads(self.cache_file.read_text(encoding="utf-8"))
            if data.get("version") != "1.2.0":
                return False
            self.file_hashes = data.get("file_hashes", {})
            self.file_metadata = data.get("file_metadata", {})
            self.graph = DependencyGraph.from_dict(data.get("graph", {}))
            self._rebuild_symbol_index()
            self._rebuild_file_index()
            return True
        except Exception:
            return False

    def save_cache(self) -> None:
        try:
            self.cache_file.parent.mkdir(parents=True, exist_ok=True)
            payload = {
                "version": "1.2.0",
                "file_hashes": self.file_hashes,
                "file_metadata": self.file_metadata,
                "graph": self.graph.to_dict(),
            }
            self.cache_file.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
            # A few bytes the pre-tool hook can read without loading the whole cache.
            self.cache_file.with_name(self.cache_file.name + ".fingerprint").write_text(
                self.graph_fingerprint + "\n", encoding="utf-8",
            )
        except (OSError, ValueError):
            pass

    def _rebuild_symbol_index(self) -> None:
        self.symbol_to_node_id.clear()
        self.fqn_to_node_id.clear()
        self.symbol_to_node_ids.clear()
        self.fqn_to_node_ids.clear()
        for node in self.graph.nodes.values():
            self.fqn_to_node_id[node.id] = node.id
            if node.package:
                self.fqn_to_node_ids.setdefault(f"{node.package}.{node.name}", []).append(node.id)
                for decl in node.declarations:
                    self.fqn_to_node_ids.setdefault(f"{node.package}.{decl}", []).append(node.id)
            if node.name.lower() not in KOTLIN_RESERVED_DECLARATIONS:
                self.symbol_to_node_ids.setdefault(node.name, []).append(node.id)
                self.symbol_to_node_id[node.name] = node.id
            for decl in node.declarations:
                if decl.lower() not in KOTLIN_RESERVED_DECLARATIONS:
                    self.symbol_to_node_ids.setdefault(decl, []).append(node.id)
                    self.symbol_to_node_id[decl] = node.id

        # Single-value compatibility indexes contain only unambiguous identities.
        for fqn, candidates in self.fqn_to_node_ids.items():
            unique = sorted(set(candidates))
            self.fqn_to_node_ids[fqn] = unique
            if len(unique) == 1:
                self.fqn_to_node_id[fqn] = unique[0]
        for symbol, candidates in list(self.symbol_to_node_ids.items()):
            unique = sorted(set(candidates))
            self.symbol_to_node_ids[symbol] = unique
            if len(unique) == 1:
                self.symbol_to_node_id[symbol] = unique[0]
            else:
                self.symbol_to_node_id.pop(symbol, None)

    def _rebuild_file_index(self) -> None:
        self.file_to_node_ids.clear()
        for node_id, node in self.graph.nodes.items():
            if node.file_path:
                self.file_to_node_ids.setdefault(node.file_path, []).append(node_id)

    def ensure_loaded(self) -> bool:
        """Load the cached project graph or perform an in-memory sync if no cache exists yet."""
        if self.graph.nodes:
            return True
        if self.load_cache() and self.graph.nodes:
            return True
        self.sync(persist=False)
        return bool(self.graph.nodes)

    def find_symbol(self, query: str, limit: int = 10) -> dict[str, Any]:
        """Find matching graph nodes for a symbol query and return structured match dictionaries."""
        self.ensure_loaded()
        nodes = [
            n for n in self.graph.find_nodes(query, limit=limit)
            if n.type not in (EntityType.MODULE.value, EntityType.HARNESS_TOOL.value, EntityType.WORKFLOW_PLAYBOOK.value, EntityType.SUBAGENT_ROSTER.value)
        ]
        return {
            "query": query,
            "matches": [
                {
                    "id": n.id,
                    "name": n.name,
                    "kind": n.type,
                    "file_path": n.file_path,
                    "module": n.module,
                    "package": n.package,
                }
                for n in nodes[:limit]
            ],
        }

    def sync(self, force_full: bool = False, *, persist: bool = True, trust_stat: bool = False) -> dict[str, Any]:
        """Incremental synchronization: scans repo, updates dirty files, heals stale paths."""
        if force_full:
            self.graph = DependencyGraph()
            self.file_hashes.clear()
            self.file_metadata.clear()
            self._rebuild_symbol_index()
            self._rebuild_file_index()
        else:
            self.load_cache()

        extensions = {".kt", ".java", ".swift", ".gradle", ".kts"}
        current_files: dict[str, Path] = {}

        from _modules import SKIP_PARTS
        ignored_dir_names = set(SKIP_PARTS) | {".agents", ".harness-backup", "node_modules", ".idea"}
        layout_marker = f"{os.sep}res{os.sep}layout"
        nav_marker = f"{os.sep}res{os.sep}navigation"
        for root, dirs, files in os.walk(self.repo):
            dirs[:] = [d for d in dirs if d not in ignored_dir_names]
            is_xml_dir = layout_marker in root or nav_marker in root
            for f in files:
                dot = f.rfind(".")
                if dot < 0:
                    continue
                ext = f[dot:].lower()
                if ext in extensions or (ext == ".xml" and is_xml_dir):
                    fp = Path(root) / f
                    try:
                        rel = fp.relative_to(self.repo).as_posix()
                        current_files[rel] = fp
                    except ValueError:
                        pass

        # Discover Harness infrastructure (.agents in target project or agents in kit repo)
        harness_roots: list[Path] = []
        if (self.repo / ".agents" / "scripts").is_dir():
            harness_roots.append(self.repo / ".agents")
        if (self.repo / "agents" / "scripts").is_dir() and (self.repo / "agents" / "VERSION").is_file():
            harness_roots.append(self.repo / "agents")

        for hroot in harness_roots:
            scripts_dir = hroot / "scripts"
            skills_dir = hroot / "skills"
            workflows_dir = hroot / "workflows"
            subagents_dir = hroot / "subagents"

            if scripts_dir.is_dir():
                for sp in scripts_dir.glob("*.py"):
                    if not sp.name.startswith("_") or sp.name in ("_adb_core.py",):
                        rel = sp.relative_to(self.repo).as_posix()
                        current_files[rel] = sp
            if skills_dir.is_dir():
                for skp in skills_dir.glob("*/SKILL.md"):
                    rel = skp.relative_to(self.repo).as_posix()
                    current_files[rel] = skp
            if workflows_dir.is_dir():
                for wp in workflows_dir.glob("*.md"):
                    rel = wp.relative_to(self.repo).as_posix()
                    current_files[rel] = wp
            if subagents_dir.is_dir():
                for ap in subagents_dir.glob("*.json"):
                    rel = ap.relative_to(self.repo).as_posix()
                    current_files[rel] = ap

        added: list[str] = []
        modified: list[str] = []
        deleted: list[str] = [rel for rel in self.file_hashes if rel not in current_files]
        files_hashed = 0
        metadata_changed = False

        for rel, path in current_files.items():
            try:
                st = path.stat()
                mtime_ns = getattr(st, "st_mtime_ns", int(st.st_mtime * 1e9))
                ctime_ns = getattr(st, "st_ctime_ns", int(st.st_ctime * 1e9))
                size = st.st_size
                dev = getattr(st, "st_dev", 0)
                ino = getattr(st, "st_ino", 0)
            except (OSError, ValueError):
                mtime_ns = 0
                ctime_ns = 0
                size = 0
                dev = 0
                ino = 0

            cached_hash = self.file_hashes.get(rel)
            meta = self.file_metadata.get(rel) or {}
            if (
                trust_stat
                and not force_full
                and cached_hash is not None
                and size > 0
                and meta.get("size") == size
                and meta.get("mtime_ns") == mtime_ns
                and meta.get("ctime_ns") == ctime_ns
                and meta.get("dev") == dev
                and meta.get("ino") == ino
            ):
                curr_hash = cached_hash
            else:
                # Default mode (trust_stat=False) hashes every source so restored
                # timestamps and same-size edits are always caught.
                curr_hash = self.compute_file_hash(path)
                files_hashed += 1
                new_meta = {
                    "size": size,
                    "mtime_ns": mtime_ns,
                    "ctime_ns": ctime_ns,
                    "dev": dev,
                    "ino": ino,
                    "hash": curr_hash,
                }
                if meta != new_meta:
                    metadata_changed = True
                self.file_metadata[rel] = new_meta

            if cached_hash is None:
                added.append(rel)
                self.file_hashes[rel] = curr_hash
            elif cached_hash != curr_hash:
                modified.append(rel)
                self.file_hashes[rel] = curr_hash

        for rel in deleted:
            self.file_hashes.pop(rel, None)
            self.file_metadata.pop(rel, None)
            nodes_to_remove = list(self.file_to_node_ids.get(rel, []))
            for nid in nodes_to_remove:
                self.graph.remove_node(nid)

        dirty_files = set(added + modified)
        files_parsed = 0
        if dirty_files or not self.graph.nodes:
            had_existing_nodes = bool(self.graph.nodes)
            has_module_nodes = any(n.type == EntityType.MODULE.value for n in self.graph.nodes.values())
            gradle_dirty = any(rel.endswith((".gradle", ".kts")) for rel in (dirty_files | set(deleted)))
            if not has_module_nodes or gradle_dirty or not had_existing_nodes:
                if has_module_nodes and gradle_dirty:
                    for nid in [n.id for n in self.graph.nodes.values() if n.type == EntityType.MODULE.value]:
                        self.graph.remove_node(nid)
                mod_nodes, mod_edges = parse_gradle_modules(self.repo)
                for m_node in mod_nodes.values():
                    self.graph.add_node(m_node)
                for m_edge in mod_edges:
                    self.graph.add_edge(m_edge.source, m_edge.target, kind=m_edge.kind)

            xml_connections: list[tuple[GraphNode, list[str]]] = []

            for rel in (dirty_files if had_existing_nodes else current_files.keys()):
                files_parsed += 1
                p = current_files[rel]
                existing_nodes = list(self.file_to_node_ids.get(rel, []))
                for nid in existing_nodes:
                    self.graph.remove_node(nid)

                if p.suffix.lower() in (".kt", ".java", ".swift"):
                    nodes = parse_code_file(p, self.repo)
                    for n in nodes:
                        self.graph.add_node(n)
                elif p.suffix.lower() == ".xml" and ("/layout" in rel or "/navigation" in rel):
                    xml_items = parse_xml_file(p, self.repo)
                    for n, refs in xml_items:
                        self.graph.add_node(n)
                        xml_connections.append((n, refs))
                elif p.suffix.lower() == ".py" and ("/scripts/" in rel or rel.startswith("agents/scripts") or rel.startswith(".agents/scripts")):
                    hn = parse_harness_script(p, self.repo)
                    if hn:
                        self.graph.add_node(hn)
                elif p.name == "SKILL.md" and ("/skills/" in rel or rel.startswith("agents/skills/") or rel.startswith(".agents/skills/")):
                    sn = parse_skill_file(p, self.repo)
                    if sn:
                        self.graph.add_node(sn)
                elif p.suffix.lower() == ".md" and ("/workflows/" in rel or rel.startswith("agents/workflows") or rel.startswith(".agents/workflows")):
                    wn = parse_workflow_file(p, self.repo)
                    if wn:
                        self.graph.add_node(wn)
                elif p.suffix.lower() == ".json" and ("/subagents/" in rel or rel.startswith("agents/subagents") or rel.startswith(".agents/subagents")):
                    an = parse_subagent_file(p, self.repo)
                    if an:
                        self.graph.add_node(an)

            self._rebuild_symbol_index()
            self._rebuild_file_index()
            self.graph.remove_edges_by_kind(EdgeKind.BINDS.value)
            from _modules import is_kmp_or_android_test_path as _is_test_p

            def _resolve_type_for_node(owner: GraphNode, sym_name: str) -> str | None:
                if not sym_name:
                    return None
                for imp in owner.imports:
                    if imp == sym_name or imp.endswith(f".{sym_name}"):
                        tid = self.fqn_to_node_id.get(imp) or (imp if imp in self.graph.nodes else None)
                        if tid:
                            return tid
                if owner.package:
                    same_pkg = self.fqn_to_node_id.get(f"{owner.package}.{sym_name}")
                    if same_pkg:
                        return same_pkg
                cands = self.symbol_to_node_ids.get(sym_name, [])
                if len(cands) == 1:
                    return cands[0]
                return None

            for node in list(self.graph.nodes.values()):
                if node.type == EntityType.MODULE.value:
                    continue

                for imp in node.imports:
                    target_id = self.fqn_to_node_id.get(imp) or (imp if imp in self.graph.nodes else None)
                    if not target_id:
                        target_sym = imp.split(".")[-1]
                        candidates = self.symbol_to_node_ids.get(target_sym, [])
                        if len(candidates) == 1:
                            target_id = candidates[0]
                    if target_id and target_id != node.id:
                        self.graph.add_edge(node.id, target_id, kind=EdgeKind.DEPENDS_ON.value)

                if node.package:
                    for ref in node.metadata.get("same_package_refs") or []:
                        target_id = self.fqn_to_node_id.get(f"{node.package}.{ref}")
                        if target_id and target_id != node.id:
                            target_node = self.graph.nodes.get(target_id)
                            if target_node and target_node.file_path != node.file_path:
                                self.graph.add_edge(node.id, target_id, kind=EdgeKind.DEPENDS_ON.value)

                # Explicit Hilt / Dagger / Koin DI bindings (`Contract --BINDS--> Impl`)
                for binding in (node.metadata or {}).get("di_bindings") or []:
                    if isinstance(binding, (list, tuple)) and len(binding) >= 2:
                        contract_sym, impl_sym = str(binding[0]), str(binding[1])
                        via_kind = str(binding[2]) if len(binding) >= 3 else "di"
                        contract_id = _resolve_type_for_node(node, contract_sym)
                        impl_id = _resolve_type_for_node(node, impl_sym)
                        if contract_id and impl_id and contract_id != impl_id:
                            self.graph.add_edge(contract_id, impl_id, kind=EdgeKind.BINDS.value, metadata={"via": via_kind, "module_file": node.file_path})
                            if node.id not in (contract_id, impl_id):
                                self.graph.add_edge(node.id, contract_id, kind=EdgeKind.DEPENDS_ON.value)
                                self.graph.add_edge(node.id, impl_id, kind=EdgeKind.DEPENDS_ON.value)

                # Clean Architecture interface-to-implementation supertypes (`Interface --BINDS--> Impl`)
                for super_sym in (node.metadata or {}).get("supertypes") or []:
                    contract_id = _resolve_type_for_node(node, str(super_sym))
                    if contract_id and contract_id != node.id:
                        contract_node = self.graph.nodes.get(contract_id)
                        if contract_node and (contract_node.metadata or {}).get("is_interface"):
                            if not (node.file_path and _is_test_p(node.file_path)):
                                self.graph.add_edge(contract_id, node.id, kind=EdgeKind.BINDS.value, metadata={"via": "implements"})

            xml_refs_by_id: dict[str, list[str]] = {
                xnode.id: list(refs) for xnode, refs in xml_connections
            }
            for node in list(self.graph.nodes.values()):
                if (node.metadata or {}).get("xml") and node.id not in xml_refs_by_id:
                    stored_refs = (node.metadata or {}).get("xml_refs")
                    if isinstance(stored_refs, list):
                        xml_refs_by_id[node.id] = list(stored_refs)

            for xnode_id, refs in xml_refs_by_id.items():
                if xnode_id not in self.graph.nodes:
                    continue
                for ref in refs:
                    target_id = (
                        self.fqn_to_node_id.get(ref)
                        or (ref if ref in self.graph.nodes else None)
                        or self.symbol_to_node_id.get(ref)
                    )
                    if not target_id and "." in ref:
                        short_ref = ref.rsplit(".", 1)[-1]
                        target_id = self.symbol_to_node_id.get(short_ref)
                    if target_id and target_id != xnode_id and not target_id.startswith("layout:"):
                        self.graph.add_edge(xnode_id, target_id, kind=EdgeKind.RENDERS.value)
                    elif f"layout:{ref}" in self.graph.nodes:
                        self.graph.add_edge(xnode_id, f"layout:{ref}", kind=EdgeKind.CONTAINS.value)

            if persist:
                self.save_cache()
        elif deleted:
            # Only deletions: the fingerprint changed too, so the saved graph must follow.
            self._rebuild_symbol_index()
            self._rebuild_file_index()
            if persist:
                self.save_cache()
        elif metadata_changed and persist:
            self.save_cache()

        return {
            "added": len(added),
            "modified": len(modified),
            "deleted": len(deleted),
            "files_discovered": len(current_files),
            "files_hashed": files_hashed,
            "files_parsed": files_parsed,
            "total_nodes": len(self.graph.nodes),
            "total_edges": len(self.graph.edges),
            "healed": len(self.healed_log),
            "graph_fingerprint": self.graph_fingerprint,
        }

    def heal_symbol(self, query: str) -> tuple[GraphNode | None, str | None]:
        """Self-healing lookup: verifies disk path, auto-corrects moved/renamed files."""
        node = self.graph.find_node(query)
        if not node:
            return None, None

        if node.file_path:
            full_path = self.repo / node.file_path
            if full_path.is_file():
                return node, None

            old_path = node.file_path
            found_path: Path | None = None

            from _modules import SKIP_PARTS
            target_filename = Path(old_path).name
            for cand in self.repo.glob(f"**/{target_filename}"):
                if cand.is_file() and not (set(cand.parts) & SKIP_PARTS):
                    found_path = cand
                    break

            if found_path:
                new_rel = found_path.relative_to(self.repo).as_posix()
                node.file_path = new_rel
                heal_msg = f"[HEALED] Symbol '{node.name}' moved from '{old_path}' -> '{new_rel}'"
                self.healed_log.append(heal_msg)
                self.save_cache()
                return node, heal_msg

        return node, None

    def dereference_string(self, query: str) -> str:
        """Finds UI string resources matching query and traces associated screens and layouts."""
        return dereference_string_to_card(self.repo, query, nodes=self.graph.nodes)


# =========================================================================
# UI String Resource Dereferencing & Localization Matching Engine
# =========================================================================

STRING_TAG_PATTERN = re.compile(
    r'<string\s+name=["\']([a-zA-Z0-9_]+)["\'][^>]*>(.*?)</string>',
    re.DOTALL | re.IGNORECASE,
)


def normalize_arabic(text: str) -> str:
    """Normalizes Arabic text for tolerant matching across spelling variations."""
    t = re.sub(r"[إأآا]", "ا", text)
    t = re.sub(r"ة", "ه", t)
    t = re.sub(r"[ىي]", "ي", t)
    t = re.sub(r"[\u064B-\u0652\u0670]", "", t)
    return t.lower().strip()


def unescape_xml_string(raw: str) -> str:
    """Removes CDATA and unescapes standard XML/HTML entities and string escape sequences."""
    text = re.sub(r"<!\[CDATA\[(.*?)\]\]>", r"\1", raw, flags=re.DOTALL)
    text = html.unescape(text)
    text = text.replace(r'\"', '"').replace(r"\'", "'").replace(r"\n", " ").replace(r"\t", " ")
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def extract_locale_from_dir(dir_name: str) -> str:
    """Extracts locale code from directory name (values -> default, values-ar -> ar)."""
    if dir_name == "values":
        return "default"
    if dir_name.startswith("values-"):
        return dir_name[7:]
    return dir_name


def find_string_resources(repo: Path, query: str) -> list[dict[str, Any]]:
    """Scans all res/values*/strings*.xml and composeResources/values*/strings*.xml in repo and matches against query (value or key)."""
    from _modules import SKIP_PARTS

    q_raw = query.strip()
    q_norm = normalize_arabic(q_raw)
    q_lower = q_raw.lower()

    matches: list[dict[str, Any]] = []
    ignored_dir_names = set(SKIP_PARTS) | {".agents", ".harness-backup", "node_modules", ".idea", ".gemini", "cache"}

    for root, dirs, files in os.walk(repo):
        dirs[:] = [d for d in dirs if d not in ignored_dir_names]
        rel_root = Path(root)
        if ("res" in rel_root.parts or "composeResources" in rel_root.parts) and rel_root.name.startswith("values"):
            locale = extract_locale_from_dir(rel_root.name)
            for f in files:
                if f.endswith(".xml") and ("string" in f.lower() or f == "donottranslate.xml"):
                    xml_path = rel_root / f
                    try:
                        rel_path = xml_path.relative_to(repo).as_posix()
                    except ValueError:
                        rel_path = xml_path.as_posix()

                    try:
                        content = xml_path.read_text(encoding="utf-8", errors="replace")
                    except Exception:
                        continue

                    for m in STRING_TAG_PATTERN.finditer(content):
                        key = m.group(1).strip()
                        raw_val = m.group(2)
                        val = unescape_xml_string(raw_val)
                        val_norm = normalize_arabic(val)

                        score = 0
                        if q_norm and q_norm == val_norm:
                            score = 100
                        elif q_lower and q_lower == key.lower():
                            score = 90
                        elif q_norm and q_norm in val_norm:
                            score = 80
                        elif q_lower and q_lower in val.lower():
                            score = 70
                        elif q_lower and q_lower in key.lower():
                            score = 60

                        if score > 0:
                            line_num = content.count("\n", 0, m.start()) + 1
                            matches.append({
                                "key": key,
                                "value": val,
                                "locale": locale,
                                "file_path": rel_path,
                                "line_number": line_num,
                                "score": score,
                            })

    matches.sort(key=lambda x: (-x["score"], x["key"], x["locale"]))
    return matches


def find_string_usages(
    repo: Path,
    key: str,
    nodes: dict[str, GraphNode] | None = None,
    max_usages: int = 10,
) -> list[dict[str, Any]]:
    """Finds code components (Screens, ViewModels, Layouts) referencing R.string.<key>, Res.string.<key>, or @string/<key>."""
    from _modules import SKIP_PARTS

    usages: list[dict[str, Any]] = []

    file_to_node: dict[str, GraphNode] = {}
    if nodes:
        for node in nodes.values():
            if node.file_path:
                norm_fp = Path(node.file_path).as_posix().lower()
                file_to_node[norm_fp] = node

    usage_pat = re.compile(
        rf"(?:(?:R|Res)\.string\.{re.escape(key)}\b|@string/{re.escape(key)}\b)",
        re.IGNORECASE,
    )

    ignored_dirs = set(SKIP_PARTS) | {".agents", ".harness-backup", "node_modules", ".idea", ".gemini", "cache"}
    valid_exts = {".kt", ".java", ".xml"}

    for root, dirs, files in os.walk(repo):
        dirs[:] = [d for d in dirs if d not in ignored_dirs]
        rel_root = Path(root)

        if ("res" in rel_root.parts or "composeResources" in rel_root.parts) and rel_root.name.startswith("values"):
            continue

        for f in files:
            ext = Path(f).suffix.lower()
            if ext not in valid_exts:
                continue

            if f.endswith(".xml") and "string" in f.lower():
                continue

            file_path = rel_root / f
            try:
                rel_posix = file_path.relative_to(repo).as_posix()
            except ValueError:
                rel_posix = file_path.as_posix()

            try:
                content = file_path.read_text(encoding="utf-8", errors="replace")
            except Exception:
                continue

            if key not in content:
                continue

            lines = content.splitlines()
            for line_idx, line in enumerate(lines, start=1):
                if usage_pat.search(line):
                    norm_key = rel_posix.lower()
                    matched_node = file_to_node.get(norm_key)
                    comp_name = matched_node.name if matched_node else Path(f).stem
                    comp_type = matched_node.type if matched_node else ("XML_LAYOUT" if ext == ".xml" else "CODE")

                    usages.append({
                        "component_name": comp_name,
                        "component_type": comp_type,
                        "file_path": rel_posix,
                        "line_number": line_idx,
                        "line_content": line.strip()[:100],
                    })
                    if len(usages) >= max_usages:
                        return usages

    return usages


def dereference_string_to_card(
    repo: Path,
    query: str,
    nodes: dict[str, GraphNode] | None = None,
) -> str:
    """End-to-end string dereferencing engine: matches UI string to resource and finds all code usages."""
    matches = find_string_resources(repo, query)
    if not matches:
        return (
            f"[-] No string resources found matching '{query}' in res/values*/strings*.xml.\n"
            "Tips:\n"
            f"  - If searching for an English symbol or class: python agents/scripts/project_graph.py --find {query}\n"
            "  - To list all detected features: python agents/scripts/project_graph.py --features"
        )

    grouped: dict[str, dict[str, Any]] = {}
    for m in matches:
        k = m["key"]
        if k not in grouped:
            grouped[k] = {
                "key": k,
                "values": [],
                "score": m["score"],
            }
        grouped[k]["values"].append((m["locale"], m["value"], m["file_path"], m["line_number"]))

    sorted_keys = sorted(grouped.keys(), key=lambda k: -grouped[k]["score"])

    lines = [
        f"[*] UI String Dereference for '{query}' ({len(sorted_keys)} key(s) matched):",
        "================================================================================",
    ]

    for k in sorted_keys[:5]:
        data = grouped[k]
        lines.append(f"[STRING RESOURCE] R.string.{k}")
        lines.append("  Translations:")
        for loc, val, fp, ln in data["values"][:4]:
            val_display = f'"{val}"' if len(val) <= 60 else f'"{val[:57]}..."'
            lines.append(f"    * [{loc}] {val_display} ({fp}:{ln})")

        usages = find_string_usages(repo, k, nodes=nodes, max_usages=6)
        if usages:
            lines.append(f"  Referenced in {len(usages)} component(s):")
            for u in usages:
                lines.append(
                    f"    * {u['component_name']} [{u['component_type']}] -> {u['file_path']}:{u['line_number']}"
                )

            suggested_features = set()
            for u in usages:
                fp_lower = u["file_path"].lower()
                m_feat = re.search(r"/(?:features|feature)/([a-zA-Z0-9_]+)/", fp_lower)
                if m_feat:
                    suggested_features.add(m_feat.group(1))

            lines.append("  Suggested Next Exploration:")
            for sf in sorted(suggested_features):
                lines.append(f"    python agents/scripts/project_graph.py --feature {sf}")
            top_comp = usages[0]["component_name"]
            lines.append(f"    python agents/scripts/project_graph.py --find {top_comp}")
        else:
            lines.append("  [-] No direct static references found in layouts or Kotlin/Java source files.")
            lines.append(f"  Suggested Action: python agents/scripts/project_graph.py --find {k}")

        lines.append("--------------------------------------------------------------------------------")

    return "\n".join(lines)


def render_dot_to_image(dot_content: str, output_path: Path, img_format: str = "svg") -> tuple[bool, str]:
    """Optional rendering using system Graphviz CLI (dot) if available."""
    dot_bin = shutil.which("dot")
    if not dot_bin:
        return False, "Graphviz 'dot' binary is not installed or not in PATH."

    try:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        res = subprocess.run(
            [dot_bin, f"-T{img_format}", "-o", str(output_path)],
            input=dot_content,
            capture_output=True,
            text=True, encoding="utf-8", errors="replace",
            check=False,
        )
        if res.returncode == 0:
            return True, f"Rendered graph successfully to: {output_path}"
        return False, f"Graphviz dot error (exit {res.returncode}): {res.stderr}"
    except Exception as e:
        return False, f"Failed to execute dot: {e}"
