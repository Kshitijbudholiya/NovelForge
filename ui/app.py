"""
ui.app
~~~~~~
MainWindow — topbar, sidebar, text editor, AI chat panel, loader overlay,
and the wiring between them and the backend workers.

Layout:   [ sidebar ] [ editor (chapter / summary) ] [ AI assistant ]
"""

from __future__ import annotations

import json
from datetime import datetime

from PyQt6.QtCore import QEvent, QSize, Qt
from PyQt6.QtGui import QKeySequence, QShortcut
from PyQt6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QPushButton,
    QSplitter,
    QStackedWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from core import chapter_store
from ui.chat_panel import ChatPanel
from ui.dialogs import NewNovelDialog
from ui.editor_panel import EditorPanel
from ui.icons import icon, icon_label
from ui.sidebar import Sidebar
from ui.style import (
    C_AMBER,
    C_SUCCESS,
    C_TEXT_DIM,
    C_TEXT_BRIGHT,
    C_WARNING,
    STYLESHEET,
)
from ui.widgets import EmptyState, LoaderOverlay, ToggleSwitch
from ui.workers import CreateNovelWorker, SendMessageWorker

NOVELS_DIR = chapter_store.NOVELS_DIR
BASE_TITLE = "NovelForge — AI Novel Writer & Editor"


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()

        try:
            from core.novel_manager import NovelManager

            self._manager = NovelManager()
            self._has_backend = True
        except ImportError:
            self._manager = None
            self._has_backend = False

        self._active_novel: str | None = None
        self._active_scope: str = "novel"
        self._active_chapter: int | None = None
        self._interactive: bool = True
        self._busy: bool = False
        self._worker = None

        self._histories: dict[str, list[dict]] = {}

        self.setWindowTitle(BASE_TITLE)
        self.setMinimumSize(1100, 700)
        self.resize(1360, 840)
        self.setStyleSheet(STYLESHEET)

        central = QWidget()
        self.setCentralWidget(central)
        main_vbox = QVBoxLayout(central)
        main_vbox.setContentsMargins(0, 0, 0, 0)
        main_vbox.setSpacing(0)

        main_vbox.addWidget(self._build_topbar())

        body = QWidget()
        body_h = QHBoxLayout(body)
        body_h.setContentsMargins(0, 0, 0, 0)
        body_h.setSpacing(0)

        self._sidebar = Sidebar()
        self._sidebar.novel_selected.connect(self._on_novel_selected)
        self._sidebar.chapter_selected.connect(self._on_chapter_selected)
        self._sidebar.add_chapter_requested.connect(self._on_add_chapter)
        body_h.addWidget(self._sidebar)

        # centre: welcome page <-> editor
        self._editor = EditorPanel()
        self._editor.status.connect(self._set_status)
        self._editor.dirty_changed.connect(lambda _d: self._update_window_title())
        self._editor.saved.connect(lambda *_: self._update_window_title())

        self._welcome_host = QWidget()
        self._welcome_host.setObjectName("editor_panel")
        self._welcome_layout = QVBoxLayout(self._welcome_host)
        self._welcome_layout.setContentsMargins(0, 0, 0, 0)
        self._welcome = None
        self._set_welcome(None)

        self._center = QStackedWidget()
        self._center.addWidget(self._welcome_host)
        self._center.addWidget(self._editor)

        self._chat = ChatPanel()
        self._chat.message_sent.connect(self._on_message_sent)
        self._chat.setMinimumWidth(320)

        self._splitter = QSplitter(Qt.Orientation.Horizontal)
        self._splitter.setChildrenCollapsible(False)
        self._splitter.addWidget(self._center)
        self._splitter.addWidget(self._chat)
        self._splitter.setStretchFactor(0, 1)
        self._splitter.setStretchFactor(1, 0)
        self._splitter.setSizes([860, 400])
        body_h.addWidget(self._splitter, 1)

        main_vbox.addWidget(body, 1)
        main_vbox.addWidget(self._build_statusbar())

        self._loader = LoaderOverlay(central)
        self._loader.resize(central.size())
        central.installEventFilter(self)

        self._sidebar.refresh()
        self._chat.set_interactive(False)

        sc = QShortcut(QKeySequence("Ctrl+N"), self)
        sc.activated.connect(self._open_new_novel_dialog)
        sc2 = QShortcut(QKeySequence("Ctrl+J"), self)
        sc2.activated.connect(lambda: self._chat_btn.setChecked(not self._chat_btn.isChecked()))

    # ── window plumbing ──────────────────────────────────────────────────
    def eventFilter(self, obj, event) -> bool:
        if event.type() == QEvent.Type.Resize:
            self._loader.resize(obj.size())
        return super().eventFilter(obj, event)

    def closeEvent(self, event) -> None:
        if self._editor.maybe_save():
            event.accept()
        else:
            event.ignore()

    def _update_window_title(self) -> None:
        nid, ch = self._editor.current_chapter()
        if nid is None or ch is None:
            self.setWindowTitle(BASE_TITLE)
            return
        mark = "● " if self._editor.is_dirty() else ""
        title = chapter_store.novel_title(nid)
        self.setWindowTitle(f"{mark}{title} · Chapter {ch} — NovelForge")

    # ── construction ─────────────────────────────────────────────────────
    def _build_topbar(self) -> QWidget:
        bar = QFrame()
        bar.setObjectName("topbar")

        h = QHBoxLayout(bar)
        h.setContentsMargins(16, 0, 14, 0)
        h.setSpacing(10)

        h.addWidget(icon_label("feather", C_AMBER, 24, stroke=1.8))
        title = QLabel("NovelForge")
        title.setObjectName("app_title")
        tagline = QLabel("AI novel writer & editor")
        tagline.setObjectName("app_tagline")
        h.addWidget(title)
        h.addWidget(tagline)
        h.addStretch()

        self._new_btn = QPushButton("  New Novel")
        self._new_btn.setObjectName("btn_primary")
        self._new_btn.setIcon(icon("plus", "#0C0E14", 16, disabled="#5F5B4E", stroke=2.4))
        self._new_btn.setIconSize(QSize(16, 16))
        self._new_btn.setFixedHeight(34)
        self._new_btn.setToolTip("Create a new novel  (Ctrl+N)")
        self._new_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._new_btn.clicked.connect(self._open_new_novel_dialog)
        h.addWidget(self._new_btn)

        h.addSpacing(14)

        self._chat_btn = QToolButton()
        self._chat_btn.setIcon(icon("panel-right", C_TEXT_DIM, 20, hover=C_TEXT_BRIGHT))
        self._chat_btn.setIconSize(QSize(20, 20))
        self._chat_btn.setCheckable(True)
        self._chat_btn.setChecked(True)
        self._chat_btn.setFixedSize(34, 34)
        self._chat_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._chat_btn.setToolTip("Show / hide the AI assistant  (Ctrl+J)")
        self._chat_btn.toggled.connect(self._on_chat_toggled)
        h.addWidget(self._chat_btn)

        h.addSpacing(6)

        toggle_row = QHBoxLayout()
        toggle_row.setSpacing(8)
        toggle_row.setContentsMargins(0, 0, 0, 0)

        self._toggle_label = QLabel("AI On")
        self._toggle_label.setObjectName("toggle_label_on")
        self._toggle = ToggleSwitch(checked=True)
        self._toggle.toggled.connect(self._on_toggle)
        self._toggle.setToolTip(
            "Turn the AI off to stop it generating text.\nYou can always edit and save manually."
        )

        toggle_row.addWidget(self._toggle_label)
        toggle_row.addWidget(self._toggle)

        toggle_container = QFrame()
        toggle_container.setObjectName("toggle_container")
        toggle_container.setLayout(toggle_row)
        toggle_container.setFixedHeight(32)
        h.addWidget(toggle_container)

        return bar

    def _build_statusbar(self) -> QWidget:
        bar = QFrame()
        bar.setObjectName("statusbar")

        h = QHBoxLayout(bar)
        h.setContentsMargins(14, 0, 14, 0)
        h.setSpacing(8)

        self._status_lbl = QLabel("Ready")
        self._status_lbl.setObjectName("status_text")
        h.addWidget(self._status_lbl)
        h.addStretch()

        h.addWidget(
            icon_label("dot", C_SUCCESS if self._has_backend else C_WARNING, 10)
        )
        self._backend_lbl = QLabel(
            "AI backend ready"
            if self._has_backend
            else "Demo mode — AI backend not available"
        )
        self._backend_lbl.setObjectName("status_text")
        h.addWidget(self._backend_lbl)
        return bar

    def _set_welcome(self, novel_title: str | None) -> None:
        if self._welcome is not None:
            self._welcome_layout.removeWidget(self._welcome)
            self._welcome.hide()
            self._welcome.deleteLater()
        if novel_title:
            self._welcome = EmptyState(
                icon_name="book",
                title=novel_title,
                subtitle="Pick a chapter in the sidebar to read and edit it,\nor add a blank chapter to write one yourself.",
                hint="Tip: ask the assistant on the right to write the next chapter.",
            )
        else:
            self._welcome = EmptyState(
                icon_name="feather",
                title="Welcome to NovelForge",
                subtitle="Create a new novel with the button above,\nor select one from the sidebar.",
            )
        self._welcome_layout.addWidget(self._welcome)

    # ── toggles ──────────────────────────────────────────────────────────
    def _on_chat_toggled(self, shown: bool) -> None:
        self._chat.setVisible(shown)
        if shown:
            self._splitter.setSizes([max(400, self.width() - 264 - 400), 400])

    def _on_toggle(self, checked: bool) -> None:
        self._interactive = checked
        if checked:
            self._toggle_label.setText("AI On")
            self._toggle_label.setObjectName("toggle_label_on")
        else:
            self._toggle_label.setText("AI Off")
            self._toggle_label.setObjectName("toggle_label_off")
        style = self._toggle_label.style()
        if style is not None:
            style.unpolish(self._toggle_label)
            style.polish(self._toggle_label)
        self._chat.set_interactive(checked and self._active_novel is not None)

    # ── novel creation ───────────────────────────────────────────────────
    def _open_new_novel_dialog(self) -> None:
        if self._busy:
            return
        dlg = NewNovelDialog(self)
        if dlg.exec() != NewNovelDialog.DialogCode.Accepted:
            return

        title, genre, premise = dlg.title, dlg.genre, dlg.premise

        if not self._has_backend or self._manager is None:
            self._demo_create(title, genre, premise)
            return

        self._set_busy(True, "Creating novel…")
        self._loader.show_loading("Generating Novel", "Writing Chapter 1…")

        worker = CreateNovelWorker(self._manager, title, genre, premise)
        worker.progress.connect(self._loader.update_sub)
        worker.progress.connect(self._set_status)
        worker.finished.connect(self._on_novel_created)
        worker.error.connect(self._on_worker_error)
        worker.finished.connect(lambda _: self._cleanup_worker())
        worker.error.connect(lambda _: self._cleanup_worker())
        self._worker = worker
        worker.start()

    def _on_novel_created(self, result: dict) -> None:
        self._loader.hide_loading()
        self._set_busy(False)
        self._sidebar.refresh()

        nid = result["novel_id"]
        ts = datetime.now().strftime("%H:%M")
        key = f"{nid}_ch1"
        self._histories[key] = [
            {"role": "assistant", "text": "Chapter 1 is ready and open in the editor.", "time": ts},
            {"role": "assistant", "text": "─── Summary ───\n" + result["summary"], "time": ts},
        ]
        if self._switch_context(nid, chapter_num=1, force=False):
            self._set_status("Chapter 1 ready.")
        else:
            self._set_status("Chapter 1 saved — it's in the sidebar.")

    # ── navigation (all guarded against losing unsaved edits) ────────────
    def _can_leave_editor(self) -> bool:
        if self._editor.maybe_save():
            return True
        # user cancelled: put the sidebar highlight back where it was
        self._sidebar.set_active(self._active_novel, self._active_chapter)
        return False

    def _on_novel_selected(self, nid: str) -> None:
        if nid == self._active_novel and self._active_chapter is None:
            return
        self._load_manager_novel(nid)
        self._switch_context(nid, chapter_num=None)

    def _on_chapter_selected(self, nid: str, cnum: int) -> None:
        if nid == self._active_novel and cnum == self._active_chapter:
            return
        self._load_manager_novel(nid)
        self._switch_context(nid, chapter_num=cnum)

    def _on_add_chapter(self, nid: str) -> None:
        if self._busy:
            return
        if not self._editor.maybe_save():
            return
        try:
            n = chapter_store.create_blank_chapter(nid)
        except OSError as exc:
            self._set_status(f"Could not create chapter: {exc}")
            return
        self._load_manager_novel(nid)
        self._sidebar.refresh()
        self._switch_context(nid, chapter_num=n, force=False)
        self._set_status(f"Chapter {n} created — start writing.")

    def _load_manager_novel(self, nid: str) -> None:
        if self._manager and self._has_backend:
            try:
                self._manager.load_novel(nid)
            except Exception:
                pass

    def _remember_history(self) -> None:
        if self._active_novel is not None:
            key = self._history_key(self._active_novel, self._active_chapter)
            self._histories[key] = self._chat.get_history()

    def _switch_context(
        self, nid: str, chapter_num: int | None, force: bool = False
    ) -> bool:
        """Show a novel or chapter. Returns False if the user cancelled."""
        same_doc = (
            chapter_num is not None
            and nid == self._active_novel
            and chapter_num == self._active_chapter
        )
        if not same_doc and not self._can_leave_editor():
            return False

        self._remember_history()

        self._active_novel = nid
        self._active_chapter = chapter_num
        self._active_scope = "chapter" if chapter_num is not None else "novel"

        title = chapter_store.novel_title(nid)
        key = self._history_key(nid, chapter_num)
        self._histories.setdefault(key, [])

        if chapter_num is not None:
            self._editor.open_chapter(nid, chapter_num, title)
            self._center.setCurrentWidget(self._editor)
        else:
            self._editor.close_document()
            self._set_welcome(title)
            self._center.setCurrentWidget(self._welcome_host)
        self._update_window_title()

        self._chat.set_context(
            novel_title=title,
            chapter=chapter_num,
            history=self._histories[key],
        )
        self._chat.set_interactive(self._interactive)
        self._sidebar.set_active(nid, chapter_num)
        return True

    # ── chat / generation ────────────────────────────────────────────────
    def _on_message_sent(self, text: str) -> None:
        if self._busy:
            return
        if not self._active_novel:
            self._set_status("Select a novel first.")
            return
        if not self._interactive:
            self._set_status("Turn the AI on to generate content.")
            return
        if not self._has_backend or self._manager is None:
            self._chat.add_message("user", text)
            self._chat.add_message("assistant", f"[Demo] You said: {text}")
            return

        self._chat.add_message("user", text)
        self._set_busy(True)
        self._chat.set_busy(True, "Thinking…")

        worker = SendMessageWorker(
            self._manager,
            self._active_novel,
            text,
            self._active_scope,
            self._active_chapter,
        )
        worker.progress.connect(self._chat.update_status)
        worker.answer.connect(self._on_answer_received)
        worker.chapter.connect(self._on_chapter_generated)
        worker.error.connect(self._on_worker_error)
        worker.answer.connect(lambda _: self._cleanup_worker())
        worker.chapter.connect(lambda _: self._cleanup_worker())
        worker.error.connect(lambda _: self._cleanup_worker())
        self._worker = worker
        worker.start()

    def _on_answer_received(self, text: str) -> None:
        self._chat.set_busy(False)
        self._set_busy(False)
        self._chat.add_message("assistant", text)
        self._remember_history()
        self._set_status("Done.")

    def _on_chapter_generated(self, pkg: dict) -> None:
        self._chat.set_busy(False)
        self._set_busy(False)

        ch_num = pkg.get("chapter_number", self._active_chapter)
        summary = pkg["summary"]
        nid = self._active_novel

        self._sidebar.refresh()

        ts = datetime.now().strftime("%H:%M")
        intro = {
            "role": "assistant",
            "text": f"Chapter {ch_num} is ready and open in the editor.",
            "time": ts,
        }
        summ = {"role": "assistant", "text": "─── Summary ───\n" + summary, "time": ts}

        self._remember_history()
        self._histories[self._history_key(nid, ch_num)] = [intro, summ]

        if self._switch_context(nid, chapter_num=ch_num):
            self._set_status(f"Chapter {ch_num} generated.")
        else:
            # user is mid-edit and chose to stay; the new chapter is safely on disk
            self._chat.add_message(
                "assistant",
                f"Chapter {ch_num} was generated and saved. Open it from the sidebar.",
            )
            self._sidebar.set_active(self._active_novel, self._active_chapter)
            self._set_status(f"Chapter {ch_num} generated — see sidebar.")

    def _on_worker_error(self, msg: str) -> None:
        self._loader.hide_loading()
        self._chat.set_busy(False)
        self._set_busy(False)
        self._chat.add_message("assistant", f"Something went wrong: {msg}")
        self._set_status(f"Error: {msg}")

    def _cleanup_worker(self) -> None:
        if self._worker:
            self._worker.quit()
            self._worker.wait(2000)
            self._worker = None

    def _set_busy(self, busy: bool, msg: str = "") -> None:
        self._busy = busy
        self._new_btn.setEnabled(not busy)
        if msg:
            self._set_status(msg)

    def _set_status(self, msg: str) -> None:
        self._status_lbl.setText(msg)

    @staticmethod
    def _history_key(nid: str | None, chapter: int | None) -> str:
        if nid is None:
            return "__home__"
        if chapter is not None:
            return f"{nid}_ch{chapter}"
        return nid

    def _demo_create(self, title: str, genre: str, premise: str) -> None:
        import uuid

        nid = str(uuid.uuid4())
        NOVELS_DIR.mkdir(exist_ok=True)
        (NOVELS_DIR / f"{nid}.json").write_text(
            json.dumps(
                {
                    "novel_id": nid,
                    "title": title,
                    "genre": genre,
                    "premise": premise,
                    "current_chapter": 1,
                    "characters": [],
                    "locations": [],
                    "factions": [],
                    "lore_topics": [],
                    "created": True,
                },
                indent=4,
            ),
            encoding="utf-8",
        )
        self._sidebar.refresh()
        self._switch_context(nid, chapter_num=None)
        self._set_status(f"'{title}' created (demo mode).")


def run() -> None:
    import sys

    app = QApplication.instance() or QApplication(sys.argv)
    if not isinstance(app, QApplication):
        app = QApplication(sys.argv)

    app.setApplicationName("NovelForge")
    app.setOrganizationName("NovelForge")
    app.setStyle("Fusion")
    app.setStyleSheet(STYLESHEET)

    win = MainWindow()
    win.show()

    sys.exit(app.exec())
