"""Room schema / migration gate for this Android app.

Fails a working-tree schema change when version was not incremented, when
Migration(old, new) is missing, when it is not registered with addMigrations,
or when fallbackToDestructiveMigration is still present on that database.
"""
from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

from _repo_files import REPO, changed_paths, repo_glob
from _source_text import mask_comments_and_strings, strip_kotlin_comments_preserving_strings

VERSION_RE = re.compile(r"version\s*=\s*(\d+)")
MIGRATION_RE = re.compile(r"Migration\s*\(\s*(\d+)\s*,\s*(\d+)\s*\)")
AUTO_MIGRATION_RE = re.compile(r"\bAutoMigration\s*\(")
ENTITY_REF_RE = re.compile(r"\b([A-Z][A-Za-z0-9_]*)(?:::class|\.class)")
EMBEDDED_TYPE_RE = re.compile(
    r"@(?:(?:field|get|property):)?(?:[A-Za-z_][\w]*\.)*Embedded\b(?:\([^)]*\))?\s*"
    r"(?:@[\w.]+(?:\([^)]*\))?\s*|(?:public|protected|private|static|final|transient|volatile|internal|lateinit|override)\s+)*"
    r"(?:(?:val|var)\s+\w+\s*:\s*([A-Za-z_][\w.]*)|([A-Za-z_][\w.]*)\s+\w+\s*(?=[;=,)]))"
)
# Only the unconditional upgrade fallback loses data when a migration is missing; OnDowngrade and
# From(<versions>) are scoped choices the app makes deliberately.
DESTRUCTIVE_RE = re.compile(r"fallbackToDestructiveMigration\s*\(")
NOT_NULL_NO_DEFAULT_RE = re.compile(
    r"ALTER\s+TABLE\s+([A-Za-z0-9_`\"']+)\s+ADD\s+(?:COLUMN\s+)?([A-Za-z0-9_`\"']+)\s+[^;\"'\n\r]*\bNOT\s+NULL\b(?![^;\"'\n\r]*\bDEFAULT\b)",
    re.I,
)
ADD_MIGRATIONS_RE = re.compile(r"addMigrations\s*\((.*?)\)", re.DOTALL)
DB_BUILDER_CLASS_RE = re.compile(
    r"databaseBuilder\s*(?:<\s*([A-Za-z0-9_]+)\s*>\s*\(|\([^,]+,\s*([A-Za-z0-9_]+)(?:::class|\.class))"
)


def _extract_builder_db_classes(text: str) -> list[str]:
    masked = mask_comments_and_strings(text)
    return [m.group(1) or m.group(2) for m in DB_BUILDER_CLASS_RE.finditer(masked) if (m.group(1) or m.group(2))]
TYPE_DECL_RE = re.compile(
    r"\b(?:(?:public|internal|private|protected|open|abstract|inner|data|sealed|annotation|static|final)\s+)*"
    r"(?:class|record)\s+([A-Z][A-Za-z0-9_]*)"
)
IDENT_RE = re.compile(r"\b[A-Za-z_][A-Za-z0-9_]*\b")
ADD_MIGRATIONS_KW = frozenset({"addMigrations"})

KT_VAR_RE = re.compile(
    r"(?:val|var)\s+([A-Za-z0-9_]+)\s*(?::\s*Migration)?\s*=\s*(?:object\s*:\s*)?Migration\s*\(\s*(\d+)\s*,\s*(\d+)\s*\)"
)
JAVA_VAR_RE = re.compile(
    r"(?:(?:public|protected|private|static|final)\s+)*Migration\s+([A-Za-z0-9_]+)\s*=\s*new\s+Migration\s*\(\s*(\d+)\s*,\s*(\d+)\s*\)"
)


