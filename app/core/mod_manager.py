from __future__ import annotations

import hashlib
import io
import json
import os
import subprocess
import sys
import time
from contextlib import redirect_stdout
from datetime import datetime
from pathlib import Path

from app.core.game_resources import GameResources


class ModManager:
    """Own the project-local me3 container and never writes to the game directory."""

    # Supported game regulation.bin digests; the merchant data and nr_reload offsets match these.
    REGULATION_VERSIONS = {
        "876a3ca279a4561d0c69f81fe5e510c75c59ab9a8a201694f8cf4a42c91e0268": "10350000",
    }

    @staticmethod
    def _no_window_flags() -> int:
        """Children of this windowed app must never allocate a console window."""
        return subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0

    def __init__(self, project_root: Path, data_root: Path, game_resources: GameResources):
        self.root = project_root.resolve()
        self.game_resources = game_resources
        # Bundled me3 is read from the project root; everything the container writes lives under data_root.
        self.container = data_root.resolve() / "merchant_container"
        me3_root = self.root / "merchant_container" / "me3"
        self.mod_dir = self.container / "generated" / "mod"
        self.profile_dir = self.container / "profiles"
        self.state_dir = self.container / "state"
        self.me3_state_dir = self.state_dir / "me3-profiles"
        self.session_local_dir = self.state_dir / "localappdata"
        self.session_roaming_dir = self.state_dir / "appdata"
        self.session_temp_dir = self.state_dir / "temp"
        self.logs_dir = self.container / "logs"
        self.me3_exe = me3_root / "bin" / "me3.exe"
        self.me3_host = me3_root / "bin" / "me3_mod_host.dll"
        self.me3_launcher = me3_root / "bin" / "me3-launcher.exe"
        self.me3_config = me3_root / "config" / "me3.toml"
        for path in (self.mod_dir, self.profile_dir, self.state_dir, self.me3_state_dir, self.logs_dir,
                     self.session_local_dir, self.session_roaming_dir, self.session_temp_dir):
            path.mkdir(parents=True, exist_ok=True)

    @staticmethod
    def _sha256(path: Path) -> str:
        digest = hashlib.sha256()
        with path.open("rb") as stream:
            for block in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(block)
        return digest.hexdigest()

    def _contained(self, path: Path) -> Path:
        resolved = path.resolve()
        if resolved != self.container and self.container not in resolved.parents:
            raise RuntimeError(f"拒绝访问容器外路径：{resolved}")
        return resolved

    def _require_me3(self) -> None:
        required = [self.me3_exe, self.me3_host, self.me3_launcher, self.me3_config]
        missing = [str(path) for path in required if not path.is_file()]
        if missing:
            raise FileNotFoundError("缺少 me3 组件，请使用完整的发布包：" + "；".join(missing))

    def _baseline(self) -> tuple[Path, str]:
        """Return the installed game's regulation.bin (read-only input) and its supported digest."""
        path = self.game_resources.require_game() / "regulation.bin"
        if not path.is_file():
            raise FileNotFoundError("游戏目录中没有 regulation.bin")
        digest = self._sha256(path)
        if digest not in self.REGULATION_VERSIONS:
            raise RuntimeError("游戏的 regulation.bin 不是本工具支持的版本(可能已更新或被其他 Mod 替换)；已停止生成")
        return path, digest

    def status(self) -> dict:
        game = self.game_resources.detect_game()
        baseline = game / "regulation.bin" if game else None
        digest = self._sha256(baseline) if baseline and baseline.is_file() else ""
        output = self.mod_dir / "regulation.bin"
        return {
            "ready": digest in self.REGULATION_VERSIONS, "container": str(self.container),
            "baseline": str(baseline or ""), "baselineSha256": digest,
            "regulationVersion": self.REGULATION_VERSIONS.get(digest, "不受支持" if digest else "未检测到游戏"),
            "generated": output.is_file(),
            "generatedPath": str(output), "generatedSha256": self._sha256(output) if output.is_file() else None,
            "externalWrites": False,
        }

    def is_running(self) -> bool:
        record_path = self.state_dir / "launch.json"
        if not record_path.is_file():
            return False
        try:
            record = json.loads(record_path.read_text(encoding="utf-8"))
            processes = self._process_snapshot()
            game_pid = int(record.get("gamePid") or 0)
            if game_pid and self._snapshot_matches(processes, game_pid, {"nightreign.exe"}):
                return True
            return self._snapshot_matches(processes, int(record["launcherPid"]), {"me3.exe", "me3-launcher.exe"})
        except (OSError, ValueError, KeyError, json.JSONDecodeError):
            return False

    def reset_generated(self) -> dict:
        """Regenerate the mod file from the game's untouched regulation.bin."""
        return self.generate([])

    def write_changes(self, changes: list[dict], filename: str = "merchant-changes.json") -> Path:
        normalized = []
        for change in changes:
            param = change.get("param")
            if param not in ("ItemTableParam", "AttachEffectTableParam", "ShopLineupParam", "EquipParamAntique"):
                raise ValueError(f"不支持的 param：{param}")
            field = str(change.get("field", "value" if param == "ShopLineupParam" else "chanceWeight"))
            allowed_fields = {"ShopLineupParam": {"value"}, "ItemTableParam": {"chanceWeight"},
                              "AttachEffectTableParam": {"chanceWeight", "chanceWeight_dlc"},
                              "EquipParamAntique": {f"attachEffectTableId_{suffix}" for suffix in
                                                    ("1", "2", "3", "curse1", "curse2", "curse3")}}
            if field not in allowed_fields[param]:
                raise ValueError(f"不支持的权重字段：{field}")
            value = int(change["value"])
            minimum, maximum = (-1, 2**31 - 1) if param == "EquipParamAntique" else (0, 32767 if field == "chanceWeight_dlc" else 65535)
            if not minimum <= value <= maximum:
                raise ValueError(f"权重越界：{value}")
            item = {"param": param, "rowId": int(change["rowId"]), "field": field, "value": value}
            if change.get("matchField"):
                item.update({"matchField": str(change["matchField"]), "matchValue": int(change["matchValue"])})
            normalized.append(item)
        path = self._contained(self.state_dir / filename)
        path.write_text(json.dumps(normalized, ensure_ascii=False, indent=2), encoding="utf-8")
        return path

    def generate(self, changes: list[dict]) -> dict:
        from app.core.regulation import apply_changes

        baseline, before = self._baseline()
        changes_path = self.write_changes(changes)
        output = self._contained(self.mod_dir / "regulation.bin")
        result = apply_changes(baseline, output, json.loads(changes_path.read_text(encoding="utf-8")))
        if self._sha256(baseline) != before:
            raise RuntimeError("生成后原版文件发生变化；已停止")
        profile = self.write_profile()
        receipt = {
            "createdAt": datetime.now().isoformat(timespec="seconds"), "baselinePath": str(baseline),
            "baselineSha256": before,
            "outputSha256": self._sha256(output), "changeCount": len(changes), "result": result,
        }
        receipt_path = self._contained(self.state_dir / "last-generation.json")
        receipt_path.write_text(json.dumps(receipt, ensure_ascii=False, indent=2), encoding="utf-8")
        return {**result, "profile": str(profile), "changeFile": str(changes_path),
                "receipt": str(receipt_path), "baselineUnchanged": True, "outputSha256": receipt["outputSha256"]}

    def write_profile(self) -> Path:
        profile = self._contained(self.profile_dir / "nightvassal.me3")
        profile.write_text(
            "profileVersion = 'v1'\nname = 'Nightvassal 诚实商人隔离方案'\nstart_online = false\n\n"
            "[[supports]]\ngame = 'nightreign'\n\n[[packages]]\n"
            f"path = '{self.mod_dir.as_posix()}'\n", encoding="utf-8")
        return profile

    def hot_apply(self, changes: list[dict]) -> dict:
        # ItemTable, AttachEffectTable and ShopLineup are all present in the
        # same live parameter repository. Price writes use ShopLineup.value.
        live_changes = list(changes)
        if not live_changes:
            raise ValueError("当前方案没有可热更新的变更")
        path = self.write_changes(live_changes, "hot-changes.json")
        launch_record = self.state_dir / "launch.json"
        if not launch_record.is_file():
            raise RuntimeError("只有从本容器启动游戏后才能热应用；当前没有容器启动记录")
        record = json.loads(launch_record.read_text(encoding="utf-8"))
        game_pid = int(record.get("gamePid") or 0)
        if not game_pid or not self._process_is(game_pid, {"nightreign.exe"}):
            raise RuntimeError("没有确认到本容器启动的游戏进程；为避免修改外部游戏进程，已拒绝热应用")
        pid_args = ["--pid", str(game_pid)]
        if getattr(sys, "frozen", False):
            from app.core import nr_reload

            previous = sys.argv
            output = io.StringIO()
            try:
                sys.argv = ["nr_reload", "--apply", str(path), *pid_args]
                with redirect_stdout(output):
                    code = nr_reload.main()
            finally:
                sys.argv = previous
            text = output.getvalue().strip()
            if code:
                self._write_hot_receipt(False, text or "热应用失败", len(live_changes))
                raise RuntimeError(text or "热应用失败")
        else:
            reloader = self.root / "app" / "core" / "nr_reload.py"
            proc = subprocess.run([sys.executable, str(reloader), "--apply", str(path), *pid_args], cwd=self.container,
                                  capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60,
                                  creationflags=self._no_window_flags())
            if proc.returncode:
                failure = proc.stdout.strip() or proc.stderr.strip()
                self._write_hot_receipt(False, failure, len(live_changes))
                raise RuntimeError(failure)
            text = proc.stdout.strip()
        self._write_hot_receipt(True, text, len(live_changes))
        return {"applied": True, "memoryVerified": True, "output": text, "changeFile": str(path),
                "appliedChanges": len(live_changes), "pricesRequireRegeneration": False}

    def _write_hot_receipt(self, success: bool, output: str, count: int) -> None:
        path = self._contained(self.state_dir / "last-hot-apply.json")
        path.write_text(json.dumps({
            "createdAt": datetime.now().isoformat(timespec="seconds"), "success": success,
            "changeCount": count, "output": output,
        }, ensure_ascii=False, indent=2), encoding="utf-8")

    def launch_command(self, require_generated: bool = True, game_executable: str | Path | None = None) -> list[str]:
        self._require_me3()
        if require_generated and not (self.mod_dir / "regulation.bin").is_file():
            raise FileNotFoundError("请先在隔离容器内生成 regulation mod")
        profile = self.write_profile()
        command = [str(self.me3_exe), "--config-file", str(self.me3_config),
                   "--profile-dir", str(self.me3_state_dir), "--crash-reporting=false", "launch",
                   "-p", str(profile), "-g", "nightreign"]
        if game_executable:
            command.extend(["--exe", str(Path(game_executable).resolve())])
        return command

    def launch(self, game_executable: str | Path | None = None) -> dict:
        command = self.launch_command(game_executable=game_executable)
        existing_game_pids = self._process_ids("nightreign.exe")
        environment = os.environ.copy()
        environment.update({"LOCALAPPDATA": str(self.session_local_dir),
                            "APPDATA": str(self.session_roaming_dir),
                            "TEMP": str(self.session_temp_dir), "TMP": str(self.session_temp_dir)})
        stdout_log = (self.logs_dir / "me3-stdout.log").open("a", encoding="utf-8")
        stderr_log = (self.logs_dir / "me3-stderr.log").open("a", encoding="utf-8")
        process = subprocess.Popen(command, cwd=self.container, env=environment, stdout=stdout_log, stderr=stderr_log,
                                   creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0)
        stdout_log.close()
        stderr_log.close()
        game_pid = 0
        if sys.platform == "win32":
            # Only a game process that appeared after this launch belongs to it.
            # me3 creates the game before it can exit, so one check after its
            # exit still finds a game it started.
            deadline = time.monotonic() + 120
            while True:
                exited = process.poll() is not None
                candidates = self._process_ids("nightreign.exe") - existing_game_pids
                if candidates:
                    game_pid = max(candidates)
                    break
                if exited or time.monotonic() > deadline:
                    break
                time.sleep(0.25)
        record = {"launcherPid": process.pid, "startedAt": datetime.now().isoformat(timespec="seconds"),
                  "command": command, "container": str(self.container),
                  "sessionData": str(self.state_dir), "environmentIsolated": True}
        if game_pid:
            record["gamePid"] = game_pid
        (self.state_dir / "launch.json").write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
        return {"started": True, "pid": game_pid or process.pid, "launcherPid": process.pid,
                "gamePid": game_pid or None, "command": command, "isolated": True}

    @staticmethod
    def _owned_launcher_running(pid: int) -> bool:
        return ModManager._process_is(pid, {"me3.exe", "me3-launcher.exe"})

    @staticmethod
    def _process_snapshot() -> dict[int, str]:
        if sys.platform != "win32":
            return {}
        try:
            from app.core.nr_reload import process_snapshot
            return process_snapshot()
        except Exception:
            return {}

    @staticmethod
    def _snapshot_matches(processes: dict[int, str], pid: int, names: set[str]) -> bool:
        return str(processes.get(int(pid), "")).casefold() in {name.casefold() for name in names}

    @staticmethod
    def _snapshot_ids(processes: dict[int, str], image_name: str) -> set[int]:
        wanted = image_name.casefold()
        return {pid for pid, name in processes.items() if name.casefold() == wanted}

    @staticmethod
    def _process_is(pid: int, names: set[str]) -> bool:
        return ModManager._snapshot_matches(ModManager._process_snapshot(), pid, names)

    @staticmethod
    def _process_ids(image_name: str) -> set[int]:
        return ModManager._snapshot_ids(ModManager._process_snapshot(), image_name)

    def stop_game(self) -> dict:
        if sys.platform != "win32":
            raise RuntimeError("关闭游戏功能仅支持 Windows")
        record_path = self.state_dir / "launch.json"
        if not record_path.is_file():
            raise RuntimeError("没有本容器创建的启动记录；为避免误伤外部进程，未执行关闭")
        record = json.loads(record_path.read_text(encoding="utf-8"))
        game_pid = int(record.get("gamePid") or 0)
        launcher_pid = int(record["launcherPid"])
        if game_pid and self._process_is(game_pid, {"nightreign.exe"}):
            pid = game_pid
        elif self._owned_launcher_running(launcher_pid):
            pid = launcher_pid
        else:
            raise RuntimeError("容器启动 PID 已失效或被复用；为避免关闭外部进程，未执行关闭")
        proc = subprocess.run(["taskkill", "/PID", str(pid), "/T"], capture_output=True, text=True,
                              encoding="utf-8", errors="replace", timeout=20,
                              creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0)
        if proc.returncode:
            raise RuntimeError("无法确认该容器启动的进程仍存在；为避免关闭外部游戏，未按进程名处理")
        return {"stopped": True, "pid": pid, "output": proc.stdout.strip()}
