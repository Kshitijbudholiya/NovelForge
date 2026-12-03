"""
ui.editor_panel
~~~~~~~~~~~~~~~
A distraction-free text editor for chapters and their summaries.

Features: manuscript-style centred column, Chapter/Summary tabs, undo/redo,
find & replace, adjustable font size, optional autosave, live word count,
Ctrl+S saving (atomic write with .bak backup) and unsaved-changes guarding.
"""

from __future__ import annotations

from PyQt6.QtCore import QSettings, QSize, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import (
    QFont,
    QKeySequence,
    QShortcut,
    QTextBlockFormat,
    QTextCursor,
    QTextDocument,
)
from PyQt6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QTextEdit,
    QPushButton,
    QStackedWidget,
    QTabBar,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from core import chapter_store
from ui.icons import icon, icon_label
from ui.style import (
    C_AMBER,
    C_TEXT_DIM,
    C_TEXT_BRIGHT,
    C_TEXT_MUTED,
    C_WARNING,
)
from ui.workers import sync_memory_async

SERIF = ["Georgia", "Charter", "Iowan Old Style", "Cambria", "Palatino Linotype", "Times New Roman", "serif"]


def _tool(name: str, tip: str, checkable: bool = False) -> QToolButton:
    b = QToolButton()
    b.setIcon(icon(name, C_TEXT_DIM, 18, hover=C_TEXT_BRIGHT))
    b.setIconSize(QSize(18, 18))
    b.setToolTip(tip)
    b.setCheckable(checkable)
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    b.setFixedSize(32, 30)
    return b


def _sep() -> QFrame:
    s = QFrame()
    s.setObjectName("tool_sep")
    s.setFixedWidth(1)
    return s


