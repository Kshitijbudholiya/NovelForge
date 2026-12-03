"""
core.chapter_store
~~~~~~~~~~~~~~~~~~
Plain-file persistence for chapters and summaries, used by the text editor.

Deliberately has no heavy dependencies (no chromadb / LLM clients) so the
editor keeps working even when the AI backend is unavailable.
"""

from __future__ import annotations

import json
import os
import re
import shutil
from pathlib import Path

NOVELS_DIR = Path(os.environ.get("NOVELFORGE_NOVELS_DIR", "novels"))

_CH_RE = re.compile(r"chapter_(\d+)\.txt$")


def novel_dir(nid: str) -> Path:
    return NOVELS_DIR / nid


def chapter_path(nid: str, n: int) -> Path:
    return novel_dir(nid) / f"chapter_{n:03d}.txt"


def summary_path(nid: str, n: int) -> Path:
    return novel_dir(nid) / f"summary_{n:03d}.txt"


def list_chapters(nid: str) -> list[int]:
    d = novel_dir(nid)
    if not d.exists():
        return []
    nums = []
    for p in d.glob("chapter_*.txt"):
        m = _CH_RE.search(p.name)
        if m:
            nums.append(int(m.group(1)))
    return sorted(nums)


def next_chapter_number(nid: str) -> int:
    chapters = list_chapters(nid)
    return (chapters[-1] + 1) if chapters else 1


def _read(path: Path) -> str:
    return path.read_text("utf-8") if path.exists() else ""


def read_chapter(nid: str, n: int) -> str:
    return _read(chapter_path(nid, n))


def read_summary(nid: str, n: int) -> str:
    return _read(summary_path(nid, n))


def _atomic_write(path: Path, text: str, backup: bool) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if backup and path.exists():
        shutil.copy2(path, path.with_name(path.name + ".bak"))
    tmp = path.with_name(path.name + ".tmp")
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    os.replace(tmp, path)


def write_chapter(nid: str, n: int, text: str) -> None:
    _atomic_write(chapter_path(nid, n), text, backup=True)


def write_summary(nid: str, n: int, text: str) -> None:
    _atomic_write(summary_path(nid, n), text, backup=True)


def create_blank_chapter(nid: str) -> int:
    """Create an empty chapter file and keep the novel's counter in sync."""
    n = next_chapter_number(nid)
    _atomic_write(chapter_path(nid, n), "", backup=False)
    meta_path = NOVELS_DIR / f"{nid}.json"
    try:
        meta = json.loads(meta_path.read_text("utf-8"))
        meta["current_chapter"] = max(int(meta.get("current_chapter", 1)), n)
        _atomic_write(meta_path, json.dumps(meta, indent=4, ensure_ascii=False), backup=False)
    except (OSError, ValueError):
        pass
    return n


def novel_title(nid: str) -> str:
    try:
        return json.loads((NOVELS_DIR / f"{nid}.json").read_text("utf-8")).get("title", "Novel")
    except (OSError, ValueError):
        return "Novel"


def word_count(text: str) -> int:
    return len(text.split())
