#!/usr/bin/env python3
"""
Pytt Knowledge Galaxy Indexer (build.py)
Python 3 standard library only.
Scans every .md file under the configured notes directory and writes
viewer/graph-data.js containing `const GRAPH = {nodes: [...], links: [...]};`.
"""

from __future__ import annotations

import json
import logging
import os
import re
import sys
import unicodedata
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

import paths as pytt_paths

ROOT_DIR = pytt_paths.APP_DATA_DIR
DEFAULT_NOTES_DIR = pytt_paths.NOTES_DIR_DEFAULT
DEFAULT_OUTPUT_FILE = pytt_paths.GRAPH_DATA_PATH
DOC_CACHE_FILE = pytt_paths.CACHE_DIR / "doc_text_cache.json"
WIKILINK_RE = re.compile(r"\[\[([^\[\]]+)\]\]")
SUPPORTED_NOTE_EXTS = {".md", ".markdown", ".txt", ".docx", ".pdf"}
SKIP_DIRS = {
    "node_modules", ".git", ".hg", ".svn", ".obsidian", ".trash", ".cache",
    "__pycache__", "venv", ".venv", "models", "vendor", "dist", "build",
    "$recycle.bin", "system volume information", "windows", "program files",
    "program files (x86)", "programdata", "appdata", "application data",
    "local settings", "cookies", "recent", "sendto", "intel", "inetpub",
    "perflogs", "python314", "recovery", ".pnpm-store", "psautorecover",
    "msdownld.tmp", "intelgraphicsprofiles", "menu démarrer", "mes documents",
    "modèles", "voisinage d'impression", "voisinage réseau", "temp", "tmp",
}
SENSITIVE_NAME_RE = re.compile(
    r"(config\.json|\.env|secret|password|mot_de_passe|credential|id_rsa|private_key|api_key|token\.txt)",
    re.IGNORECASE,
)
SECRET_VALUE_MARKERS = ("PUT-YOUR-", "gsk_", "sk-ant-", "sk-proj-")


