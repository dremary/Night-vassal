from __future__ import annotations

import copy
import json
from pathlib import Path


class EnemyCatalog:
    """Read-only enemy statistics derived from the bundled regulation evidence."""

    CATEGORIES = (
        "野外白名", "野外红名", "小头目", "地形BOSS", "封印监牢",
        "守夜BOSS", "夜王", "突袭事件", "罪人",
    )

    def __init__(self, path: Path):
        self.data = json.loads(path.read_text(encoding="utf-8"))
        self.items = list(self.data["items"])

    def payload(self) -> dict:
        return self.data

    def rune_party_rate(self, player_count: int) -> float:
        return float(self.data["runeRewardSemantics"]["party"][str(player_count)]["soulRate"])

    def variants(self, category: str, everdark: bool = False, query: str = "") -> list[str]:
        if category == "夜王":
            return []
        values: list[str] = []
        for item in self.filter(category, "全部", everdark, query):
            variant = str(item.get("variant") or "")
            if variant not in values:
                values.append(variant)
        return values

    @staticmethod
    def _apply_profile(item: dict, profile: dict) -> None:
        item["hp"] = [float(value) * float(profile.get("hpRate", 1))
                      for value in item["hp"]]
        item["runes"] = [float(value) * float(profile.get("runeRate", 1))
                         for value in item["runes"]]
        rates = profile.get("statusRates") or {}
        adds = profile.get("statusAdds") or {}
        receive_rates = profile.get("statusReceiveRates") or {}
        for key, value in item["status"].items():
            adjusted = float(value) * float(rates.get(key, 1)) + float(adds.get(key, 0))
            item["status"][key] = adjusted / float(receive_rates.get(key, 1))
        if item.get("stance") is not None:
            item["stance"] = float(item["stance"]) / float(profile.get("poiseDamageRate", 1))
        for key, rate in profile.get("damageTakenRates", {}).items():
            item["damageTaken"][key] *= float(rate)

    def filter(self, category: str = "野外白名", variant: str | set[str] = "全部", everdark: bool = False,
               query: str = "", mutation: bool = False, condemned: bool = False,
               player_count: int = 1) -> list[dict]:
        query = query.casefold().strip()
        rows = []
        for item in self.items:
            if item["category"] != category:
                continue
            if category != "夜王" and variant != "全部":
                if isinstance(variant, set):
                    if item.get("variant") not in variant:
                        continue
                elif item.get("variant") != variant:
                    continue
            form = "永夜" if category == "夜王" and everdark else "普通"
            if item["category"] == "夜王" and item.get("form") != form:
                continue
            if query and query not in (
                f"{item['name']} {item.get('lordName', '')} {item.get('variant', '')} "
                f"{' '.join(item.get('species', []))} "
                f"{item.get('note', '')} {item['npcId']}"
            ).casefold():
                continue
            item = copy.deepcopy(item)
            mutation_enabled = mutation and not (condemned and category == "小头目")
            if item.get("alwaysMutated") and item.get("mutation"):
                self._apply_profile(item, item["mutation"])
                item["mutationActive"] = True
                item["mutationPermanent"] = True
            if (mutation_enabled and not item.get("alwaysMutated")
                    and category not in ("守夜BOSS", "夜王", "突袭事件", "罪人")
                    and item.get("mutation")):
                profile = item["mutation"]
                self._apply_profile(item, profile)
                item["mutationActive"] = True
            if condemned and category == "小头目" and item.get("condemned"):
                profile = item["condemned"]
                self._apply_profile(item, profile)
                item["condemnedActive"] = True
            if player_count in (2, 3):
                multiplayer = item.get("multiplayer") or {}
                key = "twoPlayers" if player_count == 2 else "threePlayers"
                profile = multiplayer.get(key)
                if profile:
                    self._apply_profile(item, profile)
                    item["multiplayerActive"] = {
                        "paramId": multiplayer.get("paramId"),
                        "spEffectIds": profile.get("spEffectIds") or [],
                    }
            if player_count in (1, 2, 3):
                rune_rate = self.rune_party_rate(player_count)
                item["runes"] = [float(value) * rune_rate for value in item["runes"]]
                item["playerCount"] = player_count
            rows.append(item)
        if category == "夜王":
            rows.sort(key=lambda item: (
                int(item.get("lordOrder", item.get("lordId", 99))),
                int(item.get("componentOrder", 0)),
            ))
        return rows
