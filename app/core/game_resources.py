from __future__ import annotations

import os
import re
import winreg
from pathlib import Path


STEAM_APP_ID = 2622380


class GameResources:
    """Locate the Nightreign install without changing game files."""

    def __init__(self, game_executable: str = ""):
        self._configured_executable: Path | None = None
        self._detected_executable: Path | None = None
        self._auto_detection_done = False
        if game_executable:
            try:
                self.set_game_executable(game_executable)
            except (FileNotFoundError, ValueError):
                pass

    @staticmethod
    def validate_game_executable(path: str | Path) -> Path:
        executable = Path(path).expanduser()
        if not executable.is_file():
            raise FileNotFoundError("选择的游戏 EXE 不存在")
        if executable.name.casefold() != "nightreign.exe":
            raise ValueError("请选择游戏目录中的 nightreign.exe")
        return executable.resolve()

    def set_game_executable(self, path: str | Path) -> Path:
        self._configured_executable = self.validate_game_executable(path)
        self._detected_executable = self._configured_executable
        self._auto_detection_done = True
        return self._configured_executable

    @staticmethod
    def _steam_library_paths(steam_root: Path) -> list[Path]:
        roots = [steam_root]
        library_file = steam_root / "steamapps" / "libraryfolders.vdf"
        try:
            text = library_file.read_text(encoding="utf-8", errors="ignore")
            for raw in re.findall(r'"path"\s+"([^"]+)"', text):
                candidate = Path(raw.replace("\\\\", "\\"))
                if candidate not in roots:
                    roots.append(candidate)
        except OSError:
            pass
        return roots

    @staticmethod
    def _registry_value(root: int, key: str, name: str) -> str:
        try:
            with winreg.OpenKey(root, key) as handle:
                return str(winreg.QueryValueEx(handle, name)[0])
        except OSError:
            return ""

    @classmethod
    def _install_candidates(cls) -> list[Path]:
        """Steam's uninstall entry first, then every library of the current Steam install."""
        candidates = []
        location = cls._registry_value(
            winreg.HKEY_LOCAL_MACHINE,
            rf"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\Steam App {STEAM_APP_ID}", "InstallLocation")
        if location:
            candidates.append(Path(location) / "Game")
        steam = cls._registry_value(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam", "SteamPath")
        if steam:
            candidates.extend(root / "steamapps" / "common" / "ELDEN RING NIGHTREIGN" / "Game"
                              for root in cls._steam_library_paths(Path(steam)))
        return candidates

    def detect_game(self) -> Path | None:
        if self._configured_executable and self._configured_executable.is_file():
            return self._configured_executable.parent
        if self._auto_detection_done:
            if self._detected_executable and self._detected_executable.is_file():
                return self._detected_executable.parent
            self._detected_executable = None
            return None
        game = next((path for path in self._install_candidates() if (path / "nightreign.exe").is_file()), None)
        self._detected_executable = (game / "nightreign.exe").resolve() if game else None
        self._auto_detection_done = True
        return game

    def game_executable(self) -> Path | None:
        game = self.detect_game()
        return (game / "nightreign.exe").resolve() if game else None

    @staticmethod
    def is_game_running() -> bool:
        if os.name != "nt":
            return False
        try:
            from app.core.nr_reload import find_process
            return bool(find_process("nightreign.exe"))
        except Exception:
            return False

    def require_game(self) -> Path:
        game = self.detect_game()
        if not game:
            raise FileNotFoundError("未检测到黑夜君临的 nightreign.exe，无法启动 Mod")
        return game

    def status(self) -> dict:
        game = self.detect_game()
        executable = (game / "nightreign.exe").resolve() if game else None
        return {
            "gameFound": bool(game),
            "gamePath": str(game or ""),
            "gameExecutable": str(executable or ""),
            "configured": bool(self._configured_executable),
            "gameRunning": self.is_game_running(),
        }
