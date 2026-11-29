from __future__ import annotations

import json
from pathlib import Path


class HeroGrowth:
    """Character level and stackable transition deltas extracted from HeroStatusParam."""

    def __init__(self, path: Path):
        self.document = json.loads(path.read_text(encoding="utf-8"))
        self.heroes = self.document["heroes"]

    def payload(self) -> dict:
        return self.document

    def rows(self, level: int = 15, selected: set[str] | None = None) -> list[dict]:
        selected = selected or set()
        level = max(1, min(15, int(level)))
        result = []
        for hero in self.heroes:
            base = dict(hero["levels"][str(level)])
            stats = dict(base)
            active = []
            for transition in hero["transitions"]:
                if transition["id"] not in selected:
                    continue
                active.append(transition["id"])
                for field, delta in transition["levels"][str(level)].items():
                    stats[field] += int(delta)
            result.append({
                "heroId": hero["heroId"], "name": hero["name"], "level": level,
                "base": base, "stats": stats,
                "delta": {field: stats[field] - base[field] for field in base},
                "transitions": active,
            })
        return result
