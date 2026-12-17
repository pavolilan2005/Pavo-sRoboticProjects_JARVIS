from __future__ import annotations

import json
import shutil
import zipfile
from pathlib import Path

from PyQt6.QtWidgets import (
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QComboBox,
    QPlainTextEdit,
    QVBoxLayout,
    QWidget,
)

from prp_core.module_interface import BaseJarvisModule


CYAN = "#00eaff"
DIM = "#6da8bb"
VOID = "#020a12"


class _EspIdfTools(QWidget):
    """Read-only firmware preview and ESP-IDF project export."""

    def __init__(self, platform, project_root: Path):
        super().__init__()
        self.platform = platform
        self.project_root = project_root.resolve()
        self.firmware_root = self.project_root / "firmware" / "esp32_node_espidf"
        self.setStyleSheet(f"background:{VOID};color:#d7f8ff;")
        root = QVBoxLayout(self)
        title = QLabel("ESP-IDF // PAQUETE DE FIRMWARE")
        title.setStyleSheet(f"color:{CYAN};font:bold 16px 'Courier New';")
        root.addWidget(title)
        description = QLabel(
            "Los nodos y pines se administran en Centro de Control. Aquí puedes revisar el mapeo "
            "activo y exportar el proyecto ESP-IDF con el protocolo JARVIS por USB serial y Wi-Fi TCP."
        )
        description.setWordWrap(True)
        description.setStyleSheet(f"color:{DIM};")
        root.addWidget(description)

        form = QFormLayout()
        self.node_combo = QComboBox()
        form.addRow("Nodo", self.node_combo)
        root.addLayout(form)
        self.preview = QPlainTextEdit()
        self.preview.setReadOnly(True)
        self.preview.setStyleSheet(
            "QPlainTextEdit{background:#071523;border:1px solid #1d5d87;border-radius:9px;"
            "color:#d7f8ff;padding:8px;font-family:Consolas;}"
        )
        root.addWidget(self.preview, 1)

        actions = QHBoxLayout()
        self.refresh_button = QPushButton("ACTUALIZAR PREVISUALIZACIÓN")
        self.export_button = QPushButton("EXPORTAR PROYECTO ESP-IDF")
        for button in (self.refresh_button, self.export_button):
            button.setStyleSheet(
                f"QPushButton{{color:{CYAN};background:#04131f;border:1px solid {CYAN};"
                "border-radius:8px;padding:8px 10px;} QPushButton:hover{background:#0a2a3d;}"
            )
            actions.addWidget(button)
        root.addLayout(actions)
        self.status = QLabel()
        self.status.setWordWrap(True)
        self.status.setStyleSheet(f"color:{DIM};")
        root.addWidget(self.status)

        self.node_combo.currentIndexChanged.connect(self.refresh)
        self.refresh_button.clicked.connect(self.refresh)
        self.export_button.clicked.connect(self._export_project)
        self._load_nodes()

    def _load_nodes(self):
        selected = self.node_combo.currentData()
        self.node_combo.blockSignals(True)
        self.node_combo.clear()
        try:
            for node in self.platform.esp32.list_nodes():
                name = str(node.get("name", node.get("id", "Nodo")))
                transport = "Wi-Fi" if node.get("transport") in {"wifi", "tcp"} else "USB"
                endpoint = f"{node.get('host')}:{node.get('tcp_port', 8765)}" if transport == "Wi-Fi" else str(node.get("port", ""))
                self.node_combo.addItem(f"{name} · {transport} · {endpoint}", str(node.get("id", "")))
        except Exception as exc:
            self.status.setText(f"No se pudo leer la configuración de nodos: {exc}")
        index = self.node_combo.findData(selected)
        if index >= 0:
            self.node_combo.setCurrentIndex(index)
        self.node_combo.blockSignals(False)
        self.export_button.setEnabled(self.node_combo.count() > 0 and self.firmware_root.is_dir())
        self.refresh()

    def refresh(self, *_args):
        node_id = str(self.node_combo.currentData() or "")
        nodes = self.platform.esp32.list_nodes()
        node = next((item for item in nodes if str(item.get("id")) == node_id), None)
        devices = [item for item in self.platform.esp32.list_devices() if str(item.get("node")) == node_id]
        lines = []
        if node:
            lines.extend([
                f"NODO: {node.get('name', node_id)} [{node_id}]",
                f"TRANSPORTE: {str(node.get('transport', 'serial')).upper()}",
                f"PROTOCOLO: {node.get('protocol', 'jarvis-node-v1')}",
                "",
                "GPIO CONFIGURADOS:",
            ])
        for device in devices:
            lines.append(
                f"  {device.get('name', device.get('id'))} · ID {device.get('id')} · "
                f"GPIO {device.get('pin')} · {device.get('type')}"
            )
        if not devices:
            lines.append("  (sin periféricos; créalos en Centro de Control → DISPOSITIVOS)")
        self.preview.setPlainText("\n".join(lines))
        idf_path = shutil.which("idf.py")
        idf_status = f"ESP-IDF detectado: {idf_path}" if idf_path else "ESP-IDF no está en PATH; puedes exportar el código y compilarlo desde el entorno ESP-IDF."
        self.status.setText(f"{idf_status}  ·  Proyecto: {self.firmware_root}")
        self.export_button.setEnabled(bool(node and self.firmware_root.is_dir()))

    def _export_project(self):
        node_id = str(self.node_combo.currentData() or "")
        node = next((item for item in self.platform.esp32.list_nodes() if str(item.get("id")) == node_id), None)
        if not node:
            QMessageBox.information(self, "Sin nodo", "Selecciona un nodo configurado en Centro de Control.")
            return
        devices = [item for item in self.platform.esp32.list_devices() if str(item.get("node")) == node_id]
        file_name = f"JARVIS_{node_id}_ESP-IDF.zip"
        path, _ = QFileDialog.getSaveFileName(self, "Exportar proyecto ESP-IDF", str(self.project_root / file_name), "Paquete ZIP (*.zip)")
        if not path:
            return
        if not path.lower().endswith(".zip"):
            path += ".zip"
        config = {
            "version": 1,
            "protocol": str(node.get("protocol", "jarvis-node-v1")),
            "node": {"id": node_id, "name": str(node.get("name", node_id))},
            "devices": [
                {key: device.get(key) for key in ("id", "name", "pin", "type", "active_low", "default_state")}
                for device in devices
            ],
        }
        readme = (
            "JARVIS ESP32 · ESP-IDF\n\n"
            "1. Instala y activa ESP-IDF 5.x.\n"
            "2. Selecciona la placa: idf.py set-target esp32.\n"
            "3. Ejecuta idf.py menuconfig y configura SSID/contraseña Wi-Fi.\n"
            "4. Compila y graba con: idf.py build flash monitor.\n"
            "5. En Centro de Control → NODOS ESP32 guarda la IP reservada y TCP 8765.\n"
            "6. En Centro de Control → DISPOSITIVOS define GPIO y sincroniza; el mapa se guarda en NVS.\n\n"
            "El puerto UART0 usa 115200 baud y el mismo protocolo JSON por líneas que el transporte TCP.\n"
            "Configura una IP reservada en tu router para que el nodo conserve su dirección.\n"
            "El archivo config/jarvis_devices.json es una referencia del mapeo exportado; la ESP32 recibe la configuración desde JARVIS.\n"
        )
        try:
            with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
                for source in self.firmware_root.rglob("*"):
                    if (
                        source.is_file()
                        and source.name.lower() not in {"sdkconfig", "sdkconfig.old"}
                        and not any(part in {"build", ".git", "__pycache__"} for part in source.parts)
                    ):
                        archive.write(source, Path("jarvis_esp32_node") / source.relative_to(self.firmware_root))
                archive.writestr("jarvis_esp32_node/config/jarvis_devices.json", json.dumps(config, ensure_ascii=False, indent=2) + "\n")
                archive.writestr("jarvis_esp32_node/LEEME.txt", readme)
            self.status.setText(f"Proyecto ESP-IDF exportado para {node.get('name', node_id)}: {path}")
        except (OSError, ValueError, zipfile.BadZipFile) as exc:
            QMessageBox.critical(self, "No se pudo exportar", str(exc))


class Plugin(BaseJarvisModule):
    @property
    def module_id(self):
        return "mod_06_settings_flasher"

    @property
    def display_name(self):
        return "ESP-IDF"

    async def on_load(self):
        self._widget = _EspIdfTools(self.ctx.platform, Path(self.ctx.config["base_dir"]))

    async def on_unload(self):
        return None

    def get_ui_widget(self):
        return self._widget
