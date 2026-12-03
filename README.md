# NovelForge AI

> ⚠️ **Work in Progress** — NovelForge is actively under development. Features may change, break, or be incomplete. Not production-ready.

**NovelForge** is an AI-powered desktop novel writer. Your novels and vector memory stay on your machine; only the prompts sent to Evon v3.5 leave it. Give it a title, genre, and premise — it writes Chapter 1, remembers everything, and keeps writing with full narrative continuity across as many chapters as you want. Ask it questions about your story and it searches its vector memory to answer accurately.

Built on three pieces: **Gnani Evon v3.5** for writing (via the Gnani API), **ChromaDB** for local vector memory, and **PyQt6** for the desktop UI.

---
![NovelForge Screenshot](https://raw.githubusercontent.com/Kshitijbudholiya/NovelForge/main/images/Screen.png)

## What Makes This Different

Most AI writing tools forget everything after each message. NovelForge doesn't. Every chapter you generate is broken into chunks, embedded, and stored across four dedicated ChromaDB collections — story, characters, lore, and summaries. When the next chapter is generated, the RAG layer retrieves the most semantically relevant chunks from all four collections and feeds them into the prompt. Characters stay consistent. Locations don't move. Plot threads don't get dropped.

---

## Powered by ChromaDB

[ChromaDB](https://www.trychroma.com) is the vector database behind NovelForge's memory. It runs in-process and persists to a local folder (`chroma-data/`), so there is no server or Docker container to start.

- **Four collections** — `story_memory`, `character_memory`, `lore_memory`, `summary_memory`, queried independently so character recall and lore recall don't interfere.
- **Per-novel filtering** — every chunk carries a `novel_id`; queries use `where={"novel_id": ...}` so stories never bleed into each other.
- **Cosine similarity** — collections are created with the cosine space.
- **Built-in local embeddings** — Chroma's default embedder (all-MiniLM-L6-v2, ONNX, CPU) turns text into vectors. No embedding model to pull or serve. The model (~80 MB) is downloaded once on first use.
- **Persistent** — everything written survives restarts. Set `NOVELFORGE_CHROMA_DIR` to store it elsewhere.

## Powered by Gnani Evon v3.5

All writing, planning, summarising, extraction and Q&A go to **Evon v3.5**, Gnani's language model, through the [Gnani chat-completions API](https://docs.gnani.ai/api/LLM/chat-completions) (`https://api.vachana.ai/v1`, model `evon-v3.5`). Thinking is turned off (`reasoning_effort: "none"`) because it counts against the output limit and the daily token quota.

---

## Features

- **Create novels** — title, genre, and premise is all you need; Chapter 1 is written and saved automatically
- **Continue stories** — type a chapter instruction; the RAG layer retrieves relevant memory before writing
- **Ask questions** — query any detail about your story; answers are grounded in stored chapter memory
- **Interactive / Read-only toggle** — switch between writing mode and read-only browsing at any time
- **Collapsible sidebar** — novel tree with per-chapter navigation; click any chapter to load its full text and summary
- **Per-context chat history** — separate conversation thread per novel and per chapter
- **Story Bible** — characters, locations, factions, and lore auto-extracted from every chapter and saved to the novel's JSON metadata
- **Local memory** — ChromaDB and your novels live on your machine
- **No GPU needed** — generation runs on Gnani's API and embeddings run on CPU

---

## Requirements

| Component | Requirement |
|---|---|
| Python | 3.10+ |
| Gnani API key | Evon v3.5 is offered to early-access registrants — see the [quickstart](https://docs.gnani.ai/api/LLM/quickstart) |
| Network | Internet for the Gnani API, plus a one-time ~80 MB embedding-model download |
| OS | Windows 10/11, Ubuntu 20.04+, macOS 12+ |

> **Gnani limits (Free / Pay-as-you-go):** 1 request at a time, 60 requests/minute, **100,000 tokens/day** (input + output), 64K context. Each chapter takes five model calls and sends retrieved memory with each, so a daily quota covers a limited number of chapters. NovelForge retries rate-limit errors automatically; a spent daily quota resets at midnight IST.

---

## Setup

Copy the example settings file and add your key:

```bash
cp .env.example .env      # Windows: copy .env.example .env
# then edit .env and set GNANI_API_KEY
```

NovelForge reads `.env` from the folder you launch it in. Real environment variables (`export GNANI_API_KEY=...`) take precedence over the file.

| Variable | Default | Purpose |
|---|---|---|
| `GNANI_API_KEY` | *(required)* | Gnani API key |
| `GNANI_API_URL` | `https://api.vachana.ai/v1/chat/completions` | API endpoint |
| `GNANI_MODEL` | `evon-v3.5` | Model name |
| `NOVELFORGE_CHROMA_DIR` | `chroma-data` | Where vector memory is stored |
| `NOVELFORGE_NOVELS_DIR` | `novels` | Where chapters and novel metadata are stored |

---|---|---|
| `GNANI_API_URL` | `https://api.vachana.ai/v1/chat/completions` | API endpoint |
| `NOVELFORGE_CHROMA_DIR` | `chroma-data` | Where vector memory is stored |

---

## Installation

```bash
pip install novelforge
# or, from a source checkout:
pip install -r requirements.txt
```

---

## Launch

```bash
novelforge
```

Or from Python:

```python
from novelforge import launch
launch()
```

---

## Usage

1. Click **+ New Novel** in the top bar
2. Enter a title, genre, and premise — then click **Generate Chapter 1**
3. Wait while the chapter is generated, embedded, and saved
4. The chapter appears in the chat area and the sidebar updates with Chapter 1
5. Type a chapter instruction (e.g. *"The lion and rat discover an abandoned village"*) and press **Send** or **Ctrl+Enter** to generate the next chapter
6. Ask questions about your story at any time (e.g. *"What does the rat look like?"*)
7. Use the **Interactive / Read-only toggle** in the top-right to switch to browse mode
8. Click any chapter in the sidebar to read its full text and summary

---

## Project Layout

```
novelforge/
├── pyproject.toml
├── requirements.txt
├── .env.example             # copy to .env and add your Gnani key
├── README.md
├── LICENSE
│
├── novelforge/
│   ├── __init__.py              # public API — exposes launch()
│   ├── __main__.py              # python -m novelforge entry point
│   │
│   ├── core/                    # backend — no UI dependency
│   │   ├── __init__.py
│   │   ├── prompts.py           # all LLM prompt templates
│   │   ├── generators.py        # Gnani Evon v3.5 API client (retry, rate limits)
│   │   ├── memory.py            # ChromaDB vector memory layer
│   │   ├── reindex.py           # rebuild memory from chapter files
│   │   ├── novel_manager.py     # JSON metadata + flat-file chapter storage
│   │   └── rag.py               # RAG orchestration layer
│   │
│   └── ui/                      # PyQt6 frontend
│       ├── __init__.py
│       ├── style.py             # full QSS stylesheet + colour palette
│       ├── widgets.py           # ToggleSwitch, Spinner, LoaderOverlay, MessageBubble
│       ├── workers.py           # QThread workers (CreateNovelWorker, SendMessageWorker)
│       ├── dialogs.py           # New Novel dialog
│       ├── sidebar.py           # collapsible novel/chapter tree
│       ├── chat_panel.py        # chat area (header, scroll, bubbles, input bar)
│       └── app.py               # MainWindow + run() entry point
```

---

## How the Memory System Works

```
Chapter generated
       │
       ▼
  chunk_text()          splits chapter into 400-word chunks
       │
       ▼
  Chroma embeds         built-in local embedder (all-MiniLM-L6-v2, CPU)
       │
       ├──▶ story_memory index      full chapter chunks
       ├──▶ summary_memory index    compressed continuity summary
       ├──▶ character_memory index  extracted character data
       └──▶ lore_memory index       locations, factions, world rules

Next chapter generation:
  query = user instruction
       │
       ▼
  retrieve_all_memory()
       ├── story_memory.query(n_results=8)
       ├── character_memory.query(n_results=6)
       ├── lore_memory.query(n_results=6)
       └── summary_memory.query(n_results=8)
                 │
                 ▼
         context injected into LLM prompt
                 │
                 ▼
         consistent chapter generated
```

---

## Migrating from the Endee/Ollama version

Chapters and the Story Bible are plain files and carry over untouched. Vector memory does not: Endee data is not read by ChromaDB. To rebuild story and summary memory for existing novels:

```bash
python -m  core.reindex
```

Character and lore memory refill as you generate new chapters.

---

## Known Limitations

- No streaming output yet; the full chapter appears when complete
- Evon v3.5 is currently API-only for early-access users, so an internet connection and a key are required
- Chroma's embedder is English-focused; retrieval on non-English chapters will be weaker than the Evon writing quality
- Chapter deletion is not yet implemented in the UI
- Export to EPUB/PDF is not yet implemented

---

## License

MIT — see `LICENSE` for details.