class ManuscriptEdit(QTextEdit):
    """Plain-text editor styled like a manuscript page.

    Uses QTextEdit (not QPlainTextEdit) because only QTextEdit honours
    proportional line height; rich-text pasting is disabled.
    """

    COLUMN_WIDTH = 740

    def __init__(self, placeholder: str, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("manuscript")
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setPlaceholderText(placeholder)
        self.setAcceptRichText(False)
        self.setLineWrapMode(QTextEdit.LineWrapMode.WidgetWidth)
        self.setTabStopDistance(32)
        self.setCursorWidth(2)
        self.set_font_size(13)

    def set_font_size(self, pt: int) -> None:
        f = QFont()
        f.setFamilies(SERIF)
        f.setPointSize(pt)
        self.setFont(f)

    def apply_line_height(self) -> None:
        """Generous line spacing; new paragraphs inherit it from the block."""
        fmt = QTextBlockFormat()
        fmt.setLineHeight(
            160.0, QTextBlockFormat.LineHeightTypes.ProportionalHeight.value
        )
        cur = QTextCursor(self.document())
        cur.select(QTextCursor.SelectionType.Document)
        cur.mergeBlockFormat(fmt)
        cur.clearSelection()

    def load_text(self, text: str) -> None:
        doc = self.document()
        doc.setUndoRedoEnabled(False)
        self.setPlainText(text)
        self.apply_line_height()
        doc.setModified(False)
        doc.setUndoRedoEnabled(True)
        self.moveCursor(QTextCursor.MoveOperation.Start)

    def resizeEvent(self, e) -> None:
        super().resizeEvent(e)
        side = max(28, (self.width() - self.COLUMN_WIDTH) // 2)
        self.setViewportMargins(side, 28, side, 60)


class FindBar(QFrame):
    """Find / replace strip shown above the editor (Ctrl+F)."""

    closed = pyqtSignal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("find_bar")
        self._editor: QTextEdit | None = None

        h = QHBoxLayout(self)
        h.setContentsMargins(14, 8, 14, 8)
        h.setSpacing(8)

        h.addWidget(icon_label("search", C_TEXT_DIM, 16))
        self.find_edit = QLineEdit()
        self.find_edit.setPlaceholderText("Find")
        self.find_edit.setFixedWidth(170)
        self.find_edit.textChanged.connect(self._update_count)
        self.find_edit.returnPressed.connect(lambda: self.find(False))
        h.addWidget(self.find_edit)

        self.case = QToolButton()
        self.case.setText("Aa")
        self.case.setCheckable(True)
        self.case.setToolTip("Match case")
        self.case.setFixedSize(32, 30)
        self.case.toggled.connect(self._update_count)
        h.addWidget(self.case)

        prev_b = _tool("chevron-up", "Previous match (Shift+Enter)")
        prev_b.clicked.connect(lambda: self.find(True))
        next_b = _tool("chevron-down", "Next match (Enter)")
        next_b.clicked.connect(lambda: self.find(False))
        h.addWidget(prev_b)
        h.addWidget(next_b)

        self.count = QLabel("")
        self.count.setObjectName("find_count")
        h.addWidget(self.count)

        h.addSpacing(6)
        h.addWidget(icon_label("replace", C_TEXT_DIM, 16))
        self.replace_edit = QLineEdit()
        self.replace_edit.setPlaceholderText("Replace with")
        self.replace_edit.setFixedWidth(150)
        h.addWidget(self.replace_edit)

        rb = QPushButton("Replace")
        rb.setObjectName("btn_ghost")
        rb.clicked.connect(self.replace_one)
        ra = QPushButton("All")
        ra.setObjectName("btn_ghost")
        ra.clicked.connect(self.replace_all)
        h.addWidget(rb)
        h.addWidget(ra)

        h.addStretch()
        close = _tool("close", "Close (Esc)")
        close.clicked.connect(self.close_bar)
        h.addWidget(close)

        esc = QShortcut(QKeySequence("Escape"), self)
        esc.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        esc.activated.connect(self.close_bar)
        sh = QShortcut(QKeySequence("Shift+Return"), self.find_edit)
        sh.setContext(Qt.ShortcutContext.WidgetShortcut)
        sh.activated.connect(lambda: self.find(True))

        self.hide()

    def set_editor(self, editor: QTextEdit) -> None:
        self._editor = editor
        self._update_count()

    def open_bar(self) -> None:
        self.show()
        if self._editor is not None:
            sel = self._editor.textCursor().selectedText()
            if sel and "\u2029" not in sel:
                self.find_edit.setText(sel)
        self.find_edit.setFocus()
        self.find_edit.selectAll()
        self._update_count()

    def close_bar(self) -> None:
        self.hide()
        self.closed.emit()

    def _flags(self, backward: bool = False) -> QTextDocument.FindFlag:
        flags = QTextDocument.FindFlag(0)
        if self.case.isChecked():
            flags |= QTextDocument.FindFlag.FindCaseSensitively
        if backward:
            flags |= QTextDocument.FindFlag.FindBackward
        return flags

    def _update_count(self, *_) -> None:
        q = self.find_edit.text()
        if not q or self._editor is None:
            self.count.setText("")
            return
        text = self._editor.toPlainText()
        n = text.count(q) if self.case.isChecked() else text.lower().count(q.lower())
        self.count.setText(f"{n} match{'es' if n != 1 else ''}" if n else "No results")

    def find(self, backward: bool = False) -> bool:
        q = self.find_edit.text()
        ed = self._editor
        if not q or ed is None:
            return False
        flags = self._flags(backward)
        if ed.find(q, flags):
            return True
        cur = ed.textCursor()
        cur.movePosition(
            QTextCursor.MoveOperation.End if backward else QTextCursor.MoveOperation.Start
        )
        ed.setTextCursor(cur)
        return ed.find(q, flags)

    def replace_one(self) -> None:
        ed, q = self._editor, self.find_edit.text()
        if ed is None or not q:
            return
        cur = ed.textCursor()
        sel = cur.selectedText()
        same = sel == q if self.case.isChecked() else sel.lower() == q.lower()
        if cur.hasSelection() and same:
            cur.insertText(self.replace_edit.text())
        self.find(False)
        self._update_count()

    def replace_all(self) -> None:
        ed, q = self._editor, self.find_edit.text()
        if ed is None or not q:
            return
        doc = ed.document()
        edit = QTextCursor(doc)
        edit.beginEditBlock()
        search = QTextCursor(doc)
        flags = self._flags()
        n = 0
        while True:
            search = doc.find(q, search, flags)
            if search.isNull():
                break
            search.insertText(self.replace_edit.text())
            n += 1
        edit.endEditBlock()
        self.count.setText(f"{n} replaced")


class EditorPanel(QWidget):
    """Chapter + summary editor with save handling."""

    saved = pyqtSignal(str, int)
    dirty_changed = pyqtSignal(bool)
    status = pyqtSignal(str)

    FONT_MIN, FONT_MAX = 10, 28

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("editor_panel")

        self._nid: str | None = None
        self._chapter: int | None = None
        self._loading = False
        self._dirty = False

        s = QSettings("NovelForge", "NovelForge")
        self._font_pt = int(s.value("editor/font_pt", 13))
        autosave_on = str(s.value("editor/autosave", "false")).lower() == "true"

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        root.addWidget(self._build_header())
        root.addWidget(self._build_toolbar(autosave_on))

        self._find = FindBar()
        root.addWidget(self._find)

        self._chapter_edit = ManuscriptEdit("Start writing your chapter…")
        self._summary_edit = ManuscriptEdit(
            "A short summary of this chapter. It helps the AI remember the story."
        )
        self._stack = QStackedWidget()
        self._stack.addWidget(self._chapter_edit)
        self._stack.addWidget(self._summary_edit)
        root.addWidget(self._stack, 1)

        root.addWidget(self._build_footer())

        for ed in (self._chapter_edit, self._summary_edit):
            ed.set_font_size(self._font_pt)
            ed.document().modificationChanged.connect(self._on_modification_changed)
            ed.textChanged.connect(self._on_text_changed)
            ed.cursorPositionChanged.connect(self._update_cursor_label)
            ed.undoAvailable.connect(self._sync_undo_redo)
            ed.redoAvailable.connect(self._sync_undo_redo)

        self._stats_timer = QTimer(self)
        self._stats_timer.setSingleShot(True)
        self._stats_timer.setInterval(250)
        self._stats_timer.timeout.connect(self._update_stats)

        self._autosave_timer = QTimer(self)
        self._autosave_timer.setSingleShot(True)
        self._autosave_timer.setInterval(2000)
        self._autosave_timer.timeout.connect(self._autosave)

        self._find_btn.clicked.connect(self._find.open_bar)
        self._find.set_editor(self._chapter_edit)
        self._find.closed.connect(lambda: self._current_edit().setFocus())

        self._add_shortcut("Ctrl+S", self.save)
        self._add_shortcut("Ctrl+F", self._find.open_bar)
        self._add_shortcut("Ctrl+=", lambda: self._bump_font(+1))
        self._add_shortcut("Ctrl++", lambda: self._bump_font(+1))
        self._add_shortcut("Ctrl+-", lambda: self._bump_font(-1))

        self._refresh_chrome()

    # ── construction ─────────────────────────────────────────────────────
    def _add_shortcut(self, seq: str, fn) -> None:
        sc = QShortcut(QKeySequence(seq), self)
        sc.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        sc.activated.connect(fn)

    def _build_header(self) -> QFrame:
        bar = QFrame()
        bar.setObjectName("editor_header")
        bar.setFixedHeight(46)
        h = QHBoxLayout(bar)
        h.setContentsMargins(16, 0, 14, 0)
        h.setSpacing(8)

        h.addWidget(icon_label("book", C_AMBER, 18))
        self._crumb_novel = QLabel("")
        self._crumb_novel.setObjectName("crumb_novel")
        h.addWidget(self._crumb_novel)
        h.addWidget(icon_label("chevron-right", C_TEXT_MUTED, 14))
        self._crumb_chapter = QLabel("")
        self._crumb_chapter.setObjectName("crumb_chapter")
        h.addWidget(self._crumb_chapter)
        h.addStretch()

        self._save_state = QLabel("")
        self._save_state.setObjectName("save_state_ok")
        h.addWidget(self._save_state)
        h.addSpacing(6)

        self._save_btn = QPushButton("  Save")
        self._save_btn.setObjectName("btn_save")
        self._save_btn.setIcon(icon("save", "#0C0E14", 16, disabled="#5F5B4E"))
        self._save_btn.setIconSize(QSize(16, 16))
        self._save_btn.setFixedHeight(30)
        self._save_btn.setToolTip("Save  (Ctrl+S)")
        self._save_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._save_btn.clicked.connect(self.save)
        h.addWidget(self._save_btn)
        return bar

    def _build_toolbar(self, autosave_on: bool) -> QFrame:
        bar = QFrame()
        bar.setObjectName("editor_toolbar")
        bar.setFixedHeight(42)
        h = QHBoxLayout(bar)
        h.setContentsMargins(10, 0, 12, 0)
        h.setSpacing(2)

        self._tabs = QTabBar()
        self._tabs.setObjectName("editor_tabs")
        self._tabs.setExpanding(False)
        self._tabs.setDrawBase(False)
        self._tabs.setCursor(Qt.CursorShape.PointingHandCursor)
        self._tabs.addTab("Chapter")
        self._tabs.addTab("Summary")
        self._tabs.setIconSize(QSize(10, 10))
        self._tabs.currentChanged.connect(self._on_tab_changed)
        h.addWidget(self._tabs)
        h.addStretch()

        self._undo_btn = _tool("undo", "Undo  (Ctrl+Z)")
        self._redo_btn = _tool("redo", "Redo  (Ctrl+Shift+Z)")
        self._undo_btn.clicked.connect(lambda: self._current_edit().undo())
        self._redo_btn.clicked.connect(lambda: self._current_edit().redo())
        find_btn = _tool("search", "Find & replace  (Ctrl+F)")
        self._find_btn = find_btn
        smaller = _tool("minus", "Smaller text  (Ctrl+-)")
        bigger = _tool("plus", "Larger text  (Ctrl+=)")
        smaller.clicked.connect(lambda: self._bump_font(-1))
        bigger.clicked.connect(lambda: self._bump_font(+1))
        self._font_icon = icon_label("type", C_TEXT_DIM, 16)
        self._autosave_btn = _tool("clock", "Autosave after 2s of inactivity", checkable=True)
        self._autosave_btn.setChecked(autosave_on)
        self._autosave_btn.toggled.connect(self._on_autosave_toggled)

        for w in (self._undo_btn, self._redo_btn, _sep(), find_btn, _sep(),
                  smaller, self._font_icon, bigger, _sep(), self._autosave_btn):
            h.addWidget(w)
        return bar

    def _build_footer(self) -> QFrame:
        bar = QFrame()
        bar.setObjectName("editor_footer")
        bar.setFixedHeight(28)
        h = QHBoxLayout(bar)
        h.setContentsMargins(16, 0, 16, 0)
        h.setSpacing(16)
        self._stats_lbl = QLabel("")
        self._stats_lbl.setObjectName("footer_text")
        self._pos_lbl = QLabel("")
        self._pos_lbl.setObjectName("footer_text")
        self._read_lbl = QLabel("")
        self._read_lbl.setObjectName("footer_text")
        h.addWidget(self._stats_lbl)
        h.addStretch()
        h.addWidget(self._read_lbl)
        h.addWidget(self._pos_lbl)
        return bar

    # ── public api ───────────────────────────────────────────────────────
    def current_chapter(self) -> tuple[str | None, int | None]:
        return self._nid, self._chapter

    def is_dirty(self) -> bool:
        return self._dirty

    def open_chapter(self, nid: str, chapter: int, novel_title: str) -> None:
        """Load a chapter from disk. Callers should call maybe_save() first."""
        self._autosave_timer.stop()
        self._loading = True
        self._nid, self._chapter = nid, chapter
        self._crumb_novel.setText(novel_title)
        self._crumb_chapter.setText(f"Chapter {chapter}")
        self._chapter_edit.load_text(chapter_store.read_chapter(nid, chapter))
        self._summary_edit.load_text(chapter_store.read_summary(nid, chapter))
        self._loading = False
        self._tabs.setCurrentIndex(0)
        self._stack.setCurrentIndex(0)
        self._find.set_editor(self._chapter_edit)
        self._set_dirty(False)
        self._update_stats()
        self._update_cursor_label()
        self._sync_undo_redo()
        self._chapter_edit.setFocus()

    def close_document(self) -> None:
        self._nid = self._chapter = None
        self._set_dirty(False)

    def maybe_save(self) -> bool:
        """Ask about unsaved changes. Returns False if the user cancelled."""
        if not self._dirty or self._nid is None:
            return True
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Warning)
        box.setWindowTitle("Unsaved changes")
        box.setText(f"Save changes to Chapter {self._chapter}?")
        box.setInformativeText("Your edits will be lost if you don't save them.")
        box.setStandardButtons(
            QMessageBox.StandardButton.Save
            | QMessageBox.StandardButton.Discard
            | QMessageBox.StandardButton.Cancel
        )
        box.setDefaultButton(QMessageBox.StandardButton.Save)
        choice = box.exec()
        if choice == QMessageBox.StandardButton.Save:
            return self.save()
        return choice == QMessageBox.StandardButton.Discard

    def save(self) -> bool:
        if self._nid is None or self._chapter is None:
            return True
        ch_mod = self._chapter_edit.document().isModified()
        sm_mod = self._summary_edit.document().isModified()
        if not (ch_mod or sm_mod):
            self.status.emit("Nothing to save.")
            return True
        chapter_text = self._chapter_edit.toPlainText()
        summary_text = self._summary_edit.toPlainText()
        try:
            if ch_mod:
                chapter_store.write_chapter(self._nid, self._chapter, chapter_text)
            if sm_mod:
                chapter_store.write_summary(self._nid, self._chapter, summary_text)
        except OSError as exc:
            QMessageBox.critical(self, "Could not save", f"Saving failed:\n{exc}")
            self.status.emit(f"Save failed: {exc}")
            return False

        self._chapter_edit.document().setModified(False)
        self._summary_edit.document().setModified(False)
        sync_memory_async(
            self._nid,
            self._chapter,
            chapter_text if ch_mod else None,
            summary_text if sm_mod else None,
        )
        self.status.emit(f"Chapter {self._chapter} saved.")
        self.saved.emit(self._nid, self._chapter)
        return True

    # ── internals ────────────────────────────────────────────────────────
    def _current_edit(self) -> ManuscriptEdit:
        return self._summary_edit if self._tabs.currentIndex() == 1 else self._chapter_edit

    def _on_tab_changed(self, idx: int) -> None:
        self._stack.setCurrentIndex(idx)
        ed = self._current_edit()
        self._find.set_editor(ed)
        self._update_stats()
        self._update_cursor_label()
        self._sync_undo_redo()
        ed.setFocus()

    def _on_modification_changed(self, _modified: bool) -> None:
        if self._loading:
            return
        self._set_dirty(
            self._chapter_edit.document().isModified()
            or self._summary_edit.document().isModified()
        )

    def _on_text_changed(self) -> None:
        if self._loading:
            return
        self._stats_timer.start()
        if self._autosave_btn.isChecked() and self._dirty:
            self._autosave_timer.start()

    def _set_dirty(self, dirty: bool) -> None:
        changed = dirty != self._dirty
        self._dirty = dirty
        self._refresh_chrome()
        if changed:
            self.dirty_changed.emit(dirty)

    def _refresh_chrome(self) -> None:
        has_doc = self._nid is not None
        self._save_btn.setEnabled(has_doc and self._dirty)
        if self._dirty:
            self._save_state.setObjectName("save_state_dirty")
            self._save_state.setText("Unsaved changes")
        else:
            self._save_state.setObjectName("save_state_ok")
            self._save_state.setText("All changes saved" if has_doc else "")
        st = self._save_state.style()
        if st is not None:
            st.unpolish(self._save_state)
            st.polish(self._save_state)
        dot = icon("dot", C_WARNING, 10)
        from PyQt6.QtGui import QIcon
        self._tabs.setTabIcon(
            0, dot if self._chapter_edit.document().isModified() else QIcon()
        )
        self._tabs.setTabIcon(
            1, dot if self._summary_edit.document().isModified() else QIcon()
        )

    def _sync_undo_redo(self, *_) -> None:
        ed = self._current_edit()
        self._undo_btn.setEnabled(ed.document().isUndoAvailable())
        self._redo_btn.setEnabled(ed.document().isRedoAvailable())

    def _update_stats(self) -> None:
        text = self._current_edit().toPlainText()
        words = chapter_store.word_count(text)
        self._stats_lbl.setText(f"{words:,} words  ·  {len(text):,} characters")
        mins = max(1, round(words / 230)) if words else 0
        self._read_lbl.setText(f"~{mins} min read" if mins else "")

    def _update_cursor_label(self) -> None:
        c = self._current_edit().textCursor()
        self._pos_lbl.setText(f"Ln {c.blockNumber() + 1}, Col {c.positionInBlock() + 1}")

    def _bump_font(self, delta: int) -> None:
        self._font_pt = max(self.FONT_MIN, min(self.FONT_MAX, self._font_pt + delta))
        for ed in (self._chapter_edit, self._summary_edit):
            ed.set_font_size(self._font_pt)
        QSettings("NovelForge", "NovelForge").setValue("editor/font_pt", self._font_pt)

    def _on_autosave_toggled(self, on: bool) -> None:
        QSettings("NovelForge", "NovelForge").setValue("editor/autosave", "true" if on else "false")
        self.status.emit("Autosave on." if on else "Autosave off.")
        if on and self._dirty:
            self._autosave_timer.start()

    def _autosave(self) -> None:
        if self._dirty and self._nid is not None:
            self.save()
