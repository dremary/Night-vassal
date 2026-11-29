from __future__ import annotations
import math
import html
import json
import os
import random
import re
import traceback
from datetime import datetime
from PySide6.QtCore import QPointF, QRectF, Qt, QUrl
from PySide6.QtGui import QColor, QDesktopServices, QFont, QLinearGradient, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QButtonGroup, QHBoxLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout, QWidget
from app.services import AppServices
from app.gui.theme import CONTROL_RADIUS, time_palette
from app.gui.widgets import BasePage, SwitchButton, card, heading, primary, scroll_page, title_with_icon


class ThemeSwatch(QPushButton):
    """A background choice painted in its real colors; the auto swatch spans the day and marks now."""

    def __init__(self, text: str, mode: str):
        super().__init__(text)
        self.setObjectName("themeSwatch")
        self.setCheckable(True)
        self.setProperty("value", mode)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedSize(150 if mode == "auto" else 76, 38)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        mode = str(self.property("value"))
        if mode == "auto":
            gradient = QLinearGradient(rect.topLeft(), rect.topRight())
            for hour in range(25):
                gradient.setColorAt(hour / 24, QColor(time_palette("auto", datetime(2000, 1, 1, hour % 24))["backdrop"][0]))
        else:
            first, _middle, last = time_palette(mode)["backdrop"]
            gradient = QLinearGradient(rect.topLeft(), rect.bottomRight())
            gradient.setColorAt(0, QColor(first))
            gradient.setColorAt(1, QColor(last))
        painter.setBrush(gradient)
        painter.setPen(QPen(QColor(time_palette()["border"]), 2) if self.isChecked()
                       else QPen(QColor(255, 255, 255, 90 if self.underMouse() else 44), 1))
        painter.drawRoundedRect(rect, CONTROL_RADIUS, CONTROL_RADIUS)
        if mode == "auto":
            now = datetime.now()
            x = rect.left() + rect.width() * (now.hour * 60 + now.minute) / 1440
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor("#ffffff"))
            painter.drawPolygon(QPolygonF([QPointF(x - 5, rect.top()), QPointF(x + 5, rect.top()), QPointF(x, rect.top() + 7)]))
        font = QFont(self.font())
        font.setBold(True)
        painter.setFont(font)
        painter.setPen(QColor("#ffffff"))
        painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, ("✓ " if self.isChecked() else "") + self.text())


