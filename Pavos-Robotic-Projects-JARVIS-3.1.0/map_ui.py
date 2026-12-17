from __future__ import annotations

import json
import math
import time
from pathlib import Path
from typing import Any

import cv2
import numpy as np
from PyQt6.QtCore import QEasingCurve, QPropertyAnimation, QPointF, QRectF, Qt, QTimer, QUrl, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QImage, QPainter, QPainterPath, QPen, QRadialGradient
try:
    from PyQt6.QtWebEngineCore import QWebEnginePage, QWebEngineSettings
    from PyQt6.QtWebEngineWidgets import QWebEngineView

    WEBENGINE_AVAILABLE = True
except Exception:  # pragma: no cover - optional at runtime; local globe remains available
    QWebEnginePage = object  # type: ignore[assignment]
    QWebEngineSettings = None  # type: ignore[assignment]
    QWebEngineView = None  # type: ignore[assignment]
    WEBENGINE_AVAILABLE = False


from PyQt6.QtWidgets import (
    QAbstractItemView,
    QFrame,
    QGraphicsOpacityEffect,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

CYAN = "#00eaff"
ICE = "#d7f8ff"
GREEN = "#39ff88"
BLUE = "#4aa8ff"
RED = "#ff315f"
VOID = "#020a12"
PANEL = "#071523"
LINE = "#1d5d87"
TEXT_DIM = "#6da8bb"


def _button_style(color: str = CYAN, bg: str = "#04131f") -> str:
    return f"""
        QPushButton {{
            color: {color};
            background: {bg};
            border: 1px solid {color};
            border-radius: 12px;
            padding: 7px 10px;
        }}
        QPushButton:hover {{
            background: #0a2a3d;
            color: #ffffff;
            border: 1px solid #ffffff;
        }}
        QPushButton:pressed {{ background: {color}; color: #020a12; }}
    """


class HolographicGlobeView(QWidget):
    """Offline orthographic Earth renderer; independent of WebEngine and WebGL."""

    map_ready = pyqtSignal()
    map_clicked = pyqtSignal(float, float, float)
    event_received = pyqtSignal(str, object)

    def __init__(self, countries_path: Path, parent=None):
        super().__init__(parent)
        self._center_lat, self._center_lon = 23.6345, -102.5528
        self._target_lat, self._target_lon = self._center_lat, self._center_lon
        self._zoom = 1.0
        self._target_zoom = 1.0
        self._orbit = False
        self._boundary_style = False
        self._markers: list[dict[str, Any]] = []
        self._last_image: QImage | None = None
        self._projection_cache: dict[int, tuple[np.ndarray, ...]] = {}
        self._last_tick_at = time.perf_counter()
        self._image_dirty = True
        self._drag_origin = None
        self._drag_moved = False
        self._map_error = None
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setMinimumSize(420, 360)
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        self._textures = self._build_textures(
            Path(countries_path), Path(countries_path).with_name("earth_blue_marble_2004.jpg")
        )
        self._stars = [((i * 173 + 47) % 997 / 997, (i * 317 + 91) % 991 / 991) for i in range(145)]
        self._render_texture()
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self._timer.start(10)
        QTimer.singleShot(0, self._announce_ready)

    def _announce_ready(self):
        self.map_ready.emit()
        if self._map_error:
            self.event_received.emit("render_error", {"message": self._map_error})

    def _build_textures(self, countries_path: Path, earth_path: Path) -> tuple[np.ndarray, np.ndarray]:
        """Load a photographic equirectangular Earth and optional boundary overlay."""
        fallback_width, fallback_height = 2880, 1440
        ocean = (24, 10, 2)  # OpenCV BGR
        satellite = cv2.imread(str(earth_path), cv2.IMREAD_COLOR) if earth_path.is_file() else None
        satellite_loaded = satellite is not None and satellite.shape[1] >= satellite.shape[0] * 1.9
        if satellite_loaded:
            base = satellite
        else:
            base = np.full((fallback_height, fallback_width, 3), ocean, dtype=np.uint8)
            self._map_error = "No se pudo cargar la textura satelital local; usaré el globo vectorial."

        outlined = base.copy()
        try:
            features = json.loads(countries_path.read_text(encoding="utf-8")).get("features", [])
        except Exception as exc:
            self._map_error = f"No se pudo leer el mapa local: {exc}"
            features = []

        width, height = base.shape[1], base.shape[0]
        for feature in features:
            geometry = feature.get("geometry") or {}
            coords = geometry.get("coordinates") or []
            polygons = coords if geometry.get("type") == "MultiPolygon" else [coords] if geometry.get("type") == "Polygon" else []
            for polygon in polygons:
                rings = []
                for ring in polygon:
                    points = [
                        (round((float(lon) + 180) / 360 * (width - 1)),
                         round((90 - float(lat)) / 180 * (height - 1)))
                        for lon, lat, *_ in ring
                    ]
                    if len(points) >= 3:
                        rings.append(np.asarray(points, dtype=np.int32))
                if not rings:
                    continue
                if not satellite_loaded:
                    cv2.fillPoly(base, [rings[0]], (62, 72, 18), lineType=cv2.LINE_AA)
                    cv2.fillPoly(outlined, [rings[0]], (62, 72, 18), lineType=cv2.LINE_AA)
                    for hole in rings[1:]:
                        cv2.fillPoly(base, [hole], ocean, lineType=cv2.LINE_AA)
                        cv2.fillPoly(outlined, [hole], ocean, lineType=cv2.LINE_AA)
                # Split at the date line so boundaries never streak across the map.
                for points in rings:
                    for index, first in enumerate(points):
                        second = points[(index + 1) % len(points)]
                        if abs(int(first[0]) - int(second[0])) <= width // 2:
                            cv2.line(outlined, tuple(first), tuple(second), (55, 145, 112), 1, lineType=cv2.LINE_AA)

        if not features:
            self._map_error = self._map_error or "Falta el archivo de países Natural Earth."
        return base, outlined

    def _tick(self):
        now = time.perf_counter()
        dt = max(0.001, min(0.1, now - self._last_tick_at))
        self._last_tick_at = now
        easing = 1.0 - math.exp(-6.7 * dt)
        changed = False
        moving = self._orbit
        if self._orbit:
            self._target_lon = (self._target_lon + 6.6 * dt) % 360
            changed = True
        dlat = self._target_lat - self._center_lat
        dlon = (self._target_lon - self._center_lon + 180) % 360 - 180
        if abs(dlat) > 0.015 or abs(dlon) > 0.015:
            self._center_lat += dlat * easing
            self._center_lon = (self._center_lon + dlon * easing + 180) % 360 - 180
            self._image_dirty = True
            moving = True
            changed = True
        elif dlat or dlon:
            self._center_lat, self._center_lon = self._target_lat, self._target_lon
            self._image_dirty = True
            changed = True
        zoom_delta = self._target_zoom - self._zoom
        if abs(zoom_delta) > 0.002:
            self._zoom += zoom_delta * easing
            self._image_dirty = True
            moving = True
            changed = True
        elif zoom_delta:
            self._zoom = self._target_zoom
            self._image_dirty = True
            changed = True
        if self._image_dirty:
            self._render_texture(preview=moving)
            changed = True
        if changed:
            self.update()

    def _globe_geometry(self) -> tuple[float, float, float]:
        radius = max(90.0, min(self.width() * 0.37, self.height() * 0.45) * self._zoom)
        return self.width() * 0.5, self.height() * 0.46, radius

    def _render_texture(self, preview: bool = False):
        if not self._textures:
            return
        _cx, _cy, radius = self._globe_geometry()
        size = max(256, min(1800, int(radius * 2)))
        if preview:
            size = min(size, 360)  # Keep drag, orbit, and fly-to animations responsive.
        grid = self._projection_cache.get(size)
        if grid is None:
            axis = np.linspace(-1, 1, size, dtype=np.float32)
            u, v = np.meshgrid(axis, -axis)
            rho = np.sqrt(u * u + v * v)
            c = np.arcsin(np.clip(rho, 0, 1))
            sin_c, cos_c = np.sin(c), np.cos(c)
            safe_rho = np.where(rho < 1e-8, 1, rho)
            front = np.sqrt(np.clip(1.0 - rho * rho, 0.0, 1.0))
            grid = (u, v, rho, sin_c, cos_c, safe_rho, front)
            self._projection_cache[size] = grid
        u, v, rho, sin_c, cos_c, safe_rho, front = grid
        lat0, lon0 = math.radians(self._center_lat), math.radians(self._center_lon)
        lat = np.arcsin(np.clip(cos_c * math.sin(lat0) + v * sin_c * math.cos(lat0) / safe_rho, -1, 1))
        lon = lon0 + np.arctan2(u * sin_c, safe_rho * math.cos(lat0) * cos_c - v * math.sin(lat0) * sin_c)
        lat[rho < 1e-8], lon[rho < 1e-8] = lat0, lon0
        texture = self._textures[1 if self._boundary_style else 0]
        wrapped_lon = np.mod(lon + math.pi, 2 * math.pi)
        map_x = (wrapped_lon / (2 * math.pi) * (texture.shape[1] - 1)).astype(np.float32)
        map_y = ((math.pi / 2 - lat) / math.pi * (texture.shape[0] - 1)).astype(np.float32)
        globe = cv2.remap(texture, map_x, map_y, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
        # Directional light and ambient fill give the textured disk real spherical depth.
        illumination = np.clip(-u * 0.34 + v * 0.38 + front * 0.86, 0.0, 1.0)
        shade = (0.72 + 0.28 * illumination)[..., None]
        globe = np.clip(globe.astype(np.float32) * shade, 0, 255).astype(np.uint8)
        globe[rho > 1] = (15, 8, 2)
        rgb = cv2.cvtColor(globe, cv2.COLOR_BGR2RGB)
        self._last_image = QImage(rgb.data, size, size, size * 3, QImage.Format.Format_RGB888).copy()
        self._image_dirty = False

    def _project(self, lat_deg: float, lon_deg: float) -> tuple[QPointF, bool]:
        cx, cy, radius = self._globe_geometry()
        lat, lon = math.radians(lat_deg), math.radians(lon_deg)
        lat0, lon0 = math.radians(self._center_lat), math.radians(self._center_lon)
        dlon = lon - lon0
        cos_c = math.sin(lat0) * math.sin(lat) + math.cos(lat0) * math.cos(lat) * math.cos(dlon)
        x = math.cos(lat) * math.sin(dlon)
        y = math.cos(lat0) * math.sin(lat) - math.sin(lat0) * math.cos(lat) * math.cos(dlon)
        return QPointF(cx + radius * x, cy - radius * y), cos_c >= 0

    def _unproject(self, px: float, py: float) -> tuple[float, float] | None:
        cx, cy, radius = self._globe_geometry()
        u, v = (px - cx) / radius, (cy - py) / radius
        rho = math.hypot(u, v)
        if rho > 1:
            return None
        if rho < 1e-8:
            return self._center_lat, self._center_lon
        c, lat0, lon0 = math.asin(rho), math.radians(self._center_lat), math.radians(self._center_lon)
        lat = math.asin(math.cos(c) * math.sin(lat0) + v * math.sin(c) * math.cos(lat0) / rho)
        lon = lon0 + math.atan2(u * math.sin(c), rho * math.cos(lat0) * math.cos(c) - v * math.sin(lat0) * math.sin(c))
        return math.degrees(lat), (math.degrees(lon) + 180) % 360 - 180

    def paintEvent(self, event):  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.fillRect(self.rect(), QColor(2, 8, 15))
        for x, y in self._stars:
            painter.setPen(QPen(QColor(86, 184, 211, 115), 1))
            painter.drawPoint(int(x * self.width()), int(y * self.height()))
        cx, cy, radius = self._globe_geometry()
        glow = QRadialGradient(QPointF(cx, cy), radius * 1.17)
        glow.setColorAt(0.78, QColor(0, 230, 255, 5))
        glow.setColorAt(0.95, QColor(0, 225, 255, 32))
        glow.setColorAt(1, QColor(0, 225, 255, 0))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(glow)
        painter.drawEllipse(QPointF(cx, cy), radius * 1.17, radius * 1.17)
        painter.save()
        clip = QPainterPath()
        clip.addEllipse(QPointF(cx, cy), radius - 1, radius - 1)
        painter.setClipPath(clip)
        if self._last_image is not None:
            painter.drawImage(QRectF(cx-radius, cy-radius, radius*2, radius*2), self._last_image)
        self._draw_graticule(painter)
        self._draw_markers(painter)
        painter.restore()
        painter.setPen(QPen(QColor(0, 234, 255, 205), 1.4))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawEllipse(QPointF(cx, cy), radius, radius)
        painter.setPen(QPen(QColor(0, 234, 255, 55), 1))
        painter.drawLine(0, int(cy + radius + 45), self.width(), int(cy + radius + 45))
        painter.setFont(QFont("Courier New", 9, QFont.Weight.Bold))
        painter.setPen(QColor(57, 255, 136))
        painter.drawText(20, self.height() - 24, f"BLUE MARBLE LOCAL · {self._center_lat:+.2f}°, {self._center_lon:+.2f}°")
        painter.setPen(QColor(109, 168, 187))
        painter.drawText(self.width() - 250, self.height() - 24, "ARRASTRA PARA ROTAR · RUEDA PARA ZOOM")
        painter.end()

    def _draw_graticule(self, painter: QPainter):
        painter.setPen(QPen(QColor(0, 234, 255, 52), 1, Qt.PenStyle.DotLine))
        for lat in range(-60, 61, 30):
            self._draw_projected_line(painter, ((lat, lon) for lon in range(-180, 181, 3)))
        for lon in range(-180, 180, 30):
            self._draw_projected_line(painter, ((lat, lon) for lat in range(-90, 91, 3)))

    def _draw_projected_line(self, painter: QPainter, coords):
        path, drawing = QPainterPath(), False
        for lat, lon in coords:
            point, visible = self._project(lat, lon)
            if visible:
                if not drawing:
                    path.moveTo(point)
                    drawing = True
                else:
                    path.lineTo(point)
            else:
                drawing = False
        painter.drawPath(path)

    def _draw_markers(self, painter: QPainter):
        for marker in self._markers:
            point, visible = self._project(marker["lat"], marker["lon"])
            if visible:
                if marker.get("target"):
                    glow = QRadialGradient(point, 20)
                    glow.setColorAt(0.0, QColor(0, 234, 255, 105))
                    glow.setColorAt(0.45, QColor(0, 234, 255, 35))
                    glow.setColorAt(1.0, QColor(0, 234, 255, 0))
                    painter.setPen(Qt.PenStyle.NoPen)
                    painter.setBrush(glow)
                    painter.drawEllipse(point, 20, 20)
                    painter.setPen(QPen(QColor(57, 255, 136, 210), 1, Qt.PenStyle.DashLine))
                    painter.setBrush(Qt.BrushStyle.NoBrush)
                    painter.drawEllipse(point, 12, 12)
                painter.setPen(QPen(QColor(57, 255, 136), 1.5))
                painter.setBrush(QColor(0, 234, 255))
                painter.drawEllipse(point, 6 if marker.get("target") else 5, 6 if marker.get("target") else 5)
                painter.setFont(QFont("Courier New", 9, QFont.Weight.Bold))
                painter.setPen(QColor(215, 248, 255))
                painter.drawText(QPointF(point.x() + 9, point.y() - 8), marker["label"][:30])

    def mousePressEvent(self, event):  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_origin = event.position()
            self._drag_moved = False
            self.setCursor(Qt.CursorShape.ClosedHandCursor)

    def mouseMoveEvent(self, event):  # noqa: N802
        if self._drag_origin is not None and event.buttons() & Qt.MouseButton.LeftButton:
            delta = event.position() - self._drag_origin
            if abs(delta.x()) + abs(delta.y()) > 1:
                self._drag_moved = True
                _cx, _cy, radius = self._globe_geometry()
                self._target_lon = (self._target_lon - delta.x() / max(radius, 1) * 57.3) % 360
                self._target_lat = max(-89.5, min(89.5, self._target_lat + delta.y() / max(radius, 1) * 57.3))
                self._drag_origin = event.position()

    def mouseReleaseEvent(self, event):  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and self._drag_origin is not None:
            if not self._drag_moved:
                result = self._unproject(event.position().x(), event.position().y())
                if result:
                    self.map_clicked.emit(result[0], result[1], max(0.0, 500000.0 / self._zoom))
            self._drag_origin = None
            self.setCursor(Qt.CursorShape.OpenHandCursor)

    def wheelEvent(self, event):  # noqa: N802
        steps = event.angleDelta().y() / 120.0
        if steps:
            self._target_zoom = max(0.68, min(4.5, self._target_zoom * (1.13 ** steps)))
            self._image_dirty = True
            event.accept()

    def resizeEvent(self, event):  # noqa: N802
        self._image_dirty = True
        super().resizeEvent(event)

    @staticmethod
    def _zoom_for_height(height: float) -> float:
        # Convert the adapter's camera altitude (meters) to a useful globe scale.
        altitude = max(4_000.0, float(height))
        scale = max(1.0, 11_500_000.0 / altitude) ** 0.045
        return max(0.82, min(1.25, scale))

    def fly_to(self, lat: float, lon: float, height: float = 120000.0, label: str = ""):
        self._target_lat = max(-89.5, min(89.5, float(lat)))
        self._target_lon = (float(lon) + 180.0) % 360.0 - 180.0
        self._target_zoom = self._zoom_for_height(height)
        self._image_dirty = True
        self.set_target_marker(lat, lon, label or "OBJETIVO")

    def global_view(self):
        self._target_lat, self._target_lon, self._target_zoom = 23.6345, -102.5528, 1.0
        self._image_dirty = True

    def set_target_marker(self, lat: float, lon: float, label: str = "OBJETIVO"):
        self._markers = [marker for marker in self._markers if not marker.get("target")]
        self._markers.append({
            "lat": float(lat), "lon": float(lon), "label": str(label or "OBJETIVO"), "target": True,
        })
        self.update()

    def add_marker(self, lat: float, lon: float, label: str = "PUNTO", focus: bool = False):
        self._markers.append({"lat": float(lat), "lon": float(lon), "label": str(label or "PUNTO")})
        if focus:
            self.fly_to(lat, lon, label=label)
        self.update()

    def clear_markers(self):
        self._markers.clear()
        self.update()

    def set_orbit(self, enabled: bool):
        self._orbit = bool(enabled)

    def set_street_style(self, enabled: bool):
        self._boundary_style = bool(enabled)
        self._image_dirty = True


if WEBENGINE_AVAILABLE:
    class _MapPage(QWebEnginePage):
        event_received = pyqtSignal(str, object)

        def javaScriptConsoleMessage(self, level, message, line_number, source_id):  # noqa: N802
            prefix = "PRP_MAP_EVENT:"
            if str(message).startswith(prefix):
                try:
                    payload = json.loads(str(message)[len(prefix):])
                    self.event_received.emit(str(payload.get("type", "event")), payload.get("payload", {}))
                    return
                except Exception:
                    pass
            super().javaScriptConsoleMessage(level, message, line_number, source_id)


class CesiumMapView(QWidget):
    """Cesium 3D globe with tiled imagery and a local offline fallback."""

    map_ready = pyqtSignal()
    map_clicked = pyqtSignal(float, float, float)
    event_received = pyqtSignal(str, object)

    def __init__(self, html_path: Path, parent=None):
        super().__init__(parent)
        self._html_path = Path(html_path)
        self._ready = False
        self._pending: list[str] = []
        self._view = None
        self._native_view: HolographicGlobeView | None = None
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self._layout = layout

        if not WEBENGINE_AVAILABLE:
            self._activate_native_fallback("Falta PyQt6-WebEngine; usando globo local.")
            return
        if not self._html_path.is_file():
            self._activate_native_fallback("Falta el visor Cesium local; usando globo local.")
            return

        self._view = QWebEngineView(self)
        page = _MapPage(self._view)
        settings = page.settings()
        settings.setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessRemoteUrls, True)
        settings.setAttribute(QWebEngineSettings.WebAttribute.JavascriptEnabled, True)
        settings.setAttribute(QWebEngineSettings.WebAttribute.LocalStorageEnabled, True)
        settings.setAttribute(QWebEngineSettings.WebAttribute.WebGLEnabled, True)
        page.event_received.connect(self._on_event)
        self._view.setPage(page)
        try:
            profile = page.profile()
            default_ua = profile.httpUserAgent()
            if "PRP-JARVIS" not in default_ua:
                profile.setHttpUserAgent(default_ua + " PRP-JARVIS/3.6.2")
        except Exception:
            pass
        self._view.loadFinished.connect(self._on_loaded)
        self._view.setUrl(QUrl.fromLocalFile(str(self._html_path.resolve())))
        layout.addWidget(self._view)

    def _activate_native_fallback(self, message: str):
        if self._native_view is not None:
            return
        if self._view is not None:
            self._view.hide()
        countries = self._html_path.with_name("ne_110m_admin_0_countries.geojson")
        self._native_view = HolographicGlobeView(countries, self)
        self._native_view.map_ready.connect(self.map_ready.emit)
        self._native_view.map_clicked.connect(self.map_clicked.emit)
        self._native_view.event_received.connect(self.event_received.emit)
        self._layout.addWidget(self._native_view)
        self.event_received.emit("offline_fallback", {"message": message})

    def _on_loaded(self, ok: bool):
        if not ok:
            message = "Qt WebEngine no pudo cargar el visor local de Cesium."
            self.event_received.emit("page_load_error", {"message": message})
            QTimer.singleShot(0, lambda: self._activate_native_fallback(message))
            return
        self._ready = True
        for script in self._pending:
            self._view.page().runJavaScript(script)
        self._pending.clear()

    def _on_event(self, event_type: str, payload: object):
        data = payload if isinstance(payload, dict) else {}
        if event_type == "ready":
            self.map_ready.emit()
        if event_type == "clicked":
            try:
                self.map_clicked.emit(float(data["lat"]), float(data["lon"]), float(data.get("height", 0)))
            except (KeyError, TypeError, ValueError):
                pass
        self.event_received.emit(event_type, payload)
        if event_type == "load_error":
            message = str(data.get("message") or "Cesium no pudo cargar. Usando el globo local.")
            QTimer.singleShot(0, lambda: self._activate_native_fallback(message))

    @staticmethod
    def _js_string(value: Any) -> str:
        return json.dumps(str(value or ""), ensure_ascii=False)

    def _run(self, script: str):
        if self._native_view is not None or self._view is None:
            return
        if self._ready:
            self._view.page().runJavaScript(script)
        else:
            self._pending.append(script)

    def fly_to(self, lat: float, lon: float, height: float = 120000.0, label: str = ""):
        if self._native_view is not None:
            self._native_view.fly_to(lat, lon, height, label)
            return
        self._run(
            f"window.prpMap && window.prpMap.flyTo({float(lat)}, {float(lon)}, "
            f"{float(height)}, {self._js_string(label)});"
        )

    def global_view(self):
        if self._native_view is not None:
            self._native_view.global_view()
            return
        self._run("window.prpMap && window.prpMap.globalView();")

    def add_marker(self, lat: float, lon: float, label: str = "PUNTO", focus: bool = False):
        if self._native_view is not None:
            self._native_view.add_marker(lat, lon, label, focus)
            return
        self._run(
            f"window.prpMap && window.prpMap.addMarker({float(lat)}, {float(lon)}, "
            f"{self._js_string(label)}, {str(bool(focus)).lower()});"
        )

    def clear_markers(self):
        if self._native_view is not None:
            self._native_view.clear_markers()
            return
        self._run("window.prpMap && window.prpMap.clearMarkers();")

    def set_orbit(self, enabled: bool):
        if self._native_view is not None:
            self._native_view.set_orbit(enabled)
            return
        self._run(f"window.prpMap && window.prpMap.setOrbit({str(bool(enabled)).lower()});")

    def set_street_style(self, enabled: bool):
        if self._native_view is not None:
            self._native_view.set_street_style(enabled)
            return
        self._run(f"window.prpMap && window.prpMap.setStreetStyle({str(bool(enabled)).lower()});")


class HolographicMapWidget(QWidget):
    search_requested = pyqtSignal(str)
    home_requested = pyqtSignal()
    set_home_requested = pyqtSignal(float, float, str)
    save_requested = pyqtSignal(float, float, str)
    core_requested = pyqtSignal()
    reverse_requested = pyqtSignal(float, float)

    def __init__(self, base_dir: Path, parent=None):
        super().__init__(parent)
        self.base_dir = Path(base_dir)
        self._selected: dict[str, Any] | None = None
        self._orbit = False
        self._street = False
        self._results: list[dict[str, Any]] = []

        self.setStyleSheet(f"background:{VOID};")
        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(10)

        # Build the renderer first because the control panel connects directly
        # to its navigation methods.
        self.map_view = CesiumMapView(self.base_dir / "assets" / "map" / "cesium_prp.html")
        root.addWidget(self._build_control_panel(), 0)

        map_frame = QFrame()
        map_frame.setStyleSheet(f"background:{VOID}; border:1px solid {CYAN}; border-radius:20px;")
        ml = QVBoxLayout(map_frame)
        ml.setContentsMargins(3, 3, 3, 3)
        self.map_view.map_clicked.connect(self._on_map_clicked)
        self.map_view.map_ready.connect(lambda: self.set_status("GLOBO 3D LISTO · ARRASTRA Y ACÉRCATE", GREEN))
        self.map_view.event_received.connect(self._on_map_event)
        ml.addWidget(self.map_view)
        root.addWidget(map_frame, 1)

        self._pulse = 0.0
        self._pulse_timer = QTimer(self)
        self._pulse_timer.timeout.connect(self._animate_status)
        self._pulse_timer.start(45)

    def _build_control_panel(self) -> QWidget:
        panel = QFrame()
        panel.setFixedWidth(315)
        panel.setStyleSheet(f"background:{PANEL}; border:1px solid {LINE}; border-radius:20px;")
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(10)

        title = QLabel("PRP // HOLOGRAPHIC\nNAVIGATION SYSTEM")
        title.setFont(QFont("Courier New", 13, QFont.Weight.Bold))
        title.setStyleSheet(f"color:{CYAN}; border:none;")
        layout.addWidget(title)

        self._status = QLabel("INICIALIZANDO GLOBO...")
        self._status.setFont(QFont("Courier New", 8, QFont.Weight.Bold))
        self._status.setStyleSheet(f"color:{GREEN}; border:none;")
        layout.addWidget(self._status)

        self._search = QLineEdit()
        self._search.setPlaceholderText("Lugar, monumento o coordenadas...")
        self._search.setFixedHeight(40)
        self._search.setStyleSheet(f"""
            QLineEdit {{ background:#030c16; color:{ICE}; border:1px solid {LINE};
                border-radius:13px; padding:8px 11px; }}
            QLineEdit:focus {{ border:1px solid {GREEN}; }}
        """)
        self._search.returnPressed.connect(self._emit_search)
        layout.addWidget(self._search)

        search_button = QPushButton("BUSCAR Y NAVEGAR")
        search_button.setStyleSheet(_button_style(GREEN, "#062016"))
        search_button.clicked.connect(self._emit_search)
        layout.addWidget(search_button)

        row = QHBoxLayout()
        global_btn = QPushButton("GLOBAL")
        global_btn.setStyleSheet(_button_style(CYAN))
        global_btn.clicked.connect(self.map_view.global_view)
        home_btn = QPushButton("CASA")
        home_btn.setStyleSheet(_button_style(ICE))
        home_btn.clicked.connect(self.home_requested.emit)
        row.addWidget(global_btn); row.addWidget(home_btn)
        layout.addLayout(row)

        row2 = QHBoxLayout()
        self._orbit_btn = QPushButton("ÓRBITA: OFF")
        self._orbit_btn.setStyleSheet(_button_style(BLUE))
        self._orbit_btn.clicked.connect(self._toggle_orbit)
        self._style_btn = QPushButton("VISTA: SATÉLITE")
        self._style_btn.setStyleSheet(_button_style(CYAN))
        self._style_btn.clicked.connect(self._toggle_style)
        row2.addWidget(self._orbit_btn); row2.addWidget(self._style_btn)
        layout.addLayout(row2)

        section = QLabel("RESULTADOS DE BÚSQUEDA")
        section.setFont(QFont("Courier New", 8, QFont.Weight.Bold))
        section.setStyleSheet(f"color:{TEXT_DIM}; border:none; margin-top:6px;")
        layout.addWidget(section)

        self._results_list = QListWidget()
        self._results_list.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self._results_list.setStyleSheet(f"""
            QListWidget {{ background:#030c16; color:{ICE}; border:1px solid {LINE}; border-radius:14px; padding:5px; }}
            QListWidget::item {{ padding:8px; border-bottom:1px solid #0c2940; }}
            QListWidget::item:selected {{ background:#0b3442; color:{GREEN}; }}
            QListWidget::item:hover {{ background:#082437; }}
        """)
        self._results_list.itemClicked.connect(self._select_result)
        layout.addWidget(self._results_list, 1)

        self._coords = QLabel("PUNTO SELECCIONADO\nLAT --\nLON --")
        self._coords.setFont(QFont("Courier New", 8, QFont.Weight.Bold))
        self._coords.setStyleSheet(f"color:{ICE}; background:#030c16; border:1px solid {LINE}; border-radius:12px; padding:9px;")
        layout.addWidget(self._coords)

        action_row = QHBoxLayout()
        save_btn = QPushButton("GUARDAR")
        save_btn.setStyleSheet(_button_style(GREEN))
        save_btn.clicked.connect(self._save_selected)
        set_home_btn = QPushButton("FIJAR CASA")
        set_home_btn.setStyleSheet(_button_style(ICE))
        set_home_btn.clicked.connect(self._set_home)
        action_row.addWidget(save_btn); action_row.addWidget(set_home_btn)
        layout.addLayout(action_row)

        clear_btn = QPushButton("LIMPIAR MARCADORES")
        clear_btn.setStyleSheet(_button_style(RED, "#180710"))
        clear_btn.clicked.connect(self.map_view.clear_markers)
        layout.addWidget(clear_btn)

        core_btn = QPushButton("◀ VOLVER AL NÚCLEO")
        core_btn.setStyleSheet(_button_style(CYAN))
        core_btn.clicked.connect(self.core_requested.emit)
        layout.addWidget(core_btn)
        return panel


    def _on_map_event(self, event_type: str, payload: object):
        data = payload if isinstance(payload, dict) else {}
        if event_type in ("load_error", "page_load_error", "render_error"):
            message = str(data.get("message") or "FALLO AL CARGAR EL MAPA")
            self.set_status(f"ERROR HOLOMAP · {message[:48]}", RED)
        elif event_type == "offline_fallback":
            self.set_status("GLOBO LOCAL ACTIVO · ZOOM DE DETALLE NO DISPONIBLE", BLUE)
        elif event_type == "basemap_changed":
            provider = str(data.get("provider") or "")
            if provider == "arcgis-world-imagery":
                self.set_status("IMAGEN SATELITAL ONLINE · ACERCAMIENTO ACTIVO", GREEN)
            elif provider == "arcgis-world-street-map":
                self.set_status("MAPA DE CALLES ONLINE", GREEN)
            elif provider == "natural-earth":
                self.set_status("MAPA GLOBAL DE RESPALDO · IMAGEN SATELITAL NO DISPONIBLE", BLUE)
        elif event_type == "basemap_error":
            self.set_status("NO SE PUDO CARGAR LA CAPA · MAPA GLOBAL DE RESPALDO", RED)
        elif event_type == "basemap_zoom":
            self.set_status("CÁMARA 3D EN MOVIMIENTO", GREEN)

    def _emit_search(self):
        query = self._search.text().strip()
        if query:
            self.set_status("BUSCANDO COORDENADAS...", GREEN)
            self.search_requested.emit(query)

    def _toggle_orbit(self):
        self._orbit = not self._orbit
        self.map_view.set_orbit(self._orbit)
        self._orbit_btn.setText(f"ÓRBITA: {'ON' if self._orbit else 'OFF'}")

    def _toggle_style(self):
        self._street = not self._street
        self.map_view.set_street_style(self._street)
        self._style_btn.setText(f"VISTA: {'CALLES' if self._street else 'SATÉLITE'}")

    def _on_map_clicked(self, lat: float, lon: float, height: float):
        self._selected = {"lat": lat, "lon": lon, "height": height, "name": "Punto seleccionado"}
        self._coords.setText(f"PUNTO SELECCIONADO\nLAT {lat:.6f}\nLON {lon:.6f}")
        self.map_view.add_marker(lat, lon, "PUNTO", False)
        self.reverse_requested.emit(lat, lon)

    def _select_result(self, item: QListWidgetItem):
        index = item.data(Qt.ItemDataRole.UserRole)
        if index is None:
            return
        try:
            result = self._results[int(index)]
            self._selected = dict(result)
            self._coords.setText(
                f"OBJETIVO SELECCIONADO\nLAT {float(result['lat']):.6f}\nLON {float(result['lon']):.6f}"
            )
            self.map_view.fly_to(
                float(result["lat"]), float(result["lon"]), float(result.get("height", 90000)), str(result.get("name", ""))
            )
        except Exception:
            pass

    def _save_selected(self):
        if not self._selected:
            QMessageBox.information(self, "PRP HOLOMAP", "Selecciona un punto o resultado primero.")
            return
        default = str(self._selected.get("name") or "Ubicación")
        name, ok = QInputDialog.getText(self, "Guardar ubicación", "Nombre:", text=default)
        if ok and name.strip():
            self.save_requested.emit(float(self._selected["lat"]), float(self._selected["lon"]), name.strip())

    def _set_home(self):
        if not self._selected:
            QMessageBox.information(self, "PRP HOLOMAP", "Selecciona un punto o resultado primero.")
            return
        default = str(self._selected.get("name") or "Casa")
        name, ok = QInputDialog.getText(self, "Fijar ubicación principal", "Nombre:", text=default)
        if ok and name.strip():
            self.set_home_requested.emit(float(self._selected["lat"]), float(self._selected["lon"]), name.strip())

    def _animate_status(self):
        self._pulse += 0.08
        alpha = int(155 + 80 * (0.5 + 0.5 * math.sin(self._pulse)))
        color = self._status.property("prp_color") or GREEN
        q = QColor(str(color)); q.setAlpha(alpha)
        self._status.setStyleSheet(f"color:rgba({q.red()},{q.green()},{q.blue()},{q.alpha()}); border:none;")

    def set_status(self, text: str, color: str = GREEN):
        self._status.setText(str(text).upper())
        self._status.setProperty("prp_color", color)

    def set_results(self, results: list[dict[str, Any]], query: str = ""):
        self._results = [dict(item) for item in results]
        self._results_list.clear()
        for index, result in enumerate(self._results):
            name = str(result.get("name") or result.get("display_name") or "Resultado")
            type_name = str(result.get("type") or result.get("category") or "lugar").upper()
            item = QListWidgetItem(f"{name}\n{type_name} · {float(result['lat']):.4f}, {float(result['lon']):.4f}")
            item.setData(Qt.ItemDataRole.UserRole, index)
            self._results_list.addItem(item)
        if self._results:
            first = self._results[0]
            self._selected = dict(first)
            self.map_view.fly_to(float(first["lat"]), float(first["lon"]), float(first.get("height", 90000)), str(first.get("name", query)))
            self.set_status(f"OBJETIVO LOCALIZADO · {len(self._results)} RESULTADOS", GREEN)
        else:
            self.set_status("SIN COINCIDENCIAS", RED)

    def fly_to(self, lat: float, lon: float, height: float, label: str = ""):
        self._selected = {"lat": lat, "lon": lon, "height": height, "name": label or "Objetivo"}
        self.map_view.fly_to(lat, lon, height, label)
        self._coords.setText(f"OBJETIVO ACTIVO\nLAT {lat:.6f}\nLON {lon:.6f}")
        self.set_status("NAVEGANDO", GREEN)

    def add_marker(self, lat: float, lon: float, label: str = "PUNTO"):
        self.map_view.add_marker(lat, lon, label, False)

    def clear_markers(self):
        self.map_view.clear_markers()

    def fade_in(self):
        effect = QGraphicsOpacityEffect(self)
        self.setGraphicsEffect(effect)
        animation = QPropertyAnimation(effect, b"opacity", self)
        animation.setDuration(260)
        animation.setStartValue(0.0)
        animation.setEndValue(1.0)
        animation.setEasingCurve(QEasingCurve.Type.OutCubic)
        animation.finished.connect(lambda: self.setGraphicsEffect(None))
        self._fade_animation = animation
        animation.start()
