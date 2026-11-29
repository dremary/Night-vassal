from __future__ import annotations

import json
import shutil
import tempfile
import zipfile
from datetime import datetime
from pathlib import Path

from .savefile import parse_save, resign_steam_id


class SaveManager:
    LAUNCH_TAG = "启动备份"
    AUTOMATIC_CATEGORY = "自动备份"
    MANUAL_CATEGORY = "手动备份"
    # Always listed first and never renamed or deleted, so a first backup needs no setup.
    BUILTIN_CATEGORIES = (MANUAL_CATEGORY, AUTOMATIC_CATEGORY)
    LEGACY_CATEGORY = "未分类"

    def __init__(self, root: Path):
        self.root = root
        self.root.mkdir(parents=True, exist_ok=True)
        self.index_path = root / "slots.json"

    def _read_index(self) -> dict:
        if not self.index_path.exists():
            return {"categories": [], "slots": []}
        try:
            data = json.loads(self.index_path.read_text(encoding="utf-8"))
            return {
                "categories": list(data.get("categories") or []),
                "slots": list(data.get("slots") or []),
            }
        except (json.JSONDecodeError, OSError):
            return {"categories": [], "slots": []}

    def _write_index(self, data: dict) -> None:
        self.index_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

    @staticmethod
    def _safe_name(value: str, fallback: str) -> str:
        return "".join(ch for ch in str(value).strip() if ch not in '<>:"/\\|?*').strip() or fallback

    def list_categories(self) -> list[str]:
        data = self._read_index()
        result = [*self.BUILTIN_CATEGORIES]
        result += [str(value) for value in data["categories"] if str(value).strip() and str(value) not in result]
        for slot in data["slots"]:
            category = str(slot.get("category") or self.LEGACY_CATEGORY)
            if category not in result:
                result.append(category)
        return result

    def create_category(self, name: str) -> str:
        category = self._safe_name(name, "")
        if not category:
            raise ValueError("分类名不能为空")
        data = self._read_index()
        if any(value.casefold() == category.casefold() for value in self.list_categories()):
            raise ValueError("分类已经存在")
        data["categories"].append(category)
        self._write_index(data)
        return category

    def rename_category(self, old_name: str, new_name: str) -> str:
        old_category = str(old_name).strip()
        category = self._safe_name(new_name, "")
        if not old_category or not category:
            raise ValueError("分类名不能为空")
        if old_category in self.BUILTIN_CATEGORIES:
            raise ValueError("内置分类不能重命名")
        data = self._read_index()
        categories = self.list_categories()
        if old_category not in categories:
            raise KeyError("备份分类不存在")
        if old_category == category:
            return category
        if any(value.casefold() == category.casefold() for value in categories if value != old_category):
            raise ValueError("分类已经存在")

        old_dir = (self.root / old_category).resolve()
        new_dir = (self.root / category).resolve()
        root = self.root.resolve()
        if not old_dir.is_relative_to(root) or not new_dir.is_relative_to(root):
            raise ValueError("备份分类不在软件存储目录中")
        if new_dir.exists():
            raise ValueError("分类目录已经存在")
        if old_dir.exists():
            old_dir.rename(new_dir)
        for slot in data["slots"]:
            if str(slot.get("category") or self.LEGACY_CATEGORY) != old_category:
                continue
            stored = Path(slot["path"])
            try:
                relative = stored.resolve().relative_to(old_dir)
            except ValueError:
                relative = Path(self._safe_name(str(slot.get("name") or "备份"), "备份")) / stored.name
            slot["category"] = category
            slot["path"] = str(new_dir / relative)
        data["categories"] = [category if str(value) == old_category else value for value in data["categories"]]
        if category not in data["categories"]:
            data["categories"].append(category)
        self._write_index(data)
        return category

    def delete_category(self, name: str) -> dict:
        category = str(name).strip()
        if category in self.BUILTIN_CATEGORIES:
            raise ValueError("内置分类不能删除")
        data = self._read_index()
        if category not in self.list_categories():
            raise KeyError("备份分类不存在")
        root = self.root.resolve()
        category_dir = (self.root / category).resolve()
        if not category_dir.is_relative_to(root):
            raise ValueError("备份分类不在软件存储目录中，已拒绝删除")
        removed = [
            slot for slot in data["slots"]
            if str(slot.get("category") or self.LEGACY_CATEGORY) == category
        ]
        for slot in removed:
            stored = Path(slot["path"]).resolve()
            if not stored.is_relative_to(category_dir):
                raise ValueError("备份文件不在所选分类目录中，已拒绝删除")
        for slot in removed:
            stored = Path(slot["path"])
            if stored.exists():
                stored.unlink()
            parent = stored.parent
            while parent != category_dir.parent and parent.is_relative_to(category_dir):
                try:
                    parent.rmdir()
                except OSError:
                    break
                parent = parent.parent
        data["categories"] = [value for value in data["categories"] if str(value) != category]
        data["slots"] = [slot for slot in data["slots"] if slot not in removed]
        self._write_index(data)
        return {"category": category, "removed": len(removed)}

    def list_slots(self, category: str | None = None) -> list[dict]:
        data = self._read_index()
        result = []
        for slot in data["slots"]:
            slot_category = str(slot.get("category") or self.LEGACY_CATEGORY)
            if category is not None and slot_category != category:
                continue
            file = Path(slot["path"])
            result.append({**slot, "category": slot_category, "exists": file.exists(), "size": file.stat().st_size if file.exists() else 0})
        return sorted(result, key=lambda item: item.get("updatedAt", ""), reverse=True)

    def backup_before_launch(self, source: str | Path) -> dict:
        return self.create_slot(source, self.LAUNCH_TAG, category=self.AUTOMATIC_CATEGORY)

    def list_launch_backups(self) -> list[dict]:
        return [slot for slot in self.list_slots() if slot.get("name") == self.LAUNCH_TAG]

    def create_slot(self, source: str | Path, name: str, compressed: bool = False,
                    category: str = "") -> dict:
        source_path = Path(source)
        if not source_path.is_file():
            raise FileNotFoundError("请选择有效的 .sl2/.co2 存档")
        safe_name = self._safe_name(name, source_path.stem)
        safe_category = self._safe_name(category, self.LEGACY_CATEGORY)
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        slot_dir = self.root / safe_category / safe_name
        slot_dir.mkdir(parents=True, exist_ok=True)
        if compressed:
            target = slot_dir / f"{stamp}.zip"
            with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
                archive.write(source_path, source_path.name)
        else:
            target = slot_dir / f"{stamp}{source_path.suffix.lower()}"
            shutil.copy2(source_path, target)
        entry = {"id": f"{safe_category}-{safe_name}-{stamp}", "name": safe_name,
                 "category": safe_category, "path": str(target), "sourceName": source_path.name,
                 "compressed": compressed, "updatedAt": datetime.now().isoformat(timespec="seconds")}
        data = self._read_index()
        if safe_category not in data["categories"]:
            data["categories"].append(safe_category)
        data["slots"].append(entry)
        self._write_index(data)
        return entry

    def rename_slot(self, slot_id: str, name: str) -> dict:
        safe_name = self._safe_name(name, "")
        if not safe_name:
            raise ValueError("存档名不能为空")
        data = self._read_index()
        slot = next((item for item in data["slots"] if item["id"] == slot_id), None)
        if slot is None:
            raise KeyError("备份存档不存在")
        slot["name"] = safe_name
        self._write_index(data)
        return {**slot, "category": str(slot.get("category") or self.LEGACY_CATEGORY)}

    def delete_slot(self, slot_id: str) -> dict:
        data = self._read_index()
        slot = next((item for item in data["slots"] if item["id"] == slot_id), None)
        if slot is None:
            raise KeyError("备份存档不存在")
        stored = Path(slot["path"]).resolve()
        if not stored.is_relative_to(self.root.resolve()):
            raise ValueError("备份文件不在软件存储目录中，已拒绝删除")
        if stored.exists():
            stored.unlink()
        data["slots"] = [item for item in data["slots"] if item["id"] != slot_id]
        self._write_index(data)
        return slot

    def restore(self, slot_id: str, target: str | Path) -> dict:
        slot = self.resolve_slot(slot_id)
        source, target_path = Path(slot["path"]), Path(target)
        if not source.exists():
            raise FileNotFoundError("备份文件已经丢失")
        if target_path.exists():
            self.create_slot(target_path, "恢复前快照", category=self.AUTOMATIC_CATEGORY)
        target_path.parent.mkdir(parents=True, exist_ok=True)
        if slot.get("compressed"):
            with zipfile.ZipFile(source) as archive:
                candidates = [name for name in archive.namelist() if name.lower().endswith((".sl2", ".co2", ".dat"))]
                if not candidates:
                    raise ValueError("压缩备份中没有存档文件")
                with archive.open(candidates[0]) as src, target_path.open("wb") as dst:
                    shutil.copyfileobj(src, dst)
        else:
            shutil.copy2(source, target_path)
        return parse_save(target_path)

    def resolve_slot(self, slot_id: str) -> dict:
        slot = next((item for item in self._read_index()["slots"] if item["id"] == slot_id), None)
        if slot is None:
            raise KeyError("备份槽不存在")
        return slot

    @staticmethod
    def original_steam_id(path: str | Path) -> int | None:
        """Return the SteamID stored in an existing save, or None when it cannot be read."""
        try:
            value = parse_save(path).get("steamId")
        except (OSError, ValueError):
            return None
        return int(value) if value else None

    def replace_with_resigned(self, source: str | Path, target: str | Path, steam_id: int,
                              snapshot_name: str = "覆盖前快照") -> dict:
        """Write a resigned copy of source over target after storing target safely."""
        source_path, target_path = Path(source), Path(target)
        if not source_path.is_file():
            raise FileNotFoundError("工作区存档不存在")
        if not target_path.is_file():
            raise FileNotFoundError("请选择要覆盖的有效存档")
        safety = self.create_slot(target_path, snapshot_name, category=self.AUTOMATIC_CATEGORY)
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        temporary = target_path.with_name(f".{target_path.name}.nightvassal-{stamp}.tmp")
        try:
            result = resign_steam_id(source_path, temporary, steam_id)
            temporary.replace(target_path)
        except Exception:
            temporary.unlink(missing_ok=True)
            raise
        return {**result, "path": str(target_path), "backupPath": str(safety["path"])}

    def restore_resigned(self, slot_id: str, target: str | Path, steam_id: int) -> dict:
        slot = self.resolve_slot(slot_id)
        source = Path(slot["path"])
        if not source.is_file():
            raise FileNotFoundError("备份文件已经丢失")
        if not slot.get("compressed"):
            return self.replace_with_resigned(source, target, steam_id, "恢复前快照")
        with tempfile.TemporaryDirectory(prefix="restore-", dir=self.root) as folder:
            with zipfile.ZipFile(source) as archive:
                candidates = [name for name in archive.namelist() if name.lower().endswith((".sl2", ".co2", ".dat"))]
                if not candidates:
                    raise ValueError("压缩备份中没有存档文件")
                extracted = Path(folder) / Path(candidates[0]).name
                with archive.open(candidates[0]) as src, extracted.open("wb") as dst:
                    shutil.copyfileobj(src, dst)
            return self.replace_with_resigned(extracted, target, steam_id, "恢复前快照")

    def resign(self, source: str | Path, target: str | Path, steam_id: int) -> dict:
        return resign_steam_id(source, target, steam_id)
