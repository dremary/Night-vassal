from __future__ import annotations

import ctypes
import os
import sys
import traceback
from datetime import datetime
from pathlib import Path
from typing import Callable

from PySide6.QtCore import QEasingCurve, QEvent, QObject, QPoint, QPointF, QPropertyAnimation, QRect, QRunnable, QSize, Qt, QThreadPool, QTimer, QVariantAnimation, Signal
from PySide6.QtGui import QColor, QFont, QFontDatabase, QIcon, QLinearGradient, QPainter, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from app.gui.dialogs import (
    clean_error_message,
    error_cause_hints,
    error_key_lines,
    player_action_label,
    show_app_dialog,
)
from app.gui.pages.data import DataPage
from app.gui.pages.map import MapPage, MapPreviewDialog
from app.gui.pages.merchant import MerchantPage
from app.gui.pages.relic import RelicPage
from app.gui.pages.save import SavePage
from app.gui.pages.settings import SettingsPage
from app.gui.pages.simulator import SimulatorPage
from app.gui.merchant_disclaimer import MerchantDisclaimerDialog
from app.gui.theme import make_style, THEME_MODES, time_palette
from app.gui.widgets import FloatingTooltip, HoverFade
from app.particle_overlay import ParticleOverlay
from app.services import AppServices


def round_window_corners(window: QWidget, small: bool = False) -> None:
    """Ask Windows 11 to round a top-level window like native ones; Windows 10 rejects it and stays square."""
    if sys.platform != "win32":
        return
    preference = ctypes.c_int(3 if small else 2)  # DWMWCP_ROUNDSMALL / DWMWCP_ROUND
    ctypes.windll.dwmapi.DwmSetWindowAttribute(ctypes.c_void_p(int(window.winId())), 33,  # DWMWA_WINDOW_CORNER_PREFERENCE
                                               ctypes.byref(preference), ctypes.sizeof(preference))


class _FluentPolish(QObject):
    """Eases every stylesheet-painted button once it is polished, and rounds every popup, menu, tooltip
    and frameless dialog when it first shows."""

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if event.type() == QEvent.Type.Polish and HoverFade.suits(watched):
            HoverFade(watched)
        elif (event.type() == QEvent.Type.Show and isinstance(watched, QWidget) and watched.isWindow()
                and not watched.testAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
                and not watched.property("roundedCorners")):
            watched.setProperty("roundedCorners", True)
            round_window_corners(watched, small=watched.windowType() == Qt.WindowType.ToolTip)
        return False


class TaskSignals(QObject):
    result = Signal(object)
    error = Signal(object)


class Task(QRunnable):
    def __init__(self, action: Callable[[], object]):
        super().__init__()
        self.action = action
        self.signals = TaskSignals()

    def run(self) -> None:
        try:
            result = self.action()
        except Exception as exc:
            try:
                self.signals.error.emit({
                    "message": str(exc),
                    "type": type(exc).__name__,
                    "traceback": traceback.format_exc(),
                })
            except RuntimeError:
                pass
        else:
            try:
                self.signals.result.emit(result)
            except RuntimeError:
                pass


class Backdrop(QWidget):
    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        theme = time_palette()
        first, middle, last = theme["backdrop"]
        gradient = QLinearGradient(0, 0, self.width(), self.height())
        gradient.setColorAt(0, QColor(first))
        gradient.setColorAt(theme["split"], QColor(middle))
        gradient.setColorAt(1, QColor(last))
        painter.fillRect(event.rect(), gradient)


class TopBar(QFrame):
    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            handle = self.window().windowHandle()
            if handle:
                handle.startSystemMove()
        super().mousePressEvent(event)

    def mouseDoubleClickEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            window = self.window()
            window.showNormal() if window.isMaximized() else window.showMaximized()
        super().mouseDoubleClickEvent(event)


class ResizeHandle(QWidget):
    def __init__(self, parent: QWidget, edges: Qt.Edge):
        super().__init__(parent)
        self.edges = edges
        self.setMouseTracking(True)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            handle = self.window().windowHandle()
            if handle:
                handle.startSystemResize(self.edges)


