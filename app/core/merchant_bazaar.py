"""Read-only, seed-independent merchant inventory catalog."""

from __future__ import annotations

import json
from pathlib import Path


class MerchantBazaar:
    SHOPS = ("ordinary", "village", "villageAlternate", "final", "hollow")

    def __init__(self, path: Path):
        self.data = json.loads(path.read_text(encoding="utf-8"))
        if self.data.get("schemaVersion") != 1:
            raise ValueError(f"商人百货数据版本不受支持：{path}")
        flags = self.data["sequenceFlags"]
        if flags != list(range(90000, 90021)):
            raise ValueError("商人百货必须包含 21 个连续售卖序列")
        self.items: dict[str, dict] = self.data["items"]
        for mode in ("normal", "deep"):
            groups = self.data["inventories"][mode]
            for shop in self.SHOPS[:-1]:
                if len(groups[shop]) != 21:
                    raise ValueError(f"{mode}/{shop} 售卖序列数量错误")
        if len(self.data["hollow"]) != 21:
            raise ValueError("大空洞商人售卖序列数量错误")

    def inventory(self, sequence: int, mode: str, shop: str) -> list[tuple[dict, dict]]:
        if not 0 <= sequence < 21:
            raise ValueError("售卖序列必须在 1 至 21 之间")
        if mode not in ("normal", "deep") or shop not in self.SHOPS:
            raise ValueError("未知商人类型或模式")
        entries = (self.data["hollow"][sequence] if shop == "hollow" else
                   self.data["inventories"][mode][shop][sequence])
        return [(entry, self.items[entry["item"]]) for entry in entries]