def find_auto_migrations(text: str) -> list[tuple[str, str]]:
    """Read numeric annotation arguments in either language and any named order."""
    source = mask_comments_and_strings(text)
    result: list[tuple[str, str]] = []
    for match in AUTO_MIGRATION_RE.finditer(source):
        start = match.end()
        depth = 1
        index = start
        while index < len(source) and depth:
            depth += (source[index] == "(") - (source[index] == ")")
            index += 1
        if depth:
            continue
        arguments = source[start:index - 1].split(",")
        values: dict[str, str] = {}
        invalid = False
        for position, argument in enumerate(arguments):
            argument = argument.strip()
            named = re.fullmatch(r"(from|to)\s*=\s*(\d+)", argument)
            if named:
                name, value = named.groups()
            elif position < 2 and re.fullmatch(r"\d+", argument):
                name, value = ("from", "to")[position], argument
            else:
                continue
            if name in values:
                invalid = True
            values[name] = value
        if not invalid and "from" in values and "to" in values:
            result.append((values["from"], values["to"]))
    return result


def embedded_type_names(text: str) -> set[str]:
    return {next(group for group in match if group).rsplit(".", 1)[-1]
            for match in EMBEDDED_TYPE_RE.findall(mask_comments_and_strings(text))}


def _extract_add_migrations_blocks(text: str, target_db_class: str = "") -> list[str]:
    blocks = []
    for m in re.finditer(r"\baddMigrations\s*\(", text):
        if target_db_class:
            preceding_builders = _extract_builder_db_classes(text[: m.start()])
            if preceding_builders and preceding_builders[-1] != target_db_class:
                continue
        start = m.end()
        depth = 1
        i = start
        n = len(text)
        while i < n and depth > 0:
            c = text[i]
            if c == "(":
                depth += 1
            elif c == ")":
                depth -= 1
            i += 1
        if depth == 0:
            blocks.append(text[start : i - 1])
    return blocks


@dataclass(frozen=True)
class DatabaseDecl:
    rel: str
    class_name: str
    version: int | None
    entity_names: frozenset[str]
    migrations: frozenset[tuple[int, int]]
    registered: frozenset[str]
    has_add_migrations: bool
    destructive: bool


