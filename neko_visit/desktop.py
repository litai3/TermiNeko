"""Linux X11 desktop companion for remote cat visits."""

from __future__ import annotations

import ast
import asyncio
import base64
import fcntl
import io
import math
import os
import subprocess
import sys
import threading
import time
from concurrent.futures import Future, ThreadPoolExecutor
from pathlib import Path
from urllib.parse import unquote, urlparse

import mss
from PIL import Image
from PySide6.QtCore import QObject, QSettings, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from neko_api import core
from neko_api.store import default_path
from neko_terminal.animation import act, read_pane, state

from .cat_image import cat_sprite
from .client import VisitConnection
from .crypto import Invitation, parse_invitation
from .ipc import InviteReceiver, send_to_running
from .preview import PreviewReceipt, VisitPreview, nearby_host_x

WORLD_WIDTH = 160
SPRITE_WIDTH = 96
SPRITE_HEIGHT = 64


def _pixmap(image: Image.Image) -> QPixmap:
    rgba = image.convert("RGBA")
    data = rgba.tobytes()
    qimage = QImage(data, rgba.width, rgba.height, rgba.width * 4, QImage.Format.Format_RGBA8888).copy()
    return QPixmap.fromImage(qimage)


def _encode_image(image: Image.Image, fmt: str, **options) -> str:
    buffer = io.BytesIO()
    image.save(buffer, format=fmt, **options)
    return base64.b64encode(buffer.getvalue()).decode("ascii")


def _decode_image(encoded: str, max_width: int, max_height: int) -> Image.Image:
    raw = base64.b64decode(encoded, validate=True)
    if len(raw) > 1_500_000:
        raise ValueError("畫面資料過大")
    with Image.open(io.BytesIO(raw)) as image:
        if image.width > max_width or image.height > max_height:
            raise ValueError("畫面尺寸過大")
        image.load()
        return image.convert("RGBA")


def _discover_wallpaper() -> Path | None:
    candidate = os.environ.get("NEKO_VISIT_WALLPAPER")
    if candidate and Path(candidate).is_file():
        return Path(candidate)
    try:
        result = subprocess.run(
            ["gsettings", "get", "org.gnome.desktop.background", "picture-uri"],
            capture_output=True,
            text=True,
            timeout=2,
            check=False,
        )
        uri = ast.literal_eval(result.stdout.strip())
        if isinstance(uri, str) and uri.startswith("file://"):
            path = Path(unquote(urlparse(uri).path))
            if path.is_file():
                return path
    except (OSError, ValueError, SyntaxError, subprocess.TimeoutExpired):
        pass
    return None


class NetworkEvents(QObject):
    received = Signal(object)


class NetworkRunner:
    """Keeps the asyncio visit client off the Qt GUI thread."""

    def __init__(self, events: NetworkEvents):
        self.events = events
        self.loop: asyncio.AbstractEventLoop | None = None
        self.connection: VisitConnection | None = None
        self.thread: threading.Thread | None = None
        self.stop_requested = False

    def start(self, service_url: str, invitation: Invitation, role: str, stun_url: str | None) -> None:
        if self.thread is not None and self.thread.is_alive():
            raise RuntimeError("上一場拜訪尚未結束")

        async def run() -> None:
            self.loop = asyncio.get_running_loop()
            try:
                self.connection = await VisitConnection.open(service_url, invitation, role, stun_url=stun_url)
                if self.stop_requested:
                    await self.connection.close()
                    self.events.received.emit({"type": "ended", "reason": "closed"})
                    return
                while True:
                    event = await self.connection.next_event()
                    self.events.received.emit(event)
                    if event["type"] == "ended":
                        break
            except Exception as exc:
                self.events.received.emit({"type": "error", "message": str(exc)})
                self.events.received.emit({"type": "ended", "reason": "error"})
            finally:
                if self.connection is not None:
                    await self.connection.close()
                self.connection = None
                self.loop = None

        self.thread = threading.Thread(target=lambda: asyncio.run(run()), daemon=True)
        self.thread.start()

    def _schedule(self, coroutine) -> Future | None:
        if self.loop is not None:
            try:
                return asyncio.run_coroutine_threadsafe(coroutine, self.loop)
            except RuntimeError:
                coroutine.close()
        else:
            coroutine.close()
        return None

    def confirm(self) -> None:
        if self.connection is not None:
            self._schedule(self.connection.confirm())

    def send(self, message: dict) -> Future | None:
        if self.connection is not None:
            return self._schedule(self.connection.send(message))
        return None

    def stop(self) -> None:
        self.stop_requested = True
        if self.connection is not None:
            self._schedule(self.connection.close())


