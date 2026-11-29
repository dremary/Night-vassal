from __future__ import annotations

import csv
import json
from pathlib import Path

import yaml


POI_PREFIXES = ("30", "32", "34", "37", "38", "40", "41", "50", "5110", "510", "52", "5358", "5359", "5367", "5368")
MERCHANT_KIND = 49400
HOLLOW_LARGE_MERCHANT_KIND = 53990
HIDDEN_ROT_CAMPS = {43300, 43301}
UNDERGROUND_POSITION_IDS = {1160, 1159, 1107, 1110, 1153, 1175, 1174}
HOLLOW_TOWER_SLOTS = {
    1111: ("东南", 1), 1112: ("东南", 2), 1113: ("东南", 3),
    1114: ("西北", 1), 1115: ("西北", 2), 1116: ("西北", 3),
}
HOLLOW_DAY2_CIRCLES = {12000: "北", 12001: "南"}
HOLLOW_CITY_SEWER_SLOTS = ((1141, 1145), (1135, 1138))
HOLLOW_SEWER_NAMES = {
    53600: "恶兆猎人",
    53610: "猎犬骑士",
    53700: "失乡骑士",
    53710: "咒剑士",
    53720: "恶兆之子",
}
FIELD_BOSS_POSITION_RANGE = range(750, 764)
EVERGAOL_POSITION_RANGE = range(601, 608)
MAJOR_BASE_POSITION_RANGE = range(100, 130)
MINOR_BASE_POSITION_RANGE = range(300, 365)
FOREST_BLESSINGS = {
    # RotRew_500 -> WorldMapPointParam.eventFlagId1. The three map-point rows
    # are 64443630, 64443730 and 64453730 respectively (icon 42201).
    1046300590: (44, 36, 98.66, -54.77),
    1047300590: (44, 37, -24.1, -128.14),
    1057300590: (45, 37, 97.22, -34.28),
}


def _visible_kind(kind: int) -> int:
    """Do not expose a mage tower's solution as an observation."""
    if 40000 <= kind <= 40009:
        return 40000
    if 51100 <= kind <= 51109:
        return 51100
    return kind


def _is_mage_tower(kind: int) -> bool:
    return 40000 <= kind <= 40009 or 51100 <= kind <= 51109


def _point_name(kind: int, names: dict[str, str], empty: str = "无建筑") -> str:
    if kind == 0:
        return empty
    if _is_mage_tower(kind):
        return "魔法师塔"
    return names.get(str(kind), f"地标 {kind}")

# These encounters use the red field-boss marker on the source map.  IDs with
# the same Chinese name are intentionally covered by name as DLC/variant rows
# do not consistently share one numeric range.
DANGEROUS_FIELD_BOSSES = {
    "龙装", "大树守卫", "卡利亚禁卫", "铃珠猎人", "飞龙", "腐烂树灵",
    "祖灵", "黑剑眷属", "化身", "土龙", "死亡仪式鸟",
}
EVERGAOL_TIERS = {
    **{kind: "blue" for kind in (46502, 46503, 46504, 46505, 46602, 46603, 46604, 46605, 46606)},
    **{kind: "purple" for kind in (46700, 46701, 46702, 46703, 46704, 46800)},
    **{kind: "gold" for kind in (46801, 46802)},
}

def _world_coord(grid_x: int, grid_z: int, x: float, z: float) -> tuple[int, int]:
    """Project a world point onto the directly stitched six-by-six L0 tile canvas."""
    return (round(((grid_x - 41) * 256 + x + 128) / 1536 * 750),
            round(((40 - grid_z) * 256 - z + 128) / 1536 * 750))