class PageTransition(QWidget):
    """Fades the incoming page in while it rises a little (Fluent's entrance transition).

    It animates one snapshot of the page instead of the live widgets, so heavy pages (the map, a long relic
    list) cost a single render; the real page is hidden underneath and shown when the animation ends.
    """

    DURATION = 200
    RISE = 14

    def __init__(self, parent: QWidget):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.hide()
        self._snapshot = QPixmap()
        self._page: QWidget | None = None
        self._progress = 1.0
        self._animation = QVariantAnimation(self)
        self._animation.setDuration(self.DURATION)
        self._animation.setStartValue(0.0)
        self._animation.setEndValue(1.0)
        self._animation.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._animation.valueChanged.connect(self._step)
        self._animation.finished.connect(self._finish)

    def play(self, page: QWidget, geometry: QRect) -> None:
        self._animation.stop()
        self._finish()
        # A page shown for the first time still has layout requests queued (a scroll area settling whether it
        # needs a scroll bar); handle them so the snapshot is the page the animation hands over to. Only layout
        # requests: a queued paint would flash the finished page before the fade starts.
        QApplication.sendPostedEvents(None, QEvent.Type.LayoutRequest)
        self._snapshot = page.grab()
        self._page = page
        page.hide()
        self._progress = 0.0
        self.setGeometry(geometry)
        self.show()
        self.raise_()
        self._animation.start()

    def _step(self, value: float) -> None:
        self._progress = float(value)
        self.update()

    def _finish(self) -> None:
        # A quicker click may already have switched the stack on; only the current page comes back.
        if self._page is not None and self._page.parentWidget().currentWidget() is self._page:
            self._page.show()
        self._page = None
        self.hide()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setOpacity(self._progress)
        painter.drawPixmap(QPointF(0, self.RISE * (1 - self._progress)), self._snapshot)


