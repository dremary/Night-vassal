from __future__ import annotations

import json
from pathlib import Path

from app.core.catalog import Catalog


class MerchantPlanner:
    """Build deterministic ItemTable/AET weight edits for the isolated merchant mod."""

    SHOP_NAMES = {
        "normal-old": "小壶商人 · 原版池",
        "normal-new": "小壶商人 · DLC 池",
        "deep-old": "小壶商人 · 深夜原版池",
        "deep-new": "小壶商人 · 深夜 DLC 池",
    }
    COLOR_NAMES = {0: "火燃(红)", 1: "水滴(蓝)", 2: "光耀(黄)", 3: "幽静(绿)"}
    SIZE_NAMES = {1: "小型", 2: "中型", 3: "大型"}
    POOL_NAMES = {
        110: "普通遗物 · 第 1 条(当前版本)", 210: "普通遗物 · 第 2 条(当前版本)",
        310: "普通遗物 · 第 3 条(当前版本)", 100: "普通遗物 · 第 1 条(旧池)",
        200: "普通遗物 · 第 2 条(旧池)", 300: "普通遗物 · 第 3 条(旧池)",
        2_000_000: "深夜 A · 会配负面词条", 2_100_000: "深夜 B · 正面词条",
        2_200_000: "深夜 C · 正面词条(含 DLC)", 3_000_000: "深夜负面词条",
    }
    PRICE_ROWS = {
        10110: ("小壶商人 · 普通原版池", 1), 10111: ("小壶商人 · 深夜原版池", 3),
        10112: ("小壶商人 · 普通当前池", 1), 10113: ("小壶商人 · 深夜当前池", 3),
        10114: ("小壶商人 · DLC 普通池", 2), 10115: ("小壶商人 · DLC 深夜池", 6),
    }

    def __init__(self, data_dir: Path, catalog: Catalog):
        document = json.loads((data_dir / "merchant-tables.json").read_text(encoding="utf-8"))
        self.source = document.get("source", "")
        self.shops = {str(key): int(value) for key, value in document["shops"].items()}
        self.tables = {int(key): value for key, value in document["tables"].items()}
        channel_path = data_dir / "merchant-affix-channels.json"
        channel_doc = json.loads(channel_path.read_text(encoding="utf-8")) if channel_path.exists() else {}
        self.dlc_weight_overrides = {
            int(pool_id): {int(effect_id) for effect_id in effect_ids}
            for pool_id, effect_ids in channel_doc.get("dlcOverrideEffectIds", {}).items()
        }
        self.catalog = catalog

    def metadata(self) -> dict:
        return {
            "shops": [{"id": key, "name": self.SHOP_NAMES.get(key, key), "root": root}
                      for key, root in self.shops.items()],
            "sizes": [{"id": key, "name": value} for key, value in self.SIZE_NAMES.items()],
            "colors": [{"id": key, "name": value} for key, value in self.COLOR_NAMES.items()],
            "pools": [{"id": int(key), "name": self.POOL_NAMES.get(int(key), f"词条池 {key}"), "count": len(values)}
                      for key, values in sorted(self.catalog.pools.items(), key=lambda item: int(item[0]))],
            "priceRows": [{"id": row_id, "name": name, "default": default}
                          for row_id, (name, default) in self.PRICE_ROWS.items()],
            "source": self.source,
        }

    @staticmethod
    def _weight_map(raw: dict | None, keys: tuple[int, ...], default: int = 100) -> dict[int, int]:
        raw = raw or {}
        result = {}
        for key in keys:
            value = int(raw.get(str(key), raw.get(key, default)))
            if value < 0:
                raise ValueError("权重不能为负数")
            result[key] = value
        return result

    @staticmethod
    def _scaled(values: list[float], maximum: int = 60000) -> list[int]:
        if not values or max(values) <= 0:
            return [0] * len(values)
        scale = min(1.0, maximum / max(values))
        return [0 if value <= 0 else max(1, min(maximum, round(value * scale))) for value in values]

    def _leaf_score(self, relic_id: int, sizes: dict[int, int], colors: dict[int, int],
                    relic_weights: dict[int, int], allowed_relics: set[int] | None = None) -> float:
        if allowed_relics is not None and relic_id not in allowed_relics:
            return 0
        relic = self.catalog.relic_by_id.get(relic_id)
        if relic is None:
            return 0
        size = sum(1 for slot in relic.get("slots", []) if int(slot) not in (-1, 0))
        color = int(relic.get("color", -1))
        if size not in sizes or color not in colors:
            return 0
        return float(sizes[size] * colors[color] * relic_weights.get(relic_id, 100))

    def _item_plan(self, shop: str, sizes: dict[int, int], colors: dict[int, int],
                   relic_weights: dict[int, int], allowed_relics: set[int] | None = None) -> tuple[list[dict], set[int]]:
        if shop not in self.shops:
            raise ValueError(f"未知商店池：{shop}")
        changes: list[dict] = []
        leaves: set[int] = set()
        visiting: set[int] = set()

        def walk(table_id: int) -> float:
            if table_id in visiting:
                raise ValueError(f"商店表出现循环引用：{table_id}")
            rows = self.tables.get(table_id)
            if rows is None:
                return self._leaf_score(table_id, sizes, colors, relic_weights, allowed_relics)
            visiting.add(table_id)
            scores: list[float] = []
            for row in rows:
                item_id = int(row["itemId"])
                if int(row.get("category", 0)) == 7 and item_id in self.tables:
                    scores.append(walk(item_id))
                else:
                    leaves.add(item_id)
                    scores.append(self._leaf_score(item_id, sizes, colors, relic_weights, allowed_relics))
            visiting.remove(table_id)
            weights = self._scaled(scores)
            for row, value in zip(rows, weights):
                changes.append({
                    "param": "ItemTableParam",
                    "rowId": table_id,
                    "matchField": "itemId",
                    "matchValue": int(row["itemId"]),
                    "field": "chanceWeight",
                    "value": value,
                })
            return sum(scores)

        total = walk(self.shops[shop])
        if total <= 0:
            raise ValueError("当前大小、颜色和遗物权重组合会让商店没有任何可售遗物")
        return changes, leaves

    def _affix_plan(self, options: dict) -> list[dict]:
        pool_id = int(options.get("poolId", 0))
        if not pool_id:
            if options.get("weights") or options.get("zeroUnspecified"):
                raise ValueError("配置词条权重时必须指定词条池")
            return []
        pool = self.catalog.pools.get(str(pool_id))
        if pool is None:
            raise ValueError(f"未知词条池：{pool_id}")
        raw_weights = options.get("weights") or {}
        weights = {int(key): int(value) for key, value in raw_weights.items()}
        if any(value < 0 for value in weights.values()):
            raise ValueError("词条权重不能为负数")
        unknown = sorted(set(weights) - pool)
        if unknown:
            raise ValueError(f"词条不属于池 {pool_id}：{', '.join(map(str, unknown[:8]))}")
        zero_unspecified = bool(options.get("zeroUnspecified", False))
        if zero_unspecified and not any(value > 0 for value in weights.values()):
            raise ValueError(f"词条池 {pool_id} 至少要保留一个正权重词条")
        selected = sorted(pool if zero_unspecified else weights)
        field = "chanceWeight_dlc" if options.get("dlc") else "chanceWeight"
        maximum = 32767 if options.get("dlc") else 60000
        result = [{
            "param": "AttachEffectTableParam",
            "rowId": pool_id,
            "matchField": "attachEffectId",
            "matchValue": effect_id,
            "field": field,
            "value": min(maximum, weights.get(effect_id, 0)),
        } for effect_id in selected]
        if options.get("includeDlcOverrides") and field == "chanceWeight":
            override_ids = self.dlc_weight_overrides.get(pool_id, set()) & set(selected)
            result.extend({
                "param": "AttachEffectTableParam",
                "rowId": pool_id,
                "matchField": "attachEffectId",
                "matchValue": effect_id,
                "field": "chanceWeight_dlc",
                "value": min(32767, weights.get(effect_id, 0)),
            } for effect_id in sorted(override_ids))
        return result

    def build_plan(self, options: dict) -> dict:
        shop = str(options.get("shop", "normal-new"))
        sizes = self._weight_map(options.get("sizeWeights"), (1, 2, 3))
        colors = self._weight_map(options.get("colorWeights"), (0, 1, 2, 3))
        relic_weights = {int(key): int(value) for key, value in (options.get("relicWeights") or {}).items()}
        if any(value < 0 for value in relic_weights.values()):
            raise ValueError("遗物权重不能为负数")
        item_changes, leaves = self._item_plan(shop, sizes, colors, relic_weights)
        unknown_relics = sorted(set(relic_weights) - leaves)
        if unknown_relics:
            raise ValueError(f"这些遗物不在所选商店池中：{', '.join(map(str, unknown_relics[:8]))}")
        affix_options = options.get("affixPools")
        if affix_options is None:
            affix_options = [options.get("affixes") or {}]
        affix_changes = []
        seen: set[tuple[int, int, str]] = set()
        for affix_pool in affix_options:
            for change in self._affix_plan(affix_pool):
                key = (change["rowId"], change["matchValue"], change["field"])
                if key in seen:
                    raise ValueError(f"词条池方案重复：{key[0]} / {key[1]}")
                seen.add(key)
                affix_changes.append(change)
        price_changes = []
        for row_id, (_, default) in self.PRICE_ROWS.items():
            value = int((options.get("shopPrices") or {}).get(str(row_id), default))
            if not 1 <= value <= 9999:
                raise ValueError("商店价格必须是 1–9999 的自然数")
            price_changes.append({
                "param": "ShopLineupParam", "rowId": row_id, "matchValue": row_id,
                "field": "value", "value": value,
            })
        return {
            "changes": [*item_changes, *affix_changes, *price_changes],
            "summary": {
                "shop": shop,
                "shopName": self.SHOP_NAMES[shop],
                "itemChanges": len(item_changes),
                "affixChanges": len(affix_changes),
                "priceChanges": len(price_changes),
                "reachableRelics": len(leaves),
            },
        }

    NORMAL_SLOT_POOLS = {0: (100, 110), 1: (200, 210), 2: (300, 310)}

    def deep_slot_kind(self, effect_id: int) -> bool:
        """Every positive slot has one definite curse type before generation."""
        if effect_id in (-2, -3):
            return effect_id == -2
        if effect_id not in set().union(*(self.catalog.pools[str(pool)] for pool in Catalog.DEEP_POOLS)):
            raise ValueError(f"不是深夜正面词条：{effect_id}")
        return bool(self.catalog.affix_by_id[effect_id]["requiresCurse"])

    def _deep_configuration(self, affixes: dict) -> tuple[list[int], list[bool], dict[int, int]]:
        positives = {int(key): int(value) for key, value in (affixes.get("positives") or {}).items()}
        negatives = {int(key): int(value) for key, value in (affixes.get("negatives") or {}).items()}
        values = [positives.get(slot, -3) for slot in range(3)]
        kinds = [self.deep_slot_kind(value) for value in values]
        chosen = [value for value in values if value > 0]
        if len(chosen) != len(set(chosen)) or any(
            self.catalog.cannot_coexist(value, chosen[:index]) for index, value in enumerate(chosen)
        ):
            raise ValueError("正面词条不能共存")
        curses = [value for value in negatives.values() if value > 0]
        if len(curses) != len(set(curses)):
            raise ValueError("负面词条不能重复")
        for slot, value in negatives.items():
            if value > 0 and (slot not in range(3) or kinds[slot] is not True
                              or value not in self.catalog.pools["3000000"]):
                raise ValueError("负面词条必须配在有负面的深夜词条后")
        return values, kinds, negatives

    def _deep_slot_changes(self, relic: dict, values: list[int], kinds: list[bool],
                           negatives: dict[int, int]) -> list[dict]:
        required = [slot for slot, kind in enumerate(kinds) if kind is True]
        plain = [slot for slot, kind in enumerate(kinds) if kind is False]
        count = sum(pool > 0 for pool in relic["curseSlots"])
        order = required + plain
        fixed = {members.copy().pop(): int(pool) for pool, members in self.catalog.pools.items()
                 if len(members) == 1}
        changes = []
        for position, slot in enumerate(order):
            positive = fixed[values[slot]] if values[slot] > 0 else int(relic["slots"][position])
            curse = fixed[negatives[slot]] if negatives.get(slot, -1) > 0 else 3_000_000
            for field, value in ((f"attachEffectTableId_{position + 1}", positive),
                                 (f"attachEffectTableId_curse{position + 1}", curse if position < count else -1)):
                changes.append({"param": "EquipParamAntique", "rowId": int(relic["id"]),
                                "field": field, "value": value, "_side": "deep"})
        return changes

    def build_simple_plan(self, options: dict) -> dict:
        """Simple merchant customisation: large relics only, chosen colors get equal
        weight, chosen affix slots become fixed while empty slots stay fully random."""
        changes: list[dict] = []
        requested_sides = tuple(options.get("sides") or ("normal", "deep"))
        if not requested_sides or any(side not in {"normal", "deep"} for side in requested_sides):
            raise ValueError("存入修改的侧别无效")
        reachable: set[int] = set()
        for side in requested_sides:
            side_options = options.get(side) or {}
            use_new = bool(side_options.get("useNew"))
            # Current-version merchants expose both their base and DLC product
            # rows (10112/10114 and 10113/10115). Editing only the DLC root made
            # the price appear correct while many ordinary relic rolls ignored
            # the requested weights.
            shops = (["normal-old", "normal-new"] if side == "normal" else ["deep-old", "deep-new"]) if use_new else (["normal-old"] if side == "normal" else ["deep-old"])
            selected_colors = {int(value) for value in (side_options.get("colors") or [])}
            if not selected_colors:
                raise ValueError(f"{'普通' if side == 'normal' else '深夜'}石头请至少勾选一种颜色")
            colors = {key: (100 if key in selected_colors else 0) for key in (0, 1, 2, 3)}
            sizes = {1: 0, 2: 0, 3: 100}
            slot_affixes = side_options.get("affixes") or {}
            allowed_relics = None
            if side == "deep":
                values, kinds, negatives = self._deep_configuration(slot_affixes)
                negative_count = sum(kinds)
                allowed_relics = {
                    int(relic["id"])
                    for relic in self.catalog.relics
                    if bool(relic.get("deep"))
                    and len(relic["slots"]) == 3
                    and set(relic["slots"]).issubset(Catalog.DEEP_POOLS)
                    and sum(slot > 0 for slot in relic["curseSlots"]) == negative_count
                }
            side_leaves: set[int] = set()
            for shop in shops:
                item_changes, leaves = self._item_plan(shop, sizes, colors, {}, allowed_relics)
                for change in item_changes:
                    change["_side"] = side
                changes.extend(item_changes)
                reachable.update(leaves)
                side_leaves.update(leaves)

            affix_pools: list[dict] = []
            if side == "normal":
                # The native UI keeps slot keys as integers until the plan is
                # serialized. Looking up only string keys silently produced no
                # normal affix changes, while the deep branch normalized them.
                normal_affixes = {
                    int(key): int(value) for key, value in slot_affixes.items()
                    if str(key).isdigit()
                }
                normal_affixes.update({
                    int(key): int(value)
                    for key, value in (slot_affixes.get("positives") or {}).items()
                })
                for slot in range(3):
                    effect_id = normal_affixes.get(slot)
                    if not effect_id:
                        continue
                    # The current shop sells both the original relic templates
                    # (100/200/300) and DLC templates (110/210/310). Apply the
                    # selected affix to every compatible family instead of only
                    # the latter; DLC-only affixes are naturally skipped for an
                    # old pool that does not contain them.
                    pool_ids = self.NORMAL_SLOT_POOLS[slot] if use_new else self.NORMAL_SLOT_POOLS[slot][:1]
                    for pool_id in pool_ids:
                        if int(effect_id) not in self.catalog.pools.get(str(pool_id), set()):
                            continue
                        affix_pools.append({
                            "poolId": pool_id, "weights": {str(int(effect_id)): 100},
                            "zeroUnspecified": True,
                        })
            else:
                # Reuse the game's single-effect tables rather than narrowing a
                # shared random pool: a fixed slot must not constrain its neighbours.
                for relic_id in sorted(side_leaves & allowed_relics):
                    changes.extend(self._deep_slot_changes(self.catalog.relic_by_id[relic_id], values, kinds, negatives))
            for pool_plan in affix_pools:
                # chanceWeight is the primary channel for every row. Only a
                # small BIN-derived subset has a non-negative DLC override;
                # preserve -1 fallback sentinels on every other row.
                planned = self._affix_plan({
                    **pool_plan, "dlc": False, "includeDlcOverrides": use_new,
                })
                for change in planned:
                    change["_side"] = side
                changes.extend(planned)

            price_rows = []
            if side == "normal":
                # 10110 and 10112 both point at the base 49000 table but are
                # selected by different merchant/event routes. Cover both in
                # the current ruleset, plus the DLC 49020 route.
                price_rows = [10110, 10112, 10114] if use_new else [10110]
            else:
                price_rows = [10111, 10113, 10115] if use_new else [10111]
            price = int(side_options.get("price", 1))
            for row_id in price_rows:
                if not 1 <= price <= 9999:
                    raise ValueError("商店价格必须是 1–9999 的自然数")
                changes.append({
                    "param": "ShopLineupParam", "rowId": row_id, "matchValue": row_id,
                    "field": "value", "value": price, "_side": side,
                })
        return {
            "changes": changes,
            "summary": {
                "mode": "simple",
                "itemChanges": sum(1 for item in changes if item["param"] == "ItemTableParam"),
                "affixChanges": sum(1 for item in changes if item["param"] in {"AttachEffectTableParam", "EquipParamAntique"}),
                "priceChanges": sum(1 for item in changes if item["param"] == "ShopLineupParam"),
                "reachableRelics": len(reachable),
            },
        }
