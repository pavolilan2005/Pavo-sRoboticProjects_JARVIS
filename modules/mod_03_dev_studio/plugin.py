from __future__ import annotations

import sys
from pathlib import Path

from PyQt6.QtCore import QDir, QProcess, QRegularExpression, QSortFilterProxyModel, Qt
from PyQt6.QtGui import QColor, QFileSystemModel, QFont, QSyntaxHighlighter, QTextCharFormat
from PyQt6.QtWidgets import (
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSplitter,
    QTreeView,
    QVBoxLayout,
    QWidget,
)

from prp_core.module_interface import BaseJarvisModule


CYAN = "#00eaff"
DIM = "#6da8bb"
PANEL = "#071523"
VOID = "#020a12"
EDITABLE = {".py", ".pyw", ".json", ".md", ".txt", ".html", ".css", ".js", ".bat", ".toml", ".yaml", ".yml", ".ini", ".qss", ".c", ".h", ".cpp", ".hpp"}
HIDDEN = {".git", ".venv", "__pycache__", "node_modules", ".pytest_cache", ".mypy_cache"}


class _ProjectFilter(QSortFilterProxyModel):
    def filterAcceptsRow(self, source_row, source_parent):  # noqa: N802
        model = self.sourceModel()
        index = model.index(source_row, 0, source_parent)
        name = model.fileName(index)
        if name.casefold() in HIDDEN:
            return False
        if model.isDir(index):
            return True
        return Path(name).suffix.casefold() in EDITABLE


class _CodeHighlighter(QSyntaxHighlighter):
    def __init__(self, document):
        super().__init__(document)
        self.rules = []
        keyword = QTextCharFormat()
        keyword.setForeground(QColor("#65a5ff"))
        keyword.setFontWeight(QFont.Weight.Bold)
        for word in "and as assert async await break class continue def del elif else except finally for from global if import in is lambda nonlocal not or pass raise return try while with yield True False None self".split():
            self.rules.append((QRegularExpression(r"\b" + word + r"\b"), keyword))
        string = QTextCharFormat()
        string.setForeground(QColor("#68d391"))
        self.rules.append((QRegularExpression(r"(['\"]).*?\1"), string))
        comment = QTextCharFormat()
        comment.setForeground(QColor("#6da8bb"))
        self.rules.append((QRegularExpression(r"#[^\n]*"), comment))
        number = QTextCharFormat()
        number.setForeground(QColor("#ffc66d"))
        self.rules.append((QRegularExpression(r"\b\d+(?:\.\d+)?\b"), number))

    def highlightBlock(self, text):  # noqa: N802
        for pattern, style in self.rules:
            matches = pattern.globalMatch(text)
            while matches.hasNext():
                match = matches.next()
                self.setFormat(match.capturedStart(), match.capturedLength(), style)


