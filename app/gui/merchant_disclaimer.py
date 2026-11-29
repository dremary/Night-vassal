from __future__ import annotations

import math
import time
from html import escape
from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QDialog, QFrame, QHBoxLayout, QLabel, QPushButton, QTextBrowser, QVBoxLayout, QWidget

from app.gui.widgets import SquareCheckBox


MERCHANT_DISCLAIMER = (
    "本功能通过内置me3与smithbox的部分功能，实现了自定义修改小壶商人的遗物权重。\n\n"
    "使用前请先关闭游戏。选择您想要的大颗遗物的颜色、词条、并通过下方的启动mod，"
    "便能以内置mod的方式启动游戏，此时小壶商人售卖的情景原石便为您定制的遗物词条。\n\n"
    "本功能支持热更新，即在“通过本功能启动的游戏中”实时修改你想要的词条并热更新，"
    "即可无需退出游戏直接继续购买。"
)
MERCHANT_WARNING = (
    "警告：本功能生成的一切遗物基于游戏的框架下，不支持生成不符合游戏遗物规律的遗物。"
    "冲突的遗物词条不会允许选取，理论上不会被官方查出并封禁。但是，使用高有效数、"
    "过于整齐的遗物等进行联机游玩，可能会为您带来不必要的社区纠纷，请您自行权衡。"
)


class MerchantDisclaimerDialog(QDialog):
    def __init__(self, parent: QWidget, root: Path, *, require_countdown: bool = True):
        super().__init__(parent, Qt.WindowType.Dialog | Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setWindowModality(Qt.WindowModality.WindowModal)
        self.setObjectName("appDialog")
        self.setFixedWidth(720)
        self._deadline = 0.0
        self._require_countdown = require_countdown
        outer = QVBoxLayout(self)
        outer.setContentsMargins(12, 12, 12, 12)
        panel = QFrame()
        panel.setObjectName("appDialogPanel")
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(24, 22, 24, 22)
        layout.setSpacing(18)
        outer.addWidget(panel)
        title = QLabel("诚实商人 · 免责声明")
        title.setObjectName("dialogTitle")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(title)
        message = QTextBrowser()
        message.setObjectName("merchantDisclaimerText")
        message.setOpenLinks(False)
        message.setStyleSheet(
            "QTextBrowser {font-size:16px; padding:12px; border:1px solid #666374; "
            "border-radius:0; background:rgba(0,0,0,35); color:#eeeaf5;}"
        )
        paragraphs = "".join(
            f'<p style="margin:0; text-indent:32px;">{escape(part)}</p>'
            for part in MERCHANT_DISCLAIMER.split("\n\n")
        )
        warning_path = (root / "app/ui/assets/warning.png").as_uri()
        warning = (
            f'<p style="margin:0; text-indent:32px; color:#ff8292;"><img src="{escape(warning_path)}" width="16" height="16"> '
            + escape(MERCHANT_WARNING) + "</p>"
        )
        message.setHtml(paragraphs + warning)
        layout.addWidget(message, 1)
        actions = QHBoxLayout()
        self.dismiss = SquareCheckBox("不再提示")
        self.dismiss.setVisible(require_countdown)
        actions.addWidget(self.dismiss)
        actions.addStretch()
        self.confirm_button = QPushButton("确认(7秒)" if require_countdown else "确认")
        self.confirm_button.setObjectName("primary")
        self.confirm_button.setEnabled(not require_countdown)
        self.confirm_button.clicked.connect(self.accept)
        actions.addWidget(self.confirm_button)
        layout.addLayout(actions)
        self._timer = QTimer(self)
        self._timer.setInterval(100)
        self._timer.timeout.connect(self._update_countdown)
        available = parent.screen().availableGeometry()
        self.setFixedHeight(min(510, available.height() - 50))

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if self._require_countdown and not self._deadline:
            self._deadline = time.monotonic() + 7
            self._timer.start()
            self._update_countdown()

    def _update_countdown(self) -> None:
        remaining = max(0, math.ceil(self._deadline - time.monotonic()))
        self.confirm_button.setText(f"确认({remaining}秒)" if remaining else "确认")
        self.confirm_button.setEnabled(remaining == 0)
        if not remaining:
            self._timer.stop()

    def accept(self) -> None:
        if self._require_countdown and (not self._deadline or time.monotonic() < self._deadline):
            return
        self._timer.stop()
        super().accept()

    def reject(self) -> None:
        self._timer.stop()
        super().reject()
