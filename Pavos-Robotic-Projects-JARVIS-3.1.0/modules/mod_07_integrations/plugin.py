from __future__ import annotations

import threading

from PyQt6.QtCore import QObject, pyqtSignal
from PyQt6.QtWidgets import (
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from prp_core.module_interface import BaseJarvisModule


CYAN = "#00eaff"
DIM = "#6da8bb"
PANEL = "#071523"
VOID = "#020a12"


class _Signals(QObject):
    finished = pyqtSignal(str, str, object)


class _IntegrationDashboard(QWidget):
    def __init__(self, platform):
        super().__init__()
        self.platform = platform
        self.signals = _Signals(self)
        self.signals.finished.connect(self._show_result)
        self._threads: list[threading.Thread] = []
        self._buttons: dict[str, list[QPushButton]] = {}
        self.setStyleSheet(f"background:{VOID};color:#d7f8ff;")
        root = QVBoxLayout(self)
        title = QLabel("INTEGRATION LINK // OPERACIÓN")
        title.setStyleSheet(f"color:{CYAN};font:bold 16px 'Courier New';")
        root.addWidget(title)
        description = QLabel(
            "Las credenciales se administran en Centro de Control → Integraciones. "
            "Desde aquí operas OBS y Spotify y revisas la bandeja de Gmail."
        )
        description.setWordWrap(True)
        description.setStyleSheet(f"color:{DIM};")
        root.addWidget(description)

        cards = QGridLayout()
        self.labels: dict[str, QLabel] = {}
        self.gmail_list: QPlainTextEdit | None = None
        cards.addWidget(self._obs_card(), 0, 0)
        cards.addWidget(self._spotify_card(), 0, 1)
        cards.addWidget(self._gmail_card(), 0, 2)
        root.addLayout(cards)
        root.addStretch()
        note = QLabel("Cada acción se ejecuta al pulsar su botón. Los tokens y contraseñas no se muestran en este panel.")
        note.setWordWrap(True)
        note.setStyleSheet(f"color:{DIM};")
        root.addWidget(note)

    def _card(self, name: str, summary: str) -> tuple[QWidget, QVBoxLayout]:
        card = QWidget()
        card.setMinimumWidth(240)
        card.setStyleSheet(f"background:{PANEL};border:1px solid #1d5d87;border-radius:10px;")
        content = QVBoxLayout(card)
        heading = QLabel(name)
        heading.setStyleSheet(f"color:{CYAN};font:bold 13px 'Courier New';border:none;")
        content.addWidget(heading)
        state = QLabel(summary)
        state.setWordWrap(True)
        state.setStyleSheet(f"color:{DIM};border:none;min-height:42px;")
        content.addWidget(state)
        self.labels[name] = state
        return card, content

    def _button(self, group: str, label: str, capability: str, params=None) -> QPushButton:
        button = QPushButton(label)
        button.setStyleSheet(
            f"QPushButton{{color:{CYAN};background:#04131f;border:1px solid {CYAN};"
            "border-radius:8px;padding:7px 8px;} QPushButton:hover{background:#0a2a3d;}"
        )
        button.clicked.connect(
            lambda _checked=False, key=group, cap=capability, extra=dict(params or {}): self._run(key, cap, extra)
        )
        self._buttons.setdefault(group, []).append(button)
        return button

    def _obs_card(self) -> QWidget:
        config = self.platform.get_integrations().get("obs") or {}
        configured = bool(config.get("host") and config.get("port"))
        card, content = self._card("OBS", "Configurado · listo para consultar" if configured else "Falta configuración en Centro de Control")
        row = QHBoxLayout()
        row.addWidget(self._button("OBS", "ESTADO", "obs.status"))
        row.addWidget(self._button("OBS", "INICIAR REC", "obs.start_recording"))
        row.addWidget(self._button("OBS", "DETENER REC", "obs.stop_recording"))
        content.addLayout(row)
        return card

    def _spotify_card(self) -> QWidget:
        config = self.platform.get_integrations().get("spotify") or {}
        configured = bool(config.get("client_id") and config.get("client_secret"))
        card, content = self._card("SPOTIFY", "Configurado · controles de reproducción" if configured else "Falta configuración en Centro de Control")
        status_button = self._button("SPOTIFY", "ESTADO", "spotify.status")
        previous_button = self._button("SPOTIFY", "ANTERIOR", "spotify.previous")
        resume_button = self._button("SPOTIFY", "REANUDAR", "spotify.resume")
        pause_button = self._button("SPOTIFY", "PAUSAR", "spotify.pause")
        next_button = self._button("SPOTIFY", "SIGUIENTE", "spotify.next")
        for button in (status_button, previous_button, resume_button, pause_button, next_button):
            content.addWidget(button)
        return card

    def _gmail_card(self) -> QWidget:
        config = self.platform.get_integrations().get("gmail") or {}
        configured = bool(config.get("credentials_path"))
        card, content = self._card("GMAIL", "Configurado · bandeja de entrada" if configured else "Falta configurar credenciales en Centro de Control")
        self.gmail_list = QPlainTextEdit()
        self.gmail_list.setReadOnly(True)
        self.gmail_list.setMaximumHeight(190)
        self.gmail_list.setPlaceholderText("Pulsa para cargar correos no leídos.")
        self.gmail_list.setStyleSheet(
            "QPlainTextEdit{background:#030c16;border:1px solid #1d5d87;border-radius:8px;color:#d7f8ff;padding:6px;}"
        )
        content.addWidget(self.gmail_list)
        content.addWidget(self._button("GMAIL", "BANDEJA SIN LEER", "gmail.unread", {"limit": 10}))
        return card

    def _run(self, group: str, capability: str, params: dict):
        for button in self._buttons.get(group, []):
            button.setEnabled(False)
        self.labels[group].setText("EJECUTANDO…")

        def work():
            try:
                result = self.platform.execute(capability, params)
                message = str(getattr(result, "message", result))
                data = getattr(result, "data", {}) or {}
            except Exception as exc:
                message, data = f"Error: {exc}", {}
            self.signals.finished.emit(group, message, data)

        thread = threading.Thread(target=work, name=f"jarvis-integration-{group.lower()}", daemon=True)
        self._threads.append(thread)
        thread.start()

    def _show_result(self, group: str, message: str, data):
        if group == "GMAIL" and self.gmail_list is not None:
            emails = (data or {}).get("emails", [])
            if emails:
                self.gmail_list.setPlainText("\n\n".join(
                    f"{item.get('from', '(remitente desconocido)')}\n{item.get('subject', '(sin asunto)')}\n{item.get('date', '')}\n{item.get('snippet', '')}"
                    for item in emails
                ))
            else:
                self.gmail_list.setPlainText(message)
        if group == "OBS" and data.get("connected"):
            message = (
                f"Escena: {data.get('scene') or '—'} · "
                f"grabación {'activa' if data.get('recording') else 'detenida'} · "
                f"stream {'activo' if data.get('streaming') else 'detenido'}"
            )
        elif group == "SPOTIFY" and data.get("active"):
            message = f"{'Reproduciendo' if data.get('playing') else 'En pausa'}: {data.get('track', '—')} · {data.get('artists', '')}"
        self.labels[group].setText(message)
        for button in self._buttons.get(group, []):
            button.setEnabled(True)


class Plugin(BaseJarvisModule):
    @property
    def module_id(self):
        return "mod_07_integrations"

    @property
    def display_name(self):
        return "INTEGRACIONES"

    async def on_load(self):
        self._widget = _IntegrationDashboard(self.ctx.platform)

    async def on_unload(self):
        return None

    def get_ui_widget(self):
        return self._widget