class NativeWindow(QMainWindow):
    NAV = [
        ("遗物查询", 0, "MENU_MAP_173.png"),
        ("存档检查", 1, "MENU_MenuIcon_42046.png"),
        ("数据一览", 2, "MENU_MAP_174.png"),
        ("模拟计算", 3, "MENU_MAP_177.png"),
        ("地图筛选", 4, "MENU_MenuIcon_40803.png"),
        ("诚实商人", 5, "MENU_MAP_25.png"),
        ("设置", 6, "MENU_MAP_172.png"),
    ]

    def __init__(self, root: Path, data_root: Path):
        super().__init__()
        self.root=root; self.data_root=data_root; self.services:AppServices|None=None; self.pool=QThreadPool.globalInstance(); self.tasks:set[Task]=set(); self.theme_mode="auto"; self._theme_step=None; self._backdrop_minute=-1; self.map_preview:MapPreviewDialog|None=None
        QApplication.instance().setProperty("projectRoot", str(root))
        self._fluent_polish = _FluentPolish(self); QApplication.instance().installEventFilter(self._fluent_polish)
        self.serif_font_family = ""
        for font_name in ("SourceHanSerifCN-Regular.otf", "SourceHanSerifCN-Bold.otf"):
            font_id = QFontDatabase.addApplicationFont(str(root / "app/ui/assets/fonts" / font_name))
            families = QFontDatabase.applicationFontFamilies(font_id) if font_id >= 0 else []
            if families:
                self.serif_font_family = families[0]
        self._visual_settings = {"surfaceTone": "white", "transparentCards": True}
        self.setWindowFlag(Qt.WindowType.FramelessWindowHint,True); self.setWindowTitle("黑夜君临小助手"); self.resize(1440,900); self.setMinimumSize(1280,640)  # fits 1080p at 150% scaling (about 1280x672 usable)
        icon=root/"app"/"ui"/"assets"/"game"/"nav"/"MENU_MAP_160.png"
        if icon.exists():self.setWindowIcon(QIcon(str(icon)))
        background=Backdrop(); self.setCentralWidget(background); shell=QVBoxLayout(background); shell.setContentsMargins(0,0,0,0); shell.setSpacing(0)
        self.topbar=TopBar(); self.topbar.setObjectName("topbar"); self.topbar.setFixedHeight(76); top=QHBoxLayout(self.topbar); top.setContentsMargins(16,0,8,0); top.setSpacing(5)
        logo=QLabel(); logo.setFixedSize(46,46); logo.setPixmap(QPixmap(str(icon)).scaled(44,44,Qt.AspectRatioMode.KeepAspectRatio,Qt.TransformationMode.SmoothTransformation)); top.addWidget(logo)
        brand=QLabel('<b style="font-size:16px">黑夜君临小助手</b><br><span style="font-size:10px;color:#d6d1dc">Nightvassal</span>'); brand.setObjectName("brand"); brand.setFixedWidth(140); top.addWidget(brand); top.addSpacing(2)
        self.nav_group=QButtonGroup(self); self.nav_group.setExclusive(True)
        nav_root = root / "app" / "ui" / "assets" / "game" / "nav"
        for text,index,icon_name in self.NAV:
            button=QPushButton(text); button.setIcon(QIcon(str(nav_root/icon_name))); button.setIconSize(QSize(29,29)); button.setCheckable(True); button.setObjectName("nav"); button.setFixedSize(110,44); button.clicked.connect(lambda _,i=index:self.show_page(i)); self.nav_group.addButton(button,index); top.addWidget(button)
        self.nav_group.button(0).setChecked(True); top.addStretch()
        # Shown only when it matters: the game is running, or no install was found (click to choose one).
        self.game_status=QPushButton(); self.game_status.setObjectName("gameStatus"); self.game_status.setFixedHeight(30); self.game_status.setMinimumWidth(104); self.game_status.clicked.connect(self.choose_game_executable); self.game_status.hide(); top.addWidget(self.game_status,0,Qt.AlignmentFlag.AlignVCenter)
        for text,slot,name in (("—",self.showMinimized,"min"),("□",self.toggle_maximize,"max"),("×",self.close,"close")):
            button=QPushButton(text); button.setObjectName(name); button.setFixedSize(42,34); button.clicked.connect(slot); top.addWidget(button)
        shell.addWidget(self.topbar)
        self.stack=QStackedWidget(); self.stack.currentChanged.connect(lambda _index:self.hide_tooltip()); shell.addWidget(self.stack,1)
        self.relic_page=RelicPage(self); self.save_page=SavePage(self); self.data_page=DataPage(self); self.simulator_page=SimulatorPage(self); self.map_page=MapPage(self); self.merchant_page=MerchantPage(self); self.settings_page=SettingsPage(self)
        self.pages=[self.relic_page,self.save_page,self.data_page,self.simulator_page,self.map_page,self.merchant_page,self.settings_page]
        for page in self.pages:self.stack.addWidget(page)
        self.page_transition=PageTransition(background)
        self.particle_overlay=ParticleOverlay(self); self.particle_overlay.setGeometry(self.rect()); self.particle_overlay.apply_settings({})
        self.apply_visual_theme(force=True)
        self.toast=QLabel(self); self.toast.setObjectName("toastPill"); self.toast.setAlignment(Qt.AlignmentFlag.AlignCenter); self.toast.hide()
        self.floating_tooltip=FloatingTooltip(self)
        self.toast_timer=QTimer(self); self.toast_timer.setSingleShot(True); self.toast_timer.timeout.connect(self._hide_toast)
        self._toast_animation: QPropertyAnimation | None = None
        self._toast_queue: list[str] = []
        self.handles=[ResizeHandle(self,edge) for edge in (Qt.Edge.TopEdge,Qt.Edge.RightEdge,Qt.Edge.BottomEdge,Qt.Edge.LeftEdge,Qt.Edge.TopEdge|Qt.Edge.LeftEdge,Qt.Edge.TopEdge|Qt.Edge.RightEdge,Qt.Edge.BottomEdge|Qt.Edge.RightEdge,Qt.Edge.BottomEdge|Qt.Edge.LeftEdge)]
        self.clock=QTimer(self); self.clock.timeout.connect(self.update_clock); self.clock.start(1000); self.update_clock()
        self.game_status_timer=QTimer(self); self.game_status_timer.setInterval(2000); self.game_status_timer.timeout.connect(self.update_game_status)
        self._game_status_check_pending=False
        self._online_pending=False
        QTimer.singleShot(0,self.load_services)

    def load_services(self) -> None:
        self.run_task(lambda:(lambda service:(service,service.bootstrap()))(AppServices(self.root,self.data_root)),self.ready,"载入本地数据")

    def ready(self,payload) -> None:
        self.services,boot=payload
        self.apply_visual_theme(boot["settings"], force=True)
        for page in self.pages:page.set_services(self.services,boot)
        self.particle_overlay.apply_settings(boot["settings"])
        self.update_game_status(); self.game_status_timer.start()
        self.online_timer=QTimer(self); self.online_timer.setInterval(30_000)
        self.online_timer.timeout.connect(self.request_online_count); self.online_timer.start()
        self.request_online_count()

    def request_online_count(self) -> None:
        if not self.services or self._online_pending:
            return
        self._online_pending=True
        self.run_task(
            self.services.online_count,
            self._online_count_done,
            "更新 Steam 在线人数",
            quiet=True,
            fail=self._online_count_failed,
        )

    def _online_count_done(self,payload) -> None:
        self._online_pending=False
        self.relic_page.set_online(payload)

    def _online_count_failed(self,_payload) -> None:
        self._online_pending=False
        QTimer.singleShot(5_000,self.request_online_count)

    def update_game_status(self) -> None:
        if not self.services or self._game_status_check_pending:
            return
        resources = self.services.game_resources
        executable = resources.game_executable()
        self._game_status_check_pending = True
        self.run_task(
            resources.is_game_running,
            lambda running: self._apply_game_status(running, executable),
            "检测游戏状态",
            quiet=True,
        )

    def _apply_game_status(self, running: bool, executable: Path | None) -> None:
        self._game_status_check_pending = False
        if running:
            text, tone, state = "● 游戏运行中", "running", "running"
        elif executable:
            text, tone, state = "", "ready", "ready"
        else:
            text, tone, state = "● 未检测到游戏", "missing", "missing"
        signature = (state, str(executable or ""))
        if getattr(self, "_game_status_signature", None) == signature:
            return
        self._game_status_signature = signature
        self.game_status_state = state
        self.game_status.setText(text)
        self.game_status.setVisible(bool(text))
        self.game_status.setProperty("tone", tone)
        self.game_status.setToolTip(str(executable) if executable else "点击选择游戏目录中的 nightreign.exe")
        self.game_status.style().unpolish(self.game_status)
        self.game_status.style().polish(self.game_status)

    def choose_game_executable(self) -> None:
        if not self.services or getattr(self, "game_status_state", "missing") != "missing":
            return
        configured = str(self.services.settings.get("gamePath") or "")
        start = str(Path(configured).parent) if configured else str(Path.home())
        path, _ = QFileDialog.getOpenFileName(
            self, "选择黑夜君临游戏程序", start, "黑夜君临 (nightreign.exe);;可执行文件 (*.exe)"
        )
        if not path:
            return
        try:
            self.services.set_game_path(path)
        except (FileNotFoundError, ValueError) as exc:
            return self.notify(str(exc), True)
        self.update_game_status()
        self.notify("游戏路径已保存")

    def run_task(self,action:Callable[[],object],success:Callable[[object],object]|None=None,label:str="处理中",quiet:bool=False,progress_notice:str="",fail:Callable[[dict],object]|None=None,busy:tuple[QWidget,...]=()) -> None:
        # busy widgets stay disabled while the task runs; re-enable before callbacks, which may rebuild them.
        # fail runs on every failure, before the error dialog of non-quiet tasks.
        task=Task(action); self.tasks.add(task)
        for widget in busy:widget.setEnabled(False)
        if progress_notice:self.begin_notice(progress_notice)
        def done(result):
            self.tasks.discard(task)
            for widget in busy:widget.setEnabled(True)
            if success:success(result)
        def failed(payload):
            self.tasks.discard(task)
            for widget in busy:widget.setEnabled(True)
            if fail:fail(payload)
            if quiet:
                if label.startswith("更新 Steam"):self.relic_page.set_online(None)
            else:
                if progress_notice:
                    self.finish_notice(f"{label}失败", error=True)
                self.show_task_error(label, payload)
        task.signals.result.connect(done);task.signals.error.connect(failed);self.pool.start(task)

    def notify(self,message:str,error:bool=False) -> None:
        # Unmet preconditions ("请先…") get a red toast; failed tasks still get the error dialog.
        self._show_toast(str(message), error=error, duration=5000 if error else 3500)

    def _show_toast(self, text: str, *, error: bool = False, duration: int = 3500) -> None:
        self.toast_timer.stop()
        max_width = max(180, min(520, self.width() - 48))
        natural_width = self.toast.fontMetrics().horizontalAdvance(text) + 42
        self.toast.setText(text)
        self.toast.setProperty("tone", "error" if error else "normal")
        self.toast.style().unpolish(self.toast)
        self.toast.style().polish(self.toast)
        self.toast.setWordWrap(natural_width > max_width)
        self.toast.setFixedSize(min(max_width, max(150, natural_width)), 56 if natural_width > max_width else 36)
        target = QPoint(max(18, self.width() - self.toast.width() - 24), self.topbar.height() + 14)
        self.toast.move(self.width() + 16, target.y())
        self.toast.show()
        self.toast.raise_()
        animation = QPropertyAnimation(self.toast, b"pos", self)
        animation.setDuration(230)
        animation.setStartValue(self.toast.pos())
        animation.setEndValue(target)
        animation.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._toast_animation = animation
        animation.start()
        if duration > 0:
            self.toast_timer.start(duration)

    def _hide_toast(self, callback: Callable[[], object] | None = None) -> None:
        self.toast_timer.stop()
        if not self.toast.isVisible():
            if callback:
                callback()
            return
        animation = QPropertyAnimation(self.toast, b"pos", self)
        animation.setDuration(170)
        animation.setStartValue(self.toast.pos())
        animation.setEndValue(QPoint(self.width() + 16, self.toast.y()))
        animation.setEasingCurve(QEasingCurve.Type.InCubic)
        def finished() -> None:
            self.toast.hide()
            if callback:
                callback()
        animation.finished.connect(finished)
        self._toast_animation = animation
        animation.start()

    def begin_notice(self, text: str) -> None:
        self._toast_queue.clear()
        self._show_toast(text, duration=0)

    def finish_notice(self, text: str, error: bool = False) -> None:
        self._hide_toast(lambda: self._show_toast(text, error=error))

    def notify_sequence(self, messages: list[str]) -> None:
        self._toast_queue = [str(message) for message in messages if message]
        def show_next() -> None:
            if not self._toast_queue:
                return
            message = self._toast_queue.pop(0)
            self._show_toast(message, duration=2100)
            if self._toast_queue:
                self.toast_timer.timeout.disconnect()
                self.toast_timer.timeout.connect(lambda: self._hide_toast(show_next))
            else:
                self.toast_timer.timeout.disconnect()
                self.toast_timer.timeout.connect(self._hide_toast)
        self._hide_toast(show_next)

    def _position_toast(self) -> None:
        if hasattr(self, "toast"):
            self.toast.move(max(18, self.width() - self.toast.width() - 24), self.topbar.height() + 14)

    def _write_error_log(self, label: str, payload: dict) -> str:
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        log_name = f"nightvassal-error-{stamp}.log"
        candidates = [
            self.data_root / "runtime" / "logs",
            Path(os.environ.get("LOCALAPPDATA", str(self.data_root))) / "Nightvassal" / "logs",
        ]
        content = "\n".join([
            f"时间：{datetime.now().isoformat(timespec='seconds')}",
            f"操作：{label}",
            f"异常类型：{payload.get('type', 'Exception')}",
            f"原始信息：{clean_error_message(str(payload.get('message', '未知错误')))}",
            "",
            "调用堆栈：",
            str(payload.get("traceback") or "(无调用堆栈)"),
        ])
        for folder in candidates:
            try:
                folder.mkdir(parents=True, exist_ok=True)
                path = folder / log_name
                path.write_text(content, encoding="utf-8")
                return str(path)
            except OSError:
                continue
        return ""

    def show_task_error(self, label: str, payload: object) -> None:
        data = payload if isinstance(payload, dict) else {"message": str(payload), "type": "Exception", "traceback": ""}
        technical = clean_error_message(str(data.get("message") or "未知错误"))
        log_path = self._write_error_log(label, data)
        detail = "关键报错：\n" + "\n".join(f"· {line}" for line in error_key_lines(data))
        detail += "\n\n可能原因：\n" + "\n".join(f"· {line}" for line in error_cause_hints(technical))
        if log_path:
            detail += f"\n\n详细日志：{log_path}"
        show_app_dialog(
            self, "操作出现错误", f"在进行“{player_action_label(label)}”时出现了如下报错。", kind="error",
            detail=detail, log_path=log_path, confirm_text="确认",
        )

    def update_clock(self) -> None:
        now = datetime.now()
        if hasattr(self, "relic_page"):
            self.relic_page.update_time(now)
        self.apply_visual_theme(force=False)

    def apply_visual_theme(self, settings: dict | None = None, force: bool = False) -> None:
        if settings is not None:
            self._visual_settings.update(settings)
        if settings is not None and "themeMode" in settings:
            self.theme_mode = settings["themeMode"] if settings["themeMode"] in THEME_MODES else "auto"
        # Restyling takes ~0.3 s, so stylesheet colors follow the clock in 15-minute steps while the
        # cheap backdrop repaint keeps the gradient moving every minute.
        now = datetime.now()
        step = now.hour * 4 + now.minute // 15 if self.theme_mode == "auto" else None
        if not force and self._theme_step == step:
            if step is not None and now.minute != self._backdrop_minute and self.centralWidget():
                self._backdrop_minute = now.minute
                self.centralWidget().update()
            return
        self._theme_step = step
        app = QApplication.instance()
        family = self.serif_font_family or "Source Han Serif CN"
        app.setFont(QFont(family, 10))
        app.setProperty("themeMode", self.theme_mode)
        app.setProperty("surfaceTone", self._visual_settings.get("surfaceTone", "white"))
        app.setProperty("transparentCards", self._visual_settings.get("transparentCards", True))
        palette = time_palette(now=now)
        app.setProperty("accentColor", palette["accent"])
        self.particle_overlay.set_colors(palette["particles"])
        self.setStyleSheet(make_style(self._visual_settings.get("surfaceTone", "white"), palette, self._visual_settings.get("transparentCards", True), family))
        if self.centralWidget():
            self.centralWidget().update()
        for widget in self.findChildren(QWidget):
            widget.update()

    def show_page(self, index: int) -> None:
        if index == self.stack.currentIndex():
            return
        previous_index = self.stack.currentIndex()
        self.stack.setCurrentIndex(index)
        self.nav_group.button(index).setChecked(True)
        self.page_transition.play(self.stack.currentWidget(), self.stack.geometry())
        if index == self.pages.index(self.merchant_page) and self.services:
            if not self.services.settings.get("merchantDisclaimerDismissed", False):
                QTimer.singleShot(self.page_transition.DURATION, lambda:
                    self.show_merchant_disclaimer(enter_page=True, return_index=previous_index)
                    if self.stack.currentIndex() == index else None)

    def show_merchant_disclaimer(self, *, enter_page: bool = False, return_index: int = 0) -> None:
        existing = getattr(self, "merchant_disclaimer", None)
        if existing is not None and existing.isVisible():
            existing.raise_()
            return
        index = self.pages.index(self.merchant_page)
        self.stack.setCurrentIndex(index)
        self.nav_group.button(index).setChecked(True)
        dialog = MerchantDisclaimerDialog(self, self.root, require_countdown=enter_page)
        self.merchant_disclaimer = dialog

        def confirmed() -> None:
            if enter_page and dialog.dismiss.isChecked() and self.services:
                self.services.save_settings({"merchantDisclaimerDismissed": True})

        def finished(_result: int) -> None:
            if enter_page and _result != MerchantDisclaimerDialog.DialogCode.Accepted:
                self.show_page(return_index)
            if self.merchant_disclaimer is dialog:
                self.merchant_disclaimer = None
            dialog.deleteLater()

        dialog.accepted.connect(confirmed)
        dialog.finished.connect(finished)
        dialog.open()

    def show_map_preview(self, pattern_ids: list[int], index: int) -> None:
        """Show a seed in the one preview window, which double-clicking another row updates and raises."""
        if self.services is None or not pattern_ids:
            return
        if self.map_preview is None:
            self.map_preview = MapPreviewDialog(self, self.services.map_analyzer)
        self.map_preview.show_patterns(pattern_ids, index)

    def show_tooltip(self, owner: QWidget, text: str, global_pos, rich: bool = False) -> None:
        if hasattr(self, "floating_tooltip"):
            self.floating_tooltip.show_for(owner, text, global_pos, rich=rich)

    def hide_tooltip(self, owner: QWidget | None = None) -> None:
        if hasattr(self, "floating_tooltip"):
            self.floating_tooltip.hide_for(owner)

    def toggle_maximize(self) -> None:self.showNormal() if self.isMaximized() else self.showMaximized()

    def resizeEvent(self,event) -> None:
        super().resizeEvent(event); w,h=self.width(),self.height(); edge=6; corner=10
        geometries=[(corner,0,w-2*corner,edge),(w-edge,corner,edge,h-2*corner),(corner,h-edge,w-2*corner,edge),(0,corner,edge,h-2*corner),(0,0,corner,corner),(w-corner,0,corner,corner),(w-corner,h-corner,corner,corner),(0,h-corner,corner,corner)]
        for handle,geometry in zip(self.handles,geometries):handle.setGeometry(*geometry);handle.raise_()
        self.particle_overlay.setGeometry(self.rect());self.particle_overlay.raise_();self._position_toast()
        if hasattr(self,"toast") and self.toast.isVisible():self.toast.raise_()
        if hasattr(self,"floating_tooltip") and self.floating_tooltip.isVisible():self.floating_tooltip.raise_()

    def changeEvent(self,event) -> None:
        super().changeEvent(event)
        if event.type()==QEvent.Type.WindowStateChange:
            self.particle_overlay.suspend() if self.isMinimized() else self.particle_overlay.resume()
