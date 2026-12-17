from __future__ import annotations

import json
import os
import sys
import threading
import time
from datetime import datetime
from pathlib import Path

from PyQt6.QtCore import QBuffer, QIODevice, QObject, QRectF, QThread, QTimer, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QImage, QPainter, QPen
from PyQt6.QtWidgets import QComboBox, QHBoxLayout, QLabel, QMessageBox, QPushButton, QPlainTextEdit, QVBoxLayout, QWidget

from prp_core.module_interface import BaseJarvisModule

try:
    import cv2
except Exception:
    cv2 = None


CYAN = "#00eaff"
DIM = "#6da8bb"
VOID = "#020a12"


class _CameraWorker(QThread):
    failed = pyqtSignal(str)

    def __init__(self, camera_index: int, inference_worker):
        super().__init__()
        self.camera_index = camera_index
        self.inference_worker = inference_worker
        self._frame_lock = threading.Lock()
        self._latest_frame: QImage | None = None
        self._frame_id = 0

    def latest_frame(self):
        with self._frame_lock:
            return self._latest_frame, self._frame_id

    def run(self):
        if cv2 is None:
            self.failed.emit("Falta OpenCV. Instala las dependencias del módulo de cámara.")
            return
        camera = None
        try:
            capture = getattr(cv2, "VideoCapture", None)
            if not callable(capture):
                raise RuntimeError("La instalación de OpenCV no incluye VideoCapture.")
            backend = getattr(cv2, "CAP_DSHOW", 0) if sys.platform == "win32" else getattr(cv2, "CAP_ANY", 0)
            camera = capture(self.camera_index, backend)
            camera.set(cv2.CAP_PROP_BUFFERSIZE, 1)
            camera.set(cv2.CAP_PROP_FRAME_WIDTH, 960)
            camera.set(cv2.CAP_PROP_FRAME_HEIGHT, 540)
            camera.set(cv2.CAP_PROP_FPS, 30)
            if not camera.isOpened():
                self.failed.emit(f"No se pudo abrir la cámara {self.camera_index}.")
                return
            frame_count = 0
            next_frame_time = time.perf_counter()
            while not self.isInterruptionRequested():
                ok, frame = camera.read()
                if not ok or frame is None:
                    self.failed.emit("La cámara dejó de entregar imagen.")
                    break
                height, width = frame.shape[:2]
                if width > 960:
                    frame = cv2.resize(frame, (960, max(1, round(height * 960 / width))), interpolation=cv2.INTER_AREA)
                rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                h, w = rgb.shape[:2]
                image = QImage(rgb.data, w, h, w * 3, QImage.Format.Format_RGB888).copy()
                with self._frame_lock:
                    self._latest_frame = image
                    self._frame_id += 1
                    sequence = self._frame_id
                if sequence % 4 == 0 and self.inference_worker:
                    self.inference_worker.submit_frame(frame.copy())
                next_frame_time += 1 / 30
                delay = next_frame_time - time.perf_counter()
                if delay > 0:
                    self.msleep(max(1, min(15, int(delay * 1000))))
                elif delay < -0.1:
                    next_frame_time = time.perf_counter()
        except Exception as exc:
            self.failed.emit(f"La cámara se detuvo de forma segura: {exc}")
        finally:
            try:
                if camera is not None:
                    camera.release()
            except Exception:
                pass


