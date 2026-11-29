from __future__ import annotations

import json
import math
import copy
from pathlib import Path

from app.core.hero_growth import HeroGrowth


class DamageSimulator:
    """Offline character-state and weapon-panel calculator."""

    AUXILIARY_SKILL_EFFECTS = {
        301: "为盾牌附加强力防御：弹刀力变为90；小盾、中盾格挡耗精减半，大盾、突刺盾降低30%。持续10秒。",
        302: "拨开近距离攻击，使敌人失去平衡。",
        303: "拨开近距离攻击，使敌人失去平衡；发动速度快于普通格挡。",
        305: "弹反法术飞行物；成功时消耗专注值并生成3把辉剑。辉剑为固定魔力攻击，不受法术加成影响。",
        306: "拨开近距离攻击，并消除箭矢类飞行物。",
        307: "以较大范围拨开近距离攻击，使敌人失去平衡。",
        309: "偏移来袭的法术飞行物。",
        600: "10秒内强化下一次攻击：普通攻击伤害+60%，致命一击伤害+20%，精力伤害+200%。",
        601: "10秒内强化下一次攻击：普通攻击伤害+80%，致命一击伤害+35%，精力伤害+300%。",
        602: "自伤后隐匿身形，并完全消除脚步声。",
        603: "自身与附近友方造成伤害+11.5%、受到伤害-7.5%，持续45秒。",
        604: "武器伤害+10%；对骷髅类伤害+100%并阻止其复活，持续60秒。",
        605: "自身伤害+10%、附近友方伤害+7.5%；对骷髅类伤害+50%并阻止其复活，持续60秒。",
        606: "消耗15%最大生命值并附魔：物理攻击力+15、出血累计+30，持续60秒。",
        650: "武器物理伤害+7.5%，并替换重攻击动作，持续40秒。",
        651: "武器物理伤害+7.5%，并替换重攻击动作，持续40秒。",
        654: "武器物理伤害+10%、精力恢复+10/秒、受到伤害-10%，并替换共持重攻击动作，持续60秒。",
        700: "受到伤害-45%，获得全冲击等级抗性与35弹刀力；特大类武器持续3.5秒，其他武器持续3秒。",
        701: "短时间进入无敌状态；不会阻止异常累计或异常伤害，少数攻击仍可穿透。",
        702: "领域内友方受到伤害-20%、每秒恢复10生命；领域持续35秒，离开后效果保留1.5秒。",
        800: "快速向指定方向移动。",
        801: "以更长距离快速向指定方向移动。",
        802: "发动后若受到攻击，则使该次伤害无效并跃至空中。",
        850: "生成白色幻影吸引敌人注意，持续7秒。",
        1010: "自身与附近友方造成伤害+20%、受到伤害-20%，持续30秒。",
        1013: "范围内敌人受到的各类伤害+15%，持续60秒；可与该武器的常驻易伤叠加。",
        1042: "5秒内受到伤害-45%，获得全冲击等级抗性与35弹刀力；随后全属性+5，持续60秒。",
        1053: "自身与附近友方造成伤害+10%；武器附加15圣攻击力，对骷髅类伤害+100%并阻止其复活，持续60秒。",
        1182: "自身与附近敌人受到的魔力、圣属性伤害+10%，持续60秒。",
        1195: "火焰判定每次累计45睡眠值，不造成直接伤害。",
        1197: "为盾牌附加共鸣效果：自身造成伤害+12.5%，持续30秒。",
    }
    AUXILIARY_SPELL_EFFECTS = {
        "魔力武器": "为右手武器附加18点魔力攻击力，并按智力补正，持续90秒。",
        "魔力盾牌": "强化左手盾牌：魔力减伤率+70%，其他属性减伤率+30%，格挡耗精-20%，持续60秒。",
        "魔法之境": "法阵内友方造成的魔力伤害+20%；法阵持续30秒，离开后效果保留1.5秒。",
        "托普斯的力场": "偏移来袭的法术飞行物，力场约持续0.8秒。",
        "卡利亚式奉还": "弹反法术飞行物并生成3把辉剑；辉剑为固定魔力攻击，不受法术加成影响。",
        "亘古黑暗": "生成吸引法术飞行物的黑暗区域；飞行约4秒，区域持续5秒。",
        "冰雾": "雾中每0.2秒进行一次判定，每次累计9冻伤值；雾持续15秒。",
        "结冰武器": "为右手武器附加48冻伤累计，持续60秒。",
        "紧急恢复": "恢复自身生命，基础回复量115，并按信仰补正。",
        "恢复": "恢复自身及附近友方生命：自身基础回复量230，友方115，并按信仰补正。",
        "大恢复": "恢复自身及附近友方生命：自身基础回复量364，友方207，并按信仰补正。",
        "王之恢复": "恢复自身及附近友方生命：自身基础回复量420，友方210，并按信仰补正。",
        "黄金树恢复": "恢复自身及附近友方生命：自身基础回复量590，友方398，并按信仰补正。",
        "诱敌幻影": "生成吸引敌人注意的幻影；飞行约4秒，幻影持续3秒。",
        "黑暗": "使周围敌人暂时失去视野，持续7秒。",
        "火焰啊，赐予我力量！": "物理、火属性伤害+20%，精力恢复+5/秒，持续30秒。",
        "火焰的庇佑啊": "受到的火属性伤害-60%，持续70秒。",
        "黑焰刀刃": "为右手武器附加27点火攻击力并按信仰补正，附魔持续7秒；命中后施加黑焰。",
        "黑焰庇佑": "受到的物理伤害-25%，生命恢复量-20%，持续70秒。",
        "血焰刀刃": "为右手武器附加10.8点火攻击力并按信仰补正；命中后每0.1秒累计2出血值，持续2秒。",
        "拒绝": "不蓄力与蓄力均造成7号冲击并击退目标；蓄力会扩大作用范围。",
        "火防护": "受到的火属性伤害-35%，持续90秒。",
        "魔力防护": "受到的魔力伤害-35%，持续90秒。",
        "雷防护": "受到的雷属性伤害-35%，持续90秒。",
        "圣防护": "受到的圣属性伤害-35%，持续90秒。",
        "黄金魔力防护": "自身与附近友方受到的魔力伤害-60%，持续70秒。",
        "黄金雷防护": "自身与附近友方受到的雷属性伤害-60%，持续70秒。",
        "王之圣防护": "自身与附近友方受到的圣属性伤害-60%，持续70秒。",
        "黄金树庇佑": "自身与附近友方受到的魔力、火、雷、圣属性伤害-30%，持续70秒。",
        "不变盾牌": "强化左手盾牌，使其完全抵御魔力、火、雷、圣属性伤害及所有异常效果，持续30秒。",
        "圣律剑刃": "为右手武器附加18点圣攻击力并按信仰补正；对骷髅类伤害+100%并阻止其复活，持续90秒。",
        "野兽活力": "每秒恢复5点生命，持续120秒。",
        "恩惠赐福": "自身与附近友方每秒恢复8点生命，持续90秒。",
        "黄金树恩惠": "自身与附近友方每秒恢复12点生命，持续90秒。",
        "黄金树立誓": "自身与附近友方造成伤害+15%、受到伤害-10%，持续80秒。",
        "回归性原理": "消除范围内所有单位的异常状态、异常累计及临时特殊效果。",
        "因果性原理": "持续120秒；在7秒间隔内累计受到5次伤害时产生固定圣属性爆炸并解除效果。",
        "雷武器": "为右手武器附加18点雷攻击力，并按信仰补正，持续90秒。",
        "龙雷庇佑": "获得70弹刀力、全部异常抗性+30，但受到的雷属性伤害+35%，持续70秒。",
        "毒雾": "雾中每0.2秒进行一次判定，每次累计10中毒值；雾持续15秒，施放时不会惊动敌人。",
        "毒刃": "为右手武器附加45中毒累计，持续60秒。",
    }

    TALISMAN_EFFECTS = {
        1040: (("提升血量上限", "血量上限 +7%"), ("提升精力上限", "精力上限 +7%")),
        1160: (("提升出血抗性", "出血抗性 +75"), ("提升冻伤抗性", "冻伤抗性 +75")),
        1170: (("提升中毒抗性", "中毒抗性 +75"), ("提升猩红腐败抗性", "猩红腐败抗性 +75")),
        1180: (("提升催眠抗性", "催眠抗性 +75"), ("提升发狂抗性", "发狂抗性 +75")),
        1200: tuple((name, f"{name} +40") for name in
                    ("中毒抗性", "猩红腐败抗性", "出血抗性", "冻伤抗性", "催眠抗性", "发狂抗性")),
        1250: (("提升灵巧", "灵巧 +5"), ("连续攻击时提升攻击力", "连续攻击时提升攻击力")),
        2000: (("提升魔力攻击力", "魔力属性攻击力 +15%"), ("物理减伤率降低", "受到的物理伤害 +3%")),
        2010: (("提升雷电攻击力", "雷属性攻击力 +15%"), ("物理减伤率降低", "受到的物理伤害 +3%")),
        2020: (("提升火焰攻击力", "火属性攻击力 +15%"), ("物理减伤率降低", "受到的物理伤害 +3%")),
        2030: (("提升圣属性攻击力", "圣属性攻击力 +15%"), ("物理减伤率降低", "受到的物理伤害 +3%")),
        3080: (("降低魔法和祷告的专注值消耗", "魔法、祷告的专注值消耗 -25%"),
               ("降低血量上限", "血量上限 -6%")),
        4070: (("强化翻滚的闪避能力", "强化翻滚的闪避能力"),
               ("减伤率降低", "受到的各类伤害 +5%")),
    }
    TALISMAN_SINGLE_DETAILS = {
        1000: "血量上限 +12%", 1010: "专注值上限 +12%", 1020: "精力上限 +12%",
        1110: "击败敌人后获得的卢恩 +15%", 1150: "精力恢复速度 +8",
        1190: "咒死抗性 +75", 1210: "削韧伤害承受率 ×0.75",
        1230: "物理、魔力、火、雷、圣属性攻击力 +15%",
        2040: "血量低于 40% 时，攻击力 +20%", 2050: "血量全满时，攻击力 +10%",
        2060: "突刺反击的物理攻击力 +20%", 2070: "防御反击的削精力效果 ×1.5",
        2090: "致命一击伤害 +24%", 2120: "连续攻击最后一击的攻击力 +15%",
        2130: "蓄力攻击力 +12%", 2150: "箭、弩箭攻击力 +14%",
        2180: "跳跃攻击力 +12%", 2190: "吐息攻击力 +20%",
        2200: "防御反击攻击力 +20%", 2210: "投掷壶攻击力 +20%",
        2220: "调香术攻击力 +20%", 3000: "魔法攻击力 +11%",
        3040: "祷告攻击力 +11%", 3060: "延长魔法、祷告的生效时间 30%",
        3070: "缩短魔法、祷告的咏唱时间：按额外 +60 灵巧计算",
        3090: "特定魔法攻击力 +18%", 4000: "受到的物理伤害 -15%",
        4010: "受到的魔力伤害 -20%", 4020: "受到的火焰伤害 -20%",
        4030: "受到的雷电伤害 -20%", 4040: "受到的圣属性伤害 -20%",
        4050: "受到的魔力、火焰、雷电、圣属性伤害 -10%",
        4080: "血量低于 40% 时，受到的各类伤害 -40%",
        4090: "血量全满时，受到的各类伤害 -30%",
        4100: "防御时的精力消耗 -20%", 5000: "露滴圣杯瓶的血量恢复量 +20%",
        6020: "战技的专注值消耗 -25%",
    }

    STAT_FIELDS = {
        "生命": "addLifeForceStatus",
        "专注": "addWillpowerStatus",
        "耐力": "addEndureStatus",
        "力量": "addStrengthStatus",
        "灵巧": "addDexterityStatus",
        "智力": "addMagicStatus",
        "信仰": "addFaithStatus",
        "感应": "addLuckStatus",
    }
    RESOURCE_GRAPHS = {
        "生命": 100,
        "专注": 101,
        "耐力": 104,
    }
    ELEMENTS = (
        ("物理", "Physics", "physics"),
        ("魔力", "Magic", "magic"),
        ("火", "Fire", "fire"),
        ("雷", "Thunder", "thunder"),
        ("圣", "Dark", "dark"),
    )
    SCALING = (
        ("力量", "Strength", "correctStrength", "correctStrengthRate"),
        ("灵巧", "Dexterity", "correctAgility", "correctAgilityRate"),
        ("智力", "Magic", "correctMagic", "correctMagicRate"),
        ("信仰", "Faith", "correctFaith", "correctFaithRate"),
        ("感应", "Luck", "correctLuck", "correctLuckRate"),
    )
    ATTACK_ATTRIBUTES = {
        0: "斩击",
        1: "打击",
        2: "突刺",
        3: "标准",
    }
    GUARD = (
        ("物理", "physGuardCutRate", "physicsGuardCutRate"),
        ("魔力", "magGuardCutRate", "magicGuardCutRate"),
        ("火", "fireGuardCutRate", "fireGuardCutRate"),
        ("雷", "thunGuardCutRate", "thunderGuardCutRate"),
        ("圣", "darkGuardCutRate", "darkGuardCutRate"),
        ("防御强度", "staminaGuardDef", "staminaGuardDefRate"),
    )

    def __init__(self, data_path: Path, hero_growth: HeroGrowth):
        self.data_path = data_path
        self.hero_growth = hero_growth
        self.data = json.loads(data_path.read_text(encoding="utf-8"))
        self.action_data = json.loads(data_path.with_name("weapon-actions.json").read_text(encoding="utf-8"))
        self.spell_data = json.loads(data_path.with_name("spell-actions.json").read_text(encoding="utf-8"))
        self.skill_data = json.loads(data_path.with_name("weapon-skills.json").read_text(encoding="utf-8"))
        attack_effects = json.loads(data_path.with_name("attack-effects.json").read_text(encoding="utf-8"))
        self.attack_effects = attack_effects["effects"]
        self.status_details = attack_effects["statusDetails"]
        self.combat_effects = json.loads(data_path.with_name("combat-effects.json").read_text(encoding="utf-8"))
        self.temporary_buffs = {int(row["id"]): row for row in self.combat_effects["buffs"]}
        self.enemy_debuffs = {int(row["id"]): row for row in self.combat_effects["enemyDebuffs"]}
        self.skill_by_id = {int(row["id"]): row for row in self.skill_data["skills"]}
        self.spell_by_id = {int(row["id"]): row for row in self.spell_data["spells"]
                            if row["name"] != f"法术 {row['id']}"}
        self.weapon_by_id = {int(row["id"]): row for row in self.data["weapons"]}
        self.talisman_by_id = {int(row["id"]): row for row in self.data["talismans"]}

    def categories(self) -> list[str]:
        return list(self.data["weaponCategories"])

    def weapons(self, category: str) -> list[dict]:
        return [row for row in self.data["weapons"] if row["category"] == category]

    def weapon_affinities(self, weapon_id: int) -> list[dict]:
        return list(self.data["weaponVariants"].get(str(int(weapon_id)), []))

    def talisman_options(self) -> list[dict]:
        options = []
        for row in self.data["talismans"]:
            talisman_id = int(row["id"])
            effects = self.TALISMAN_EFFECTS.get(talisman_id)
            if effects is None:
                description = str(row["description"] or "-")
                effects = ((description, self.TALISMAN_SINGLE_DETAILS.get(talisman_id, description)),)
            for index, (effect, detail) in enumerate(effects):
                if talisman_id in (1250, 2080) and (talisman_id != 1250 or index == 1):
                    detail = row["description"]
                effect_id = (int(row["spEffectIds"][index]) if talisman_id == 1250
                             else int(row["spEffectIds"][0]))
                options.append({
                    "id": effect_id, "name": effect, "category": "护符",
                    "explanation": detail,
                    "note": f"来源：{row['name']}",
                    "stack": "同一护符不可重复装备",
                    "icon": f"assets/game/item/talismans/MENU_ItemIcon_{row['iconId']:05d}.png",
                    "sourceTalismanId": row["id"],
                })
        return options

    def available_upgrades(self, weapon_id: int) -> list[int]:
        weapon = self.weapon_by_id[int(weapon_id)]
        reinforce_type = int(weapon["reinforceTypeId"])
        return [level for level in range(4) if str(reinforce_type + level) in self.data["reinforce"]]

    def character_state(
        self,
        hero_id: int,
        level: int,
        transitions: list[str],
        effect_ids: list[int],
        runes: int = 0,
        prominence_id: str | None = None,
        *,
        hp_ratio: float = 1.0,
    ) -> dict:
        hero = next(row for row in self.hero_growth.payload()["heroes"] if int(row["heroId"]) == int(hero_id))
        level_key = str(level)
        prominence = next(
            (row for row in self.hero_growth.payload().get("merchantProminence", [])
             if str(row["id"]) == str(prominence_id)),
            None,
        )
        base = dict((prominence or hero)["levels"][level_key])
        stats = dict(base)
        active = set(transitions)
        selected_effects = {int(effect_id) for effect_id in effect_ids}
        for transition in hero["transitions"]:
            if transition["id"] in active or int(transition["effectId"]) in selected_effects:
                for field, delta in transition["levels"][level_key].items():
                    stats[field] += int(delta)
        modifiers = self.combine_modifiers(effect_ids, hp_ratio=hp_ratio)
        conditional_effects = [effect for effect_id in effect_ids
                               for effect in self.data.get("conditionalModifiers", {}).get(str(effect_id), [])]
        conditional_effects.extend({
            "name": rule["targetStatus"] + "状态特攻", "kind": "", "categories": [],
            "targetStatus": rule["targetStatus"], "rates": rule["values"],
        } for effect_id in effect_ids
            for rule in self.data.get("effectRules", {}).get(str(effect_id), [])
            if rule.get("targetStatus"))
        rune_rate = (self._graph_raw(self.data["graphs"]["60"], max(0, int(runes)))
                     if 8970030 in effect_ids else 1.0)
        for stat, modifier_field in self.STAT_FIELDS.items():
            stats[stat] += int(modifiers.get(modifier_field, 0))
        resource_rates = {
            "生命": float(modifiers.get("maxHpRate", 1.0)),
            "专注": float(modifiers.get("maxMpRate", 1.0)),
            "耐力": float(modifiers.get("maxStaminaRate", 1.0)),
        }
        resource_base = {
            field: math.floor(self._graph_raw(self.data["graphs"][str(graph_id)], stats[field]) + 1e-6)
            for field, graph_id in self.RESOURCE_GRAPHS.items()
        }
        return {
            "hero": hero,
            "inputs": {"hero_id": hero_id, "level": level, "transitions": list(transitions),
                       "runes": runes, "prominence_id": prominence_id, "hp_ratio": hp_ratio},
            "hpRatio": hp_ratio,
            "effectIds": list(effect_ids),
            "conditionalEffects": conditional_effects,
            "runeAttackRate": rune_rate,
            "base": base,
            "stats": stats,
            "delta": {field: stats[field] - base[field] for field in stats},
            "resourceBase": resource_base,
            "resourceRates": resource_rates,
            "resources": {
                field: math.floor(resource_base[field] * resource_rates[field] + 1e-6)
                for field in resource_base
            },
            "modifiers": modifiers,
            "temporaryBuffIds": [effect_id for effect_id in effect_ids if effect_id in self.temporary_buffs],
        }

    def contributing_effects(self, panel: dict, state: dict, *, action: dict | None = None,
                             hit: dict | None = None) -> list[int]:
        """Report only selected effects that change this panel or direct hit."""
        result = []
        weapon_id = int(panel["weapon"]["id"])
        base_id = weapon_id if weapon_id in self.weapon_by_id else next(
            int(origin) for origin, rows in self.data["weaponVariants"].items()
            if any(int(row["id"]) == weapon_id for row in rows))
        for effect_id in dict.fromkeys(state["effectIds"]):
            effects = [value for value in state["effectIds"] if value != effect_id]
            reduced = self.character_state(**state["inputs"], effect_ids=effects)
            reduced["enemyStatuses"] = state.get("enemyStatuses", [])
            reduced_panel = self.weapon_panel(base_id, panel["upgrade"], reduced,
                                              weapon_id if base_id != weapon_id else None,
                                              panel["twoHanded"])
            if action is None:
                changed = (panel["spellScaling"] != reduced_panel["spellScaling"] if panel["spellScaling"] is not None
                           else panel["exactElements"] != reduced_panel["exactElements"])
            elif action.get("kind") in ("weapon", "skill", "spell"):
                source_id = int(action["sourceId"])
                if action["kind"] == "weapon":
                    alternatives = self.weapon_actions(source_id, reduced_panel, state["hero"]["name"],
                                                       panel["twoHanded"], reduced)
                elif action["kind"] == "skill":
                    alternatives = self.skill_actions(source_id, reduced_panel, reduced)
                else:
                    alternatives = self.spell_actions(source_id, reduced_panel, reduced)
                original_ids = set(hit.get("atkIds", [hit["atkId"]]))
                alternative = next((candidate for entry in alternatives if entry["name"] == action["name"]
                                    for candidate in entry["hits"]
                                    if original_ids.intersection(candidate.get("atkIds", [candidate["atkId"]]))
                                    and candidate.get("phaseLabel") == hit.get("phaseLabel")), None)
                components = hit.get("rawComponents", hit["components"])
                changed = components != (alternative["components"] if alternative else {})
            else:
                changed = False
            if changed:
                result.append(effect_id)
        return result

    @staticmethod
    def condition_active(rule: dict, hp_ratio: float) -> bool:
        return (hp_ratio < float(rule.get("hpBelow", 2.0))
                and hp_ratio >= float(rule.get("hpAtLeast", 0.0)))

    def combine_modifiers(self, effect_ids: list[int], *, hp_ratio: float = 1.0) -> dict:
        combined: dict[str, float] = {}
        for effect_id in dict.fromkeys(effect_ids):
            if effect_id in self.temporary_buffs:
                for source_id in self.temporary_buffs[effect_id]["spEffectIds"]:
                    row = self.combat_effects["effects"][str(source_id)]
                    if int(row["wepParamChange"]) != 0:
                        continue
                    for element in ("physics", "magic", "fire", "thunder", "dark"):
                        field = f"{element}AttackRate"
                        combined[field] = combined.get(field, 1.0) * float(row[field])
                continue
            if int(effect_id) == 30_002_090:
                # 短剑护符的 1.24 倍只在处决命中时由运行时触发，不能进入常驻面板。
                continue
            count = effect_ids.count(effect_id)
            rules = self.data["effectRules"].get(str(int(effect_id)), [])
            control = self.data["effectControls"].get(str(effect_id), {})
            if control.get("mode") == "stages":
                maximum_index = int(control["maximum"]) - (0 if control.get("baseStage") else 1)
                index = min(count - 1, maximum_index)
                rules = [rules[index]]
                count = 1
            for rule in rules:
                if rule.get("targetStatus") or not self.condition_active(rule, hp_ratio):
                    continue
                for field, raw_value in rule["values"].items():
                    value = float(raw_value)
                    if field.endswith("Rate"):
                        combined[field] = combined.get(field, 1.0) * value ** count
                    else:
                        combined[field] = combined.get(field, 0.0) + value * count
        return combined

    @staticmethod
    def _action_modifiers(state: dict, kind: str, categories: list[int]) -> tuple[dict[str, float], list[str]]:
        rates = {element: float(state.get("runeAttackRate", 1.0))
                 for element in ("physics", "magic", "fire", "thunder", "dark")}
        applied = []
        for effect in state.get("conditionalEffects", []):
            if effect.get("targetStatus") and effect["targetStatus"] not in state.get("enemyStatuses", []):
                continue
            if effect["kind"] and effect["kind"] != kind:
                continue
            if effect["categories"] and not set(effect["categories"]).intersection(categories):
                continue
            applied.append(str(effect["name"]))
            for element in rates:
                rates[element] *= float(effect["rates"].get(f"{element}AttackRate", 1.0))
        if float(state.get("runeAttackRate", 1.0)) != 1.0:
            applied.append("恶魔的添翼")
        return rates, applied

    @staticmethod
    def _status_correction(state: dict | None) -> float:
        arcane = float((state or {}).get("stats", {}).get("感应", 10))
        return 1.0 + max(0.0, arcane - 10.0) * 1.6 / 89.0

    @staticmethod
    def _physical_type(hit: dict, panel: dict) -> str:
        attribute = int(hit["atkAttribute"])
        if attribute in (252, 253):
            attribute = int(panel["weapon"]["atkAttribute2" if attribute == 253 else "atkAttribute"])
        return {0: "slash", 1: "strike", 2: "pierce", 3: "physical"}[attribute]

    def enemy_damage(self, actions: list[dict], enemy: dict, *, frost_rates: dict[str, float],
                     state: dict, panel: dict) -> list[dict]:
        """Apply target-side rates per element, then truncate the summed direct hit."""
        result = copy.deepcopy(actions)
        debuffs = [self.enemy_debuffs[effect_id] for effect_id in dict.fromkeys(enemy["debuffIds"])]
        species_fields = {"虚空生物": "A", "死诞者": "B", "古龙": "C", "普通龙": "D"}
        elements = {"物理": "physical", "魔力": "magic", "火": "fire", "雷": "lightning", "圣": "holy"}
        for action in result:
            species_rate = 1.0
            if action.get("kind") != "spell":
                for species in enemy["species"]:
                    species_rate *= float(panel["weapon"][f"weak{species_fields[species]}_DamageRate"])
            for effect_id in state["temporaryBuffIds"]:
                for source_id in self.temporary_buffs[effect_id]["spEffectIds"]:
                    row = self.combat_effects["effects"][str(source_id)]
                    if action.get("kind") == "spell" and row["wepParamChange"]:
                        continue
                    for species in enemy["species"]:
                        species_rate *= float(row[f"weakDmgRate{species_fields[species]}"])
            consumed = False
            for hit in action["hits"]:
                if hit.get("poise") is not None:
                    hit["poise"] *= float(enemy.get("poiseDamageRate", 1))
                raw_components = hit["components"]
                components = {}
                for name, amount in raw_components.items():
                    key = hit["physicalType"] if name == "物理" else elements[name]
                    rate = float(enemy["damageTaken"][key]) * float(enemy["damageMultiplier"]) * species_rate
                    if "冻伤" in enemy["statuses"]:
                        rate *= float(frost_rates[key])
                    for debuff in debuffs:
                        if consumed and debuff.get("singleUse"):
                            continue
                        rate *= float(debuff["damageTakenRates"].get(key, 1))
                    components[name] = max(0, float(amount) * rate)
                hit["rawComponents"] = raw_components
                hit["components"] = components
                total = sum(components.values())
                hit["damage"] = max(1, math.floor(total + 1e-6)) if total > 0 else 0
                consumed = consumed or total > 0
        return result

    def _weapon_status_value(self, weapon: dict, status: dict,
                             state: dict | None) -> int:
        arcane = float((state or {}).get("stats", {}).get("感应", 10))
        correction = (1.0 + arcane / 33.0
                      if weapon.get("name") == "蛇弓" and status.get("name") == "中毒"
                      else self._status_correction(state))
        sources = status.get("sources") or [{
            "value": status["value"], "scalesWithArcane": True,
        }]
        return sum(math.floor(float(source["value"]) * (
            correction if source.get("scalesWithArcane") else 1.0
        ) + 1e-6) for source in sources)

    def _hit_metadata(self, effect_ids: list[int], state: dict | None = None
                      ) -> tuple[list[dict], int | None]:
        statuses: dict[str, dict] = {}
        combo = 0
        correction = self._status_correction(state)
        for effect_id in dict.fromkeys(effect_ids):
            effect = self.attack_effects.get(str(effect_id), {})
            combo = max(combo, int(effect.get("combo", 0)))
            for status in effect.get("statuses", []):
                value = math.floor(float(status["value"]) * (
                    correction if status.get("scalesWithArcane") else 1.0
                ) + 1e-6)
                if value <= 0:
                    continue
                name = str(status["name"])
                current = statuses.setdefault(name, {
                    "name": name, "value": 0, "menuIconId": int(status["menuIconId"]),
                })
                current["value"] += value
        return list(statuses.values()), combo or None

    def _health_effect_notes(self, effect_ids: list[int]) -> str:
        notes = []
        periodic = False
        for effect_id in dict.fromkeys(effect_ids):
            health = self.attack_effects.get(str(effect_id), {}).get("healthChange")
            if health is None:
                continue
            duration = float(health["duration"])
            if 0 < health["maxHpRate"] < 1:
                notes.append(f"血量上限降低{(1-health['maxHpRate'])*100:g}%，持续{duration:g}秒")
            loss = []
            if health["hpPercent"] > 0:
                loss.append(f"血量上限的{health['hpPercent']:g}%")
            if health["hpPoint"] > 0:
                loss.append(f"{health['hpPoint']:g}点")
            if loss and health["interval"] > 0:
                periodic = True
                notes.append(f"持续扣血：{duration:g}秒内，每{health['interval']:g}秒扣除" + " + ".join(loss))
        if periodic:
            notes.append("持续扣血单独结算，不计入直击伤害列")
        return "；".join(dict.fromkeys(notes))

    def _action_metadata(self, panel: dict, hit: dict,
                         effect_ids: list[int], state: dict | None = None
                         ) -> tuple[list[dict], int | None]:
        statuses, combo = self._hit_metadata(effect_ids, state)
        by_name = {str(item["name"]): item for item in statuses}
        rate = float(hit.get("statusAilmentAtkPowerCorrectRate", 0)) / 100.0
        for status in panel["statusEffects"]:
            value = float(status["value"])
            value = math.floor(value * rate + 1e-6)
            if value <= 0:
                continue
            name = str(status["name"])
            current = by_name.get(name)
            if current is None:
                current = {"name": name, "value": 0,
                           "menuIconId": int(status["menuIconId"])}
                statuses.append(current)
                by_name[name] = current
            current["value"] += value
        return statuses, combo

    @staticmethod
    def _graph_raw(graph: dict, stat: float) -> float:
        points = [(float(graph[f"stageMaxVal{i}"]), float(graph[f"stageMaxGrowVal{i}"])) for i in range(5)]
        if stat <= points[0][0]:
            return points[0][1]
        for (x0, y0), (x1, y1) in zip(points, points[1:]):
            if stat <= x1:
                if x0 == x1:
                    return y1
                return y0 + (stat - x0) * (y1 - y0) / (x1 - x0)
        return points[-1][1]

    @classmethod
    def _graph_value(cls, graph: dict, stat: float) -> float:
        return cls._graph_raw(graph, stat) / 100.0

    def _scaling_grade(self, value: float) -> str:
        for row in self.data["scalingGrades"]:
            if value >= float(row["minimum"]):
                return str(row["grade"])
        return "-"

    def weapon_panel(self, weapon_id: int, upgrade: int, state: dict, affinity_id: int | None = None,
                     two_handed: bool = False) -> dict:
        weapon = self.weapon_by_id[int(weapon_id)]
        if affinity_id is not None:
            weapon = next(
                row for row in self.weapon_affinities(weapon_id)
                if int(row["id"]) == int(affinity_id)
            )
        reinforce_id = int(weapon["reinforceTypeId"]) + int(upgrade)
        reinforce = self.data["reinforce"].get(str(reinforce_id))
        if reinforce is None:
            raise ValueError(f"武器 #{weapon_id} 缺少强化 +{upgrade} 参数")
        correction = self.data["corrections"].get(str(int(weapon["attackElementCorrectId"])), {})
        modifiers = state["modifiers"]
        buff_rows = [self.combat_effects["effects"][str(source_id)]
                     for effect_id in state["temporaryBuffIds"]
                     for source_id in self.temporary_buffs[effect_id]["spEffectIds"]]
        values = {}
        exact_elements = {}
        fixed_multipliers = {}
        base_elements = {}
        exact_total = 0.0
        for label, param_element, field_element in self.ELEMENTS:
            base_attack = float(weapon[f"attackBase{param_element}"])
            graph = self.data["graphs"][str(int(weapon[f"correctType_{param_element}"]))]
            scaling_correction = 0.0
            for stat_label, correction_stat, weapon_scaling, reinforce_scaling in self.SCALING:
                if not int(correction.get(f"is{correction_stat}Correct_by{param_element}", 1)):
                    continue
                scaling = float(weapon[weapon_scaling]) * float(reinforce[reinforce_scaling])
                overwrite = float(correction.get(f"overwrite{correction_stat}CorrectRate_by{param_element}", -1))
                if overwrite >= 0:
                    scaling = overwrite
                effective_stat = float(state["stats"][stat_label])
                if (two_handed and stat_label == "力量"
                        and self.action_data["twoHandStrengthBonus"].get(str(int(weapon["id"])), False)):
                    effective_stat = math.floor(effective_stat * 1.5)
                scaling_correction += (
                    self._graph_value(graph, effective_stat)
                    * scaling / 100.0
                )
            multiplier = (float(reinforce[f"{field_element}AtkRate"]) * 0.6
                          * (1.0 + scaling_correction)
                          * float(modifiers.get(f"{field_element}AttackRate", 1.0)))
            fixed_multipliers[label] = multiplier
            exact = base_attack * multiplier
            exact += float(modifiers.get(f"{field_element}AttackPower", 0.0))
            base_elements[label] = exact
            flat_buff, power_rate, weapon_rate, _ = self._temporary_weapon_modifiers(buff_rows, state, field_element)
            exact = (exact * power_rate + flat_buff * float(modifiers.get(f"{field_element}AttackRate", 1))) * weapon_rate
            exact_total += exact
            exact_elements[label] = exact
            values[label] = math.floor(exact + 1e-6)
        imbue_tier = min(3, int(weapon["rarity"]) + int(upgrade))
        for effect_id in state["effectIds"]:
            tiers = self.data["startingWeaponImbues"].get(str(effect_id))
            if tiers is None:
                continue
            imbue = tiers[imbue_tier]
            for label, _, field_element in self.ELEMENTS:
                added = float(imbue[f"{field_element}AttackPower"])
                exact_elements[label] += added
                base_elements[label] += added
                values[label] = math.floor(exact_elements[label] + 1e-6)
                exact_total += added
        attack_attributes = []
        for field in ("atkAttribute", "atkAttribute2"):
            label = self.ATTACK_ATTRIBUTES.get(int(weapon[field]))
            if label and label not in attack_attributes:
                attack_attributes.append(label)
        guard = {
            label: round(float(weapon[weapon_field]) * float(reinforce[reinforce_field]), 1)
            for label, weapon_field, reinforce_field in self.GUARD
        }
        scaling_values = {
            stat_label: float(weapon[weapon_scaling]) * float(reinforce[reinforce_scaling])
            for stat_label, _, weapon_scaling, reinforce_scaling in self.SCALING
        }
        scaling = {stat_label: self._scaling_grade(value)
                   for stat_label, value in scaling_values.items()}
        status_effects = []
        for status in weapon.get("statusEffects", []):
            value = self._weapon_status_value(weapon, status, state)
            status_effects.append({**status, "value": value})
        for row in buff_rows:
            on_hit = self.combat_effects["effects"].get(str(row["atkOccurrenceSpEffectId"]), row)
            for name, field, icon_id in (("中毒", "poizonAttackPower", 40130), ("腐败", "diseaseAttackPower", 40131),
                                          ("出血", "bloodAttackPower", 40132), ("冻伤", "freezeAttackPower", 40134),
                                          ("睡眠", "sleepAttackPower", 40135), ("发狂", "madnessAttackPower", 40136)):
                amount = float(on_hit[field])
                if on_hit["isUseStatusAilmentAtkPowerCorrect"]:
                    amount *= self._status_correction(state)
                if amount <= 0:
                    continue
                existing = next((item for item in status_effects if item["name"] == name), None)
                if existing is None:
                    status_effects.append({"name": name, "value": math.floor(amount + 1e-6), "menuIconId": icon_id})
                else:
                    existing["value"] += math.floor(amount + 1e-6)
        spell_scaling = None
        if weapon["category"] in ("法杖", "圣印记"):
            stat_label, stat_key = (("智力", "Magic") if weapon["category"] == "法杖"
                                    else ("信仰", "Faith"))
            graph = self.data["graphs"][str(int(weapon["correctType_Magic"]))]
            influence = float(correction[f"Influence{stat_key}CorrectRate_byMagic"]) / 100.0
            stat_scaling = (float(weapon[f"correct{stat_key}"])
                            * float(reinforce[f"correct{stat_key}Rate"])) / 100.0
            spell_scaling = (100.0 * influence * float(reinforce["correctSpellScalingRate"])
                             * (1.0 + self._graph_value(graph, float(state["stats"][stat_label]))
                                * stat_scaling))
        return {
            "weapon": weapon,
            "upgrade": int(upgrade),
            "twoHanded": bool(two_handed),
            "category": str(weapon["category"]),
            "affinity": str(weapon.get("affinity") or "无"),
            "attackAttributes": attack_attributes,
            "elements": values,
            "exactElements": exact_elements,
            "fixedMultipliers": fixed_multipliers,
            "baseElements": base_elements,
            "temporaryBuffRows": buff_rows,
            "critical": round(float(weapon["criticalAtkRate"]) * 100),
            "guard": guard,
            "scaling": scaling,
            "scalingValues": scaling_values,
            "total": math.floor(exact_total + 1e-6),
            "exact": exact_total,
            "spellScaling": spell_scaling,
            "statusEffects": status_effects,
        }

    def _temporary_weapon_modifiers(self, rows: list[dict], state: dict, element: str,
                                   hit: dict | None = None) -> tuple[float, float, float, float]:
        flat, power, weapon_rate, global_adjustment = 0.0, 1.0, 1.0, 1.0
        for row in rows:
            corrected = hit is not None and row["isUseAtkParamAtkPowerCorrect"]
            point = float(hit["spEffectAtkPowerCorrectRate_byPoint"]) / 100 if corrected else 1.0
            rate = float(hit["spEffectAtkPowerCorrectRate_byRate"]) / 100 if corrected else 1.0
            damage = float(hit["spEffectAtkPowerCorrectRate_byDmg"]) / 100 if corrected else 1.0
            power *= 1 + (float(row[f"{element}AttackPowerRate"]) - 1) * rate
            raw_rate = float(row[f"{element}AttackRate"])
            adjusted_rate = 1 + (raw_rate - 1) * damage
            if int(row["wepParamChange"]) == 1:
                weapon_rate *= adjusted_rate
            else:
                global_adjustment *= adjusted_rate / raw_rate
            scaling = 1.0
            for flag, stat in (("bAdjustMagicAblity", "智力"), ("bAdjustFaithAblity", "信仰")):
                if row[flag]:
                    scaling *= 1 + self._graph_value(self.data["graphs"]["16"], state["stats"][stat])
            flat += float(row[f"{element}AttackPower"]) * 0.6 * scaling * point
        return flat, power, weapon_rate, global_adjustment

    def _fixed_multiplier(self, panel: dict, state: dict, label: str,
                          correction_id: int, hit: dict | None = None, *, weapon_attack: bool = True) -> float:
        weapon = panel["weapon"]
        _, param_element, field_element = next(item for item in self.ELEMENTS if item[0] == label)
        element_rate = float(state["modifiers"].get(f"{field_element}AttackRate", 1.0))
        reinforce = self.data["reinforce"][str(
            int(weapon["reinforceTypeId"]) + int(panel["upgrade"])
        )]
        if correction_id < 0:
            correction_id = int(weapon["attackElementCorrectId"])
        correction = self.data["corrections"].get(str(correction_id), {})
        graph = self.data["graphs"][str(int(weapon[f"correctType_{param_element}"]))]
        scaling_correction = 0.0
        for stat_label, correction_stat, weapon_scaling, reinforce_scaling in self.SCALING:
            if not int(correction.get(f"is{correction_stat}Correct_by{param_element}", 1)):
                continue
            scaling = float(weapon[weapon_scaling]) * float(reinforce[reinforce_scaling])
            overwrite = float(correction.get(
                f"overwrite{correction_stat}CorrectRate_by{param_element}", -1
            ))
            if overwrite >= 0:
                scaling = overwrite
            effective_stat = float(state["stats"][stat_label])
            if (panel.get("twoHanded") and stat_label == "力量"
                    and self.action_data["twoHandStrengthBonus"].get(str(int(weapon["id"])), False)):
                effective_stat = math.floor(effective_stat * 1.5)
            scaling_correction += self._graph_value(graph, effective_stat) * scaling / 100.0
        tier = min(3, int(weapon["rarity"]) + int(panel["upgrade"]))
        _, _, weapon_rate, adjustment = self._temporary_weapon_modifiers(panel["temporaryBuffRows"], state, field_element, hit)
        return ((1.0, 1.23, 1.5, 1.8)[tier] * 0.6 * (1.0 + scaling_correction) * element_rate
                * adjustment * (weapon_rate if weapon_attack else 1.0))

    def _action_panel_element(self, panel: dict, state: dict, label: str,
                              correction_id: int, hit: dict | None = None) -> float:
        """Return the weapon-panel part used by an AtkParam action.

        overwriteAttackElementCorrectId replaces the physical scaling correction for
        the action instead of reusing the already calculated weapon panel.  The other
        elemental panel terms continue to use the weapon panel, matching the current
        parameter calculator's A-component chain.
        """
        if label != "物理" or correction_id < 0:
            element = next(field for name, _, field in self.ELEMENTS if name == label)
            flat, power, rate, adjustment = self._temporary_weapon_modifiers(panel["temporaryBuffRows"], state, element, hit)
            return (float(panel["baseElements"][label]) * power
                    + flat * float(state["modifiers"].get(f"{element}AttackRate", 1))) * rate * adjustment
        weapon = panel["weapon"]
        correction = self.data["corrections"].get(str(correction_id), {})
        graph = self.data["graphs"][str(int(weapon["correctType_Physics"]))]
        reinforce = self.data["reinforce"][str(
            int(weapon["reinforceTypeId"]) + int(panel["upgrade"])
        )]
        scaling_correction = 0.0
        for stat_label, correction_stat, weapon_scaling, reinforce_scaling in self.SCALING:
            if not int(correction.get(f"is{correction_stat}Correct_byPhysics", 1)):
                continue
            scaling = float(weapon[weapon_scaling]) * float(reinforce[reinforce_scaling])
            overwrite = float(correction.get(
                f"overwrite{correction_stat}CorrectRate_byPhysics", -1
            ))
            if overwrite >= 0:
                scaling = overwrite
            effective_stat = float(state["stats"][stat_label])
            if (panel["twoHanded"] and stat_label == "力量"
                    and self.action_data["twoHandStrengthBonus"].get(
                        str(int(weapon["id"])), False
                    )):
                effective_stat = math.floor(effective_stat * 1.5)
            scaling_correction += self._graph_value(graph, effective_stat) * scaling / 100.0
        flat, power, rate, adjustment = self._temporary_weapon_modifiers(panel["temporaryBuffRows"], state, "physics", hit)
        element_rate = float(state["modifiers"].get("physicsAttackRate", 1.0))
        original_intrinsic = float(weapon["attackBasePhysics"]) * panel["fixedMultipliers"]["物理"]
        retained_flat = float(panel["baseElements"]["物理"]) - original_intrinsic
        corrected = (float(weapon["attackBasePhysics"]) * float(reinforce["physicsAtkRate"])
                     * 0.6 * (1.0 + scaling_correction) * element_rate + retained_flat)
        return (corrected * power + flat * element_rate) * rate * adjustment

    def catalyst_spells(self, weapon_id: int) -> list[dict]:
        catalyst = self.spell_data["catalysts"].get(str(int(weapon_id)), {})
        return [self.spell_by_id[spell_id] for spell_id in catalyst.get("spellIds", [])
                if spell_id in self.spell_by_id]

    def spell_affiliations(self, spell_id: int) -> list[str]:
        """Use the same PARAM subcategories as the generated school bonuses.

        Labels come from the corresponding bundled affix text, not spell-name
        guesses. Categories with no school-specific bonus have no affiliation.
        """
        spell = self.spell_by_id[int(spell_id)]
        categories = set(spell.get("subCategories", []))
        categories.update(category for branch in spell["branches"]
                          for hit in branch["hits"] for category in hit.get("subCategories", []))
        names = set()
        for effects in self.data.get("conditionalModifiers", {}).values():
            for effect in effects:
                name = str(effect["name"])
                if (categories.intersection(effect["categories"])
                        and name.startswith("强化") and name.endswith(("的魔法", "的祷告"))):
                    names.add(name.removeprefix("强化"))
        return sorted(names)

    def spell_collection(self, panel: dict, state: dict) -> list[dict]:
        """Calculate every spell compatible with the selected catalyst."""
        kind = {"法杖": "魔法", "圣印记": "祷告"}.get(panel["category"])
        result = []
        for spell in sorted(self.spell_by_id.values(), key=lambda row: (row["name"], row["id"])):
            if kind is None or spell["kind"] != kind:
                continue
            actions = self.spell_actions(int(spell["id"]), panel, state)
            if not actions:
                continue
            result.append({"spell": spell, "affiliations": self.spell_affiliations(int(spell["id"])),
                           "actions": actions})
        return result

    def available_skills(self, weapon_id: int) -> list[dict]:
        entry = self.skill_data["weapons"].get(str(int(weapon_id)), {})
        return [self.skill_by_id[skill_id] for skill_id in entry.get("choices", [])
                if skill_id in self.skill_by_id]

    def temporary_buff_unavailable(self, effect_id: int, weapon: dict) -> str:
        buff = self.temporary_buffs.get(effect_id)
        if buff is None or "162:0" not in buff["conflictGroups"]:
            return ""
        if buff["sourceKind"] == "skill":
            if not any(row["id"] == buff["sourceId"] for row in self.available_skills(int(weapon["id"]))):
                return "当前武器不能使用该战技附魔，不可选择"
        elif not weapon["isEnhance"]:
            return "当前武器不能使用道具或法祷附魔，不可选择"
        return ""

    def skill_actions(self, skill_id: int, panel: dict, state: dict) -> list[dict]:
        skill = self.skill_by_id[int(skill_id)]
        auxiliary_note = self.AUXILIARY_SKILL_EFFECTS.get(int(skill_id))
        weapon = panel["weapon"]
        base_id = int(weapon["id"])
        if base_id not in self.weapon_by_id:
            base_id = next(int(origin) for origin, rows in self.data["weaponVariants"].items()
                           if any(int(row["id"]) == base_id for row in rows))
        poise = float(self.action_data["weaponPoise"].get(str(base_id), 0))
        rescue = float(self.action_data["weaponRescue"].get(str(int(weapon["id"])),
                       self.action_data["weaponRescue"].get(str(base_id), 0)))
        elements = (("物理", "atkPhysCorrection", "atkPhys"),
                    ("魔力", "atkMagCorrection", "atkMag"),
                    ("火", "atkFireCorrection", "atkFire"),
                    ("雷", "atkThunCorrection", "atkThun"),
                    ("圣", "atkDarkCorrection", "atkDark"))
        common_tae = set.intersection(*(
            {event["tae"] for event in hit.get("taeEvents", [])}
            for hit in skill["hits"]
        )) if skill["hits"] else set()
        sequence = {}
        if len(common_tae) == 1 and len(skill["hits"]) > 1:
            group = next(iter(common_tae))
            times = [(min(float(event["start"]) for event in hit["taeEvents"]
                          if event["tae"] == group), int(hit["atkId"]))
                     for hit in skill["hits"]]
            if len({time for time, _ in times}) == len(times):
                sequence = {attack_id: index + 1 for index, (_, attack_id)
                            in enumerate(sorted(times))}
        hits = []
        shown_cost_actions: set[str] = set()
        fp_costs = {
            action: int(value) for action, value in skill["fp"].items() if int(value) > 0
        }
        represented_cost_actions = {
            str(hit.get("costAction") or "") for hit in skill["hits"]
            if str(hit.get("costAction") or "")
        }
        hidden_cost_actions = set(fp_costs) - represented_cost_actions
        cost_labels = {"L2": "发动", "R1": "轻击", "R2": "重击", "L1": "防御"}
        hidden_activation_shown = False
        for hit in skill["hits"]:
            projectile_paths = hit.get("projectilePaths", [])
            path_text = "；".join(
                f"行为 #{path['behavior'][0]['behaviorRowId']} → "
                + " → ".join(f"子弹 #{node['bulletId']}×{node['numShoot']}"
                             for node in path["chain"])
                for path in projectile_paths if path["behavior"]
            )
            behavior_text = "；".join(
                f"当前武器模组 {row['variationId']} → 行为 #{row['behaviorRowId']}"
                for row in hit.get("verifiedBehaviorRows", [])
            )
            components = {}
            rates = []
            categories = [int(hit[f"subCategory{index}"]) for index in range(1, 6)
                          if int(hit[f"subCategory{index}"]) > 0]
            bonuses, applied = self._action_modifiers(state, "战技", categories)
            no_damage = hit.get("damageFormulaHint") == "none"
            has_weapon_rate = (not no_damage
                               and any(float(hit[field]) > 0 for _, field, _ in elements))
            has_independent_base = (not no_damage
                                    and any(float(hit[field]) > 0 for _, _, field in elements))
            for label, correction, flat in elements:
                if no_damage:
                    continue
                rate = float(hit[correction]) / 100.0
                base = float(hit[flat])
                if not rate and not base or not panel["exactElements"][label] and not base:
                    continue
                fixed = (base * self._fixed_multiplier(
                    panel, state, label, int(hit.get("overwriteAttackElementCorrectId", -1)), hit,
                ) if base else 0.0)
                panel_element = self._action_panel_element(
                    panel, state, label, int(hit.get("overwriteAttackElementCorrectId", -1)), hit,
                )
                amount = panel_element * rate + fixed
                element = next(field for name, _, field in self.ELEMENTS if name == label)
                amount *= bonuses[element]
                if amount:
                    components[label] = amount
                    parts = []
                    if rate:
                        parts.append(f"{rate * 100:g}%")
                    if base:
                        parts.append(f"固定值{base:g}")
                    rates.append(f"{label}{'+'.join(parts)}")
            if not rates:
                rates.append("无伤害")
            formula_type = ("无伤害" if no_damage else
                            "混合" if has_weapon_rate and has_independent_base else
                            "固定值" if has_independent_base else
                            "单属性面板" if len(components) == 1 else "武器面板")
            if formula_type == "武器面板" and len(rates) > 1:
                active_rates = [float(hit[correction]) for label, correction, _ in elements
                                if label in components]
                if len(set(active_rates)) == 1:
                    active_labels = "、".join(label for label, _, _ in elements if label in components)
                    rates = [f"面板{active_rates[0]:g}%({active_labels})"]
            target_effects = [int(hit[f"spEffectId{index}"]) for index in range(5)
                              if int(hit[f"spEffectId{index}"]) > 0]
            for path in projectile_paths:
                for node in path["chain"]:
                    if int(node["atkId"]) != int(hit["atkId"]):
                        continue
                    target_effects.extend(node.get("targetEffectIds", []))
            statuses, combo = self._action_metadata(panel, hit, target_effects, state)
            reference_action = hit.get("referenceAction")
            parameter_label = str(hit.get("parameterLabel") or "")
            reference_label = str((reference_action or {}).get("action") or "")
            if parameter_label:
                phase = parameter_label
            elif reference_label:
                phase = reference_label
            elif int(hit["atkId"]) == skill["atkParamId"]:
                phase = "直接判定"
            else:
                phase = "候选判定"
            if not reference_action and not hit.get("parameterLabel"):
                for path in projectile_paths:
                    for index, node in enumerate(path["chain"]):
                        if int(node["atkId"]) == int(hit["atkId"]):
                            phase = "投射物" if index == 0 else f"碰撞派生 {index}"
                            break
                if phase == "直接判定" and int(hit["atkId"]) in sequence:
                    phase = f"时序第{sequence[int(hit['atkId'])]}段"
            tae_events = hit.get("taeEvents", [])
            tae_path = ""
            if tae_events:
                event = tae_events[0]
                tae_path = (f"；当前 TAE {event['tae']} 动画 {event['animationId']} "
                            f"事件 {event['type']} {float(event['start']):.2f}s "
                            f"→ 行为判定 {event['judgeId']}")
            hit_damage = math.floor(sum(components.values()) + 1e-6)
            hit_poise = (poise * float(hit["atkSuperArmorCorrection"]) / 100.0
                         + float(hit["atkSuperArmor"]))
            hit_rescue = math.floor(rescue * float(hit["reviveDamageCorrection"]) / 100.0
                                    + 1e-6)
            hit_impact = int(hit.get("dmgLevel", 0))
            if (hit_damage == 0 and not statuses and combo is None and hit_impact == 0
                    and abs(hit_poise) < 1e-9 and hit_rescue == 0):
                continue
            cost_action = str(hit.get("costAction") or "")
            cost_phase = str(hit.get("costPhase") or "")
            cost_group = (f"{cost_action}|{cost_phase}"
                          if cost_action == "R2" and cost_phase else cost_action)
            show_branch_cost = bool(cost_group and cost_group not in shown_cost_actions)
            if show_branch_cost:
                shown_cost_actions.add(cost_group)
            branch_stamina = skill.get("branchStamina", {}).get(cost_action, [])
            own_stamina = [value for value in hit["stamina"] if int(value) > 0]
            stamina_values = (own_stamina or branch_stamina) if show_branch_cost else []
            mp_text = "—"
            if show_branch_cost and cost_action in fp_costs:
                current_cost = fp_costs[cost_action]
                if ("L2" in hidden_cost_actions and cost_action != "L2"
                        and not hidden_activation_shown):
                    mp_text = (f"发动 {fp_costs['L2']} + "
                               f"{cost_labels.get(cost_action, cost_action)} {current_cost}")
                    hidden_activation_shown = True
                elif cost_action == "L2":
                    different_followups = [
                        fp_costs[action] for action in ("R1", "R2")
                        if action in hidden_cost_actions and fp_costs[action] != current_cost
                    ]
                    if different_followups:
                        mp_text = f"发动 {current_cost} / 追加 {different_followups[0]}"
                    elif len(set(fp_costs.values())) > 1:
                        mp_text = f"发动 {current_cost}"
                    else:
                        mp_text = str(current_cost)
                elif len(set(fp_costs.values())) > 1:
                    mp_text = f"{cost_labels.get(cost_action, cost_action)} {current_cost}"
                else:
                    mp_text = str(current_cost)
            hits.append({
                "atkId": int(hit["atkId"]), "rates": rates, "components": components,
                "physicalType": self._physical_type(hit, panel),
                "damage": hit_damage,
                "formulaType": formula_type, "appliedEffects": applied,
                "notes": "；".join(filter(None, (auxiliary_note, self._health_effect_notes(target_effects)))) or "—",
                "statuses": statuses, "combo": combo, "impact": hit_impact,
                "phaseLabel": phase,
                "poise": hit_poise,
                "rescue": hit_rescue,
                "stamina": " / ".join(map(str, stamina_values)) or "—",
                "mp": mp_text,
                "numShoot": (int(projectile_paths[0]["chain"][0]["numShoot"])
                             if len(projectile_paths) == 1 else 1),
                "path": ("SwordArtsParam → AtkParam_Pc"
                          if int(hit["atkId"]) == skill["atkParamId"]
                          else "SwordArtsParam → 同技能族 AtkParam_Pc"
                          if skill["referenceSource"] == "current-family-alias"
                          else "SwordArtsParam → Behavior/TAE/Bullet → AtkParam_Pc"
                          if skill["referenceSource"] == "current-chain"
                          else "SwordArtsParam → AtkParam_Pc"
                          if skill["referenceSource"] == "name-only"
                          else "SwordArtsParam → AtkParam_Pc")
                        + (f"；{behavior_text}" if behavior_text else "")
                        + (f"；{path_text}" if path_text else "") + tae_path,
                "sourceLabel": next((node.get("name") for path in projectile_paths
                                      for node in path["chain"] if node.get("name")), ""),
                "referenceAction": reference_action,
                "atkIds": [int(hit["atkId"])],
            })
        merged_hits = []
        merged_keys = {}
        for hit in hits:
            if not hit.get("referenceAction"):
                merged_hits.append(hit)
                continue
            key = (
                hit["phaseLabel"], tuple(hit["rates"]), hit["damage"], hit["formulaType"],
                tuple(sorted(hit["components"].items())), hit["notes"], hit["poise"],
                hit["rescue"], hit["impact"], hit["combo"],
                tuple((item["name"], item["value"]) for item in hit["statuses"]),
                hit["stamina"], hit["mp"], hit["numShoot"],
            )
            existing = merged_keys.get(key)
            if existing is None:
                merged_keys[key] = hit
                merged_hits.append(hit)
                continue
            existing["atkIds"].extend(hit["atkIds"])
            if hit.get("path") and hit["path"] not in existing["path"]:
                existing["path"] += f"；等价参数 {hit['atkId']} 已合并"
        hits = merged_hits
        if not hits:
            if not auxiliary_note:
                return []
            mp = next((int(skill["fp"][action]) for action in ("L2", "R1", "R2", "L1")
                       if int(skill["fp"].get(action, -1)) > 0), 0)
            return [self._auxiliary_action(
                f"战技 · {skill['name']}", auxiliary_note,
                mp=str(mp) if mp > 0 else "—", path="SwordArtsParam → SpEffectParam",
            )]
        uncertain = skill["referenceSource"] == "name-only"
        return [{"name": f"战技 · {skill['name']}", "kind": "skill", "sourceId": int(skill_id),
                 "candidateBranches": uncertain, "hits": hits}]

    def spell_actions(self, spell_id: int, panel: dict, state: dict) -> list[dict]:
        spell = self.spell_by_id[int(spell_id)]
        auxiliary_note = self.AUXILIARY_SPELL_EFFECTS.get(str(spell["name"]))
        if auxiliary_note and spell.get("onHitEffectIds"):
            health_notes = self._health_effect_notes(spell["onHitEffectIds"])
            if health_notes:
                auxiliary_note += "；" + health_notes
        weapon_id = int(panel["weapon"]["id"])
        base_id = weapon_id
        if base_id not in self.weapon_by_id:
            base_id = next(int(origin) for origin, rows in self.data["weaponVariants"].items()
                           if any(int(row["id"]) == base_id for row in rows))
        base_poise = float(self.action_data["weaponPoise"].get(str(base_id), 0))
        base_rescue = float(self.action_data["weaponRescue"].get(
            str(weapon_id), self.action_data["weaponRescue"].get(str(base_id), 0)
        ))
        elements = (("物理", "atkPhysCorrection", "atkPhys", "physics"),
                    ("魔力", "atkMagCorrection", "atkMag", "magic"),
                    ("火", "atkFireCorrection", "atkFire", "fire"),
                    ("雷", "atkThunCorrection", "atkThun", "thunder"),
                    ("圣", "atkDarkCorrection", "atkDark", "dark"))
        result = []
        for branch in spell["branches"]:
            if branch.get("inferred"):
                continue
            hits = []
            for hit_index, hit in enumerate(branch["hits"]):
                components = {}
                rates = []
                categories = list({*spell.get("subCategories", []), *hit.get("subCategories", [])})
                bonuses, applied = self._action_modifiers(state, str(spell["kind"]), categories)
                no_damage = hit.get("damageFormulaHint") == "none"
                # Zero-base elements still carry default corrections; these are not
                # an instruction to add the catalyst's melee weapon damage.
                for label, correction, base_field, modifier in elements:
                    base = float(hit["bases"][base_field])
                    if no_damage or not base:
                        continue
                    fixed = base * self._fixed_multiplier(
                        panel, state, label,
                        int(hit.get("overwriteAttackElementCorrectId", -1)), hit, weapon_attack=False,
                    )
                    amount = fixed * bonuses[modifier]
                    if amount:
                        components[label] = amount
                        rates.append(f"{label}固定值{base:g}")
                if not rates:
                    rates.append("无直接伤害")
                formula_type = "固定值" if components else "无直接伤害"
                path = " → ".join(
                    f"{node['relation']}"
                    + (f" 子弹 #{node['bulletId']}" if node.get("bulletId") is not None else "")
                    + (f" 行为 #{node['behaviorRowId']}"
                       if node.get("behaviorRowId") is not None else "")
                    for node in hit["path"]
                )
                statuses, combo = self._hit_metadata(hit.get("targetEffectIds", []), state)
                duplicate_count = len(hit.get("alternatePaths", []))
                if duplicate_count:
                    path += f"(另合并 {duplicate_count} 条等价路径)"
                rescue_contributors = hit.get("rescueContributorAtkIds", [])
                if rescue_contributors:
                    path += ("；救人值合并中间判定 "
                             + "、".join(f"#{int(value)}" for value in rescue_contributors))
                damage = math.floor(sum(components.values()) + 1e-6)
                poise = (base_poise * float(hit["poiseCorrection"]) / 100.0
                         + float(hit["poise"]))
                rescue = math.floor(base_rescue * float(hit["rescueCorrection"]) / 100.0
                                    + 1e-6)
                impact = int(hit["impact"])
                health_notes = self._health_effect_notes(hit.get("targetEffectIds", []))
                if (damage == 0 and not statuses and combo is None and impact == 0
                        and abs(poise) < 1e-9 and rescue == 0 and not health_notes):
                    continue
                hits.append({
                    "atkId": hit["atkId"], "rates": rates, "components": components,
                    "physicalType": self._physical_type(hit, panel),
                    "damage": damage,
                    "formulaType": formula_type,
                    "appliedEffects": applied,
                    "notes": "；".join(filter(None, (
                        auxiliary_note if hit_index == 0 else None,
                        spell.get("effectNote") or health_notes,
                    ))) or "—",
                    "statuses": statuses, "combo": combo, "impact": impact,
                    "poise": poise,
                    "rescue": rescue,
                    "stamina": "—", "mp": "—",
                    "numShoot": int(hit["numShoot"]),
                    "path": path,
                    "sourceLabel": hit.get("bulletName", ""),
                    "atkIds": hit.get("atkIds", [hit["atkId"]]),
                    "phaseLabel": (str(hit.get("parameterLabel")) if hit.get("parameterLabel") else
                                   "碰撞派生" if any(node["relation"] == "命中生成"
                                                   for node in hit["path"]) else
                                   "间隔派生" if any(node["relation"] == "间隔生成"
                                                      for node in hit["path"]) else
                                   "投射物" if hit.get("bulletId") is not None else "直接判定"),
                })
            if hits:
                label = str(branch.get("label") or f"释放 {branch['slot']}")
                charged = "蓄力" in label and "不蓄力" not in label
                stamina = int(spell["chargeStamina"] if charged and spell["chargeStamina"] > 0
                              else spell["stamina"])
                mp = int(spell["chargeMp"] if charged and spell["chargeMp"] > 0
                         else spell["mp"])
                hits[0]["stamina"] = str(stamina) if stamina > 0 else "—"
                loop_mp = int(spell.get("loopMp", -1))
                if loop_mp > 0:
                    hits[0]["mp"] = (f"持续 {loop_mp}" if mp == loop_mp
                                     else f"{mp} + 持续 {loop_mp}")
                else:
                    hits[0]["mp"] = str(mp) if mp > 0 else "—"
                action_name = str(spell["name"]) if label == "命中" else f"{spell['name']} · {label}"
                result.append({"name": action_name, "kind": "spell", "sourceId": int(spell_id), "hits": hits})
        if not result and auxiliary_note:
            stamina = int(spell.get("stamina", 0))
            mp = int(spell.get("mp", 0))
            result.append(self._auxiliary_action(
                f"{spell['name']} · 辅助效果", auxiliary_note,
                stamina=str(stamina) if stamina > 0 else "—",
                mp=str(mp) if mp > 0 else "—", path="Magic → SpEffectParam",
            ))
        for action in result:
            for hit in action["hits"]:
                if any(name in hit["notes"] for name in
                       ("中毒", "腐败", "出血", "冻伤", "睡眠", "催眠", "发狂", "癫火", "骤死", "咒死")):
                    hit["notes"] = "—"
        return result

    @staticmethod
    def _auxiliary_action(name: str, notes: str, *, stamina: str = "—", mp: str = "—",
                          path: str) -> dict:
        return {"name": name, "hits": [{
            "atkId": 0, "atkIds": [], "rates": ["无伤害"], "components": {},
            "damage": 0, "formulaType": "辅助效果", "appliedEffects": [],
            "notes": notes, "statuses": [], "combo": None, "impact": None,
            "phaseLabel": "辅助效果", "poise": None, "rescue": None,
            "stamina": stamina, "mp": mp, "numShoot": 1,
            "path": path, "sourceLabel": "",
        }]}

    def weapon_actions(self, weapon_id: int, panel: dict, hero_name: str,
                       two_handed: bool, state: dict | None = None) -> list[dict]:
        module = self.action_data["weaponModules"].get(str(int(weapon_id)))
        if module is None:
            return []
        category = str(panel["category"])
        special_key = (self.action_data["specialModules"].get(f"{hero_name}|{int(weapon_id)}")
                       or self.action_data["specialModules"].get(f"{hero_name}|{category}"))
        key = special_key or module["key"]
        variations = []
        if special_key and module["heroBehaviorVariationId"] >= 0:
            variations.append(module["heroBehaviorVariationId"])
        variations.append(module["behaviorVariationId"])
        base_variation = self.action_data["categoryBaseVariation"].get(category)
        if base_variation is not None:
            variations.append(base_variation)
        projectile_variation = self.action_data["projectileVariations"].get(category)
        if projectile_variation is not None:
            variations.append(projectile_variation)
        cost_layers = [self.action_data["behaviorCosts"].get(str(value), {}) for value in variations]
        base_poise = float(self.action_data["weaponPoise"].get(str(int(weapon_id)), 0))
        base_rescue = float(self.action_data["weaponRescue"].get(
            str(int(panel["weapon"]["id"])),
            self.action_data["weaponRescue"].get(str(int(weapon_id)), 0),
        ))
        labels = (("物理", "atkPhysCorrection", "atkPhys"),
                  ("魔力", "atkMagCorrection", "atkMag"),
                  ("火", "atkFireCorrection", "atkFire"),
                  ("雷", "atkThunCorrection", "atkThun"),
                  ("圣", "atkDarkCorrection", "atkDark"))
        results = []
        for action in self.action_data["actions"].get(key, []):
            name = str(action["name"])
            critical_rate = float(panel["weapon"]["criticalAtkRate"]) if "处决" in name else 1.0
            stance = str(action.get("stance") or
                         ("single" if name.startswith("单手") else
                          "two-handed" if name.startswith(("双手", "共持")) else
                          "dual" if name.startswith(("双武器", "各持")) else
                          "left" if name.startswith("左手") else "other"))
            if stance == "single" and two_handed:
                continue
            if stance == "two-handed" and not two_handed:
                continue
            if stance == "left" or (stance == "dual" and two_handed):
                continue
            hits = []
            cost_shown = False
            for hit in action["hits"]:
                attack_id = str(int(hit["atkId"]))
                costs = next((layer[attack_id] for layer in cost_layers if attack_id in layer), [])
                damage = 0.0
                rates = []
                components = {}
                categories = [int(hit[f"subCategory{index}"]) for index in range(1, 6)
                              if int(hit[f"subCategory{index}"]) > 0]
                bonuses, applied = self._action_modifiers(state or {}, "武器", categories)
                if "处决" in name and 30_002_090 in (state or {}).get("effectIds", []):
                    bonuses = {element: rate * 1.24 for element, rate in bonuses.items()}
                    applied.append("短剑护符")
                for label, correction_field, base_field in labels:
                    correction_id = int(hit.get("overwriteAttackElementCorrectId", -1))
                    exact = (self._action_panel_element(panel, state, label, correction_id, hit)
                             if state is not None else float(panel["exactElements"][label]))
                    if exact <= 0 and float(hit[base_field]) <= 0:
                        continue
                    rate = float(hit[correction_field]) / 100.0
                    element = next(field for name, _, field in self.ELEMENTS if name == label)
                    base = float(hit[base_field])
                    fixed = (base * self._fixed_multiplier(
                        panel, state, label, correction_id, hit,
                    ) if base and state is not None else base)
                    component = (exact * rate * critical_rate + fixed) * bonuses[element]
                    damage += component
                    components[label] = component
                    parts = []
                    if rate:
                        parts.append(f"{rate * critical_rate * 100:g}%")
                    if base:
                        parts.append(f"固定值{base:g}")
                    rates.append(f"{label}{'+'.join(parts)}")
                if len(rates) > 1 and all(float(hit[base_field]) == 0
                                          for _, _, base_field in labels):
                    active_rates = [float(hit[correction_field]) for label, correction_field, _ in labels
                                    if label in components]
                    if len(set(active_rates)) == 1:
                        active_labels = "、".join(label for label, _, _ in labels if label in components)
                        rates = [f"面板{active_rates[0] * critical_rate:g}%({active_labels})"]
                effect_ids = [
                    int(hit[f"spEffectId{index}"]) for index in range(5)
                    if int(hit[f"spEffectId{index}"]) > 0
                ]
                statuses, combo = self._action_metadata(panel, hit, effect_ids, state)
                stamina = "—"
                positive_costs = sorted(value for value in costs if value > 0)
                if not cost_shown and positive_costs:
                    stamina = " / ".join(map(str, positive_costs))
                    cost_shown = True
                hits.append({
                    "atkId": int(hit["atkId"]),
                    "physicalType": self._physical_type(hit, panel),
                    "rates": rates,
                    "damage": math.floor(damage + 1e-6),
                    "components": components,
                    "appliedEffects": applied,
                    "notes": self._health_effect_notes(effect_ids) or "—", "statuses": statuses, "combo": combo,
                    "impact": int(hit.get("dmgLevel", 0)),
                    "poise": base_poise * float(hit["atkSuperArmorCorrection"]) / 100.0
                             + float(hit["atkSuperArmor"]),
                    "rescue": math.floor(base_rescue * float(hit["reviveDamageCorrection"]) / 100.0
                                         + 1e-6),
                    "stamina": stamina,
                    "mp": "—",
                })
            if not hits:
                continue
            results.append({"name": name, "kind": "weapon", "sourceId": int(weapon_id), "hits": hits})
        return results