class SettingsPage(BasePage):
    def __init__(self, window: "NativeWindow"):
        super().__init__(window)
        area, body, outer = scroll_page()
        body.setMaximumWidth(880)
        QVBoxLayout(self).addWidget(area)
        outer.addWidget(title_with_icon(
            "设置", "MENU_MAP_172.png", window.root,
            "界面选项会立即预览，点击保存后写入本机配置。"))

        profile = card()
        profile_layout = QVBoxLayout(profile)
        profile_layout.setContentsMargins(24, 20, 24, 20)
        profile_layout.setSpacing(15)
        profile_layout.addWidget(heading("基本信息"))
        name_row = QHBoxLayout()
        name_row.addWidget(QLabel("称呼"))
        name_row.addStretch(1)
        self.nickname = QLineEdit()
        self.nickname.setFixedWidth(280)
        self.nickname.setPlaceholderText("player")
        name_row.addWidget(self.nickname)
        profile_layout.addLayout(name_row)
        auto_row = QHBoxLayout()
        auto_row.addWidget(QLabel("自动识别称呼"))
        auto_row.addStretch(1)
        self.auto_player = SwitchButton()
        self.auto_player.setToolTip(
            "开启后，启动时扫描本机存档，使用游玩时间最长的角色名替换称呼；"
            "没有检测到存档时使用上方“称呼”字段。")
        auto_row.addWidget(self.auto_player)
        profile_layout.addLayout(auto_row)
        outer.addWidget(profile)

        merchant_info = card()
        merchant_info_layout = QHBoxLayout(merchant_info)
        merchant_info_layout.setContentsMargins(24, 16, 24, 16)
        merchant_info_layout.addWidget(QLabel("诚实商人免责声明"))
        merchant_info_layout.addStretch()
        disclaimer = QPushButton("查看免责声明")
        disclaimer.clicked.connect(lambda: self.window_ref.show_merchant_disclaimer())
        merchant_info_layout.addWidget(disclaimer)
        outer.addWidget(merchant_info)

        appearance = card()
        appearance_layout = QVBoxLayout(appearance)
        appearance_layout.setContentsMargins(24, 20, 24, 20)
        appearance_layout.setSpacing(15)
        appearance_layout.addWidget(heading("界面外观"))
        surface_row = QHBoxLayout()
        surface_row.addWidget(QLabel("框体底色"))
        surface_row.addStretch(1)
        self.surface_group, surface_tabs = self._segments((("白色", "white"), ("黑色", "black")))
        self.surface_group.buttonClicked.connect(lambda _button: self.preview_surface())
        surface_row.addWidget(surface_tabs)
        appearance_layout.addLayout(surface_row)
        transparent_row = QHBoxLayout()
        transparent_row.addWidget(QLabel("透明卡片(保留边框)"))
        transparent_row.addStretch(1)
        self.transparent_cards = SwitchButton()
        self.transparent_cards.toggled.connect(self.preview_transparent)
        transparent_row.addWidget(self.transparent_cards)
        appearance_layout.addLayout(transparent_row)
        period_row = QHBoxLayout()
        period_row.addWidget(QLabel("三时段背景"))
        period_row.addStretch(1)
        self.theme_group = QButtonGroup(self)
        self.theme_group.setExclusive(True)
        for label, mode in (("跟随时间", "auto"), ("上午", "morning"), ("下午", "afternoon"), ("夜间", "night")):
            swatch = ThemeSwatch(label, mode)
            self.theme_group.addButton(swatch)
            period_row.addWidget(swatch)
        self.theme_group.buttonClicked.connect(self.set_theme)
        appearance_layout.addLayout(period_row)
        outer.addWidget(appearance)

        effects = card()
        effects_layout = QVBoxLayout(effects)
        effects_layout.setContentsMargins(24, 20, 24, 20)
        effects_layout.setSpacing(15)
        effects_layout.addWidget(heading("视觉效果"))
        particle_row = QHBoxLayout()
        particle_row.addWidget(QLabel("动态粒子"))
        particle_row.addStretch(1)
        self.particles = SwitchButton()
        particle_row.addWidget(self.particles)
        effects_layout.addLayout(particle_row)
        amount_row = QHBoxLayout()
        amount_row.addWidget(QLabel("粒子数量"))
        amount_row.addStretch(1)
        self.amount_group, amount_tabs = self._segments((("简洁", "minimal"), ("标准", "standard"), ("丰富", "rich")))
        amount_row.addWidget(amount_tabs)
        effects_layout.addLayout(amount_row)
        motion_row = QHBoxLayout()
        motion_row.addWidget(QLabel("飘散速度"))
        motion_row.addStretch(1)
        self.motion_group, motion_tabs = self._segments((("舒缓", "calm"), ("标准", "standard"), ("迅速", "swift")))
        motion_row.addWidget(motion_tabs)
        effects_layout.addLayout(motion_row)
        outer.addWidget(effects)

        copyright_card = card()
        copyright_layout = QVBoxLayout(copyright_card)
        copyright_layout.setContentsMargins(24, 20, 24, 20)
        copyright_layout.setSpacing(15)
        copyright_layout.addWidget(heading("版权与许可"))
        self.copyright_notice = QLabel(
            "本软件代码采用 AGPL-3.0 许可证。\n\n"
            "本项目使用的游戏图标、地图、角色图片及其他游戏素材，版权均属于其合法权利人。"
            "本项目为非官方工具，与 FromSoftware、Bandai Namco Entertainment 无隶属或官方认可关系。\n\n"
            "软件开源许可证不授予游戏素材的额外使用权；此声明不代表取得其再分发许可。")
        self.copyright_notice.setObjectName("copyrightNotice")
        self.copyright_notice.setWordWrap(True)
        self.copyright_notice.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        copyright_layout.addWidget(self.copyright_notice)
        license_actions = QHBoxLayout()
        license_actions.addStretch(1)
        self.licenses_button = QPushButton("查看许可证文件")
        self.licenses_button.clicked.connect(lambda: QDesktopServices.openUrl(
            QUrl.fromLocalFile(str(self.window_ref.root / "third_party" / "licenses"))))
        license_actions.addWidget(self.licenses_button)
        copyright_layout.addLayout(license_actions)
        outer.addWidget(copyright_card)

        footer = QHBoxLayout()
        self.save_state = QLabel()
        self.save_state.setObjectName("muted")
        footer.addWidget(self.save_state)
        footer.addStretch(1)
        reset = QPushButton("恢复默认")
        reset.setObjectName("dangerText")
        reset.clicked.connect(self.reset_defaults)
        save = primary("保存设置")
        save.clicked.connect(self.save)
        footer.addWidget(reset)
        footer.addWidget(save)
        outer.addLayout(footer)
        outer.addStretch()

    @staticmethod
    def _segments(options: tuple[tuple[str, str], ...]) -> tuple[QButtonGroup, QWidget]:
        group = QButtonGroup()
        group.setExclusive(True)
        holder = QWidget()
        holder.setObjectName("modeTabs")
        row = QHBoxLayout(holder)
        row.setContentsMargins(2, 2, 2, 2)
        row.setSpacing(2)
        for text, value in options:
            button = QPushButton(text)
            button.setObjectName("modeTab")
            button.setCheckable(True)
            button.setProperty("value", value)
            button.setFixedWidth(66)
            group.addButton(button)
            row.addWidget(button)
        return group, holder

    @staticmethod
    def _select(group: QButtonGroup, value: str) -> None:
        for button in group.buttons():
            button.setChecked(button.property("value") == value)

    @staticmethod
    def _value(group: QButtonGroup) -> str:
        checked = group.checkedButton()
        return str(checked.property("value")) if checked else "standard"

    def set_services(self, services: AppServices, boot: dict) -> None:
        super().set_services(services, boot)
        data = boot["settings"]
        self.nickname.setText(data.get("nickname", "player"))
        self.auto_player.setChecked(data.get("autoPlayerFromSave", True))
        self.particles.setChecked(data.get("particles", True))
        self.transparent_cards.setChecked(data.get("transparentCards", True))
        self._select(self.amount_group, data.get("particleAmount", "rich"))
        self._select(self.motion_group, data.get("particleMotion", "swift"))
        self._select(self.surface_group, data.get("surfaceTone", "white"))
        self._select(self.theme_group, data.get("themeMode", "auto"))

    def set_theme(self, button) -> None:
        if self.services:
            self.window_ref.apply_visual_theme(self.services.save_settings({"themeMode": button.property("value")}), force=True)

    def preview_surface(self) -> None:
        self.window_ref.apply_visual_theme({"surfaceTone": self._value(self.surface_group)}, force=True)

    def preview_transparent(self, checked: bool) -> None:
        self.window_ref.apply_visual_theme({"transparentCards": bool(checked)}, force=True)

    def reset_defaults(self) -> None:
        self.nickname.setText("player")
        self.auto_player.setChecked(True)
        self.particles.setChecked(True)
        self.transparent_cards.setChecked(True)
        self._select(self.amount_group, "rich")
        self._select(self.motion_group, "swift")
        self._select(self.surface_group, "white")
        self._select(self.theme_group, "auto")
        self.set_theme(self.theme_group.checkedButton())
        self.preview_surface()

    def save(self) -> None:
        if not self.services:
            return
        settings = self.services.save_settings({
            "nickname": self.nickname.text().strip() or "player",
            "autoPlayerFromSave": self.auto_player.isChecked(),
            "particles": self.particles.isChecked(),
            "transparentCards": self.transparent_cards.isChecked(),
            "particleAmount": self._value(self.amount_group),
            "particleMotion": self._value(self.motion_group),
            "surfaceTone": self._value(self.surface_group),
            "themeMode": self._value(self.theme_group),
        })
        self.window_ref.apply_visual_theme(settings, force=True)
        self.window_ref.particle_overlay.apply_settings(settings)
        self.window_ref.relic_page.nickname = self.services.display_name()
        self.window_ref.relic_page.update_time(datetime.now())
        self.window_ref.notify("设置已保存")