class _VisionInferenceWorker(QThread):
    result_ready = pyqtSignal(object, object, str)
    failed = pyqtSignal(str)
    ready = pyqtSignal()

    LABELS_ES = {
        "bottle": "BOTELLA", "cell phone": "TELÉFONO", "cup": "TAZA",
        "laptop": "PORTÁTIL", "keyboard": "TECLADO", "mouse": "RATÓN",
        "book": "LIBRO", "chair": "SILLA", "person": "PERSONA",
        "backpack": "MOCHILA", "remote": "MANDO", "tv": "PANTALLA",
        "clock": "RELOJ", "scissors": "TIJERAS", "apple": "MANZANA",
        "banana": "PLÁTANO", "car": "COCHE", "dog": "PERRO", "cat": "GATO",
    }

    def __init__(self, object_model: Path, hand_model: Path):
        super().__init__()
        self.object_model, self.hand_model = Path(object_model), Path(hand_model)
        self._lock = threading.Lock()
        self._latest_frame = None
        self._last_timestamp = 0

    def submit_frame(self, frame):
        with self._lock:
            self._latest_frame = frame

    def run(self):
        detector = hand_detector = None
        try:
            if not self.object_model.is_file() or not self.hand_model.is_file():
                raise RuntimeError("Faltan los modelos locales de objetos o manos en assets/models.")
            import mediapipe as mp
            from mediapipe.tasks import python
            from mediapipe.tasks.python import vision

            detector_options = vision.ObjectDetectorOptions(
                base_options=python.BaseOptions(model_asset_path=str(self.object_model)),
                running_mode=vision.RunningMode.VIDEO,
                score_threshold=0.38,
                max_results=8,
            )
            hand_options = vision.HandLandmarkerOptions(
                base_options=python.BaseOptions(model_asset_path=str(self.hand_model)),
                running_mode=vision.RunningMode.VIDEO,
                num_hands=2,
                min_hand_detection_confidence=0.45,
                min_hand_presence_confidence=0.45,
                min_tracking_confidence=0.45,
            )
            detector = vision.ObjectDetector.create_from_options(detector_options)
            hand_detector = vision.HandLandmarker.create_from_options(hand_options)
            self.ready.emit()
            last_processed = 0.0
            while not self.isInterruptionRequested():
                with self._lock:
                    frame, self._latest_frame = self._latest_frame, None
                if frame is None:
                    self.msleep(12)
                    continue
                wait_ms = 155 - int((time.perf_counter() - last_processed) * 1000)
                if wait_ms > 0:
                    self.msleep(min(wait_ms, 155))
                    with self._lock:
                        frame = self._latest_frame if self._latest_frame is not None else frame
                        self._latest_frame = None
                rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                mp_image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
                timestamp = max(int(time.monotonic() * 1000), self._last_timestamp + 1)
                self._last_timestamp = timestamp
                objects_result = detector.detect_for_video(mp_image, timestamp)
                frame_h, frame_w = frame.shape[:2]
                square_size = max(frame_h, frame_w)
                top = (square_size - frame_h) // 2
                bottom = square_size - frame_h - top
                left = (square_size - frame_w) // 2
                right = square_size - frame_w - left
                hand_rgb = cv2.copyMakeBorder(rgb, top, bottom, left, right, cv2.BORDER_CONSTANT, value=(0, 0, 0))
                hand_image = mp.Image(image_format=mp.ImageFormat.SRGB, data=hand_rgb)
                hands_result = hand_detector.detect_for_video(hand_image, timestamp)
                boxes = []
                summary = []
                for detection in objects_result.detections:
                    category = detection.categories[0] if detection.categories else None
                    if category is None:
                        continue
                    name = category.category_name or category.display_name or "objeto"
                    score = float(category.score)
                    rect = detection.bounding_box
                    boxes.append((rect.origin_x, rect.origin_y, rect.width, rect.height, name, score))
                    label = self.LABELS_ES.get(name.lower(), name.upper())
                    summary.append(f"{label} {round(score * 100)}%")
                hands = [[
                    (max(0.0, min(1.0, (float(point.x) * square_size - left) / frame_w)),
                     max(0.0, min(1.0, (float(point.y) * square_size - top) / frame_h)))
                    for point in landmarks
                ] for landmarks in hands_result.hand_landmarks]
                if hands:
                    summary.append("MANO" if len(hands) == 1 else f"{len(hands)} MANOS")
                summary = list(dict.fromkeys(summary))
                self.result_ready.emit(boxes, hands, " · ".join(summary) if summary else "SIN OBJETOS DESTACADOS")
                last_processed = time.perf_counter()
        except Exception as exc:
            self.failed.emit(f"Reconocimiento local no disponible: {exc}")
        finally:
            for task in (hand_detector, detector):
                close = getattr(task, "close", None)
                if callable(close):
                    try:
                        close()
                    except Exception:
                        pass


