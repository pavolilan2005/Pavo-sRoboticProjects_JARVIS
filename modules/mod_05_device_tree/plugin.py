from __future__ import annotations

import threading

from PyQt6.QtCore import Qt, pyqtSignal, QObject
from PyQt6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QPushButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from prp_core.module_interface import BaseJarvisModule


CYAN = "#00eaff"
DIM = "#6da8bb"
VOID = "#020a12"


class _Signals(QObject):
    finished = pyqtSignal(str, object, str)


class _DeviceTree(QWidget):
    def __init__(self, platform):
        super().__init__()
        self.platform = platform
        self.signals = _Signals(self)
        self.signals.finished.connect(self._operation_finished)
        self._threads: list[threading.Thread] = []
        self._busy = False
        self.setStyleSheet(f"background:{VOID};color:#d7f8ff;")
        root = QVBoxLayout(self)
        title = QLabel("DEVICE TREE // ESP32 · ESP-IDF")
        title.setStyleSheet(f"color:{CYAN};font:bold 16px 'Courier New';")
        root.addWidget(title)
        description = QLabel(
            "La configuración de nodos y GPIO vive en Centro de Control. "
            "Este árbol muestra la ruta de conexión y permite accionar cada salida."
        )
        description.setWordWrap(True)
        description.setStyleSheet(f"color:{DIM};")
        root.addWidget(description)

        self.tree = QTreeWidget()
        self.tree.setColumnCount(4)
        self.tree.setHeaderLabels(["NODO / PERIFÉRICO", "CONEXIÓN / TIPO", "HOST / GPIO", "ACCIÓN"])
        self.tree.setRootIsDecorated(True)
        self.tree.setAlternatingRowColors(True)
        self.tree.setStyleSheet(
            "QTreeWidget{background:#071523;border:1px solid #1d5d87;border-radius:10px;color:#d7f8ff;}"
            "QTreeWidget::item{height:38px;}"
            "QTreeWidget::item:selected{background:#0b3448;color:#d7f8ff;}"
            "QHeaderView::section{background:#04131f;color:#00eaff;padding:7px;border:0;}"
        )
        self.tree.itemSelectionChanged.connect(self._selection_changed)
        root.addWidget(self.tree, 1)

        actions = QHBoxLayout()
        self.refresh_button = QPushButton("ACTUALIZAR ÁRBOL")
        self.connect_button = QPushButton("CONECTAR NODO SELECCIONADO")
        self.status = QLabel("LISTO")
        self.status.setWordWrap(True)
        self.status.setStyleSheet(f"color:{DIM};")
        for button in (self.refresh_button, self.connect_button):
            button.setStyleSheet(
                f"QPushButton{{color:{CYAN};background:#04131f;border:1px solid {CYAN};"
                "border-radius:8px;padding:8px 10px;} QPushButton:hover{background:#0a2a3d;}"
            )
            actions.addWidget(button)
        actions.addWidget(self.status, 1)
        root.addLayout(actions)
        self.refresh_button.clicked.connect(self.refresh)
        self.connect_button.clicked.connect(self._connect_selected)
        self.connect_button.setEnabled(False)
        self.refresh()

    def refresh(self):
        self.tree.clear()
        try:
            nodes = self.platform.esp32.list_nodes()
            devices = self.platform.esp32.list_devices()
        except Exception as exc:
            self.status.setText(f"No se pudo leer el catálogo: {exc}")
            return
        by_node: dict[str, QTreeWidgetItem] = {}
        for node in nodes:
            node_id = str(node.get("id", ""))
            transport = str(node.get("transport", "serial")).lower()
            endpoint = (
                f"{node.get('host', '')}:{node.get('tcp_port', 8765)}"
                if transport in {"wifi", "tcp"}
                else str(node.get("port", "sin puerto"))
            )
            state = "ONLINE" if node.get("online") else "OFFLINE"
            item = QTreeWidgetItem([
                str(node.get("name", node_id or "Nodo")),
                "WI-FI / TCP" if transport in {"wifi", "tcp"} else "USB SERIAL",
                endpoint,
                state,
            ])
            item.setData(0, Qt.ItemDataRole.UserRole, ("node", node_id))
            item.setToolTip(3, str(node.get("last_error", "")))
            self.tree.addTopLevelItem(item)
            by_node[node_id] = item

        for device in devices:
            node_id = str(device.get("node", ""))
            parent = by_node.get(node_id)
            if parent is None:
                parent = QTreeWidgetItem([node_id or "SIN NODO", "NODO NO CONFIGURADO", "", "OFFLINE"])
                parent.setData(0, Qt.ItemDataRole.UserRole, ("node", node_id))
                self.tree.addTopLevelItem(parent)
                by_node[node_id] = parent
            state = device.get("state")
            state_label = self._state_label(state)
            device_type = str(device.get("type", "digital_output"))
            label = str(device.get("name", device.get("id", "Dispositivo")))
            pin_label = f"GPIO {device.get('pin', '—')}"
            if device_type == "analog_input" and state is not None:
                pin_label += f" · ADC {state}"
            item = QTreeWidgetItem([
                label,
                device_type.replace("_", " ").upper(),
                pin_label,
                state_label,
            ])
            item.setData(0, Qt.ItemDataRole.UserRole, ("device", dict(device)))
            item.setToolTip(3, f"Estado actual: {state_label}")
            parent.addChild(item)
            control = QPushButton(self._action_label(device_type, state))
            control.setEnabled(bool(node_id) and not self._busy)
            control.setStyleSheet(self._control_style(device_type, state))
            action = self._next_action(device_type, state)
            control.clicked.connect(
                lambda _checked=False, target=dict(device), command=action: self._control_device(target, command)
            )
            self.tree.setItemWidget(item, 3, control)

        self.tree.expandAll()
        self.tree.resizeColumnToContents(0)
        self.tree.resizeColumnToContents(1)
        self.tree.resizeColumnToContents(2)
        self.tree.setColumnWidth(3, 145)
        self.status.setText(f"{len(nodes)} nodo(s) · {len(devices)} periférico(s) · acción directa por fila")
        self._selection_changed()

    @staticmethod
    def _state_label(value) -> str:
        if value is None:
            return "SIN LEER"
        return "ENCENDIDO" if str(value).strip().lower() in {"1", "true", "on", "encendido"} else "APAGADO"

    @staticmethod
    def _action_label(device_type: str, state) -> str:
        if device_type in {"digital_input", "analog_input"}:
            return "LEER ESTADO"
        if device_type == "pwm_output":
            return "AJUSTAR 50 %"
        return "APAGAR" if _DeviceTree._state_label(state) == "ENCENDIDO" else "ENCENDER"

    @staticmethod
    def _next_action(device_type: str, state) -> str:
        if device_type in {"digital_input", "analog_input"}:
            return "status"
        if device_type == "pwm_output":
            return "set"
        return "off" if _DeviceTree._state_label(state) == "ENCENDIDO" else "on"

    @staticmethod
    def _control_style(device_type: str, state) -> str:
        color = "#ff6683" if _DeviceTree._next_action(device_type, state) == "off" else CYAN
        return (
            f"QPushButton{{color:{color};background:#04131f;border:1px solid {color};"
            "border-radius:7px;padding:5px 7px;} QPushButton:hover{background:#0a2a3d;}"
        )

    def _selection_changed(self):
        items = self.tree.selectedItems()
        meta = items[0].data(0, Qt.ItemDataRole.UserRole) if items else None
        self.connect_button.setEnabled(bool(meta and meta[0] == "node" and meta[1]) and not self._busy)

    def _run_background(self, operation, label: str, device_id: str = ""):
        if self._busy:
            return
        self._busy = True
        self.refresh_button.setEnabled(False)
        self.connect_button.setEnabled(False)
        self.status.setText(label)

        def work():
            try:
                result = operation()
                message = str(getattr(result, "message", result))
                data = getattr(result, "data", {}) or {}
                state = data.get("state")
            except Exception as exc:
                message = f"Error: {exc}"
                state = None
            self.signals.finished.emit(device_id, state, message)

        thread = threading.Thread(target=work, name="jarvis-device-tree", daemon=True)
        self._threads.append(thread)
        thread.start()

    def _connect_selected(self):
        items = self.tree.selectedItems()
        if not items:
            return
        meta = items[0].data(0, Qt.ItemDataRole.UserRole)
        if not meta or meta[0] != "node":
            return
        node_id = meta[1]
        self._run_background(lambda: self.platform.esp32.connect(node_id), f"Conectando {node_id}…")

    def _control_device(self, device: dict, action: str):
        params = {"device": str(device.get("id", "")), "action": action}
        if action == "set":
            params["value"] = 50
        label = str(device.get("name", device.get("id", "Dispositivo")))
        self._run_background(
            lambda: self.platform.execute("domotics.control", params),
            f"Enviando {action.upper()} a {label}…",
            str(device.get("id", "")),
        )

    def _operation_finished(self, device_id: str, state, message: str):
        self._busy = False
        self.refresh_button.setEnabled(True)
        if device_id and state is not None:
            message = f"{message} · estado {state}"
        self.status.setText(message)
        self.refresh()
        self.status.setText(message)


class Plugin(BaseJarvisModule):
    @property
    def module_id(self):
        return "mod_05_device_tree"

    @property
    def display_name(self):
        return "DISPOSITIVOS"

    async def on_load(self):
        self._widget = _DeviceTree(self.ctx.platform)

    async def on_unload(self):
        return None

    def get_ui_widget(self):
        return self._widget