class _DevStudio(QWidget):
    def __init__(self, root: Path):
        super().__init__()
        self.root = root.resolve()
        self.current_path: Path | None = None
        self.process: QProcess | None = None
        self.setStyleSheet(f"background:{VOID}; color:#d7f8ff;")

        layout = QVBoxLayout(self)
        header = QLabel("DEV STUDIO // ARCHIVOS DEL PROYECTO")
        header.setStyleSheet(f"color:{CYAN}; font: bold 16px 'Courier New';")
        layout.addWidget(header)
        detail = QLabel("Edita archivos dentro de JARVIS. La ejecución de Python requiere pulsar RUN explícitamente.")
        detail.setWordWrap(True)
        detail.setStyleSheet(f"color:{DIM};")
        layout.addWidget(detail)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        self.model = QFileSystemModel(self)
        self.model.setFilter(QDir.Filter.AllEntries | QDir.Filter.NoDotAndDotDot)
        self.model.setRootPath(str(self.root))
        self.proxy = _ProjectFilter(self)
        self.proxy.setSourceModel(self.model)
        self.tree = QTreeView()
        self.tree.setModel(self.proxy)
        self.tree.setRootIndex(self.proxy.mapFromSource(self.model.index(str(self.root))))
        self.tree.setHeaderHidden(True)
        for col in range(1, 4):
            self.tree.hideColumn(col)
        self.tree.doubleClicked.connect(self._open_index)
        splitter.addWidget(self.tree)

        editor_panel = QWidget()
        editor_layout = QVBoxLayout(editor_panel)
        editor_layout.setContentsMargins(0, 0, 0, 0)
        self.editor = QPlainTextEdit()
        self.editor.setPlaceholderText("Selecciona un archivo del proyecto para editarlo…")
        self.editor.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.editor.setFont(QFont("Consolas", 10))
        self.editor.setStyleSheet(f"QPlainTextEdit{{background:{PANEL};color:#e6f4ff;border:1px solid #1d5d87;border-radius:8px;padding:8px;}}")
        self.highlighter = _CodeHighlighter(self.editor.document())
        editor_layout.addWidget(self.editor, 1)

        actions = QHBoxLayout()
        self.path_label = QLabel("SIN ARCHIVO")
        self.path_label.setStyleSheet(f"color:{DIM};")
        actions.addWidget(self.path_label, 1)
        self.open_button = QPushButton("ABRIR")
        self.save_button = QPushButton("GUARDAR")
        self.run_button = QPushButton("RUN PYTHON")
        self.stop_button = QPushButton("DETENER")
        for button in (self.open_button, self.save_button, self.run_button, self.stop_button):
            button.setStyleSheet(f"QPushButton{{color:{CYAN};background:#04131f;border:1px solid {CYAN};border-radius:8px;padding:7px 10px;}} QPushButton:hover{{background:#0a2a3d;}}")
            actions.addWidget(button)
        self.open_button.clicked.connect(self._choose_file)
        self.save_button.clicked.connect(self._save_file)
        self.run_button.clicked.connect(self._run_file)
        self.stop_button.clicked.connect(self._stop_process)
        editor_layout.addLayout(actions)
        self.output = QPlainTextEdit()
        self.output.setReadOnly(True)
        self.output.setMaximumHeight(130)
        self.output.setPlaceholderText("Salida de RUN PYTHON…")
        self.output.setStyleSheet(f"QPlainTextEdit{{background:#030c16;color:#7ee7a8;border:1px solid #1d5d87;border-radius:8px;padding:6px;}}")
        editor_layout.addWidget(self.output)
        splitter.addWidget(editor_panel)
        splitter.setSizes([250, 750])
        layout.addWidget(splitter, 1)

    def _safe_path(self, path: str | Path) -> Path:
        target = Path(path).resolve()
        try:
            target.relative_to(self.root)
        except ValueError as exc:
            raise ValueError("Solo se permiten archivos dentro de la carpeta del proyecto.") from exc
        return target

    def _open_index(self, index):
        source = self.proxy.mapToSource(index)
        if self.model.isDir(source):
            return
        self._open_file(self.model.filePath(source))

    def _choose_file(self):
        path, _ = QFileDialog.getOpenFileName(self, "Abrir archivo del proyecto", str(self.root), "Archivos de código y texto (*.py *.pyw *.json *.md *.txt *.html *.css *.js *.bat *.toml *.yaml *.yml *.ini *.qss *.c *.h *.cpp *.hpp)")
        if path:
            self._open_file(path)

    def _open_file(self, path: str | Path):
        try:
            target = self._safe_path(path)
            if target.suffix.casefold() not in EDITABLE:
                raise ValueError("Este editor abre archivos de código y texto.")
            if target.stat().st_size > 2_000_000:
                raise ValueError("El archivo supera el límite de 2 MB del editor.")
            self.editor.setPlainText(target.read_text(encoding="utf-8"))
            self.current_path = target
            self.path_label.setText(str(target.relative_to(self.root)))
            self.editor.document().setModified(False)
        except (OSError, UnicodeError, ValueError) as exc:
            QMessageBox.warning(self, "No se pudo abrir el archivo", str(exc))

    def _save_file(self):
        if self.current_path is None:
            QMessageBox.information(self, "Sin archivo", "Abre un archivo del proyecto antes de guardar.")
            return
        try:
            target = self._safe_path(self.current_path)
            target.write_text(self.editor.toPlainText(), encoding="utf-8", newline="\n")
            self.editor.document().setModified(False)
            self.output.appendPlainText(f"Guardado: {target.relative_to(self.root)}")
        except (OSError, ValueError) as exc:
            QMessageBox.critical(self, "No se pudo guardar", str(exc))

    def _run_file(self):
        if self.current_path is None or self.current_path.suffix.casefold() not in {".py", ".pyw"}:
            QMessageBox.information(self, "Selecciona Python", "Abre un archivo .py o .pyw para ejecutarlo.")
            return
        self._save_file()
        if self.editor.document().isModified():
            return
        if self.process and self.process.state() != QProcess.ProcessState.NotRunning:
            QMessageBox.information(self, "Proceso activo", "Detén la ejecución actual antes de iniciar otra.")
            return
        venv_python = self.root / ".venv" / "Scripts" / "python.exe"
        program = str(venv_python) if venv_python.is_file() else sys.executable
        self.process = QProcess(self)
        self.process.setWorkingDirectory(str(self.root))
        self.process.setProgram(program)
        self.process.setArguments([str(self.current_path)])
        self.process.readyReadStandardOutput.connect(lambda: self._read_output(False))
        self.process.readyReadStandardError.connect(lambda: self._read_output(True))
        self.process.finished.connect(lambda code, _status: self.output.appendPlainText(f"\nProceso finalizado ({code})."))
        self.output.appendPlainText(f"\n> {Path(program).name} {self.current_path.relative_to(self.root)}")
        self.process.start()

    def _read_output(self, is_error: bool):
        if not self.process:
            return
        data = self.process.readAllStandardError() if is_error else self.process.readAllStandardOutput()
        self.output.insertPlainText(bytes(data).decode("utf-8", errors="replace"))

    def _stop_process(self):
        if self.process and self.process.state() != QProcess.ProcessState.NotRunning:
            self.process.terminate()
            if not self.process.waitForFinished(1200):
                self.process.kill()


class Plugin(BaseJarvisModule):
    @property
    def module_id(self):
        return "mod_03_dev_studio"

    @property
    def display_name(self):
        return "DEV STUDIO"

    async def on_load(self):
        self._widget = _DevStudio(Path(self.ctx.config["base_dir"]))

    async def on_unload(self):
        if getattr(self, "_widget", None):
            self._widget._stop_process()

    def get_ui_widget(self):
        return self._widget
