from __future__ import annotations

import json
import re
import traceback

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QDialog, QFrame, QHBoxLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout, QWidget

from app.gui.theme import make_style, time_palette


class AppDialog(QDialog):
    """Frameless modal dialog that follows the application's visual language."""

    def __init__(
        self,
        parent: QWidget | None,
        title_text: str,
        message: str,
        *,
        kind: str = "warning",
        detail: str = "",
        log_path: str = "",
        confirm_text: str = "确定",
        cancel_text: str = "",
        open_url: str = "",
        input_placeholder: str = "",
    ):
        super().__init__(parent)
        self.setModal(True)
        self.setWindowFlags(Qt.WindowType.Dialog | Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setObjectName("appDialog")
        self.setMinimumWidth(500)
        self.setMaximumWidth(760)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(12, 12, 12, 12)
        panel = QFrame()
        panel.setObjectName("appDialogPanel")
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(24, 21, 24, 20)
        layout.setSpacing(14)
        outer.addWidget(panel)

        header = QHBoxLayout()
        mark = QLabel("!" if kind in {"warning", "error"} else ("?" if kind == "question" else "✓"))
        mark.setObjectName("dialogMark")
        mark.setProperty("tone", kind)
        mark.setFixedSize(30, 30)
        mark.setAlignment(Qt.AlignmentFlag.AlignCenter)
        header.addWidget(mark)
        heading_label = QLabel(title_text.translate(str.maketrans("\uFF08\uFF09", "()")))
        heading_label.setObjectName("dialogTitle")
        header.addWidget(heading_label, 1)
        layout.addLayout(header)

        message_label = QLabel(message.translate(str.maketrans("\uFF08\uFF09", "()")))
        message_label.setObjectName("dialogMessage")
        message_label.setTextFormat(Qt.TextFormat.PlainText)
        message_label.setWordWrap(True)
        message_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        layout.addWidget(message_label)
        if detail:
            detail_label = QLabel(detail.translate(str.maketrans("\uFF08\uFF09", "()")))
            detail_label.setObjectName("dialogDetail")
            detail_label.setTextFormat(Qt.TextFormat.PlainText)
            detail_label.setWordWrap(True)
            detail_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            layout.addWidget(detail_label)
        self.input: QLineEdit | None = None
        if input_placeholder:
            self.input = QLineEdit()
            self.input.setPlaceholderText(input_placeholder)
            layout.addWidget(self.input)

        actions = QHBoxLayout()
        actions.addStretch(1)
        if log_path:
            log_button = QPushButton("打开报错日志")
            log_button.setObjectName("dialogSecondary")
            log_button.setProperty("rectangular", kind == "error")
            log_button.clicked.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(log_path)))
            actions.addWidget(log_button)
        if cancel_text:
            cancel = QPushButton(cancel_text)
            cancel.setObjectName("dialogSecondary")
            cancel.clicked.connect(self.reject)
            actions.addWidget(cancel)
        confirm = QPushButton(confirm_text)
        confirm.setObjectName("primary")
        confirm.setProperty("rectangular", kind == "error")
        confirm.clicked.connect(lambda: (QDesktopServices.openUrl(QUrl(open_url)) if open_url else None, self.accept()))
        actions.addWidget(confirm)
        self.confirm_button = confirm
        layout.addLayout(actions)

        if parent is None:
            self.setStyleSheet(make_style("white", time_palette()))


def show_app_dialog(
    parent: QWidget | None,
    title_text: str,
    message: str,
    *,
    kind: str = "warning",
    detail: str = "",
    log_path: str = "",
    confirm_text: str = "确定",
    cancel_text: str = "",
    open_url: str = "",
) -> bool:
    dialog = AppDialog(parent, title_text, message, kind=kind, detail=detail, log_path=log_path,
                       confirm_text=confirm_text, cancel_text=cancel_text, open_url=open_url)
    return dialog.exec() == QDialog.DialogCode.Accepted


def clean_error_message(message: str) -> str:
    text = str(message or "未知错误").strip()
    if text.startswith("{"):
        try:
            payload = json.loads(text)
            text = str(payload.get("error") or payload.get("message") or text)
        except (TypeError, ValueError, json.JSONDecodeError):
            pass
    return text.replace("\\u0027", "'").strip()


def exception_payload(exc: BaseException) -> dict[str, str]:
    return {
        "message": str(exc),
        "type": type(exc).__name__,
        "traceback": traceback.format_exc(),
    }


