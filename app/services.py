from __future__ import annotations

import json
import os
import random
import urllib.request
from datetime import datetime
from pathlib import Path

from app.core.catalog import Catalog
from app.core.enemy_catalog import EnemyCatalog
from app.core.game_resources import GameResources
from app.core.hero_growth import HeroGrowth
from app.core.map_analyzer import MapAnalyzer
from app.core.merchant import MerchantPlanner
from app.core.merchant_bazaar import MerchantBazaar
from app.core.mod_manager import ModManager
from app.core.save_manager import SaveManager
from app.core.savefile import parse_save
from app.core.simulator import DamageSimulator


class AppServices:
    """UI-independent application facade shared by all native pages."""

    def __init__(self, project_root: Path, data_root: Path):
        self.root = project_root
        self.data_dir = project_root / "app" / "data"
        self.catalog = Catalog(self.data_dir)
        self.hero_growth = HeroGrowth(self.data_dir / "hero-growth.json")
        self.enemies = EnemyCatalog(self.data_dir / "enemies.json")
        self.simulator = DamageSimulator(self.data_dir / "simulator.json", self.hero_growth)
        self.save_manager = SaveManager(data_root / "runtime" / "save_slots")
        self.map_analyzer = MapAnalyzer(self.data_dir, project_root / "app" / "ui" / "assets" / "maps")
        self.merchant = MerchantPlanner(self.data_dir, self.catalog)
        self.merchant_bazaar = MerchantBazaar(self.data_dir / "merchant-bazaar.json")
        self.quotes = json.loads((self.data_dir / "night-reign-quotes.json").read_text(encoding="utf-8"))
        self.settings_path = data_root / "runtime" / "settings.json"
        self.settings = self._load_settings()
        self._detected_player_name: str | None = None
        self.game_resources = GameResources(str(self.settings.get("gamePath", "")))
        self.mod_manager = ModManager(project_root, data_root, self.game_resources)

    def _load_settings(self) -> dict:
        defaults = {
            "nickname": "player",
            "autoPlayerFromSave": True,
            "particleAmount": "rich",
            "particleMotion": "swift",
            "surfaceTone": "white",
            "transparentCards": True,
            "particles": True,
            "themeMode": "auto",
            "savePath": self._detect_save(),
            "replacementPath": "",
            "gamePath": "",
            "merchantDisclaimerDismissed": False,
        }
        try:
            settings = {**defaults, **json.loads(self.settings_path.read_text(encoding="utf-8"))}
            settings.pop("renderMode", None)
            settings.pop("uiFont", None)
            return settings
        except (OSError, json.JSONDecodeError):
            return defaults

    @staticmethod
    def _detect_save() -> str:
        roaming = Path(os.environ.get("APPDATA", "")) / "Nightreign"
        try:
            candidates = [*roaming.glob("*/NR0000.sl2"), *roaming.glob("*/NR0000.co2")]
            if not candidates:
                candidates = [*roaming.rglob("*.sl2"), *roaming.rglob("*.co2")]
            return str(max(candidates, key=lambda item: item.stat().st_mtime)) if candidates else ""
        except OSError:
            return ""

    @staticmethod
    def greeting() -> str:
        hour = datetime.now().hour
        if 5 <= hour < 11:
            return "早上好"
        if 11 <= hour < 14:
            return "中午好"
        if 14 <= hour < 18:
            return "下午好"
        if 18 <= hour < 23:
            return "晚上好"
        return "夜深了"

    def _player_save_files(self) -> list[Path]:
        files: list[Path] = []
        configured = Path(str(self.settings.get("savePath") or ""))
        if configured.is_file():
            files.append(configured)
        roaming = Path(os.environ.get("APPDATA", "")) / "Nightreign"
        try:
            candidates = sorted(
                {*roaming.glob("*/NR0000.sl2"), *roaming.glob("*/NR0000.co2")},
                key=lambda path: path.stat().st_mtime,
                reverse=True,
            )
        except OSError:
            candidates = []
        seen = {path.resolve() for path in files}
        for path in candidates:
            resolved = path.resolve()
            if resolved not in seen:
                seen.add(resolved)
                files.append(path)
        return files

    def detect_longest_player(self) -> str | None:
        """Return the character name with the most play time across local saves."""
        best: tuple[int, str] | None = None
        for save in self._player_save_files():
            try:
                payload = parse_save(save)
            except Exception:
                continue
            for character in payload.get("characters", []):
                seconds = character.get("playTimeSeconds")
                name = str(character.get("name") or "").strip()
                if not isinstance(seconds, int) or seconds is None or seconds < 0:
                    continue
                if not name or name.startswith("槽位 "):
                    continue
                if best is None or seconds > best[0]:
                    best = (seconds, name)
        return best[1] if best else None

    def display_name(self) -> str:
        configured = str(self.settings.get("nickname") or "player")
        if not self.settings.get("autoPlayerFromSave", True):
            return configured
        return self._detected_player_name or configured

    def bootstrap(self) -> dict:
        detected = self.detect_longest_player() if self.settings.get("autoPlayerFromSave", True) else None
        self._detected_player_name = detected
        overview = self.catalog.overview()
        overview["tabs"]["inside"].extend(self.simulator.talisman_options())
        return {
            "settings": self.settings,
            "greeting": self.greeting(),
            "playerName": self.display_name(),
            "quotes": self.random_quotes(),
            "categories": self.catalog.categories,
            "affixOptions": self.catalog.affix_options(),
            "overview": {
                **overview,
                "heroGrowth": self.hero_growth.payload(),
                "enemies": self.enemies.payload(),
            },
            "counts": {
                "affixes": len(self.catalog.affixes),
                "relics": len(self.catalog.relics),
                "patterns": len(self.map_analyzer.patterns),
            },
            "saveSlots": self.save_manager.list_slots(),
            "saveCategories": self.save_manager.list_categories(),
            "merchant": {"container": self.mod_manager.status(), "catalog": self.merchant.metadata()},
            "resources": self.game_resources.status(),
            "paths": {
                "root": str(self.root),
                "save": self.settings.get("savePath", ""),
            },
        }

    def random_quotes(self) -> list[str]:
        return random.sample(self.quotes, k=min(random.randint(2, 3), len(self.quotes)))

    def online_count(self) -> dict:
        request = urllib.request.Request(
            "https://api.steampowered.com/ISteamUserStats/GetNumberOfCurrentPlayers/v1/?appid=2622380",
            headers={"User-Agent": "Nightvassal/0.2"},
        )
        with urllib.request.urlopen(request, timeout=8) as response:
            count = int(json.load(response)["response"]["player_count"])
        if count <= 0:
            raise ValueError("Steam 返回了无效在线人数")
        return {"count": count, "status": "online"}

    def inspect_save(self, path: str) -> dict:
        payload = parse_save(path)
        payload["audit"] = self.catalog.audit_payload(payload)
        return payload

    def detect_local_save(self) -> str:
        return self._detect_save()

    def save_settings(self, updates: dict) -> dict:
        allowed = {"nickname", "autoPlayerFromSave", "particles", "particleAmount", "particleMotion", "surfaceTone", "transparentCards", "themeMode", "savePath", "replacementPath", "gamePath", "targetSteamId", "merchantDisclaimerDismissed"}
        normalized = {key: value for key, value in updates.items() if key in allowed}
        if "gamePath" in updates and updates.get("gamePath"):
            normalized["gamePath"] = str(self.game_resources.set_game_executable(str(updates["gamePath"])))
        self.settings.update(normalized)
        self.settings.pop("renderMode", None)
        self.settings.pop("uiFont", None)
        self.settings_path.parent.mkdir(parents=True, exist_ok=True)
        self.settings_path.write_text(json.dumps(self.settings, ensure_ascii=False, indent=2), encoding="utf-8")
        return self.settings

    def set_game_path(self, path: str) -> dict:
        executable = self.game_resources.set_game_executable(path)
        self.save_settings({"gamePath": str(executable)})
        return self.game_resources.status()
