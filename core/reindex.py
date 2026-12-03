"""Rebuild ChromaDB memory for existing novels from their chapter files.

Novels written before the move from Endee to Chroma have their chapters and
summaries on disk but nothing in the new vector store. Run:

    python -m  core.reindex            # every novel in ./novels
    python -m  core.reindex <novel_id> # just one

Only story text and summaries are restored. Character and lore memory were
never written to disk, so they refill as new chapters are generated (the
Story Bible in each novel's JSON is unaffected).
"""

from __future__ import annotations

import re
import sys

from core.memory import save_story, save_summary
from core.novel_manager import NOVELS_DIR

_CHAPTER_RE = re.compile(r"chapter_(\d+)\.txt$")


def reindex_novel(novel_id: str) -> int:
    folder = NOVELS_DIR / novel_id
    count = 0
    for path in sorted(folder.glob("chapter_*.txt")):
        match = _CHAPTER_RE.search(path.name)
        if not match:
            continue
        number = int(match.group(1))
        save_story(novel_id, number, path.read_text(encoding="utf-8"))
        summary = folder / f"summary_{number:03d}.txt"
        if summary.exists():
            save_summary(novel_id, number, summary.read_text(encoding="utf-8"))
        count += 1
    return count


def main(argv: list[str] | None = None) -> None:
    args = sys.argv[1:] if argv is None else argv
    ids = args or [p.name for p in NOVELS_DIR.iterdir() if p.is_dir()]
    for novel_id in ids:
        print(f"{novel_id}: reindexed {reindex_novel(novel_id)} chapter(s)")


if __name__ == "__main__":
    main()