class _VisionPreview(QWidget):
    HAND_CONNECTIONS = ((0, 1), (1, 2), (2, 3), (3, 4), (0, 5), (5, 6), (6, 7), (7, 8),
        (5, 9), (9, 10), (10, 11), (11, 12), (9, 13), (13, 14), (14, 15), (15, 16),
        (13, 17), (17, 18), (18, 19), (19, 20), (0, 17))

    def __init__(self, parent=None):
        super().__init__(parent)
        self.image: QImage | None = None
        self.boxes = []
        self.hands = []
        self.setMinimumSize(360, 240)
        self.setStyleSheet("background:#030c16;border:1px solid #1d5d87;border-radius:12px;")

    def set_frame(self, image: QImage):
        self.image = image
        self.update()

    def set_detections(self, boxes, hands):
        self.boxes, self.hands = boxes, hands
        self.update()

    def clear_frame(self):
        self.image = None
        self.boxes, self.hands = [], []
        self.update()

    def paintEvent(self, event):  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        painter.fillRect(self.rect(), QColor(3, 12, 22))
        if self.image is None:
            painter.setPen(QColor(109, 168, 187))
            painter.setFont(QFont("Courier New", 15, QFont.Weight.Bold))
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "CÁMARA EN ESPERA")
            painter.end()
            return
        iw, ih = self.image.width(), self.image.height()
        scale = min(self.width() / iw, self.height() / ih)
        dw, dh = iw * scale, ih * scale
        left, top = (self.width() - dw) / 2, (self.height() - dh) / 2
        painter.drawImage(QRectF(left, top, dw, dh), self.image)
        painter.save()
        painter.setClipRect(int(left), int(top), int(dw), int(dh))
        painter.setFont(QFont("Courier New", 10, QFont.Weight.Bold))
        for x, y, w, h, name, score in self.boxes:
            rect_x, rect_y = left + x * scale, top + y * scale
            rect_w, rect_h = w * scale, h * scale
            painter.setPen(QPen(QColor(0, 234, 255), 2))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRect(int(rect_x), int(rect_y), int(rect_w), int(rect_h))
            label = f"{_VisionInferenceWorker.LABELS_ES.get(name.lower(), name.upper())} {score:.0%}"
            painter.fillRect(int(rect_x), max(0, int(rect_y - 22)), min(220, len(label) * 8), 22, QColor(2, 20, 29, 220))
            painter.setPen(QColor(0, 234, 255))
            painter.drawText(int(rect_x + 5), max(16, int(rect_y - 6)), label)
        painter.setPen(QPen(QColor(57, 255, 136), 2))
        for hand in self.hands:
            for start, end in self.HAND_CONNECTIONS:
                if max(start, end) < len(hand):
                    a, b = hand[start], hand[end]
                    painter.drawLine(int(left + a[0] * dw), int(top + a[1] * dh),
                                     int(left + b[0] * dw), int(top + b[1] * dh))
            for x, y in hand:
                painter.setBrush(QColor(57, 255, 136))
                painter.drawEllipse(int(left + x * dw - 2), int(top + y * dh - 2), 5, 5)
        painter.restore()
        painter.end()
class _AnalysisSignals(QObject):
    finished = pyqtSignal(str)