def _load_doc_cache() -> dict[str, dict]:
    if DOC_CACHE_FILE.exists():
        try:
            data = json.loads(DOC_CACHE_FILE.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return data
        except Exception:
            pass
    return {}


def _save_doc_cache(cache: dict[str, dict]) -> None:
    try:
        DOC_CACHE_FILE.parent.mkdir(parents=True, exist_ok=True)
        tmp = DOC_CACHE_FILE.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(cache, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, DOC_CACHE_FILE)
    except Exception:
        pass


def read_note_file(path: Path, cache: dict[str, dict] | None = None) -> tuple[str, bool]:
    """Read text cleanly from .md, .markdown, .txt, .docx (stdlib), or .pdf (pypdf) with mtime/size cache."""
    ext = path.suffix.lower()
    try:
        if ext in (".md", ".markdown", ".txt"):
            return path.read_text(encoding="utf-8", errors="replace"), False

        st = path.stat()
        key = str(path)
        if cache is not None:
            entry = cache.get(key)
            if entry and entry.get("size") == st.st_size and entry.get("mtime") == int(st.st_mtime):
                return str(entry.get("text") or ""), False

        extracted = ""
        if ext == ".docx":
            with zipfile.ZipFile(path, "r") as zf:
                xml_bytes = zf.read("word/document.xml")
            root = ET.fromstring(xml_bytes)
            paras = []
            for p in root.iter():
                if p.tag.endswith("}p"):
                    texts = [t.text for t in p.iter() if t.tag.endswith("}t") and t.text]
                    if texts:
                        paras.append("".join(texts))
            extracted = "\n\n".join(paras)
        elif ext == ".pdf":
            if st.st_size <= 15 * 1024 * 1024:
                try:
                    import pypdf  # type: ignore[import-not-found]
                    logging.getLogger("pypdf").setLevel(logging.ERROR)
                    reader = pypdf.PdfReader(str(path), strict=False)
                    if not reader.is_encrypted:
                        txt = "\n\n".join((pg.extract_text() or "") for pg in reader.pages[:4]).strip()
                        extracted = txt if len(txt) >= 24 else ""
                except Exception:
                    extracted = ""

        if cache is not None:
            cache[key] = {"size": st.st_size, "mtime": int(st.st_mtime), "text": extracted}
            return extracted, True
        return extracted, False
    except Exception:
        return "", False


def normalize_text(text: str) -> str:
    """Lowercase and strip accents for robust French/English matching."""
    nfkd = unicodedata.normalize("NFKD", text.lower())
    return "".join(ch for ch in nfkd if not unicodedata.combining(ch))


def extract_wikilinks(content: str) -> list[str]:
    """Return normalized wikilink targets from markdown content."""
    links: list[str] = []
    for raw in WIKILINK_RE.findall(content):
        target = raw.split("|", 1)[0].split("#", 1)[0].strip()
        if target:
            links.append(normalize_text(target))
    return links


def clean_excerpt(content: str, max_chars: int = 700) -> str:
    """Produce a clean ~700-character excerpt from markdown content."""
    text = content.strip()
    # Strip optional YAML frontmatter
    if text.startswith("---"):
        parts = text.split("---", 2)
        if len(parts) == 3:
            text = parts[2].strip()
    # Clean wikilink brackets for display while keeping text
    text = re.sub(r"\[\[([^\]|]+)\|([^\]]+)\]\]", r"\2", text)
    text = re.sub(r"\[\[([^\]]+)\]\]", r"\1", text)
    # Collapse excessive blank lines
    text = re.sub(r"\n{3,}", "\n\n", text)
    if len(text) <= max_chars:
        return text
    cut = text[:max_chars].rsplit(" ", 1)[0].rstrip(" ,;:-")
    return cut + "…"


def get_notes_dir(config_path: Path | None = None) -> Path:
    """Resolve primary writable notes directory from config.json if present, else ./notes."""
    cfg_file = config_path or (ROOT_DIR / "config.json")
    if cfg_file.exists():
        try:
            cfg = json.loads(cfg_file.read_text(encoding="utf-8"))
            raw = cfg.get("notes_dir")
            if raw:
                p = Path(raw)
                return p if p.is_absolute() else (ROOT_DIR / p).resolve()
        except Exception:
            pass
    return DEFAULT_NOTES_DIR


def get_notes_dirs(config_path: Path | None = None) -> list[Path]:
    """Resolve one or multiple indexed roots (supports full multi-drive C:\\ + D:\\ mode)."""
    cfg_file = config_path or (ROOT_DIR / "config.json")
    roots: list[Path] = []
    if cfg_file.exists():
        try:
            cfg = json.loads(cfg_file.read_text(encoding="utf-8"))
            raw_list = cfg.get("notes_dirs")
            if isinstance(raw_list, list) and raw_list:
                for item in raw_list:
                    s = str(item or "").strip()
                    if not s:
                        continue
                    p = Path(s)
                    p = p if p.is_absolute() else (ROOT_DIR / p).resolve()
                    if p.exists() and p not in roots:
                        roots.append(p)
        except Exception:
            pass
    if not roots:
        roots.append(get_notes_dir(cfg_file))
    return roots


def _is_secret_content(text: str) -> bool:
    return any(m in text for m in SECRET_VALUE_MARKERS)


def _derive_group_for_path(note_path: Path, root: Path, multi_drive: bool) -> str:
    """Compute a clean, human-readable constellation group name across C:\\ and D:\\."""
    try:
        rel = note_path.relative_to(root)
    except ValueError:
        rel = Path(note_path.name)
    parts = rel.parts

    # Captures inside Pytt's own notes/captures folder
    try:
        note_path.resolve().relative_to(DEFAULT_NOTES_DIR.resolve())
        if len(parts) > 1 and parts[0].lower() == "captures":
            return "Captures"
        return "Notes Pytt"
    except ValueError:
        pass

    drive_prefix = (note_path.drive or "").upper()  # e.g. "C:" or "D:"
    if multi_drive and drive_prefix:
        # C:\Users\<user>\<Folder>\... -> "C: Desktop", "C: Documents", "C: Downloads"
        if len(parts) >= 3 and parts[0].lower() == "users":
            return f"{drive_prefix} {parts[2]}"
        # D:\Clients\<ClientName>\... -> "D: Clients · ClientA", "D: Clients · ClientB"
        if len(parts) >= 3 and parts[0].lower() == "clients":
            return f"{drive_prefix} Clients · {parts[1]}"
        if len(parts) >= 2:
            return f"{drive_prefix} {parts[0]}"
        return f"{drive_prefix} Racine"

    return parts[0] if len(parts) > 1 else "general"


def make_node_record(
    node_id: int,
    md_path: Path,
    notes_root: Path,
    content: str,
    group_override: str | None = None,
) -> tuple[dict, dict]:
    """
    Build both the public graph node dict and internal search/linking metadata.
    CRITICAL: node["id"] always equals its index in the nodes array.
    """
    try:
        rel = md_path.relative_to(notes_root)
        rel_str = rel.as_posix()
    except ValueError:
        rel = Path(md_path.name)
        rel_str = str(md_path)
    group = group_override or (rel.parts[0] if len(rel.parts) > 1 else "general")
    label = md_path.stem
    excerpt = clean_excerpt(content, max_chars=700)
    node = {
        "id": node_id,
        "label": label,
        "group": group,
        "node_type": "note",
        "excerpt": excerpt,
        "path": rel_str,
    }
    meta = {
        "id": node_id,
        "label": label,
        "label_norm": normalize_text(label),
        "group": group,
        "node_type": "note",
        "path": rel_str,
        "abs_path": str(md_path),
        "content": content,
        "content_norm": normalize_text(content),
        "wikilinks": set(extract_wikilinks(content)),
    }
    return node, meta


def make_core_record(notes_root: Path | list[Path], doc_count: int, groups: list[str]) -> tuple[dict, dict]:
    """Create the central core hub node (id=0) anchoring the entire 3D galaxy."""
    if isinstance(notes_root, list) and len(notes_root) > 1:
        drives = " & ".join((p.drive or p.name or str(p)).rstrip("\\") for p in notes_root)
        label = f"Noyau · PC ({drives})"
        root_desc = " + ".join(str(p) for p in notes_root)
        abs_p = str(notes_root[0])
    else:
        single = notes_root[0] if isinstance(notes_root, list) else notes_root
        folder_name = single.name or single.drive or "Notes"
        label = f"Noyau · {folder_name}"
        root_desc = str(single)
        abs_p = str(single)
    group_preview = ", ".join(groups[:12])
    excerpt = (
        f"Noyau central de la galaxie ({root_desc}) — "
        f"{doc_count} documents connectés dans {len(groups)} constellations ({group_preview})."
    )
    node = {
        "id": 0,
        "label": label,
        "group": "noyau",
        "node_type": "core",
        "doc_count": doc_count,
        "excerpt": excerpt,
        "path": "",
    }
    meta = {
        "id": 0,
        "label": label,
        "label_norm": normalize_text(label),
        "group": "noyau",
        "node_type": "core",
        "path": "",
        "abs_path": abs_p,
        "content": excerpt,
        "content_norm": normalize_text(excerpt),
        "wikilinks": set(),
    }
    return node, meta


def make_hub_record(hub_id: int, group_name: str, doc_count: int) -> tuple[dict, dict]:
    """Create a constellation hub node representing a client/folder group."""
    excerpt = (
        f"Constellation « {group_name} » — {doc_count} document"
        f"{'s' if doc_count > 1 else ''} raccordé{'s' if doc_count > 1 else ''} au noyau central."
    )
    node = {
        "id": hub_id,
        "label": group_name,
        "group": group_name,
        "node_type": "hub",
        "doc_count": doc_count,
        "excerpt": excerpt,
        "path": group_name,
    }
    meta = {
        "id": hub_id,
        "label": group_name,
        "label_norm": normalize_text(group_name),
        "group": group_name,
        "node_type": "hub",
        "path": group_name,
        "abs_path": "",
        "content": excerpt,
        "content_norm": normalize_text(excerpt),
        "wikilinks": set(),
    }
    return node, meta


def notes_should_link(meta_a: dict, meta_b: dict) -> tuple[bool, str]:
    """
    Determine whether two notes should be linked:
    1. Direct wikilink from A to B's label or vice versa
    2. Shared [[wikilinks]] between A and B
    3. One note's body mentions the other note's title
    """
    if meta_a.get("node_type", "note") != "note" or meta_b.get("node_type", "note") != "note":
        return False, ""

    label_a = meta_a["label_norm"]
    label_b = meta_b["label_norm"]
    wl_a = meta_a["wikilinks"]
    wl_b = meta_b["wikilinks"]

    if label_b and label_b in wl_a:
        return True, "wikilink"
    if label_a and label_a in wl_b:
        return True, "wikilink"
    if wl_a and wl_b and (wl_a & wl_b):
        return True, "shared_wikilink"

    if len(label_b) >= 4:
        pattern_b = r"(?<!\w)" + re.escape(label_b) + r"(?!\w)"
        if re.search(pattern_b, meta_a["content_norm"]):
            return True, "title_mention"
    if len(label_a) >= 4:
        pattern_a = r"(?<!\w)" + re.escape(label_a) + r"(?!\w)"
        if re.search(pattern_a, meta_b["content_norm"]):
            return True, "title_mention"

    return False, ""


def compute_links_for_new_node(new_meta: dict, existing_metas: list[dict]) -> list[dict]:
    """Compute all links between a newly added node and existing nodes (plus its structural hub/core)."""
    new_links: list[dict] = []
    new_id = new_meta["id"]
    seen_targets: set[int] = set()

    # Always connect new notes structurally to their group hub or the central core (id=0)
    hub_anchor: int | None = None
    core_anchor: int | None = None
    for other in existing_metas:
        ntype = other.get("node_type", "note")
        if ntype == "core":
            core_anchor = int(other["id"])
        elif ntype == "hub" and other.get("group") == new_meta.get("group"):
            hub_anchor = int(other["id"])
    structural_id = hub_anchor if hub_anchor is not None else core_anchor
    if structural_id is not None and structural_id != new_id:
        new_links.append({
            "source": structural_id,
            "target": new_id,
            "reason": "hub_doc",
        })
        seen_targets.add(structural_id)

    for other in existing_metas:
        oid = int(other["id"])
        if oid == new_id or oid in seen_targets:
            continue
        linked, reason = notes_should_link(new_meta, other)
        if linked:
            new_links.append({
                "source": oid,
                "target": new_id,
                "reason": reason,
            })
            seen_targets.add(oid)
    return new_links


SHALLOW_SOFTWARE_DIRS = {"applications", "programmes", "sp football life 2027", "fl27"}


def _walk_root_files(
    scan_root: Path,
    base_root: Path,
    multi_drive: bool,
    max_per_group: int,
    max_total: int,
    collected: list[tuple[Path, Path, str]],
    seen_paths: set[str],
    group_seen: dict[str, int],
    max_depth: int | None = None,
) -> None:
    """Safely walk scan_root skipping OS/system dirs, symlinks/junctions, Pytt internals, and secret files."""
    if not scan_root.exists():
        return
    pytt_root_low = str(ROOT_DIR.resolve()).lower()
    pytt_notes_low = str(DEFAULT_NOTES_DIR.resolve()).lower()
    ollama_dir_low = str((ROOT_DIR.parent / "Ollama").resolve()).lower()
    base_depth = len(scan_root.resolve().parts)

    for dirpath, dirnames, filenames in os.walk(scan_root, followlinks=False):
        dp_low = os.path.abspath(dirpath).lower()
        cur_depth = len(Path(dirpath).resolve().parts) - base_depth
        # Never index Pytt's own source code/cache/models (except notes/captures!) or Ollama binaries
        if (dp_low == pytt_root_low or dp_low.startswith(pytt_root_low + os.sep)) and not (
            dp_low == pytt_notes_low or dp_low.startswith(pytt_notes_low + os.sep)
        ):
            dirnames[:] = []
            continue
        if dp_low == ollama_dir_low or dp_low.startswith(ollama_dir_low + os.sep):
            dirnames[:] = []
            continue

        if max_depth is not None and cur_depth >= max_depth:
            dirnames[:] = []
        else:
            clean_dirs = []
            for d in sorted(dirnames):
                if d.startswith(".") or d.startswith("$"):
                    continue
                dl = d.lower()
                if dl in SKIP_DIRS:
                    continue
                full_d = os.path.join(dirpath, d)
                if os.path.islink(full_d):
                    continue
                full_d_low = os.path.abspath(full_d).lower()
                if (full_d_low == pytt_root_low or full_d_low.startswith(pytt_root_low + os.sep)) and not (
                    full_d_low == pytt_notes_low or full_d_low.startswith(pytt_notes_low + os.sep)
                ):
                    continue
                if full_d_low == ollama_dir_low:
                    continue
                clean_dirs.append(d)
            dirnames[:] = clean_dirs

        for fn in sorted(filenames):
            if fn.startswith(".") or fn.startswith("~$") or SENSITIVE_NAME_RE.search(fn):
                continue
            p = Path(dirpath) / fn
            if p.suffix.lower() not in SUPPORTED_NOTE_EXTS:
                continue
            key = str(p).lower()
            if key in seen_paths:
                continue
            grp = _derive_group_for_path(p, base_root, multi_drive)
            if group_seen.get(grp, 0) >= max_per_group:
                continue
            try:
                if not p.is_file() or p.is_symlink():
                    continue
            except OSError:
                continue
            seen_paths.add(key)
            group_seen[grp] = group_seen.get(grp, 0) + 1
            collected.append((p, base_root, grp))
            if len(collected) >= max_total:
                return


def scan_notes(notes_dir: Path | list[Path], max_files: int = 650) -> tuple[dict, list[dict]]:
    """
    Scan .md, .txt, .docx (and .pdf) files under one folder OR multiple drives (C:\\ + D:\\)
    and build a unified core-anchored constellation galaxy:
      - Node 0: Central Core (Noyau)
      - Nodes 1..K: One Constellation Hub per client/folder group linked to Node 0
      - Nodes K+1..N-1: Every document linked to its Constellation Hub (+ semantic cross-links)
    """
    roots_in = notes_dir if isinstance(notes_dir, list) else [notes_dir]
    roots = [r.resolve() for r in roots_in if r.exists()]
    if not roots:
        return {"nodes": [], "links": []}, []

    multi_drive = len(roots) > 1 or any(str(r).rstrip("\\").endswith(":") for r in roots)
    max_per_group = 350 if multi_drive else max_files
    collected: list[tuple[Path, Path, str]] = []
    seen_paths: set[str] = set()
    group_seen: dict[str, int] = {}

    for root in roots:
        if len(collected) >= max_files:
            break
        root_drive = str(root).rstrip("\\").upper()
        # On C:\ root, focus directly on C:\Users\<user> + any non-OS top-level folders for speed & safety
        if root_drive == "C:":
            user_home = Path.home().resolve()
            if user_home.exists() and str(user_home).upper().startswith("C:\\"):
                _walk_root_files(user_home, root, True, max_per_group, max_files, collected, seen_paths, group_seen, max_depth=5)
            try:
                for entry in sorted(root.iterdir(), key=lambda x: x.name.lower()):
                    if len(collected) >= max_files:
                        break
                    en = entry.name.lower()
                    if en in SKIP_DIRS or en == "users" or entry.name.startswith(".") or entry.name.startswith("$"):
                        continue
                    if entry.is_dir() and not entry.is_symlink():
                        _walk_root_files(entry, root, True, 30, max_files, collected, seen_paths, group_seen, max_depth=2)
            except OSError:
                pass
        elif root_drive.endswith(":"):
            # Prioritize user/client work folders BEFORE heavy installed-app/game trees
            try:
                entries = sorted(root.iterdir(), key=lambda x: (1 if x.name.lower() in SHALLOW_SOFTWARE_DIRS else 0, x.name.lower()))
                # First collect root-level files directly on D:\
                for entry in entries:
                    if len(collected) >= max_files:
                        break
                    if entry.is_file() and not entry.is_symlink() and entry.suffix.lower() in SUPPORTED_NOTE_EXTS:
                        if not entry.name.startswith(".") and not entry.name.startswith("~$") and not SENSITIVE_NAME_RE.search(entry.name):
                            k = str(entry).lower()
                            if k not in seen_paths:
                                seen_paths.add(k)
                                grp = _derive_group_for_path(entry, root, True)
                                group_seen[grp] = group_seen.get(grp, 0) + 1
                                collected.append((entry, root, grp))
                for entry in entries:
                    if len(collected) >= max_files:
                        break
                    if not entry.is_dir() or entry.is_symlink():
                        continue
                    en = entry.name.lower()
                    if en in SKIP_DIRS or entry.name.startswith(".") or entry.name.startswith("$"):
                        continue
                    if en in SHALLOW_SOFTWARE_DIRS:
                        _walk_root_files(entry, root, True, 20, max_files, collected, seen_paths, group_seen, max_depth=2)
                    else:
                        _walk_root_files(entry, root, True, max_per_group, max_files, collected, seen_paths, group_seen)
            except OSError:
                pass
        else:
            _walk_root_files(root, root, multi_drive, max_per_group, max_files, collected, seen_paths, group_seen)

    # Always include user voice captures under D:\Applications\Jarvis\notes when in multi-drive mode
    if multi_drive and DEFAULT_NOTES_DIR.exists() and len(collected) < max_files:
        _walk_root_files(DEFAULT_NOTES_DIR, DEFAULT_NOTES_DIR, True, 60, max_files, collected, seen_paths, group_seen)

    collected.sort(key=lambda item: (item[2].lower(), item[0].name.lower()))

    doc_cache = _load_doc_cache()
    cache_dirty = False
    valid_docs: list[tuple[Path, Path, str, str]] = []
    group_counts: dict[str, int] = {}
    for note_path, base_root, grp in collected:
        content, updated = read_note_file(note_path, doc_cache)
        if updated:
            cache_dirty = True
        if not content.strip() or _is_secret_content(content):
            continue
        valid_docs.append((note_path, base_root, content, grp))
        group_counts[grp] = group_counts.get(grp, 0) + 1

    if cache_dirty:
        _save_doc_cache(doc_cache)

    if not valid_docs:
        return {"nodes": [], "links": []}, []

    groups_sorted = sorted(group_counts.keys(), key=lambda g: (-group_counts[g], g.lower()))
    nodes: list[dict] = []
    metas: list[dict] = []
    links: list[dict] = []
    existing_pairs: set[tuple[int, int]] = set()

    def _add_link(src: int, dst: int, reason: str) -> None:
        if src == dst:
            return
        pair = (min(src, dst), max(src, dst))
        if pair in existing_pairs:
            return
        existing_pairs.add(pair)
        links.append({"source": src, "target": dst, "reason": reason})

    # 1. Central Core (id = 0)
    core_node, core_meta = make_core_record(roots if multi_drive else roots[0], len(valid_docs), groups_sorted)
    nodes.append(core_node)
    metas.append(core_meta)

    # 2. Constellation Hubs (id = 1..K), each directly linked to Central Core
    hub_id_by_group: dict[str, int] = {}
    for grp in groups_sorted:
        hid = len(nodes)
        hub_node, hub_meta = make_hub_record(hid, grp, group_counts[grp])
        nodes.append(hub_node)
        metas.append(hub_meta)
        hub_id_by_group[grp] = hid
        _add_link(0, hid, "core_hub")

    # 3. Document Nodes (id = K+1..N-1), every single document linked to its Constellation Hub
    doc_indices: list[int] = []
    for note_path, base_root, content, grp in valid_docs:
        idx = len(nodes)
        node, meta = make_node_record(idx, note_path, base_root, content, group_override=grp)
        nodes.append(node)
        metas.append(meta)
        doc_indices.append(idx)
        _add_link(hub_id_by_group[grp], idx, "hub_doc")

    # 4. Cross-document wikilink / title-mention links between real documents
    for a_pos in range(len(doc_indices)):
        i = doc_indices[a_pos]
        for b_pos in range(a_pos + 1, len(doc_indices)):
            j = doc_indices[b_pos]
            linked, reason = notes_should_link(metas[i], metas[j])
            if linked:
                _add_link(i, j, reason)

    return {"nodes": nodes, "links": links}, metas


def write_graph_data(graph: dict, output_file: Path = DEFAULT_OUTPUT_FILE) -> None:
    """Write viewer/graph-data.js atomically."""
    output_file.parent.mkdir(parents=True, exist_ok=True)
    payload = "const GRAPH = " + json.dumps(graph, ensure_ascii=False, indent=2) + ";\n"
    tmp = output_file.with_suffix(".js.tmp")
    tmp.write_text(payload, encoding="utf-8")
    os.replace(tmp, output_file)


def build(notes_dir: Path | list[Path] | None = None, output_file: Path = DEFAULT_OUTPUT_FILE) -> dict:
    """Full rebuild of viewer/graph-data.js from configured folder(s) / drives."""
    src = notes_dir if notes_dir is not None else get_notes_dirs()
    graph, _ = scan_notes(src)
    write_graph_data(graph, output_file)
    return graph


def main() -> int:
    src: Path | list[Path] = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else get_notes_dirs()
    output_file = Path(sys.argv[2]).resolve() if len(sys.argv) > 2 else DEFAULT_OUTPUT_FILE
    graph = build(src, output_file)
    groups = sorted({n["group"] for n in graph["nodes"] if n.get("node_type") != "core"})
    print(
        f"Indexed {len(graph['nodes'])} nodes across {len(groups)} groups "
        f"with {len(graph['links'])} links -> {output_file}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
