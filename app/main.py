from __future__ import annotations

import os
import sys
import tempfile
import traceback
from pathlib import Path

os.environ.setdefault("CRYPTOGRAPHY_OPENSSL_NO_LEGACY", "1")

from PySide6.QtCore import QLockFile, Qt
from PySide6.QtWidgets import QApplication

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.gui.dialogs import show_app_dialog
from app.gui.window import NativeWindow


PROJECT_ROOT = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[1])).resolve()
# Frozen builds keep bundled files in _internal and user data beside the executable.
DATA_ROOT = Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else PROJECT_ROOT


def _acquire_instance_lock() -> QLockFile | None:
    temp_dir = Path(os.environ.get("TEMP") or tempfile.gettempdir())
    temp_dir.mkdir(parents=True, exist_ok=True)
    lock = QLockFile(str(temp_dir / "nightvassal-instance.lock"))
    lock.setStaleLockTime(30_000)
    return lock if lock.tryLock(100) else None


def main() -> int:
    app = QApplication(sys.argv)
    app.setEffectEnabled(Qt.UIEffect.UI_AnimateCombo, False)
    app.setApplicationName("黑夜君临小助手")
    app.setOrganizationName("Nightvassal")
    lock = _acquire_instance_lock()
    if lock is None:
        show_app_dialog(None, "黑夜君临小助手已在运行", "请切换到已经打开的工具窗口。", kind="info")
        return 0
    window = NativeWindow(PROJECT_ROOT, DATA_ROOT)
    original_excepthook = sys.excepthook

    def report_unhandled(exc_type, exc, tb) -> None:
        if issubclass(exc_type, (KeyboardInterrupt, SystemExit)):
            original_excepthook(exc_type, exc, tb)
            return
        payload = {
            "message": str(exc),
            "type": exc_type.__name__,
            "traceback": "".join(traceback.format_exception(exc_type, exc, tb)),
        }
        try:
            window.show_task_error("处理界面操作", payload)
        except Exception:
            original_excepthook(exc_type, exc, tb)

    sys.excepthook = report_unhandled
    available = window.screen().availableGeometry()
    # Screens smaller than the default size, such as 1080p at 150% scaling, start maximized.
    if available.width() < window.width() or available.height() < window.height():
        window.showMaximized()
    else:
        window.show()
    exit_code = app.exec()
    lock.unlock()
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