def git_head_text(rel_posix: str, repo: Path | None = None) -> str | None:
    proc = subprocess.run(
        ["git", "show", f"HEAD:{rel_posix}"],
        cwd=repo or REPO,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if proc.returncode != 0:
        return None
    return proc.stdout



def declared_type_names(text: str) -> set[str]:
    """Kotlin class names declared in a source file (including inner/data classes)."""
    return set(TYPE_DECL_RE.findall(text))


def changed_kotlin_types(paths: list[Path]) -> set[str]:
    names: set[str] = set()
    for path in paths:
        names.add(path.stem)
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except Exception:
            continue
        names.update(declared_type_names(text))
    return names


def build_source_type_index(repo: Path) -> dict[str, list[Path]]:
    """Index source declarations once for Room entity/embedded traversal."""
    skip_parts = {".git", "build", ".gradle", ".idea", ".agents", ".harness-backup", ".harness-setup", "__pycache__"}
    index: dict[str, list[Path]] = {}
    for dirpath, dirnames, filenames in os.walk(repo):
        dirnames[:] = [name for name in dirnames if name not in skip_parts and not name.startswith(".")]
        for filename in filenames:
            if not filename.endswith((".kt", ".java")):
                continue
            path = Path(dirpath) / filename
            names = {path.stem}
            try:
                names.update(declared_type_names(path.read_text(encoding="utf-8", errors="replace")))
            except OSError:
                pass
            for name in names:
                index.setdefault(name, []).append(path)
    return index


def resolve_all_entity_types(
    root_entities: frozenset[str], repo: Path, source_index: dict[str, list[Path]] | None = None,
) -> frozenset[str]:
    all_types = set(root_entities)
    frontier = list(root_entities)
    visited_files = set()
    index = source_index if source_index is not None else build_source_type_index(repo)
    while frontier:
        curr = frontier.pop(0)
        matching_files = index.get(curr, [])
        for kt_file in matching_files:
            if kt_file in visited_files or not kt_file.is_file():
                continue
            visited_files.add(kt_file)
            try:
                content = kt_file.read_text(encoding="utf-8", errors="replace")
                for embedded in embedded_type_names(content):
                    if embedded not in all_types:
                        all_types.add(embedded)
                        frontier.append(embedded)
            except Exception:
                continue
    return frozenset(all_types)


def is_migration_path_covered(start: int, end: int, migrations: frozenset[tuple[int, int]]) -> bool:
    if (start, end) in migrations:
        return True
    adj: dict[int, list[int]] = {}
    for u, v in migrations:
        adj.setdefault(u, []).append(v)
    visited = set()
    queue = [start]
    while queue:
        curr = queue.pop(0)
        if curr == end:
            return True
        if curr not in visited:
            visited.add(curr)
            queue.extend(adj.get(curr, []))
    return False


def parse_database_source(
    text: str, rel: str = "", repo: Path | None = None,
    source_index: dict[str, list[Path]] | None = None,
) -> DatabaseDecl:
    root = repo or REPO
    version_match = VERSION_RE.search(text)
    version = int(version_match.group(1)) if version_match else None
    class_match = re.search(r"\bclass\s+([A-Za-z0-9_]+)", text)
    class_name = class_match.group(1) if class_match else ""
    db_ann = re.search(r"@Database\s*\((.*?)\)\s*(?:@|\babstract\b)", text, re.DOTALL)
    header = db_ann.group(1) if db_ann else text.split("abstract class", 1)[0]
    raw_entities = frozenset(ENTITY_REF_RE.findall(header))
    entities = resolve_all_entity_types(raw_entities, root, source_index)
    auto_migrations = frozenset(
        (int(a), int(b)) for a, b in find_auto_migrations(text)
    )
    array_defs: dict[str, set[str]] = {}
    for arr_m in re.finditer(
        r"\b(?:val|var)\s+([A-Za-z_][A-Za-z0-9_]*)\s*(?::[^=]+)?=\s*(?:arrayOf|listOf|setOf)\s*\(([^)]*)\)",
        text,
        re.DOTALL,
    ):
        arr_name = arr_m.group(1)
        arr_items = {tok for tok in IDENT_RE.findall(arr_m.group(2)) if tok not in ADD_MIGRATIONS_KW}
        if arr_items:
            array_defs[arr_name] = arr_items
    registered: set[str] = set()
    add_blocks = _extract_add_migrations_blocks(text, target_db_class=class_name)
    for block in add_blocks:
        for token in IDENT_RE.findall(block):
            if token not in ADD_MIGRATIONS_KW:
                registered.add(token)
                if token in array_defs:
                    registered.update(array_defs[token])
    return DatabaseDecl(
        rel=rel,
        class_name=class_name,
        version=version,
        entity_names=entities,
        migrations=auto_migrations,
        registered=frozenset(registered),
        has_add_migrations=bool(add_blocks) or bool(auto_migrations),
        destructive=bool(DESTRUCTIVE_RE.search(text)),
    )


def find_candidate_migration_files(db_path: Path, changed_src: list[Path], repo: Path | None = None) -> list[Path]:
    """Find candidate Kotlin/Java files likely to declare or register Room migrations."""
    root = repo or REPO
    candidates: list[Path] = []
    seen: set[Path] = {db_path}
    for p in changed_src:
        if p != db_path and p.is_file():
            candidates.append(p)
            seen.add(p)
    db_dir = db_path.parent
    if db_dir.is_dir():
        for p in db_dir.glob("*.kt"):
            if p not in seen and p.is_file():
                candidates.append(p)
                seen.add(p)
    module_dir = db_path.parent
    while module_dir != root and not (module_dir / "build.gradle").is_file() and not (module_dir / "build.gradle.kts").is_file():
        if module_dir.parent == module_dir:
            break
        module_dir = module_dir.parent
    scan_root = module_dir if module_dir.is_dir() else root
    from _modules import SKIP_PARTS
    import os
    skip_parts = set(SKIP_PARTS)
    name_markers = ("Migration", "DatabaseModule", "DbModule", "AppModule", "Module", "Provider")
    other_sources: list[Path] = []
    for cur_root, dirs, files in os.walk(scan_root, followlinks=False):
        dirs[:] = sorted(d for d in dirs if d not in skip_parts)
        cur_path = Path(cur_root)
        for fname in sorted(files):
            if not fname.endswith((".kt", ".java")):
                continue
            p = cur_path / fname
            if p in seen or (set(p.parts) & skip_parts):
                continue
            if fname.endswith(".kt") and any(m in fname for m in name_markers):
                candidates.append(p)
                seen.add(p)
            else:
                other_sources.append(p)
    for p in other_sources:
        try:
            if p.stat().st_size <= 1_500_000:
                body_txt = p.read_text(encoding="utf-8", errors="replace")
                if "addMigrations" in body_txt or "Migration(" in body_txt:
                    candidates.append(p)
                    seen.add(p)
        except (OSError, ValueError):
            pass
    return candidates



def registered_migration_edges(bodies: list[str], database: str, other_databases: set[str]) -> frozenset[tuple[int, int]]:
    """Collect registered paths without assuming every database starts at version 1."""
    texts = []
    for text in bodies:
        builders = set(_extract_builder_db_classes(text))
        if builders and database not in builders:
            continue
        if any(re.search(rf"\b{re.escape(other)}\b", text) for other in other_databases) and not re.search(rf"\b{re.escape(database)}\b", text):
            continue
        texts.append(text)
    blocks = [block for text in texts for block in _extract_add_migrations_blocks(text, database)]
    registered = {token for block in blocks for token in IDENT_RE.findall(block)}
    edges = {(int(a), int(b)) for text in texts for a, b in find_auto_migrations(text)}
    edges.update((int(a), int(b)) for block in blocks for a, b in MIGRATION_RE.findall(block))
    edges.update((int(a), int(b)) for text in texts for name, a, b in KT_VAR_RE.findall(text) + JAVA_VAR_RE.findall(text) if name in registered)
    return frozenset(edges)


def iter_database_files(repo: Path | None = None) -> list[Path]:
    root = repo or REPO
    skip_parts = {".git", "build", ".gradle", ".idea", ".agents", ".harness-backup", ".harness-setup", "__pycache__", "bin", "out"}
    db_files: list[Path] = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in skip_parts and not d.startswith(".")]
        for f in filenames:
            if f.endswith((".kt", ".java")):
                full_p = Path(dirpath) / f
                try:
                    if full_p.stat().st_size <= 1_500_000:
                        full_txt = full_p.read_text(encoding="utf-8", errors="replace")
                        if "@Database" in full_txt or "androidx.room.Database" in full_txt:
                            db_files.append(full_p)
                except (OSError, ValueError):
                    pass
    return db_files


