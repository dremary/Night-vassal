from __future__ import annotations

import json
import re
from collections import Counter
from itertools import permutations
from pathlib import Path


class Catalog:
    COLOR_NAMES = {0: "火燃 · 红", 1: "水滴 · 蓝", 2: "光耀 · 黄", 3: "幽静 · 绿", 4: "特殊"}
    SIZE_NAMES = {1: "小型", 2: "中型", 3: "大型"}
    NORMAL_POOLS = {100, 110, 200, 210, 300, 310}
    DEEP_POOLS = {2_000_000, 2_100_000, 2_200_000}

    @staticmethod
    def official_relic_category(relic: dict) -> str:
        """Simulator picker groups, following the requested display-name rules."""
        name = str(relic["name"])
        if name.endswith(("的黑夜", "的暗夜")) or name in {"安定者的遗志", "安定的遗志"}:
            return "夜王遗物"
        return "商店遗物" if re.fullmatch(r".+的.+情景", name) else "支线遗物"

    def __init__(self, data_dir: Path):
        affix_doc = json.loads((data_dir / "affixes.json").read_text(encoding="utf-8"))
        relic_doc = json.loads((data_dir / "relics.json").read_text(encoding="utf-8"))
        self.affixes = affix_doc["affixes"]
        affix_icon_path = data_dir / "affix-icons.json"
        affix_icons = json.loads(affix_icon_path.read_text(encoding="utf-8")) if affix_icon_path.exists() else {}
        for affix in self.affixes:
            icon = affix_icons.get(str(affix["effectId"]), {})
            affix["statusIconId"] = int(icon.get("statusIconId", -1))
            affix["icon"] = str(icon.get("icon", ""))
        icon_map_path = data_dir / "relic-icons.json"
        icon_map = json.loads(icon_map_path.read_text(encoding="utf-8")) if icon_map_path.exists() else {}
        self.relics = relic_doc["relics"]
        official_effect_path = data_dir / "official-relic-effects.json"
        official_effects = (
            json.loads(official_effect_path.read_text(encoding="utf-8")).get("tableRowToEffectId", {})
            if official_effect_path.exists() else {}
        )
        for relic in self.relics:
            relic_id = int(relic["id"])
            slots = sum(int(slot) not in (-1, 0) for slot in relic.get("slots", []))
            relic["displaySlots"] = [
                int(official_effects.get(str(slot), slot)) if int(slot) > 0 else int(slot)
                for slot in relic.get("slots", [])
            ]
            relic["iconId"] = int(icon_map.get(str(relic_id), -1))
            relic["icon"] = f"assets/relic-icons/{relic['iconId']}.png" if relic["iconId"] >= 0 else ""
            relic["colorName"] = self.COLOR_NAMES.get(int(relic.get("color", -1)), "特殊")
            relic["size"] = slots
            relic["sizeName"] = self.SIZE_NAMES.get(slots, "固定")
            relic["kind"] = "官方遗物" if self.is_official_relic_id(relic_id) else ("深夜遗物" if relic.get("deep") else "普通遗物")
        self.pools = {str(key): set(value) for key, value in relic_doc["pools"].items()}
        self.extra_affixes = relic_doc.get("extraAffixes", [])
        self.extra_affix_ids = {int(item["effectId"]) for item in self.extra_affixes}
        for affix in self.extra_affixes:
            icon = affix_icons.get(str(affix["effectId"]), {})
            affix["statusIconId"] = int(icon.get("statusIconId", -1))
            affix["icon"] = str(icon.get("icon", ""))
        self.affix_by_id = {int(item["effectId"]): item for item in [*self.affixes, *self.extra_affixes]}
        self.relic_by_id = {int(item["id"]): item for item in self.relics}
        self.categories = sorted({str(item.get("category", "其他")) for item in self.affixes})
        browser_path = data_dir / "data-browser.json"
        self.browser_tabs = json.loads(browser_path.read_text(encoding="utf-8")).get("tabs", {}) if browser_path.exists() else {}
        self.hidden_affix_ids = {int(item["entry_id"]) for rows in self.browser_tabs.values()
                                 for item in rows if item.get("hiddenReason")}

    def affix_options(self) -> list[dict]:
        return [{
            "id": int(item["effectId"]), "name": item.get("name") or f"词条 {item['effectId']}",
            "category": self._display_text(item.get("category"), "其他"),
            "explanation": self._display_text(item.get("explanation")),
            "poolIds": item.get("poolIds", []), "isCurse": bool(item.get("isCurse")),
            "requiresCurse": bool(item.get("requiresCurse")), "icon": item.get("icon", ""),
            "compatibilityId": int(item.get("compatibilityId", -1)),
            "superposability": item.get("superposability", ""),
        } for item in self.affixes if int(item["effectId"]) not in self.hidden_affix_ids]

    @staticmethod
    def _display_text(value: object, fallback: str = "-") -> str:
        text = str(value or "").strip().translate(str.maketrans("\uFF08\uFF09", "()"))
        return fallback if text.casefold() in {"", "null", "none", "nan"} else text

    def check_affix_combo(self, effects: list[int]) -> dict:
        effects = [int(value) for value in effects if int(value) not in (-1, 0)]
        reasons: list[str] = []
        notes: list[str] = []
        issues: list[dict] = []
        # Small, medium and large relics draw each slot from tables with the same members (only weights
        # differ), so one to three affixes follow the same rules.
        if not 1 <= len(effects) <= 3:
            reasons.append("请选择一到三条词条")
            issues.append({"kind": "count", "text": "一件遗物有一到三条词条"})
        unknown = [value for value in effects if value not in self.affix_by_id]
        if unknown:
            reasons.append("存在未知词条")
            issues.append({"kind": "unknown", "text": "存在未知词条：" + "、".join(f"#{value}" for value in unknown)})
        if len(set(effects)) != len(effects):
            reasons.append("同一词条不能重复选择")
            dup = next(effect_id for effect_id, count in Counter(effects).items() if count > 1)
            name = self.affix_by_id.get(dup, {}).get("name", f"词条 #{dup}")
            issues.append({"kind": "duplicate", "text": f"「{name}」不能在同一颗石头上重复出现"})
        known = [self.affix_by_id[value] for value in effects if value in self.affix_by_id]
        groups = [int(item.get("compatibilityId", -1)) for item in known]
        conflict_groups = [group for group, count in Counter(group for group in groups if group != -1).items() if count > 1]
        if conflict_groups:
            reasons.append("所选词条中有不能同时出现的词条")
            seen_pairs: set[tuple[int, int]] = set()
            for group in conflict_groups:
                members = [self.affix_by_id[value] for value, g in zip(effects, groups) if g == group and value in self.affix_by_id]
                for i in range(len(members)):
                    for j in range(i + 1, len(members)):
                        left, right = members[i], members[j]
                        pair = (min(int(left["effectId"]), int(right["effectId"])), max(int(left["effectId"]), int(right["effectId"])))
                        if pair in seen_pairs:
                            continue
                        seen_pairs.add(pair)
                        categories = {str(item.get("category", "")).strip() for item in (left, right) if str(item.get("category", "")).strip()}
                        label = next(iter(categories), "同类互斥")
                        issues.append({
                            "kind": "conflict",
                            "text": f"「{left.get('name', '未知词条')}」和「{right.get('name', '未知词条')}」同属「{label}」类",
                        })
        normal = set().union(*(self.pools.get(str(pool), set()) for pool in self.NORMAL_POOLS))
        deep = set().union(*(self.pools.get(str(pool), set()) for pool in self.DEEP_POOLS))
        curse = self.pools.get("3000000", set())
        family = "普通"
        if known:
            in_normal = all(value in normal for value in effects)
            in_deep = all(value in deep for value in effects)
            if in_normal:
                family = "普通或深夜" if in_deep else "普通"
            elif in_deep:
                family = "深夜"
                required = sum(bool(self.affix_by_id[value].get("requiresCurse")) for value in effects)
                if required:
                    notes.append(f"其中 {required} 条来自深夜 A 池，游戏中会各自配一条负面词条")
            elif all(value in curse for value in effects):
                family = "深夜负面"
                notes.append(f"这是 {len(effects)} 条负面词条；它们需要与深夜 A 池正面词条配对")
            else:
                reasons.append("普通、深夜正面与负面词条不能这样混用")
                exclusive = []
                for value in effects:
                    if value not in self.affix_by_id:
                        continue
                    families = self.affix_families(value)
                    item = self.affix_by_id[value]
                    name = item.get("name", f"词条 #{value}")
                    if families == {"normal"}:
                        exclusive.append({"kind": "exclusive", "text": f"「{name}」是普通遗物专属词条"})
                    elif families == {"deep"}:
                        exclusive.append({"kind": "exclusive", "text": f"「{name}」是深夜遗物专属词条"})
                issues.extend(exclusive)
                if not exclusive:
                    issues.append({"kind": "mixing", "text": "普通、深夜正面与负面词条不能在同一组合中混用"})
        correct_order: list[dict] = []
        status = "invalid" if reasons else "legal"
        if not reasons and len(known) > 1:
            correct_order = sorted(known, key=lambda item: (int(item.get("sortId", 0)), int(item["effectId"])))
            if [int(item["effectId"]) for item in known] != [int(item["effectId"]) for item in correct_order]:
                status = "order"
        return {
            "legal": status == "legal", "status": status, "family": family,
            "sizeName": self.SIZE_NAMES.get(len(effects), ""),
            "reasons": reasons, "notes": notes, "issues": issues, "correctOrder": correct_order,
            "effects": [self.affix_by_id.get(value, {}) for value in effects],
        }

    def affix_families(self, effect_id: int) -> set[str]:
        item = self.affix_by_id.get(int(effect_id))
        if not item or item.get("isCurse"):
            return set()
        pools = {int(value) for value in item.get("poolIds", [])}
        result: set[str] = set()
        if pools & self.NORMAL_POOLS:
            result.add("normal")
        if pools & self.DEEP_POOLS:
            result.add("deep")
        return result

    def possible_families(self, effects: list[int]) -> set[str]:
        selected = [int(value) for value in effects if int(value) not in (-1, 0)]
        possible = {"normal", "deep"}
        for effect_id in selected:
            possible &= self.affix_families(effect_id)
        return possible

    def cannot_coexist(self, candidate: int, selected: list[int]) -> bool:
        """Check positive-affix compatibility and normal/deep pool eligibility."""
        candidate = int(candidate)
        others = [int(value) for value in selected if int(value) not in (-1, 0)]
        if candidate in others or candidate not in self.affix_by_id:
            return True
        item = self.affix_by_id[candidate]
        group = int(item.get("compatibilityId", -1))
        if group != -1 and any(int(self.affix_by_id[value].get("compatibilityId", -1)) == group for value in others if value in self.affix_by_id):
            return True
        return not self.possible_families([*others, candidate])

    def overview(self) -> dict:
        def compact(source: list[dict]) -> list[dict]:
            result = []
            for item in source:
                if item.get("hiddenReason"):
                    continue
                effect_id = int(item.get("entry_id", item.get("effectId", 0)))
                catalog_item = self.affix_by_id.get(effect_id, {})
                result.append({
                    "id": effect_id,
                    "name": self._display_text(
                        item.get("entry_name", item.get("name")),
                        self._display_text(catalog_item.get("name"), f"词条 {effect_id}"),
                    ),
                    "category": self._display_text(
                        item.get("entry_type", item.get("category")),
                        self._display_text(catalog_item.get("category"), "未分类"),
                    ),
                    "explanation": self._display_text(
                        item.get("explanation"),
                        self._display_text(catalog_item.get("explanation")),
                    ),
                    "note": self._display_text(item.get("note")),
                    "stack": self._display_text(
                        item.get("superposability"),
                        self._display_text(catalog_item.get("superposability"), "未知"),
                    ),
                    "requiresCurse": (
                        str(item.get("withDebuff", "0")) == "1"
                        or bool(item.get("requiresCurse"))
                    ),
                    "requiresHeld": bool(item.get("requiresHeld")),
                    "icon": item.get("icon") or catalog_item.get("icon", ""),
                })
            return result
        if self.browser_tabs:
            tabs = {name: compact(items) for name, items in self.browser_tabs.items()}
        else:
            normal = [item for item in self.affixes if set(item.get("poolIds", [])) & {110, 210, 310}]
            deep = [item for item in self.affixes if set(item.get("poolIds", [])) & {2000000, 2100000, 2200000}]
            curses = [item for item in self.affixes if 3000000 in item.get("poolIds", [])]
            tabs = {"inside": [], "outside": compact(normal), "deep-inside": [], "deep-outside": compact([*deep, *curses])}
        return {
            "tabs": tabs,
        }

    def _effect_detail(self, effect_id: int, curse: bool = False) -> dict:
        if int(effect_id) in (-1, 0):
            return {"id": -1, "name": "", "icon": "", "category": "", "stack": "", "isCurse": curse}
        item = self.affix_by_id.get(int(effect_id), {})
        return {
            "id": int(effect_id), "name": item.get("name", f"未知词条 {effect_id}"),
            "icon": item.get("icon", ""), "category": item.get("category", "其他"),
            "stack": item.get("superposability", ""), "isCurse": curse or bool(item.get("isCurse")),
            "requiresCurse": bool(item.get("requiresCurse")),
        }

    def search(self, query: str = "", kind: str = "affix", category: str = "", page: int = 0, page_size: int = 60) -> dict:
        query = query.strip().casefold()
        source = self.relics if kind == "relic" else self.affixes

        def matches(item: dict) -> bool:
            if category and kind == "affix" and item.get("category") != category:
                return False
            if not query:
                return True
            fields = [item.get("id"), item.get("effectId"), item.get("name"), item.get("category"), item.get("explanation")]
            fields.extend(item.get("aliases", []))
            return query in " ".join(str(value) for value in fields if value is not None).casefold()

        filtered = [item for item in source if matches(item)]
        start = max(0, page) * page_size
        return {"items": filtered[start : start + page_size], "total": len(filtered), "page": page, "pageSize": page_size}

    @staticmethod
    def is_official_relic_id(relic_id: int) -> bool:
        """Return whether an item ID belongs to the game's fixed official relic ranges."""
        return 1000 <= relic_id <= 2100 or 10000 <= relic_id <= 19999

    def check_relic(self, relic_id: int, effects: list[int], curses: list[int] | None = None) -> dict:
        curses = (curses or [-1, -1, -1])[:3]
        effects = effects[:3]
        relic = self.relic_by_id.get(int(relic_id))
        reasons: list[str] = []
        warnings: list[str] = []
        if relic is None:
            reason = f"未知遗物 ID：{relic_id}"
            return {
                "legal": False, "reasons": [reason], "warnings": [],
                "illegalType": "violent", "illegalLabel": "非法：暴力修改",
                "illegalDetail": "检测到不符合原版生成规则的数据：\n• " + reason, "illegalSummary": reason,
                "correctOrder": [],
            }
        while len(effects) < 3:
            effects.append(-1)
        while len(curses) < 3:
            curses.append(-1)

        # Official/unique relics have fixed effects and are not generated from the
        # random relic pools. Treating them as random rolls creates false positives
        # during whole-save scans, so they deliberately bypass the random rules.
        if self.is_official_relic_id(int(relic_id)):
            return {
                "legal": True,
                "skipped": True,
                "official": True,
                "skipReason": "官方固定遗物，不参与随机遗物合法性检测",
                "reasons": [],
                "warnings": [],
                "relic": relic,
            }

        slots = relic.get("slots", [-1, -1, -1])
        curse_slots = relic.get("curseSlots", [-1, -1, -1])
        if 20000 <= relic_id <= 30035:
            reasons.append(f"遗物 ID {relic_id} 属于正常游戏不会产出的区间")
        if relic_id < 100 or relic_id > 2013322:
            reasons.append(f"遗物 ID {relic_id} 超出正常范围")

        coexistence_details: list[str] = []
        correct_order: list[dict] = []
        present = [value for value in [*effects, *curses] if value not in (-1, 0)]
        unverifiable_extras = sorted({value for value in effects if value in self.extra_affix_ids})
        if unverifiable_extras:
            warnings.append(
                "包含游戏已知但没有掉落池元数据的特殊来源词条，已检查结构与共存性，未强行判为非法："
                + "、".join(map(str, unverifiable_extras))
            )
        unknown = sorted({value for value in present if value not in self.affix_by_id})
        if unknown:
            reasons.append("存在未知词条：" + "、".join(map(str, unknown)))
        else:
            duplicates = [effect_id for effect_id, count in Counter(present).items() if count > 1]
            if duplicates:
                reasons.append("同一词条重复出现：" + "、".join(map(str, duplicates)))
                coexistence_details.extend(
                    f"「{self.affix_by_id[effect_id].get('name', f'词条 {effect_id}')}」不能重复共存"
                    for effect_id in duplicates
                )
            groups: dict[int, list[int]] = {}
            for effect_id in present:
                group = int(self.affix_by_id[effect_id].get("compatibilityId", -1))
                if group != -1:
                    groups.setdefault(group, []).append(effect_id)
            conflicts = [values for values in groups.values() if len(values) > 1]
            if conflicts:
                reasons.append("存在不能同时出现的词条：" + "、".join(map(str, conflicts[0])))
                for values in conflicts:
                    for left_index in range(len(values)):
                        for right_index in range(left_index + 1, len(values)):
                            left_id, right_id = values[left_index], values[right_index]
                            left = self.affix_by_id[left_id].get("name", f"词条 {left_id}")
                            right = self.affix_by_id[right_id].get("name", f"词条 {right_id}")
                            coexistence_details.append(f"「{left}」与「{right}」相互不共存")

            if relic.get("deep"):
                slot_count = sum(pool not in (-1, 0) for pool in slots)
                effect_count = sum(effect not in (-1, 0) for effect in effects)
                if effect_count != slot_count:
                    reasons.append(f"这件遗物应有 {slot_count} 条正面词条，当前有 {effect_count} 条")
                deep_pool = set().union(*(self.pools.get(str(pool), set()) for pool in (2000000, 2100000, 2200000)))
                curse_pool = self.pools.get("3000000", set())
                for index, (effect_id, curse_id) in enumerate(zip(effects, curses)):
                    if (effect_id not in (-1, 0) and effect_id not in deep_pool
                            and effect_id not in self.extra_affix_ids):
                        reasons.append(f"第 {index + 1} 行正面词条不属于深夜词条池")
                    needs_curse = effect_id not in (-1, 0) and self.affix_by_id[effect_id].get("requiresCurse", False)
                    if needs_curse and curse_id in (-1, 0):
                        reasons.append(f"第 {index + 1} 行正面词条需要配对负面词条")
                    if not needs_curse and curse_id not in (-1, 0):
                        reasons.append(f"第 {index + 1} 行不应携带负面词条")
                    if curse_id not in (-1, 0) and curse_id not in curse_pool:
                        reasons.append(f"第 {index + 1} 行负面词条不属于诅咒池")
            else:
                candidates: list[list[str]] = []
                for order in permutations(range(3)):
                    problems: list[str] = []
                    for index, template_index in enumerate(order):
                        effect_id, curse_id = effects[index], curses[index]
                        effect_pool, curse_pool = slots[template_index], curse_slots[template_index]
                        if effect_pool in (-1, 0) and effect_id not in (-1, 0):
                            problems.append(f"第 {index + 1} 行多出正面词条")
                        elif effect_pool not in (-1, 0) and effect_id in (-1, 0):
                            problems.append(f"第 {index + 1} 行缺少正面词条")
                        elif (effect_pool not in (-1, 0)
                              and effect_id not in self.pools.get(str(effect_pool), set())
                              and effect_id not in self.extra_affix_ids):
                            problems.append(f"第 {index + 1} 行正面词条不属于这件遗物")
                        if curse_pool in (-1, 0) and curse_id not in (-1, 0):
                            problems.append(f"第 {index + 1} 行不应携带负面词条")
                        elif curse_pool not in (-1, 0) and curse_id in (-1, 0):
                            problems.append(f"第 {index + 1} 行缺少负面词条")
                        elif curse_pool not in (-1, 0) and curse_id not in self.pools.get(str(curse_pool), set()):
                            problems.append(f"第 {index + 1} 行负面词条不属于诅咒池")
                    candidates.append(problems)
                reasons.extend(min(candidates, key=len))

            # extraAffixes deliberately carry only identity/name metadata. Their
            # placeholder sortId is not evidence of the game's canonical order.
            if not reasons and not unverifiable_extras:
                sort_keys = [(int(self.affix_by_id[effect_id].get("sortId", 0)), effect_id)
                             for effect_id in effects if effect_id not in (-1, 0)]
                if sort_keys != sorted(sort_keys):
                    reasons.append("正面词条顺序不对")
                    indices = [index for index, effect_id in enumerate(effects) if effect_id not in (-1, 0)]
                    indices.sort(key=lambda index: (
                        int(self.affix_by_id[effects[index]].get("sortId", 0)), effects[index]
                    ))
                    for index in indices:
                        effect_id = effects[index]
                        curse_id = curses[index] if index < len(curses) else -1
                        correct_order.append({
                            "effectId": effect_id,
                            "effectName": self.affix_by_id[effect_id].get("name", f"词条 {effect_id}"),
                            "curseId": curse_id,
                            "curseName": self.affix_by_id.get(curse_id, {}).get("name", "")
                            if curse_id not in (-1, 0) else "",
                        })

        illegal_type = ""
        illegal_label = ""
        illegal_detail = ""
        illegal_summary = ""  # one line for the relic card; illegalDetail has everything
        if reasons:
            if all(reason == "正面词条顺序不对" for reason in reasons):
                illegal_type = "order"
                illegal_label = "非法：顺序"
                illegal_summary = "词条顺序不对，悬停查看正确顺序"
                rows = []
                for index, row in enumerate(correct_order, 1):
                    text = str(row["effectName"])
                    if row.get("curseName"):
                        text += f"｜负面 {row['curseName']}"
                    rows.append(f"{index}. {text}")
                illegal_detail = "正确的遗物词条顺序：\n" + "\n".join(rows)
            elif all(
                reason.startswith("同一词条重复出现") or reason.startswith("存在不能同时出现的词条")
                for reason in reasons
            ):
                illegal_type = "coexistence"
                illegal_label = "非法：共存性"
                illegal_summary = coexistence_details[0]
                illegal_detail = "\n".join(dict.fromkeys(coexistence_details))
            else:
                illegal_type = "violent"
                illegal_label = "非法：暴力修改"
                illegal_summary = reasons[0]
                illegal_detail = "检测到不符合原版生成规则的数据：\n" + "\n".join(
                    f"• {reason}" for reason in reasons
                )
        return {
            "legal": not reasons,
            "skipped": False,
            "official": False,
            "reasons": reasons,
            "warnings": warnings,
            "relic": relic,
            "illegalType": illegal_type,
            "illegalLabel": illegal_label,
            "illegalDetail": illegal_detail,
            "illegalSummary": illegal_summary,
            "correctOrder": correct_order,
        }

    def audit_payload(self, payload: dict) -> dict:
        illegal = 0
        legal = 0
        skipped_official = 0
        total = 0
        details = []
        for character in payload.get("characters", []):
            char_result = []
            char_items = []
            char_skipped = 0
            for relic in character.get("relics", []):
                total += 1
                result = self.check_relic(relic["itemId"], list(relic["effects"]), list(relic["curses"]))
                item = {
                    "index": relic["index"],
                    "gaHandle": relic.get("gaHandle"),
                    "itemId": relic["itemId"],
                    "effects": list(relic["effects"]),
                    "curses": list(relic["curses"]),
                    "effectNames": [
                        self.affix_by_id.get(int(effect_id), {}).get("name", f"未知词条 {effect_id}")
                        if int(effect_id) not in (-1, 0)
                        else ""
                        for effect_id in relic["effects"]
                    ],
                    "curseNames": [
                        self.affix_by_id.get(int(effect_id), {}).get("name", f"未知诅咒 {effect_id}")
                        if int(effect_id) not in (-1, 0)
                        else ""
                        for effect_id in relic["curses"]
                    ],
                    "effectDetails": [self._effect_detail(effect_id) for effect_id in relic["effects"]],
                    "curseDetails": [self._effect_detail(effect_id, True) for effect_id in relic["curses"]],
                    **result,
                }
                char_items.append(item)
                if result.get("skipped"):
                    skipped_official += 1
                    char_skipped += 1
                elif not result["legal"]:
                    illegal += 1
                    char_result.append(item)
                else:
                    legal += 1
            details.append(
                {
                    "slot": character["slot"],
                    "name": character["name"],
                    "illegal": char_result,
                    "items": char_items,
                    "skippedOfficial": char_skipped,
                }
            )
        return {
            "totalRelics": total,
            "checkedRelics": total - skipped_official,
            "illegalRelics": illegal,
            "legalRelics": legal,
            "skippedOfficial": skipped_official,
            "characters": details,
        }