class MapAnalyzer:
    """Fixed-template, user-filled map-pattern selector; no image recognition."""

    TERRAIN_NAMES = {0: "宁姆韦德", 1: "山顶", 2: "火山口", 3: "腐败森林", 4: "大空洞", 5: "“隐城”诺克拉提欧"}
    NIGHTLORD_NAMES = {
        0: "“黑夜野兽”格拉狄乌斯", 1: "“黑夜之爵”艾德雷", 2: "“黑夜之智”格诺斯塔",
        3: "“深海黑夜”玛利斯", 4: "“黑夜之魔”利普拉", 5: "“黑夜光骑士”弗格尔",
        6: "“黑夜雾霾”卡莉果", 7: "“黑夜王”布德奇冥", 8: "安定者们", 9: "废弃物之王",
    }
    START_NAMES = {
        700: "西南边缘", 701: "风暴山丘关卡南侧", 702: "习战者破屋西侧",
        703: "风暴山丘地道上方", 704: "湖区东南", 705: "骑兵大桥东侧",
        706: "圣人桥东北", 707: "小黄金树", 708: "唤声船下方",
        13000: "大空洞西南", 13001: "大空洞南部", 13002: "大空洞东北",
    }
    # The nine normal spawn markers use the fixed 1000 x 1000 map canvas
    # coordinates exposed by the map-pattern UI. They are not ordinary
    # WorldMapPointParam positions and must not pass through _normal_coord().
    NORMAL_STARTS = {
        700: (.20, .75),
        701: (.21, .56),
        702: (.23, .35),
        703: (.35, .41),
        704: (.56, .81),
        705: (.55, .67),
        706: (.52, .21),
        707: (.81, .59),
        708: (.67, .39),
    }
    HOLLOW_STARTS = {
        13000: (.27, .67),
        13001: (.54, .84),
        13002: (.76, .28),
    }

    def __init__(self, data_dir: Path, map_dir: Path):
        self.data_dir, self.map_dir = data_dir, map_dir
        with (data_dir / "map_patterns.csv").open("r", encoding="utf-8-sig", newline="") as handle:
            self.patterns = list(csv.DictReader(handle))
        with (data_dir / "map_names.csv").open("r", encoding="utf-8-sig", newline="") as handle:
            rows = list(csv.reader(handle))
        self.names = {row[0]: row[1] for row in rows[1:] if len(row) >= 2}
        raid_path = data_dir / "map_raid_events.json"
        self.raid_events: dict[str, str] = (
            json.loads(raid_path.read_text(encoding="utf-8")) if raid_path.exists() else {}
        )
        self.crystals = yaml.safe_load((data_dir / "crystal.yaml").read_text(encoding="utf-8"))
        geometry = json.loads((data_dir / "map-geometry.json").read_text(encoding="utf-8"))
        # WorldMapPointParam[164453900], projected with the current game tile canvas.
        self.legendary_merchant_position = tuple(geometry["legendaryMerchant"])
        self.normal_positions: dict[int, tuple[int, int]] = {}
        self.hollow_positions: dict[int, tuple[int, int]] = {}
        self.hollow_position_layers: dict[tuple[int, int], str] = {}
        with (data_dir / "positions.csv").open("r", encoding="utf-8-sig", newline="") as handle:
            for row in csv.DictReader(handle):
                pos_id, x, y = int(row["ID"]), float(row["picX"]), float(row["picY"])
                self.normal_positions[pos_id] = (round(x), round(y))
                self.hollow_positions[pos_id] = (round(x), round(y))
                self.hollow_position_layers[self.hollow_positions[pos_id]] = (
                    "lower" if pos_id in UNDERGROUND_POSITION_IDS else "surface"
                )
        construct_details: dict[int, list[dict]] = {}
        with (data_dir / "constructs.csv").open("r", encoding="utf-8-sig", newline="") as handle:
            for row in csv.reader(handle):
                if not row or row[0] == "ID": continue
                try:
                    pattern_id, kind = int(row[1]), int(row[2])
                    display_position, coordinate_position = int(row[4]), int(row[5])
                    is_displayed = row[3] == "1"
                    construct_details.setdefault(pattern_id, []).append({
                        "kind": kind,
                        "position": display_position,
                        "coordinatePosition": coordinate_position,
                        "displayed": is_displayed,
                    })
                except (ValueError, IndexError):
                    continue
        self.pattern_constructs: dict[int, dict[tuple[int, int], int]] = {}
        self.pattern_observations: dict[int, dict[str, int]] = {}
        self.observation_points: dict[str, dict] = {}
        self.pattern_details: dict[int, list[dict]] = {}
        for pattern in self.patterns:
            pid, terrain = int(pattern["id"]), int(pattern["Special"])
            positions = self.hollow_positions if terrain == 4 else self.normal_positions
            major: dict[tuple[int, int], int] = {}
            observations: dict[str, int] = {}
            details: list[dict] = []
            for construct in construct_details.get(pid, []):
                kind = int(construct["kind"])
                if kind in HIDDEN_ROT_CAMPS:
                    continue
                pos_id = int(construct["position"])
                if pos_id not in positions:
                    continue
                category = self._construct_category(terrain, int(construct["coordinatePosition"]), kind)
                visible_kind = _visible_kind(kind)
                if category == "major":
                    # 未定名的图标型点位(如 20800/20400/21500/51000)没有可靠名称与
                    # 图标映射，先在求解与画布上隐去，避免出现“地标 51000”这类占位。
                    if str(kind) in self.names:
                        major[positions[pos_id]] = visible_kind
                        if _is_mage_tower(kind):
                            details.append({
                                "id": kind, "name": self.names[str(kind)],
                                "category": "mageTower", "pointKey": f"{positions[pos_id][0]},{positions[pos_id][1]}",
                                "danger": False,
                                "layer": "lower" if pos_id in UNDERGROUND_POSITION_IDS else "surface",
                                "x": round(positions[pos_id][0] / 750, 5),
                                "y": round(positions[pos_id][1] / 750, 5),
                            })
                elif category == "hollowLargeMerchant":
                    slot = int(construct["coordinatePosition"])
                    observation_key = f"hollowLargeMerchant:{slot}"
                    observations[observation_key] = kind
                    self.observation_points[observation_key] = {
                        "x": round(positions[pos_id][0] / 750, 5),
                        "y": round(positions[pos_id][1] / 750, 5),
                        "layer": "surface", "category": category,
                    }
                    details.append({
                        "id": kind, "name": "大商人",
                        "category": category, "pointKey": observation_key, "danger": False,
                        "layer": "surface",
                        "x": round(positions[pos_id][0] / 750, 5),
                        "y": round(positions[pos_id][1] / 750, 5),
                    })
                elif category and construct["displayed"]:
                    name = self.names.get(str(kind), f"地标 {kind}")
                    slot = int(construct["coordinatePosition"])
                    observation_slot = slot % 2000 if terrain != 4 else slot
                    observation_key = ""
                    if category in {"fieldBoss", "evergaol"} and not (terrain != 4 and observation_slot in {756, 757}):
                        observation_key = f"{category}:{observation_slot}"
                    elif _is_mage_tower(kind):
                        observation_key = f"mageTower:{observation_slot}"
                    if observation_key:
                        observations[observation_key] = visible_kind
                        self.observation_points[observation_key] = {
                            "x": round(positions[pos_id][0] / 750, 5),
                            "y": round(positions[pos_id][1] / 750, 5),
                            "layer": "lower" if pos_id in UNDERGROUND_POSITION_IDS else "surface",
                            "category": "mageTower" if _is_mage_tower(kind) else category,
                        }
                    detail = {
                        "id": kind,
                        "name": name,
                        "category": "mageTower" if _is_mage_tower(kind) else category,
                        "pointKey": observation_key,
                        "tier": EVERGAOL_TIERS.get(kind, "") if category == "evergaol" else "",
                        "danger": category == "fieldBoss" and any(marker in name for marker in DANGEROUS_FIELD_BOSSES),
                        "layer": "lower" if pos_id in UNDERGROUND_POSITION_IDS else "surface",
                        "x": round(positions[pos_id][0] / 750, 5),
                        "y": round(positions[pos_id][1] / 750, 5),
                    }
                    tower = HOLLOW_TOWER_SLOTS.get(int(construct["coordinatePosition"]))
                    if tower:
                        direction, floor = tower
                        detail.update({
                            "name": f"{direction}神授塔 {floor}层：{name}",
                            "tower": direction,
                            "floor": floor,
                            "layer": "surface",
                        })
                    details.append(detail)
            self.pattern_constructs[pid] = major
            if terrain == 3:
                active_flag = int(pattern["RotRew_500"])
                if active_flag not in FOREST_BLESSINGS:
                    raise ValueError(f"腐败森林图样 {pid} 的增益点旗标 {active_flag} 缺少坐标")
                for flag, (grid_x, grid_z, local_x, local_z) in FOREST_BLESSINGS.items():
                    key = f"forestBlessing:{flag}"
                    x, y = _world_coord(grid_x, grid_z, local_x, local_z)
                    self.observation_points[key] = {
                        "x": round(x / 750, 5), "y": round(y / 750, 5),
                        "layer": "surface", "category": "forestBlessing",
                    }
                    observations[key] = 1 if flag == active_flag else 0
                active_point = self.observation_points[f"forestBlessing:{active_flag}"]
                details.append({
                    "id": 42200, "name": "腐败森林增益", "category": "forestBlessing",
                    "pointKey": f"forestBlessing:{active_flag}", "danger": False,
                    **{key: active_point[key] for key in ("x", "y", "layer")},
                })
            self.pattern_observations[pid] = observations
            field_details = [detail for detail in details if detail["category"] == "fieldBoss"]
            castle = next((detail for detail in details if detail["category"] == "castle"), None)
            if terrain not in (4, 5) and castle and len(field_details) >= 2:
                basement, rooftop = field_details[:2]
                details = [detail for detail in details if detail not in (basement, rooftop)]
                castle["name"] = (
                    f"楼顶：{rooftop['name']}\n"
                    f"{castle['name']}\n"
                    f"下水道：{basement['name']}"
                )
                castle["multiline"] = True
            if terrain == 4:
                constructs_by_position = {
                    int(construct["position"]): construct
                    for construct in construct_details.get(pid, [])
                }
                for city_slot, sewer_slot in HOLLOW_CITY_SEWER_SLOTS:
                    city = constructs_by_position.get(city_slot)
                    sewer = constructs_by_position.get(sewer_slot)
                    if not city or not sewer:
                        continue
                    city_kind, sewer_kind = int(city["kind"]), int(sewer["kind"])
                    if city_slot not in positions or sewer_kind not in HOLLOW_SEWER_NAMES:
                        continue
                    details.append({
                        "id": city_kind,
                        "name": f"下水道：{HOLLOW_SEWER_NAMES[sewer_kind]}",
                        "category": "citySewer",
                        "cityKind": city_kind,
                        "sewerKind": sewer_kind,
                        "danger": False,
                        "layer": "lower" if city_slot in UNDERGROUND_POSITION_IDS else "surface",
                        "x": round(positions[city_slot][0] / 750, 5),
                        "y": round(positions[city_slot][1] / 750, 5),
                    })
                tower_bosses = [detail for detail in details if detail["category"] == "towerBoss"]
                details = [detail for detail in details if detail["category"] != "towerBoss"]
                for direction in ("西北", "东南"):
                    floors = sorted(
                        (detail for detail in tower_bosses if detail["tower"] == direction),
                        key=lambda detail: int(detail["floor"]),
                        reverse=True,
                    )
                    if len(floors) != 3:
                        continue
                    anchor = next(detail for detail in floors if detail["floor"] == 2)
                    details.append({
                        **anchor,
                        "id": 0,
                        "name": "\n".join(
                            f"{detail['floor']}层：{self.names.get(str(int(detail['id']) // 10), detail['name'])}"
                            for detail in floors
                        ),
                        "category": "tower",
                        "towerName": f"{direction}神授塔",
                        "bosses": [
                            {"floor": detail["floor"], "id": int(detail["id"]) // 10,
                             "name": self.names.get(str(int(detail["id"]) // 10), detail["name"])}
                            for detail in floors
                        ],
                        "multiline": True,
                    })
            for day in (1, 2):
                location_id = int(pattern.get(f"Day{day}Loc", -1))
                coordinate = positions.get(location_id)
                if coordinate:
                    boss_id = str(pattern.get(f"Day{day}Boss", ""))
                    name = f"DAY {day}：{self.names.get(boss_id, f'Boss {boss_id}')}"
                    if terrain == 4 and day == 2 and location_id in HOLLOW_DAY2_CIRCLES:
                        name += f"\n中间日缩圈：{HOLLOW_DAY2_CIRCLES[location_id]}"
                    details.append({
                        "id": 40713 if day == 1 else 42220,
                        "name": name,
                        "category": "nightCircle",
                        "day": day,
                        "locationId": location_id,
                        "danger": False,
                        "layer": "lower" if location_id in UNDERGROUND_POSITION_IDS else "surface",
                        "x": round(coordinate[0] / 750, 5),
                        "y": round(coordinate[1] / 750, 5),
                        "multiline": "\n" in name,
                    })
            if terrain == 4:
                x, y = self.legendary_merchant_position
                details.append({
                    "id": 42049, "name": "金武商人(第二日条件出现)",
                    "category": "legendaryMerchant", "pointKey": "", "danger": False,
                    "layer": "surface", "x": round(x / 750, 5), "y": round(y / 750, 5),
                })
            self.pattern_details[pid] = details

    def _construct_category(self, terrain: int, coordinate_position: int, kind: int) -> str | None:
        """Classify a bin construct by its coordinate table, not its icon/name.

        Normal and shifting-earth maps share the same table with an optional
        +2000 DLC offset.  The ranges are stable across every bundled seed.
        Great Hollow uses a separate layout; keep its existing six/seven
        user-identifiable structures as the main-stage inputs while still
        expanding its field encounters only after a seed is resolved.
        """
        if kind == MERCHANT_KIND:
            return "merchant"
        if terrain == 4 and kind == HOLLOW_LARGE_MERCHANT_KIND and coordinate_position in range(1210, 1214):
            return "hollowLargeMerchant"
        if terrain == 4:
            if coordinate_position in HOLLOW_TOWER_SLOTS:
                return "towerBoss"
            if coordinate_position == 1103 or 1155 <= coordinate_position <= 1165:
                return "fieldBoss"
            return "major" if self._is_poi(kind) else None
        if kind in {49410, 49420, 49430}:
            return "castle" if terrain != 5 else None
        position = coordinate_position % 2000
        if position in MAJOR_BASE_POSITION_RANGE:
            return "major"
        if position in MINOR_BASE_POSITION_RANGE:
            return "minor"
        if position in FIELD_BOSS_POSITION_RANGE:
            return "fieldBoss"
        if position in EVERGAOL_POSITION_RANGE:
            return "evergaol"
        return None

    @staticmethod
    def _is_poi(kind: int) -> bool:
        return kind != 0 and any(str(kind).startswith(prefix) for prefix in POI_PREFIXES)

    def raid_event_options(self, terrain: int, nightlord: int | None = None) -> list[dict]:
        """Return every raid event and whether it can occur with the current map constraints."""
        all_events = sorted(set(self.raid_events.values()))
        compatible = {
            self.raid_events.get(str(row["id"]), "")
            for row in self.patterns
            if int(row["Special"]) == terrain
            and (nightlord is None or int(row["NightLord"]) == nightlord)
        }
        return [
            {"name": event, "compatible": event in compatible}
            for event in all_events
            if event
        ]

    def setup(self, terrain: int, nightlord: int | None = None,
              raid_event: str | None = None) -> dict:
        subset = [
            row for row in self.patterns
            if int(row["Special"]) == terrain
            and (nightlord is None or int(row["NightLord"]) == nightlord)
            and (not raid_event or self.raid_events.get(str(row["id"]), "") == raid_event)
        ]
        all_positions: set[tuple[int, int]] = set()
        for row in subset:
            all_positions.update(self.pattern_constructs[int(row["id"])])
        points = []
        for x, y in sorted(all_positions, key=lambda point: (point[1], point[0])):
            possible = set()
            for row in subset:
                kind = self.pattern_constructs[int(row["id"])].get((x, y), 0)
                possible.add(kind or 0)
            points.append({
                "key": f"{x},{y}",
                "x": round(x / 750, 5),
                "y": round(y / 750, 5),
                "layer": self.hollow_position_layers.get((x, y), "surface") if terrain == 4 else "surface",
                "types": [{"id": kind, "name": _point_name(kind, self.names)} for kind in sorted(possible)],
            })
        observation_keys = set().union(
            *(self.pattern_observations[int(row["id"])].keys() for row in subset)
        ) if subset else set()
        for key in sorted(observation_keys, key=lambda item: (
            self.observation_points[item]["y"], self.observation_points[item]["x"], item,
        )):
            kinds = {self.pattern_observations[int(row["id"])].get(key, 0) for row in subset}
            category = self.observation_points[key]["category"]
            if category == "forestBlessing":
                labels = {0: "无增益", 1: "有增益"}
            elif category == "hollowLargeMerchant":
                labels = {0: "无大商人", HOLLOW_LARGE_MERCHANT_KIND: "大商人"}
            elif category == "mageTower":
                labels = {0: "无魔法师塔", 40000: "魔法师塔", 51100: "魔法师塔"}
            else:
                labels = {0: "无敌人"}
            points.append({
                "key": key,
                **self.observation_points[key],
                "types": [
                    {"id": kind, "name": labels.get(kind, self.names.get(str(kind), f"敌人 {kind}"))}
                    for kind in sorted(kinds)
                ],
            })
        starts = sorted({int(row["Start_190"]) for row in subset})
        positions = self.hollow_positions if terrain == 4 else self.normal_positions
        start_items = []
        for value in starts:
            position = self.HOLLOW_STARTS.get(value) if terrain == 4 else self.NORMAL_STARTS.get(value)
            if position is None and value in positions:
                position = (round(positions[value][0] / 750, 5), round(positions[value][1] / 750, 5))
            if position is not None:
                start_items.append({"id": value, "name": self.START_NAMES.get(value, "出生位置"), "x": position[0], "y": position[1]})
        return {"terrain": terrain, "terrainName": self.TERRAIN_NAMES.get(terrain, str(terrain)), "nightlord": nightlord, "raidEvent": raid_event or "", "points": points, "starts": start_items, "candidateCount": len(subset), "crystals": self.crystals if terrain == 4 else None}

    def filter_crystals(self, observed_ids: set[int] | list[int] | tuple[int, ...],
                        absent_ids: set[int] | list[int] | tuple[int, ...] = ()) -> dict:
        """Resolve the independent Great Hollow crystal layout from observations."""
        groups = {
            str(name): {int(point_id) for point_id in point_ids}
            for name, point_ids in (self.crystals.get("patterns") or {}).items()
        }
        all_points = set().union(*groups.values()) if groups else set()
        observed = {int(point_id) for point_id in observed_ids if int(point_id) in all_points}
        absent = {int(point_id) for point_id in absent_ids if int(point_id) in all_points}
        remaining = [
            name for name, point_ids in groups.items()
            if observed <= point_ids and point_ids.isdisjoint(absent)
        ]
        possible = set().union(*(groups[name] for name in remaining)) if remaining else set()
        guaranteed = set.intersection(*(groups[name] for name in remaining)) if remaining else set()
        resolved = remaining[0] if len(remaining) == 1 else None
        probabilities = {
            point_id: sum(point_id in groups[name] for name in remaining) / len(remaining)
            for point_id in sorted(possible)
        } if remaining else {}
        return {
            "observed": sorted(observed),
            "absent": sorted(absent),
            "remaining": remaining,
            "resolved": resolved,
            "active": sorted(groups[resolved]) if resolved else [],
            "guaranteed": sorted(guaranteed),
            "possible": sorted(possible),
            "probabilities": probabilities,
        }

    def filter_patterns(self, filters: dict, top_k: int = 80) -> dict:
        raid_event = str(filters.get("raidEvent") or "").strip()
        values = {key: str(value).strip() for key, value in filters.items() if key not in ("poi", "pointKeys", "raidEvent") and str(value).strip() not in ("", "-1", "None")}
        selections = filters.get("poi") or []
        point_keys = filters.get("pointKeys") or []
        base_rows = [
            row for row in self.patterns
            if all(row.get(key) == value for key, value in values.items())
            and (not raid_event or self.raid_events.get(str(row["id"]), "") == raid_event)
        ]

        def matches_points(row: dict, selected: list[dict]) -> bool:
            for selection in selected:
                actual = self._point_value(row, selection["key"])
                if actual != int(selection["type"]):
                    return False
            return True

        result = [row for row in base_rows if matches_points(row, selections)]
        confidence = 1.0 if len(result) == 1 else round(min(.95, .35 + len(selections) * .22 + (0.12 if values.get("Start_190") else 0)), 3)
        items = [{**row, "confidence": confidence, "labels": self._labels(row)} for row in result[:top_k]]
        point_options: dict[str, list[dict]] = {}
        for key in point_keys:
            if key not in self.observation_points and not self._coordinate_key(key):
                continue
            other_selections = [selection for selection in selections if selection.get("key") != key]
            relevant_rows = [row for row in base_rows if matches_points(row, other_selections)]
            counts: dict[int, int] = {}
            for row in relevant_rows:
                kind = self._point_value(row, key)
                counts[kind] = counts.get(kind, 0) + 1
            category = self.observation_points.get(key, {}).get("category")
            empty_name = "无增益" if category == "forestBlessing" else "无敌人" if category in {"fieldBoss", "evergaol"} else "无魔法师塔" if category == "mageTower" else "无建筑"
            point_options[key] = [
                {"id": kind, "name": "有增益" if category == "forestBlessing" and kind else _point_name(kind, self.names, empty_name), "count": count}
                for kind, count in sorted(counts.items())
            ]
        resolved_poi: dict[str, int] = {}
        inferred_poi: dict[str, int] = {}
        for key, options in point_options.items():
            if len(options) == 1:
                inferred_poi[key] = int(options[0]["id"])
        if len(result) == 1:
            for key in point_keys:
                if key not in self.observation_points and not self._coordinate_key(key):
                    continue
                resolved_poi[key] = self._point_value(result[0], key)
        resolved_details = list(self.pattern_details.get(int(result[0]["id"]), [])) if len(result) == 1 else []
        raid_event = self.raid_events.get(str(result[0]["id"]), "") if len(result) == 1 else ""
        raid_target = self._raid_target(result[0], raid_event) if len(result) == 1 else ""
        return {
            "total": len(result),
            "items": items,
            "pointOptions": point_options,
            "inferredPoi": inferred_poi,
            "resolvedPoi": resolved_poi,
            "resolvedDetails": resolved_details,
            "raidEvent": raid_event,
            "raidTarget": raid_target,
        }

    @staticmethod
    def _coordinate_key(key: str) -> tuple[int, int] | None:
        try:
            x, y = str(key).split(",")
            return int(x), int(y)
        except (TypeError, ValueError):
            return None

    def _point_value(self, row: dict, key: str) -> int:
        pattern_id = int(row["id"])
        if key in self.observation_points:
            return self.pattern_observations[pattern_id].get(key, 0)
        coordinate = self._coordinate_key(key)
        return self.pattern_constructs[pattern_id].get(coordinate, 0) if coordinate else 0

    def browse_seeds(self, nightlord: int | None = None, day1_boss: int | None = None,
                     day2_boss: int | None = None, raid_event: str | None = None) -> list[dict]:
        """List every pattern row that matches the given night-lord / night-boss /
        raid-event conditions.  Used by the map traversal mode."""
        rows: list[dict] = []
        for row in self.patterns:
            if nightlord is not None and int(row["NightLord"]) != nightlord:
                continue
            if day1_boss is not None and int(row["Day1Boss"]) != day1_boss:
                continue
            if day2_boss is not None and int(row["Day2Boss"]) != day2_boss:
                continue
            if raid_event is not None and self.raid_events.get(str(row["id"])) != raid_event:
                continue
            rows.append({
                "id": int(row["id"]),
                "terrain": int(row["Special"]),
                "nightLord": int(row["NightLord"]),
                "start": int(row["Start_190"]),
                "day1Boss": str(row["Day1Boss"]),
                "day2Boss": str(row["Day2Boss"]),
                "raid": self.raid_events.get(str(row["id"]), ""),
            })
        rows.sort(key=lambda item: item["id"])
        return rows

    def pattern_payload(self, pattern_id: int) -> dict | None:
        """Resolve one concrete seed into everything needed to draw all its
        landmarks on the map canvas."""
        pattern_id = int(pattern_id)
        row = next((item for item in self.patterns if int(item["id"]) == pattern_id), None)
        if row is None:
            return None
        terrain, lord = int(row["Special"]), int(row["NightLord"])
        constructs = self.pattern_constructs.get(pattern_id, {})
        raid = self.raid_events.get(str(pattern_id), "")
        return {
            "pattern": row,
            "terrain": terrain,
            "nightLord": lord,
            "start": int(row["Start_190"]),
            "day1Boss": str(row["Day1Boss"]),
            "day2Boss": str(row["Day2Boss"]),
            "setup": self.setup(terrain, lord),
            "poi": {
                **{f"{x},{y}": kind for (x, y), kind in constructs.items() if kind},
                **{key: kind for key, kind in self.pattern_observations.get(pattern_id, {}).items() if kind},
            },
            "details": list(self.pattern_details.get(pattern_id, [])),
            "raid": raid,
            "raidTarget": self._raid_target(row, raid),
        }

    def _raid_target(self, row: dict, raid_event: str) -> str:
        """Resolve the enemy hint carried by new-threat pattern columns."""
        if "新型黑夜威胁" not in str(raid_event or ""):
            return ""
        key = "extra1" if str(raid_event).startswith("DAY 1") else "extra2"
        value = str(row.get(key, "") or "")
        if not value or value == "-1":
            return ""
        return str(self.names.get(value, ""))

    def _labels(self, row: dict) -> dict:
        keys = ("NightLord", "Special", "Start_190", "Treasure_800", "Event_30*0", "EventFlag", "EvPat_30**", "EvPatFlag", "RotRew_500", "Day1Boss", "Day1Loc", "Day2Boss", "Day2Loc", "extra1", "extra2")
        labels = {key: self.names.get(str(row.get(key)), str(row.get(key))) for key in keys}
        labels["NightLord"] = self.NIGHTLORD_NAMES.get(int(row["NightLord"]), labels["NightLord"])
        labels["Special"] = self.TERRAIN_NAMES.get(int(row["Special"]), labels["Special"])
        start_id = int(row["Start_190"])
        labels["Start_190"] = self.START_NAMES.get(start_id, "出生位置")
        labels["Treasure_800"] = self.names.get(str(row["Treasure_800"]), f"宝藏配置 #{row['Treasure_800']}")
        labels["Event_30*0"] = self.names.get(str(row["Event_30*0"]), f"事件配置 #{row['Event_30*0']}")
        labels["Day1Loc"] = self.names.get(str(row["Day1Loc"]), f"地表区域 #{row['Day1Loc']}")
        labels["Day2Loc"] = self.names.get(str(row["Day2Loc"]), f"地表区域 #{row['Day2Loc']}")
        labels["extra1"] = "无" if str(row.get("extra1")) == "-1" else labels["extra1"]
        labels["extra2"] = "无" if str(row.get("extra2")) == "-1" else labels["extra2"]
        return labels