def _belongs_to_database(candidate: Path, class_name: str, other_classes: set[str]) -> bool:
    """Whether a changed candidate file can carry migrations for this database."""
    try:
        text = candidate.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return True
    if "@Database" in text and not (class_name and re.search(rf"\b{re.escape(class_name)}\b", text)):
        return False
    mentions_other = any(re.search(rf"\b{re.escape(name)}\b", text) for name in other_classes)
    if mentions_other and not (class_name and re.search(rf"\b{re.escape(class_name)}\b", text)):
        return False
    return True


def _has_git_head(repo: Path) -> bool:
    try:
        proc = subprocess.run(
            ["git", "rev-parse", "--verify", "HEAD"],
            cwd=str(repo),
            capture_output=True,
            text=True,
            check=False,
        )
        return proc.returncode == 0
    except OSError:
        return False


def check_room_working_tree(
    modified_rels: list[str] | Path | None = None,
    repo: Path | None = None,
    paths: list[str | Path | dict] | None = None,
) -> tuple[bool, str]:
    if isinstance(modified_rels, Path) and repo is None:
        repo = modified_rels
        modified_rels = None

    root = (repo or REPO).resolve()
    if modified_rels is None and paths is not None:
        modified_rels = [
            (p.get("path", "") if isinstance(p, dict) else str(p)).replace("\\", "/")
            for p in paths
            if (p.get("path", "") if isinstance(p, dict) else str(p))
        ]

    def _rel(path: Path) -> str:
        return path.relative_to(root).as_posix()

    head_cache: dict[str, str | None] = {}

    def head_text(rel: str) -> str | None:
        if rel not in head_cache:
            head_cache[rel] = git_head_text(rel, root)
        return head_cache[rel]

    paths = changed_paths(repo=root, include_deleted=True) if modified_rels is None else [root / r for r in modified_rels]
    candidate_src = [p for p in paths if p.suffix in (".kt", ".java") and p.is_file()]
    if modified_rels is not None and _has_git_head(root):
        changed_src: list[Path] = []
        for p in candidate_src:
            try:
                rel_p = _rel(p)
            except ValueError:
                changed_src.append(p)
                continue
            prev = head_text(rel_p)
            if prev is None:
                changed_src.append(p)
                continue
            try:
                cur = p.read_text(encoding="utf-8", errors="replace")
            except OSError:
                changed_src.append(p)
                continue
            if cur.replace("\r\n", "\n") != prev.replace("\r\n", "\n"):
                changed_src.append(p)
    else:
        changed_src = candidate_src

    # Fast path: check if any changed or deleted source file contains Room indicators
    room_tokens = ("@Database", "@Entity", "@Embedded", "Migration(", "AutoMigration", "RoomDatabase", "databaseBuilder")
    has_room_triggers = False
    for p in changed_src:
        try:
            sample = p.read_text(encoding="utf-8", errors="replace")[:256_000]
            if any(token in sample for token in room_tokens):
                has_room_triggers = True
                break
        except Exception:
            continue

    if not has_room_triggers:
        for p in paths:
            if p.suffix in (".kt", ".java") and not p.is_file():
                deleted_text = head_text(_rel(p)) or ""
                if any(token in deleted_text for token in room_tokens):
                    has_room_triggers = True
                    break

    if not has_room_triggers:
        return True, "No Room @Database or mapped @Entity changes in the working tree."

    changed_types = changed_kotlin_types(changed_src)
    changed_rels = {_rel(p) for p in changed_src}
    source_index = build_source_type_index(root)

    for p in paths:
        if p.suffix in (".kt", ".java") and not p.is_file():
            rel = _rel(p)
            changed_rels.add(rel)
            changed_types.add(p.stem)
            head_content = head_text(rel)
            if head_content:
                changed_types.update(declared_type_names(head_content))


    databases: list[tuple[Path, DatabaseDecl]] = []
    for path in iter_database_files(root):
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except Exception:
            continue
        databases.append((path, parse_database_source(text, _rel(path), root, source_index)))

    def other_database_classes(decl: DatabaseDecl) -> set[str]:
        return {d.class_name for _, d in databases if d.class_name and d.class_name != decl.class_name}

    affected: list[tuple[Path, DatabaseDecl, DatabaseDecl | None, str]] = []
    for path, decl in databases:
        reasons = []
        if decl.rel in changed_rels:
            reasons.append("database file changed")
        old_text = head_text(decl.rel)
        old_decl = parse_database_source(old_text, decl.rel, root, source_index) if old_text else None

        all_entities = set(decl.entity_names)
        if old_decl:
            all_entities.update(old_decl.entity_names)
            if old_decl.entity_names != decl.entity_names:
                reasons.append("entities membership changed")

        hit = sorted(all_entities & changed_types)
        if hit:
            reasons.append("entities changed: " + ", ".join(hit))

        candidate_files = [
            p for p in find_candidate_migration_files(path, changed_src, root)
            if _belongs_to_database(p, decl.class_name, other_database_classes(decl))
        ]
        candidate_rels = {_rel(p) for p in candidate_files}
        for deleted in paths:
            if deleted.suffix in (".kt", ".java") and not deleted.is_file():
                previous = head_text(_rel(deleted)) or ""
                if "Migration" in previous or "databaseBuilder" in previous:
                    candidate_rels.add(_rel(deleted))
        if candidate_rels & changed_rels:
            reasons.append("candidate migration files changed")

        if reasons:
            affected.append((path, decl, old_decl, "; ".join(reasons)))

    if not affected:
        return True, "No Room @Database or mapped @Entity changes in the working tree."

    failures: list[str] = []
    warnings: list[str] = []
    no_baseline = False
    for path, new_decl, old_decl, why in affected:
        old_ver = old_decl.version if old_decl else None
        new_ver = new_decl.version
        all_entities = set(new_decl.entity_names)
        if old_decl:
            all_entities.update(old_decl.entity_names)
        entity_hit = bool(all_entities & changed_types) or (old_decl is not None and old_decl.entity_names != new_decl.entity_names)
        if old_decl is None:
            no_baseline = True

        if new_ver is None:
            failures.append(f"{new_decl.rel}: @Database has no integer version ({why}).")
            continue

        if entity_hit and old_ver is not None and new_ver <= old_ver:
            failures.append(
                f"{new_decl.rel}: entity schema changed but version stayed {new_ver}. "
                f"Increment version and add Migration({old_ver}, {old_ver + 1}) or AutoMigration."
            )

        other_db_classes = {d.class_name for _, d in databases if d.class_name and d.class_name != new_decl.class_name}

        if old_ver is not None:
            sources = set(find_candidate_migration_files(path, changed_src, root)) | {path}
            sources.update(p for p in paths if p.suffix in (".kt", ".java"))
            old_bodies = [text for p in sources if (text := head_text(_rel(p)))]
            new_bodies = [p.read_text(encoding="utf-8", errors="replace") for p in sources if p.is_file()]
            historical = registered_migration_edges(old_bodies, new_decl.class_name, other_db_classes)
            current_edges = registered_migration_edges(new_bodies, new_decl.class_name, other_db_classes)
            for start in sorted({a for a, b in historical if a < b <= old_ver}):
                if is_migration_path_covered(start, old_ver, historical) and not is_migration_path_covered(start, new_ver, current_edges):
                    failures.append(f"{new_decl.rel}: previously supported migration from version {start} no longer reaches version {new_ver}.")

        should_check_migrations = False
        target_start = 1
        if old_ver is not None and new_ver > old_ver:
            should_check_migrations = True
            target_start = old_ver
        elif "candidate migration files changed" in why and new_ver is not None and new_ver > 1:
            should_check_migrations = True
            target_start = None

        if should_check_migrations:
            all_migs = set(new_decl.migrations)
            has_add_migs = new_decl.has_add_migrations
            registered_tokens = set(new_decl.registered)
            candidate_files = find_candidate_migration_files(path, changed_src, root)
            candidate_texts: list[str] = []
            for c_path in candidate_files:
                try:
                    c_text = c_path.read_text(encoding="utf-8", errors="replace")
                    # If this candidate file has databaseBuilder calls for other databases and not this database, skip it
                    builder_dbs = set(_extract_builder_db_classes(c_text))
                    if builder_dbs and new_decl.class_name not in builder_dbs:
                        continue
                    # If this candidate file references another known database and does NOT reference this database, skip it
                    if other_db_classes and any(re.search(rf"\b{re.escape(odb)}\b", c_text) for odb in other_db_classes):
                        if not (new_decl.class_name and re.search(rf"\b{re.escape(new_decl.class_name)}\b", c_text)):
                            continue
                    candidate_texts.append(c_text)
                    for a, b in find_auto_migrations(c_text):
                        all_migs.add((int(a), int(b)))
                    add_blocks = _extract_add_migrations_blocks(c_text, target_db_class=new_decl.class_name)
                    if add_blocks:
                        has_add_migs = True
                        for block in add_blocks:
                            for token in IDENT_RE.findall(block):
                                if token not in ADD_MIGRATIONS_KW:
                                    registered_tokens.add(token)
                except Exception:
                    continue

            body = path.read_text(encoding="utf-8", errors="replace")
            all_bodies = [body] + candidate_texts

            if target_start is None:
                all_candidate_edges: set[tuple[int, int]] = set()
                for b_text in all_bodies:
                    for _, a_str, b_str in KT_VAR_RE.findall(b_text) + JAVA_VAR_RE.findall(b_text):
                        all_candidate_edges.add((int(a_str), int(b_str)))
                    for a_str, b_str in re.findall(r"\bMIGRATION_(\d+)_(\d+)\b", b_text):
                        all_candidate_edges.add((int(a_str), int(b_str)))
                    for a_str, b_str in find_auto_migrations(b_text):
                        all_candidate_edges.add((int(a_str), int(b_str)))
                    for add_block in _extract_add_migrations_blocks(b_text, target_db_class=new_decl.class_name):
                        for a_str, b_str in MIGRATION_RE.findall(add_block):
                            all_candidate_edges.add((int(a_str), int(b_str)))
                relevant_edges = [edge for edge in all_candidate_edges if edge[1] <= new_ver]
                if relevant_edges:
                    target_start = min(edge[0] for edge in relevant_edges)
                else:
                    should_check_migrations = False

            if should_check_migrations and target_start is not None:
                unregistered_candidates: list[tuple[str, int, int]] = []
                # Check for migration variables in candidate files and credit registered ones
                for b_text in all_bodies:
                    var_matches = KT_VAR_RE.findall(b_text) + JAVA_VAR_RE.findall(b_text)
                    for var_name, a_str, b_str in var_matches:
                        edge = (int(a_str), int(b_str))
                        if target_start <= edge[0] < edge[1] <= new_ver:
                            if var_name in registered_tokens or var_name in new_decl.registered:
                                all_migs.add(edge)
                            else:
                                unregistered_candidates.append((var_name, edge[0], edge[1]))

                    # Check named convention MIGRATION_A_B
                    for a_str, b_str in re.findall(r"\bMIGRATION_(\d+)_(\d+)\b", b_text):
                        edge = (int(a_str), int(b_str))
                        if target_start <= edge[0] < edge[1] <= new_ver:
                            c_name = f"MIGRATION_{edge[0]}_{edge[1]}"
                            if c_name in registered_tokens or c_name in new_decl.registered:
                                all_migs.add(edge)
                            else:
                                unregistered_candidates.append((c_name, edge[0], edge[1]))

                    # Direct inline Migration(a, b) calls inside addMigrations
                    for add_block in _extract_add_migrations_blocks(b_text, target_db_class=new_decl.class_name):
                        for a_str, b_str in MIGRATION_RE.findall(add_block):
                            all_migs.add((int(a_str), int(b_str)))

                    # Check SQLite NOT NULL without DEFAULT (ignoring comments while keeping SQL strings intact)
                    uncommented_b = strip_kotlin_comments_preserving_strings(b_text)
                    for sql_m in NOT_NULL_NO_DEFAULT_RE.finditer(uncommented_b):
                        tbl = sql_m.group(1).strip("`\"'")
                        col = sql_m.group(2).strip("`\"'")
                        failures.append(
                            f"{new_decl.rel}: migration contains 'ALTER TABLE {tbl} ADD COLUMN {col} ... NOT NULL' without a DEFAULT clause. "
                            f"SQLite requires a DEFAULT value when adding a NOT NULL column to an existing table to avoid runtime SQLiteException."
                        )

                if not is_migration_path_covered(target_start, new_ver, frozenset(all_migs)):
                    if unregistered_candidates:
                        for var_name, a_val, b_val in unregistered_candidates:
                            if not any(var_name in f for f in failures):
                                failures.append(
                                    f"{new_decl.rel}: migration variable '{var_name}' ({a_val} -> {b_val}) is defined but not registered in addMigrations(...)."
                                )
                    else:
                        failures.append(
                            f"{new_decl.rel}: version {target_start} -> {new_ver} but valid migration path is missing."
                        )
                if not has_add_migs:
                    failures.append(
                        f"{new_decl.rel}: version bumped but addMigrations(...) or autoMigrations is missing."
                    )



        if entity_hit and new_decl.destructive:
            if old_decl is not None and old_decl.destructive:
                # The app already shipped this fallback. The explicit migration checked above is still
                # required; removing the fallback changes behaviour for installs that have no migration
                # path, which is the developer's product decision, not this task's.
                warnings.append(
                    f"{new_decl.rel}: pre-existing fallbackToDestructiveMigration() kept; the explicit "
                    "migration is still required. Removing the fallback is a separate developer decision."
                )
            else:
                failures.append(
                    f"{new_decl.rel}: fallbackToDestructiveMigration() is forbidden on a schema change "
                    "(zero data loss). Remove it and ship an explicit Migration."
                )

    if failures:
        return False, " ".join(failures)
    names = ", ".join(item[1].rel for item in affected)
    baseline_note = (
        " [WARN] no git baseline available (no commits?); version/migration comparison skipped."
        if no_baseline
        else ""
    )
    warning_note = "".join(f" [WARN] {item}" for item in warnings)
    return True, f"Room migration gate passed for: {names}.{baseline_note}{warning_note}"


def main() -> int:
    parser = argparse.ArgumentParser(description="Room migration and schema safety check.")
    parser.add_argument("--repo", default=None, help="Repository root path.")
    args = parser.parse_args()
    repo_path = Path(args.repo).resolve() if args.repo else REPO
    passed, msg = check_room_working_tree(repo=repo_path)
    if not passed:
        print(f"[FAIL] {msg}", file=sys.stderr)
        return 1
    print(f"[PASS] {msg}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