class _VisionHud(QWidget):
    def __init__(self, root: Path):
        super().__init__()
        self.root = root.resolve()
        self.worker: _CameraWorker | None = None
        self.inference_worker: _VisionInferenceWorker | None = None
        self._stopping_camera = False
        self.current_frame: QImage | None = None
        self.camera_notice = ""
        self._last_frame_id = 0
        self._fps_frames = 0
        self._fps_started = time.perf_counter()
        self._display_fps = 0.0
        self._inference_fps = 0.0
        self._last_inference_result_at = None
        self._detection_summary = "cargando modelos locales…"
        self._analysis_signals = _AnalysisSignals(self)
        self._analysis_signals.finished.connect(self._analysis_finished)
        self._analysis_thread: threading.Thread | None = None
        self.setStyleSheet(f"background:{VOID}; color:#d7f8ff;")
        layout = QVBoxLayout(self)
        title = QLabel("VISION HUD // CÁMARA BAJO DEMANDA")
        title.setStyleSheet(f"color:{CYAN};font:bold 16px 'Courier New';")
        layout.addWidget(title)
        description = QLabel("Vista en directo de hasta 30 fps. Reconoce objetos comunes y manos localmente, sin enviar imágenes a internet. Gemini solo recibe una captura si pulsas su botón y confirmas.")
        description.setWordWrap(True)
        description.setStyleSheet(f"color:{DIM};")
        layout.addWidget(description)

        controls = QVBoxLayout()
        camera_controls = QHBoxLayout()
        capture_controls = QHBoxLayout()
        self.camera_combo = QComboBox()
        for index in range(6):
            self.camera_combo.addItem(f"CÁMARA {index}", index)
        self.start_button = QPushButton("INICIAR CÁMARA")
        self.stop_button = QPushButton("DETENER")
        self.snapshot_button = QPushButton("GUARDAR CAPTURA")
        self.analyze_button = QPushButton("ANALIZAR CAPTURA CON GEMINI (OPCIONAL)")
        for button in (self.start_button, self.stop_button, self.snapshot_button, self.analyze_button):
            button.setStyleSheet(f"QPushButton{{color:{CYAN};background:#04131f;border:1px solid {CYAN};border-radius:8px;padding:8px 12px;}} QPushButton:hover{{background:#0a2a3d;}}")
        camera_controls.addWidget(self.camera_combo)
        camera_controls.addWidget(self.start_button)
        camera_controls.addWidget(self.stop_button)
        camera_controls.addStretch()
        capture_controls.addWidget(self.snapshot_button)
        capture_controls.addWidget(self.analyze_button)
        capture_controls.addStretch()
        controls.addLayout(camera_controls)
        controls.addLayout(capture_controls)
        layout.addLayout(controls)
        self.preview = _VisionPreview()
        layout.addWidget(self.preview, 1)
        self.status = QLabel("PRIVACIDAD: CÁMARA APAGADA")
        self.status.setStyleSheet(f"color:{DIM};")
        layout.addWidget(self.status)
        self.analysis_output = QPlainTextEdit()
        self.analysis_output.setReadOnly(True)
        self.analysis_output.setMaximumHeight(150)
        self.analysis_output.setPlaceholderText("El análisis aparecerá aquí. La imagen no se envía hasta pulsar el botón.")
        self.analysis_output.setStyleSheet("background:#030c16;border:1px solid #1d5d87;border-radius:8px;color:#d7f8ff;padding:6px;")
        layout.addWidget(self.analysis_output)
        self.start_button.clicked.connect(self._start_camera)
        self.stop_button.clicked.connect(self._stop_camera)
        self.snapshot_button.clicked.connect(self._save_snapshot)
        self.analyze_button.clicked.connect(self._analyze_capture)
        self.snapshot_button.setEnabled(False)
        self.analyze_button.setEnabled(False)
        self.analyze_button.setToolTip("Envía la imagen actual a Google Gemini para su análisis.")
        self._frame_timer = QTimer(self)
        self._frame_timer.timeout.connect(self._poll_frame)
        self._frame_timer.setInterval(33)
        if cv2 is None:
            self.start_button.setEnabled(False)
            self.status.setText("OpenCV no está instalado; revisa requirements.txt.")

    def _start_camera(self):
        if not self._stop_camera():
            return
        self.camera_notice = ""
        self.current_frame = None
        self.snapshot_button.setEnabled(False)
        self.analyze_button.setEnabled(False)
        self._detection_summary = "cargando modelos locales…"
        self._inference_fps = 0.0
        self._last_inference_result_at = None
        self._last_frame_id = 0
        self._fps_frames = 0
        self._fps_started = time.perf_counter()
        object_model = self.root / "assets" / "models" / "efficientdet_lite0.tflite"
        hand_model = self.root / "assets" / "models" / "hand_landmarker.task"
        self.inference_worker = _VisionInferenceWorker(object_model, hand_model)
        self.inference_worker.result_ready.connect(self._vision_result)
        self.inference_worker.failed.connect(self._vision_failed)
        self.inference_worker.ready.connect(lambda: setattr(self, "_detection_summary", "buscando objetos y manos"))
        self.inference_worker.start()
        index = int(self.camera_combo.currentData())
        self.worker = _CameraWorker(index, self.inference_worker)
        self.worker.failed.connect(self._camera_error)
        self.worker.finished.connect(self._worker_finished)
        self.worker.start()
        self._frame_timer.start()
        self.status.setText(f"CONECTANDO CON CÁMARA {index}…")

    def _poll_frame(self):
        if not self.worker or not self.worker.isRunning():
            return
        frame, frame_id = self.worker.latest_frame()
        if frame is None or frame_id == self._last_frame_id:
            return
        self._last_frame_id = frame_id
        self.current_frame = frame
        self.preview.set_frame(frame)
        self.snapshot_button.setEnabled(True)
        self.analyze_button.setEnabled(self._analysis_thread is None or not self._analysis_thread.is_alive())
        self._fps_frames += 1
        elapsed = time.perf_counter() - self._fps_started
        if elapsed >= 1.0:
            self._display_fps = self._fps_frames / elapsed
            self._fps_frames = 0
            self._fps_started = time.perf_counter()
            summary = self._detection_summary
            warning = f" · {self.camera_notice}" if self.camera_notice else ""
            self.status.setText(f"VISTA {self._display_fps:.0f} FPS · IA LOCAL {self._inference_fps:.1f} FPS · {summary}{warning}")

    def _vision_result(self, boxes, hands, summary: str):
        now = time.perf_counter()
        if self._last_inference_result_at is not None:
            current_fps = 1.0 / max(0.001, now - self._last_inference_result_at)
            self._inference_fps = current_fps if not self._inference_fps else self._inference_fps * 0.7 + current_fps * 0.3
        self._last_inference_result_at = now
        self.preview.set_detections(boxes, hands)
        self._detection_summary = summary

    def _vision_failed(self, message: str):
        self._detection_summary = "reconocimiento no disponible"
        self.camera_notice = message
        self.status.setText(f"CÁMARA ACTIVA · {message}")

    def _camera_error(self, message: str):
        self.status.setText(message)
        self.preview.clear_frame()

    def _worker_finished(self):
        self.start_button.setEnabled(True)
        if self.worker and not self.worker.isRunning():
            if self._stopping_camera:
                self.worker = None
                self._stopping_camera = False
                self.status.setText("PRIVACIDAD: CÁMARA APAGADA")
            else:
                self._frame_timer.stop()
                self.worker = None
                if self.inference_worker and self.inference_worker.isRunning():
                    self.inference_worker.requestInterruption()
                    self.inference_worker.finished.connect(self._inference_finished)
                self.start_button.setEnabled(cv2 is not None)
            self.snapshot_button.setEnabled(self.current_frame is not None)

    def _inference_finished(self):
        if self.inference_worker and not self.inference_worker.isRunning():
            self.inference_worker = None

    def _stop_camera(self) -> bool:
        self._frame_timer.stop()
        if self.worker and self.worker.isRunning():
            self._stopping_camera = True
            self.worker.requestInterruption()
            if not self.worker.wait(5000):
                self.start_button.setEnabled(False)
                self.status.setText("ESPERANDO A QUE LA CÁMARA CIERRE DE FORMA SEGURA…")
                return False
        self.worker = None
        if self.inference_worker and self.inference_worker.isRunning():
            self.inference_worker.requestInterruption()
            if not self.inference_worker.wait(5000):
                self.start_button.setEnabled(False)
                self.status.setText("ESPERANDO A QUE TERMINE EL ANÁLISIS LOCAL…")
                return False
        self.inference_worker = None
        self._stopping_camera = False
        self.start_button.setEnabled(cv2 is not None)
        self.snapshot_button.setEnabled(self.current_frame is not None)
        self.preview.clear_frame()
        self.status.setText("PRIVACIDAD: CÁMARA APAGADA · MODELOS LOCALES EN EL DISPOSITIVO")
        return True

    def _save_snapshot(self):
        if self.current_frame is None:
            QMessageBox.information(self, "Sin imagen", "Inicia la cámara antes de guardar una captura.")
            return
        output = self.root / "captures" / "vision"
        filename = f"JARVIS_{datetime.now().strftime('%Y%m%d_%H%M%S')}.png"
        output.mkdir(parents=True, exist_ok=True)
        target = output / filename
        if not self.current_frame.save(str(target), "PNG"):
            QMessageBox.warning(self, "Captura", "No se pudo escribir la imagen en la carpeta de capturas.")
            return
        self.status.setText(f"CAPTURA GUARDADA · {target.relative_to(self.root)}")

    def _analyze_capture(self):
        if self.current_frame is None:
            QMessageBox.information(self, "Sin imagen", "Inicia la cámara antes de analizar una captura.")
            return
        key_path = self.root / "config" / "api_keys.json"
        try:
            config = json.loads(key_path.read_text(encoding="utf-8")) if key_path.is_file() else {}
            if not isinstance(config, dict):
                raise ValueError("La configuración debe ser un objeto JSON.")
            api_key = str(config.get("gemini_api_key", "")).strip() or os.getenv("GEMINI_API_KEY", "").strip()
            model = str(config.get("gemini_vision_model", "gemini-3.8-flash")).strip() or "gemini-3.8-flash"
        except (OSError, ValueError, json.JSONDecodeError) as exc:
            QMessageBox.warning(self, "Configuración de Gemini", f"No se pudo leer la configuración local: {exc}")
            return
        if not api_key:
            QMessageBox.information(self, "Falta API key", "Guarda la API key de Gemini desde Centro de Control antes de analizar imágenes.")
            return
        answer = QMessageBox.question(
            self,
            "Enviar captura a Gemini",
            "La captura actual se enviará a Google Gemini para analizarla. ¿Continuar?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        buffer = QBuffer()
        buffer.open(QIODevice.OpenModeFlag.WriteOnly)
        self.current_frame.save(buffer, "PNG")
        image_bytes = bytes(buffer.data())
        buffer.close()
        if not image_bytes:
            QMessageBox.warning(self, "Captura vacía", "No se pudo preparar la imagen para enviarla.")
            return
        self.analyze_button.setEnabled(False)
        self.analysis_output.setPlainText("Enviando la captura a Gemini…")
        self.status.setText("ANÁLISIS GEMINI EN CURSO · CAPTURA ENVIADA")
        self._analysis_thread = threading.Thread(
            target=self._analyze_image,
            args=(api_key, model, image_bytes),
            name="jarvis-gemini-vision",
            daemon=True,
        )
        self._analysis_thread.start()

    def _analyze_image(self, api_key: str, model: str, image_bytes: bytes):
        client = None
        try:
            from google import genai
            from google.genai import types

            client = genai.Client(api_key=api_key)
            image = types.Part.from_bytes(data=image_bytes, mime_type="image/png")
            response = client.models.generate_content(
                model=model,
                contents=[
                    "Describe en español los objetos visibles y el contexto de esta imagen. "
                    "Si ves un circuito, etiqueta o texto, indica lo que puede leerse con cautela.",
                    image,
                ],
            )
            result = str(response.text or "Gemini no devolvió texto para esta captura.")
        except Exception as exc:
            result = f"No se pudo analizar la captura: {str(exc).replace(api_key, '[clave oculta]')}"
        finally:
            close = getattr(client, "close", None)
            if callable(close):
                try:
                    close()
                except Exception:
                    pass
        try:
            self._analysis_signals.finished.emit(result)
        except RuntimeError:
            # The user may have reloaded or closed the module while the request
            # was still running; discard the late response if its Qt object is gone.
            pass

    def _analysis_finished(self, result: str):
        self.analysis_output.setPlainText(result)
        self.status.setText("ANÁLISIS TERMINADO · CÁMARA BAJO CONTROL MANUAL")
        self.analyze_button.setEnabled(self.current_frame is not None)

    def hideEvent(self, event):  # noqa: N802
        self._stop_camera()
        super().hideEvent(event)

    def closeEvent(self, event):  # noqa: N802
        if not self._stop_camera() and self.worker:
            self.worker.wait()
        super().closeEvent(event)


class Plugin(BaseJarvisModule):
    @property
    def module_id(self):
        return "mod_04_vision_hud"

    @property
    def display_name(self):
        return "VISIÓN"

    async def on_load(self):
        self._widget = _VisionHud(Path(self.ctx.config["base_dir"]))

    async def on_unload(self):
        if getattr(self, "_widget", None):
            if not self._widget._stop_camera() and self._widget.worker:
                self._widget.worker.wait()

    def get_ui_widget(self):
        return self._widget