def player_action_label(label: str) -> str:
    return {
        "载入本地数据": "启动软件并读取本地资料",
        "解析并检测存档": "读取并检查存档",
        "读取存档 ID": "读取被覆盖存档的 Steam ID",
        "替换当前 SteamID": "替换存档中的 Steam ID",
        "恢复到本机": "用备份恢复本机存档",
        "覆盖到其他存档": "用工作区存档覆盖所选存档",
        "恢复备份": "用备份恢复存档",
        "检查原版文件": "检查游戏原版参数文件",
        "生成隔离 Mod": "生成诚实商人 Mod",
        "热应用": "把诚实商人修改写入当前游戏",
        "热更新当前游戏": "把诚实商人修改写入当前游戏",
        "保存修改": "保存诚实商人修改",
        "启动 Mod": "生成并启动诚实商人 Mod",
        "停止游戏": "关闭由本软件启动的游戏",
        "刷新容器": "检查诚实商人运行状态",
        "处理界面操作": "操作软件界面",
    }.get(str(label), str(label or "当前操作"))


def error_key_lines(payload: dict, limit: int = 5) -> list[str]:
    candidates: list[str] = []
    message = clean_error_message(str(payload.get("message") or "未知错误"))
    candidates.extend(line.strip() for line in message.splitlines() if line.strip())
    trace_lines = [line.strip() for line in str(payload.get("traceback") or "").splitlines() if line.strip()]
    file_line = next((line for line in reversed(trace_lines) if line.startswith("File ")), "")
    if file_line:
        candidates.append(file_line)
    if trace_lines:
        candidates.append(trace_lines[-1])

    result: list[str] = []
    for line in candidates:
        compact = re.sub(r"\s+", " ", line)
        if compact and compact not in result:
            result.append(compact[:240] + ("…" if len(compact) > 240 else ""))
        if len(result) >= limit:
            break
    return result or ["未取得具体异常信息，请打开完整报错日志。"]


def error_cause_hints(message: str) -> list[str]:
    text = clean_error_message(message)
    folded = text.casefold()
    if "0x8007007e" in folded or "dll" in folded:
        return [
            "发布目录可能不完整，依赖 DLL 没有与程序放在一起。",
            "安全软件可能隔离了程序依赖文件。",
            "程序与依赖组件的位数或版本可能不一致。",
        ]
    if "没有找到黑夜君临游戏目录" in text or "未检测到黑夜君临" in text or "nightreign.exe" in folded:
        return [
            "游戏可能尚未安装，或 Steam 游戏库位置已经移动。",
            "软件中保存的游戏路径可能失效，请重新选择 nightreign.exe。",
        ]
    if any(key in folded for key in ("checksum", "decode", "json", "存档损坏", "解析存档")):
        return [
            "所选文件可能不是受支持的存档，或文件内容已经损坏。",
            "游戏更新后数据格式可能发生变化，当前版本的软件尚未适配。",
            "存档可能仍被游戏或同步程序写入，导致读取到不完整内容。",
        ]
    if any(key in folded for key in ("regulation", "manifest", "sha-256", "隔离容器不完整", "基线")):
        return [
            "发布目录或诚实商人容器可能不完整，部分文件被移动或修改。",
            "原版 regulation.bin 版本可能与当前软件预期不一致。",
            "安全软件可能隔离了参数文件或生成组件。",
        ]
    if any(key in folded for key in ("openprocess", "readprocessmemory", "writeprocessmemory", "pid", "热更新", "memory")):
        return [
            "游戏可能没有由本软件启动，或游戏进程已经重启，原会话已失效。",
            "当前权限可能不足以访问游戏进程，或安全软件阻止了内存操作。",
            "游戏更新后参数位置可能变化，当前版本的软件尚未适配。",
        ]
    if any(key in folded for key in ("permission", "access is denied", "拒绝访问", "used by another process", "占用")):
        return [
            "目标文件可能正被游戏、Steam 云同步或其他程序占用。",
            "当前用户可能没有该目录的读写权限。",
            "安全软件可能阻止了文件读取、替换或生成。",
        ]
    if any(key in folded for key in ("no space", "disk full", "磁盘空间", "空间不足")):
        return ["目标磁盘空间可能不足。", "目标目录可能只读或当前用户没有写入权限。"]
    if any(key in folded for key in ("timed out", "timeout", "超时")):
        return [
            "游戏、参数引擎或 Mod 启动器可能没有响应。",
            "磁盘读取、Steam 启动或安全软件扫描可能耗时过长。",
        ]
    if any(key in folded for key in ("http", "connection", "network", "网络", "连接")):
        return ["当前网络可能不可用或不稳定。", "防火墙、代理或服务端状态可能阻止了连接。"]
    return [
        "相关文件可能被移动、修改或被其他程序占用。",
        "输入数据或游戏版本可能超出当前软件支持范围。",
        "打开完整报错日志可取得调用位置，便于进一步排查。",
    ]