class CatOverlay(QWidget):
    """A click-through desktop layer with the local and visiting cats."""

    def __init__(self, geometry):
        super().__init__(
            None, Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setWindowFlag(Qt.WindowType.WindowTransparentForInput)
        self.setGeometry(geometry)
        self.local: QPixmap | None = None
        self.local_x = 0.5
        self.visitor: QPixmap | None = None
        self.visitor_x = 0.5
        self.local_away = False
        self.sharing = False

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, False)
        if self.local is not None and not self.local_away:
            painter.drawPixmap(
                round(self.local_x * self.width()) - self.local.width() // 2,
                self.height() - self.local.height(),
                self.local,
            )
        if self.visitor is not None:
            painter.drawPixmap(
                round(self.visitor_x * self.width()) - self.visitor.width() // 2,
                self.height() - self.visitor.height(),
                self.visitor,
            )
        if self.sharing:
            painter.fillRect(8, 8, 272, 34, QColor(155, 24, 24, 230))
            painter.setPen(QColor("white"))
            painter.setFont(QFont("Sans Serif", 11))
            painter.drawText(16, 30, "正在分享應用程式畫面")
        painter.end()


class VisitWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        screen = QApplication.primaryScreen()
        if screen is None:
            raise RuntimeError("找不到桌面螢幕")
        self.screen_geometry = screen.geometry()
        self.overlay = CatOverlay(self.screen_geometry)
        self.overlay.show()
        self.invite_receiver: InviteReceiver | None = None
        self.settings = QSettings("TemiNeko", "Visit")
        self.network: NetworkRunner | None = None
        self.invitation: Invitation | None = None
        self.invite_deadline: float | None = None
        self.role: str | None = None
        self.ready = False
        self.preview = VisitPreview()
        self.preview_receipt = PreviewReceipt()
        self.share_revision = 0
        self.preview_pending: Future | None = None
        self.wallpaper: Image.Image | None = None
        self.local_image: Image.Image | None = None
        self.visitor_image: Image.Image | None = None
        self.visitor_x = 0.5
        self.local_x = 0.5
        self.pool = ThreadPoolExecutor(max_workers=1)
        self.render_future: Future | None = self.pool.submit(self._render_local)
        self._build_ui()
        self.render_timer = QTimer(self)
        self.render_timer.timeout.connect(self._update_local)
        self.render_timer.start(220)
        self.preview_timer = QTimer(self)
        self.preview_timer.timeout.connect(self._send_preview)
        self.preview_timer.start(350)
        self.expiry_timer = QTimer(self)
        self.expiry_timer.timeout.connect(self._check_invite_expiry)
        self.expiry_timer.start(1000)

    def _build_ui(self) -> None:
        self.setWindowTitle("TemiNeko 遠端拜訪")
        root = QWidget()
        layout = QVBoxLayout(root)
        form = QFormLayout()
        self.service_input = QLineEdit(
            str(self.settings.value("service_url", os.environ.get("NEKO_VISIT_SERVICE", "ws://127.0.0.1:8765/visit")))
        )
        self.stun_input = QLineEdit(str(self.settings.value("stun_url", os.environ.get("NEKO_VISIT_STUN", ""))))
        self.service_input.editingFinished.connect(
            lambda: self.settings.setValue("service_url", self.service_input.text().strip())
        )
        self.stun_input.editingFinished.connect(
            lambda: self.settings.setValue("stun_url", self.stun_input.text().strip())
        )
        form.addRow("連線服務", self.service_input)
        form.addRow("STUN（可選）", self.stun_input)
        layout.addLayout(form)

        buttons = QHBoxLayout()
        self.invite_button = QPushButton("邀請朋友接待")
        self.invite_button.clicked.connect(self._start_owner)
        buttons.addWidget(self.invite_button)
        self.join_button = QPushButton("接受貓咪拜訪")
        self.join_button.clicked.connect(self._start_host)
        buttons.addWidget(self.join_button)
        layout.addLayout(buttons)

        self.code_input = QLineEdit()
        self.code_input.setPlaceholderText("把邀請連結貼給朋友，或在此貼上收到的邀請")
        layout.addWidget(self.code_input)
        self.copy_button = QPushButton("複製邀請")
        self.copy_button.clicked.connect(lambda: QApplication.clipboard().setText(self.code_input.text()))
        layout.addWidget(self.copy_button)

        self.preview_label = QLabel("拜訪開始後，這裡會顯示貓咪周圍")
        self.preview_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.preview_label.setFixedSize(400, 240)
        self.preview_label.setStyleSheet("background: #242424; color: #eeeeee")
        layout.addWidget(self.preview_label)

        controls = QHBoxLayout()
        self.feed_button = QPushButton("餵我的貓")
        self.feed_button.clicked.connect(lambda: self._care("feed", "eat"))
        controls.addWidget(self.feed_button)
        self.pet_button = QPushButton("摸我的貓")
        self.pet_button.clicked.connect(lambda: self._care("pet", "pet"))
        controls.addWidget(self.pet_button)
        self.wallpaper_button = QPushButton("選擇桌布")
        self.wallpaper_button.clicked.connect(self._choose_wallpaper)
        controls.addWidget(self.wallpaper_button)
        layout.addLayout(controls)

        self.share_button = QPushButton("開放應用程式畫面")
        self.share_button.clicked.connect(self._toggle_sharing)
        self.share_button.setEnabled(False)
        layout.addWidget(self.share_button)
        self.end_button = QPushButton("結束拜訪")
        self.end_button.clicked.connect(self._end_visit)
        self.end_button.setEnabled(False)
        layout.addWidget(self.end_button)
        self.status_label = QLabel("我的貓在桌面上。")
        layout.addWidget(self.status_label)
        self.setCentralWidget(root)
        self.setFixedSize(440, 515)

    def _wallpaper_path(self) -> Path | None:
        stored = self.settings.value("wallpaper")
        if stored and Path(str(stored)).is_file():
            return Path(str(stored))
        return _discover_wallpaper()

    def _load_wallpaper(self) -> bool:
        path = self._wallpaper_path()
        if path is None:
            return self._choose_wallpaper()
        try:
            with Image.open(path) as source:
                self.wallpaper = source.convert("RGB").resize(
                    (self.screen_geometry.width(), self.screen_geometry.height()), Image.Resampling.LANCZOS
                )
        except (OSError, ValueError) as exc:
            self.status_label.setText(f"無法讀取桌布：{exc}")
            return self._choose_wallpaper()
        return True

    def _choose_wallpaper(self) -> bool:
        chosen, _ = QFileDialog.getOpenFileName(self, "選擇接待者桌布", "", "圖片 (*.png *.jpg *.jpeg *.webp)")
        if not chosen:
            return False
        self.settings.setValue("wallpaper", chosen)
        return self._load_wallpaper()

    def _start_connection(self, invitation: Invitation, role: str) -> None:
        self.invitation = invitation
        self.invite_deadline = time.monotonic() + 600 if role == "owner" else None
        self.role = role
        self.ready = False
        events = NetworkEvents()
        runner = NetworkRunner(events)
        events.received.connect(lambda event: self._on_event(event) if self.network is runner else None)
        self.network = runner
        self.network.start(self.service_input.text().strip(), invitation, role, self.stun_input.text().strip() or None)
        self.invite_button.setEnabled(False)
        self.join_button.setEnabled(False)
        self.end_button.setEnabled(True)
        self.status_label.setText("正在連接拜訪服務...")

    def _start_owner(self) -> None:
        invitation = Invitation.create()
        try:
            self.code_input.setText(invitation.link(self.service_input.text().strip()))
        except ValueError as exc:
            self.status_label.setText(str(exc))
            return
        self._start_connection(invitation, "owner")

    def _start_host(self) -> None:
        try:
            service_url, invitation = parse_invitation(self.code_input.text(), self.service_input.text().strip())
        except ValueError as exc:
            self.status_label.setText(str(exc))
            return
        self.service_input.setText(service_url)
        self.settings.setValue("service_url", service_url)
        if not self._load_wallpaper():
            self.status_label.setText("接待前請選擇桌布；不會以螢幕截圖取代桌布。")
            return
        self._start_connection(invitation, "host")

    def open_invitation(self, invitation_text: str) -> None:
        self.showNormal()
        self.raise_()
        self.activateWindow()
        if not invitation_text:
            return
        if self.role is not None:
            self.status_label.setText("目前正在拜訪，請先結束這一場。")
            return
        self.code_input.setText(invitation_text)
        self._start_host()

    def _care(self, operation: str, animation: str) -> None:
        result = core.run({"op": operation})
        if result["ok"]:
            name = result["cat"]["name"]
            act(animation, 160, 1, name, default_path().with_name("pane.json"))
            self.status_label.setText(result.get("message") or f"{name} 很高興。")
        else:
            self.status_label.setText(result["error"])

    @staticmethod
    def _render_local() -> tuple[Image.Image, float]:
        pane = default_path().with_name("pane.json")
        frame = state(read_pane(pane, WORLD_WIDTH), time.time(), WORLD_WIDTH)
        return cat_sprite(frame), max(0.0, min(1.0, frame.x / WORLD_WIDTH))

    def _update_local(self) -> None:
        if self.render_future is None or not self.render_future.done():
            return
        try:
            self.local_image, self.local_x = self.render_future.result()
        except Exception as exc:
            self.status_label.setText(f"貓咪畫面暫時無法更新：{exc}")
        else:
            self.overlay.local = _pixmap(self.local_image)
            self.overlay.local_x = self._host_x_fraction() if self.role == "host" else self.local_x
            self.overlay.update()
            if self.ready and self.role == "owner" and self.network is not None:
                self.network.send({"type": "cat", "image": _encode_image(self.local_image, "PNG"), "x": self.local_x})
        self.render_future = self.pool.submit(self._render_local)

    def _host_x_fraction(self) -> float:
        width = self.screen_geometry.width()
        return nearby_host_x(round(self.visitor_x * width), width) / width

    def _capture(self, rect: tuple[int, int, int, int]) -> Image.Image:
        x, y, width, height = rect
        with mss.mss() as grabber:
            shot = grabber.grab(
                {
                    "left": self.screen_geometry.x() + x,
                    "top": self.screen_geometry.y() + y,
                    "width": width,
                    "height": height,
                }
            )
            return Image.frombytes("RGB", shot.size, shot.rgb)

    def _send_preview(self) -> None:
        if not (self.ready and self.role == "host" and self.network and self.wallpaper and self.visitor_image):
            return
        if self.preview_pending is not None and not self.preview_pending.done():
            return
        screen_width = self.screen_geometry.width()
        screen_height = self.screen_geometry.height()
        visitor_x = round(self.visitor_x * screen_width)
        sprites = [(self.visitor_image, visitor_x - SPRITE_WIDTH // 2, screen_height - SPRITE_HEIGHT)]
        if self.local_image is not None:
            sprites.append(
                (
                    self.local_image,
                    round(self._host_x_fraction() * screen_width) - SPRITE_WIDTH // 2,
                    screen_height - SPRITE_HEIGHT,
                )
            )
        try:
            frame = self.preview.frame(
                self.wallpaper,
                (visitor_x, screen_height - SPRITE_HEIGHT // 2),
                sprites,
                self._capture,
            )
            self.preview_pending = self.network.send(
                {
                    "type": "preview",
                    "image": _encode_image(frame, "JPEG", quality=75),
                    "sharing": self.preview.applications_shared,
                    "revision": self.share_revision,
                }
            )
        except Exception as exc:
            if self.preview.applications_shared:
                self.preview.stop_sharing()
                self.share_revision += 1
                self.network.send({"type": "share_state", "sharing": False, "revision": self.share_revision})
            self.overlay.sharing = False
            self.overlay.update()
            self.share_button.setText("開放應用程式畫面")
            self.status_label.setText(f"畫面分享已停止：{exc}")

    def _toggle_sharing(self) -> None:
        if not (self.ready and self.role == "host"):
            return
        if self.preview.applications_shared:
            self.preview.stop_sharing()
            self.share_button.setText("開放應用程式畫面")
            self.status_label.setText("只分享桌布與貓咪。")
        else:
            answer = QMessageBox.question(
                self, "開放應用程式畫面", "這次拜訪要讓對方看到貓咪附近的實際應用程式內容嗎？"
            )
            if answer != QMessageBox.StandardButton.Yes:
                return
            self.preview.share_applications()
            self.share_button.setText("停止分享應用程式畫面")
            self.status_label.setText("正在分享應用程式畫面；按上方按鈕可立即停止。")
        self.overlay.sharing = self.preview.applications_shared
        self.overlay.update()
        if self.preview_pending is not None:
            self.preview_pending.cancel()
            self.preview_pending = None
        self.share_revision += 1
        if self.network is not None:
            self.network.send(
                {"type": "share_state", "sharing": self.preview.applications_shared, "revision": self.share_revision}
            )
        self._send_preview()

    def _on_event(self, event: dict) -> None:
        kind = event.get("type")
        if kind == "created":
            self.status_label.setText("邀請碼已建立，10 分鐘內有效。請交給朋友。")
        elif kind == "join_request" and self.role == "owner":
            answer = QMessageBox.question(self, "確認拜訪", "有人輸入邀請碼。確認這是你邀請的朋友嗎？")
            if answer == QMessageBox.StandardButton.Yes and self.network:
                self.network.confirm()
            else:
                self._end_visit()
        elif kind == "pending" and self.role == "host":
            answer = QMessageBox.question(self, "接受拜訪", "讓對方的貓咪出現在你的桌面嗎？")
            if answer == QMessageBox.StandardButton.Yes and self.network:
                self.network.confirm()
            else:
                self._end_visit()
        elif kind == "active":
            self.invite_deadline = None
            self.overlay.local_away = self.role == "owner"
            self.overlay.update()
            self.status_label.setText("雙方已確認，正在建立加密連線...")
        elif kind == "ready":
            self.ready = True
            self.share_button.setEnabled(self.role == "host")
            self.status_label.setText("貓咪正在拜訪。")
        elif kind == "message":
            self._on_message(event.get("data", {}))
        elif kind == "transport":
            mode = "直接連線" if event.get("mode") == "direct" else "加密中繼"
            self.status_label.setText(f"貓咪正在拜訪：{mode}")
        elif kind == "error":
            self.status_label.setText(event.get("message", "連線錯誤"))
        elif kind == "ended":
            self._reset_visit()

    def _on_message(self, message: dict) -> None:
        try:
            if message.get("type") == "cat" and self.role == "host":
                image = _decode_image(message["image"], 256, 256)
                self.visitor_image = image
                position = float(message["x"])
                if not math.isfinite(position):
                    raise ValueError("貓咪位置不正確")
                self.visitor_x = max(0.0, min(1.0, position))
                self.overlay.visitor = _pixmap(image)
                self.overlay.visitor_x = self.visitor_x
                self.overlay.local_x = self._host_x_fraction()
                self.overlay.update()
            elif message.get("type") == "share_state" and self.role == "owner":
                revision = int(message["revision"])
                sharing = message["sharing"]
                if not isinstance(sharing, bool):
                    raise ValueError("分享狀態不正確")
                self.preview_receipt.change_mode(revision, sharing)
                if not self.preview_receipt.sharing:
                    self.preview_label.clear()
                    self.preview_label.setText("接待者已停止分享應用程式畫面，等待桌布畫面...")
            elif message.get("type") == "preview" and self.role == "owner":
                if not self.preview_receipt.accept_frame(int(message["revision"]), message["sharing"]):
                    return
                image = _decode_image(message["image"], 800, 480)
                self.preview_label.setPixmap(_pixmap(image).scaled(400, 240, Qt.AspectRatioMode.KeepAspectRatio))
        except (KeyError, TypeError, ValueError, OSError) as exc:
            self.status_label.setText(f"無法顯示對方畫面：{exc}")

    def _reset_visit(self) -> None:
        self.preview.end_visit()
        if self.preview_pending is not None:
            self.preview_pending.cancel()
            self.preview_pending = None
        self.share_revision = 0
        self.preview_receipt = PreviewReceipt()
        self.overlay.sharing = False
        self.overlay.local_away = False
        self.overlay.local_x = self.local_x
        self.overlay.visitor = None
        self.overlay.update()
        self.visitor_image = None
        self.invitation = None
        self.invite_deadline = None
        self.role = None
        self.ready = False
        self.share_button.setEnabled(False)
        self.share_button.setText("開放應用程式畫面")
        self.end_button.setEnabled(False)
        self.invite_button.setEnabled(True)
        self.join_button.setEnabled(True)
        self.preview_label.clear()
        self.preview_label.setText("拜訪開始後，這裡會顯示貓咪周圍")
        self.status_label.setText("拜訪已結束，貓咪回家了。")

    def _end_visit(self) -> None:
        if self.network is not None:
            self.network.stop()
        self._reset_visit()

    def _check_invite_expiry(self) -> None:
        if self.invite_deadline is not None and time.monotonic() >= self.invite_deadline:
            self._end_visit()
            self.status_label.setText("邀請已過期，請重新產生。")

    def closeEvent(self, event) -> None:
        if self.network is not None:
            self.network.stop()
        self.pool.shutdown(wait=False, cancel_futures=True)
        self.overlay.close()
        super().closeEvent(event)


def main() -> None:
    if os.environ.get("XDG_SESSION_TYPE") == "wayland" or not os.environ.get("DISPLAY"):
        print("neko-visit 第一版需要 Linux X11 桌面工作階段。", file=sys.stderr)
        raise SystemExit(2)
    if len(sys.argv) > 2:
        print("用法：neko-visit [邀請連結]", file=sys.stderr)
        raise SystemExit(2)
    incoming = sys.argv[1] if len(sys.argv) == 2 else ""
    app = QApplication(sys.argv)
    server_name = f"temineko-visit-{os.getuid()}"
    if send_to_running(server_name, incoming):
        return
    lock_path = default_path().with_name("visit-app.lock")
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    with lock_path.open("a+") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print("TemiNeko 桌面程式已經開啟。", file=sys.stderr)
            raise SystemExit(2) from None
        window = VisitWindow()
        window.invite_receiver = InviteReceiver(server_name, window.open_invitation)
        window.show()
        if incoming:
            QTimer.singleShot(0, lambda: window.open_invitation(incoming))
        raise SystemExit(app.exec())


if __name__ == "__main__":
    main()
