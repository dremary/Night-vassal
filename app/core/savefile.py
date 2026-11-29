from __future__ import annotations

import hashlib
import os
import struct
from dataclasses import dataclass
from pathlib import Path

os.environ.setdefault("CRYPTOGRAPHY_OPENSSL_NO_LEGACY", "1")
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes


AES_KEY = bytes.fromhex("18F6326605BD178A5524523AC0A0C609")
ENTRY_MAGIC = bytes.fromhex("40000000FFFFFFFF")
FACE_MAGIC = bytes.fromhex("27000046414345")
VESSEL_SECTION_TAG = bytes.fromhex("C2000300002C00000300")
HERO_NAMES = {
    1: "追踪者", 2: "守护者", 3: "铁眼", 4: "女爵", 5: "无赖",
    6: "复仇者", 7: "隐士", 8: "执行者", 9: "学者", 10: "送葬者",
}
PROFILE_BASE = 0x1950
PROFILE_STRIDE = 0x290


class SaveFormatError(ValueError):
    pass


@dataclass
class EntryRef:
    index: int
    size: int
    offset: int


def _u32(data: bytes, offset: int) -> int:
    return struct.unpack_from("<I", data, offset)[0]


def _refs(data: bytes) -> list[EntryRef]:
    if len(data) < 64 or data[:4] != b"BND4":
        raise SaveFormatError("不是有效的 Nightreign BND4 存档")
    count = _u32(data, 12)
    if count <= 0 or count > 128:
        raise SaveFormatError(f"存档条目数异常：{count}")
    result: list[EntryRef] = []
    for index in range(count):
        pos = 64 + index * 32
        if pos + 32 > len(data):
            raise SaveFormatError(f"条目 {index} 头部越界")
        if data[pos : pos + 8] != ENTRY_MAGIC:
            raise SaveFormatError(f"条目 {index} 魔数不符")
        size, offset = _u32(data, pos + 8), _u32(data, pos + 16)
        if size <= 16 or offset <= 0 or offset + size > len(data) or (size - 16) % 16:
            raise SaveFormatError(f"条目 {index} 加密数据越界或长度无效")
        result.append(EntryRef(index, size, offset))
    return result


def _decrypt(data: bytes, ref: EntryRef) -> bytearray:
    iv = data[ref.offset : ref.offset + 16]
    payload = data[ref.offset + 16 : ref.offset + ref.size]
    dec = Cipher(algorithms.AES(AES_KEY), modes.CBC(iv)).decryptor()
    return bytearray(dec.update(payload) + dec.finalize())


def _checksum_ok(plain: bytes) -> bool:
    if len(plain) < 32:
        return False
    end = len(plain) - 28
    return hashlib.md5(plain[4:end]).digest() == plain[end : end + 16]


def _patch_checksum(plain: bytearray) -> None:
    end = len(plain) - 28
    plain[end : end + 16] = hashlib.md5(plain[4:end]).digest()


def _slot_flags(shared: bytes) -> list[bool]:
    cursor = 0
    while True:
        hit = shared.find(FACE_MAGIC, cursor)
        if hit < 0:
            return [True] * 10
        start = hit - 61
        if start >= 0:
            flags = shared[start : start + 10]
            if len(flags) == 10 and all(value in (0, 1) for value in flags):
                return [value == 1 for value in flags]
        cursor = hit + 1


def _affix_at(data: bytes, offset: int) -> int:
    value = _u32(data, offset)
    return -1 if value in (0, 0xFFFFFFFF) else value


def _read_name(data: bytes, offset: int) -> str:
    raw = data[offset : offset + 32]
    if len(raw) < 2:
        return ""
    return raw.decode("utf-16-le", errors="ignore").split("\0", 1)[0].strip()


def _format_play_time(seconds: int) -> str:
    hours, rest = divmod(max(0, int(seconds)), 3600)
    minutes, secs = divmod(rest, 60)
    return f"{hours}:{minutes:02d}:{secs:02d}"


def _deep_night_depth(rating: int | None) -> int | None:
    """Convert the stored 0..9999 rating to the five displayed Depths."""
    if rating is None or not 0 <= rating <= 9999:
        return None
    if rating < 1000:
        return 1
    if rating < 2000:
        return 2
    if rating < 4000:
        return 3
    if rating < 6000:
        return 4
    return 5


def _battle_stats(data: bytes, name_offset: int) -> dict:
    """Read the atlas statistics block that follows PlayerGameData.

    Its position is stable relative to the variable inventory/name area.  The
    supplied main profile validates every exposed field against the in-game
    atlas screenshots, including 959 sorties, 631 wins and the 9999 cap.
    """
    base = name_offset + 0xDBB1
    if base + 0x160 > len(data):
        return {}
    get = lambda rel: _u32(data, base + rel)
    total, wins, deepest, best_raw = get(0x04), get(0x08), get(0x20), get(0x24)
    if total > 10_000_000 or wins > total or deepest not in range(0, 6) or best_raw > 10_000:
        return {}

    roles = []
    role_base = name_offset + 0x2A789
    if role_base + 120 <= len(data):
        for index in range(10):
            pos = role_base + index * 12
            hero_id = data[pos]
            if hero_id != index + 1:
                roles = []
                break
            roles.append({
                "heroId": hero_id, "name": HERO_NAMES[hero_id],
                "sorties": _u32(data, pos + 4), "defeats": _u32(data, pos + 8),
            })

    normal = {
        "specialTerrains": get(0x68), "events": get(0x6C), "endingsReached": get(0x1C),
        "runesGained": get(0xA8), "runesSpent": get(0xA0), "murkGained": get(0xB0),
        "sigsGained": get(0xB8), "weaponsGained": get(0x8C), "effectsGained": get(0x84),
        "enemiesDefeated": get(0x48), "strongEnemiesDefeated": get(0x4C),
        "chestsOpened": get(0x50), "rescues": get(0x7C),
        "bestAttack": get(0x70), "bestRunesGained": get(0x74),
        "bestRunesSpent": get(0x78), "mostRunesLost": get(0x90),
        "bestEffectsGained": get(0x88), "bestEnemiesDefeated": get(0x58),
        "bestStrongEnemiesDefeated": get(0x5C), "bestChestsOpened": get(0x60),
        "bestRescues": get(0x80),
    }
    deep = {
        "specialTerrains": get(0x108), "events": get(0x10C),
        "runesGained": get(0x148), "runesSpent": get(0x140), "murkGained": get(0x150),
        "sigsGained": get(0x158), "weaponsGained": get(0x12C), "effectsGained": get(0x124),
        "enemiesDefeated": get(0xE8), "strongEnemiesDefeated": get(0xEC),
        "alteredEnemiesDefeated": get(0x134), "chestsOpened": get(0xF0), "rescues": get(0x11C),
        "bestAttack": get(0x110), "bestRunesGained": get(0x114),
        "bestRunesSpent": get(0x118), "mostRunesLost": get(0x130),
        "bestEffectsGained": get(0x128), "bestEnemiesDefeated": get(0xF8),
        "bestStrongEnemiesDefeated": get(0xFC), "bestAlteredEnemiesDefeated": get(0x138),
        "bestChestsOpened": get(0x100), "bestRescues": get(0x120),
    }
    return {
        "totalSorties": total, "wins": wins, "winStreak": get(0x10),
        "deepWinStreak": get(0x18), "deepestDepth": deepest,
        "bestRating": min(best_raw, 9999), "bestRatingStored": best_raw,
        "roles": roles, "normal": normal, "deep": deep,
    }


def _profile_summary(shared: bytes, slot: int, expected_name: str) -> dict:
    """Read the load-screen summary stored in USERDATA_10.

    Nightreign retained the ProfileSummary concept used by Elden Ring, but its
    record layout and spacing changed.  Name matching guards against treating a
    version-specific offset as valid data.
    """
    base = PROFILE_BASE + slot * PROFILE_STRIDE
    if base + 0x48 > len(shared):
        return {}
    name = _read_name(shared, base + 0x12)
    if not name or name != expected_name:
        return {}
    seconds = _u32(shared, base + 0x38)
    if seconds > 100 * 365 * 24 * 3600:
        return {}
    return {"name": name, "playTimeSeconds": seconds, "playTime": _format_play_time(seconds)}


def _parse_character(slot: int, plain: bytes) -> dict:
    cursor = 20
    relic_records: dict[int, dict] = {}
    record_sizes = {8: 88, 9: 16, 12: 80}
    for record in range(5120):
        if cursor + 8 > len(plain):
            raise SaveFormatError(f"槽位 {slot + 1} 的第 {record} 条物品记录越界")
        handle, item_id = struct.unpack_from("<II", plain, cursor)
        kind = handle >> 28
        size = record_sizes.get(kind, 8)
        if cursor + size > len(plain):
            raise SaveFormatError(f"槽位 {slot + 1} 的物品记录不完整")
        if kind == 12:
            if handle in relic_records:
                raise SaveFormatError(f"槽位 {slot + 1} 的遗物句柄重复")
            relic_records[handle] = {
                "gaHandle": handle, "itemId": item_id & 0x00FFFFFF,
                "effects": [_affix_at(plain, cursor + field) for field in (16, 20, 24)],
                "curses": [_affix_at(plain, cursor + field) for field in (56, 60, 64)],
            }
        cursor += size

    name_offset = cursor + 0x94
    name = _read_name(plain, name_offset) or f"槽位 {slot + 1}"
    # This value is stored in each character entry, not USERDATA_10.  The two
    # supplied profiles decode to 5750 and 2775, matching their current ratings.
    rating = _u32(plain, name_offset + 0x104) if name_offset + 0x108 <= len(plain) else None
    rating = rating if rating is not None and 0 <= rating <= 9999 else None
    hero_id = plain[name_offset + 0x2B] if name_offset + 0x2C <= len(plain) else 0
    hero_id = hero_id if hero_id in HERO_NAMES else None
    currencies = {
        "暗痕": _u32(plain, name_offset + 52) if name_offset + 56 <= len(plain) else None,
        "为王之证": _u32(plain, name_offset - 64) if name_offset >= 64 else None,
    }
    inventory_header = name_offset + 0x5B8
    if inventory_header + 4 > len(plain):
        raise SaveFormatError(f"槽位 {slot + 1} 的库存头部不完整")
    inventory_count = _u32(plain, inventory_header)
    inventory_start = inventory_header + 4
    if inventory_count > 3065 or inventory_start + inventory_count * 14 > len(plain):
        raise SaveFormatError(f"槽位 {slot + 1} 的库存数量或长度无效")
    owned = {_u32(plain, inventory_start + index * 14) for index in range(inventory_count)}
    relics = [item for handle, item in relic_records.items() if handle in owned]
    for index, relic in enumerate(relics):
        relic["index"] = index
    loadouts = _parse_loadouts(plain, {item["gaHandle"]: item for item in relics})
    battle_stats = _battle_stats(plain, name_offset)
    return {"slot": slot, "name": name, "parseError": None, "relics": relics,
            "currencies": currencies, "loadouts": loadouts,
            "deepNightRating": rating, "deepNightDepth": _deep_night_depth(rating),
            "deepNightBestRating": battle_stats.get("bestRating"),
            "deepNightDeepestDepth": battle_stats.get("deepestDepth"),
            "deepNightWinStreak": battle_stats.get("deepWinStreak"),
            "winStreak": battle_stats.get("winStreak"),
            "lastHeroId": hero_id, "lastHero": HERO_NAMES.get(hero_id),
            "lastHeroSource": "档位当前角色编号" if hero_id else None,
            "battleStats": battle_stats}


def _loadout_relics(handles: tuple[int, ...] | list[int], relic_by_handle: dict[int, dict]) -> list[dict | None]:
    return [relic_by_handle.get(handle) if handle & 0xF0000000 == 0xC0000000 else None for handle in handles]


def _parse_loadouts(data: bytes, relic_by_handle: dict[int, dict]) -> dict:
    section = data.find(VESSEL_SECTION_TAG)
    if section < 0:
        return {"found": False, "heroes": [], "presets": [], "message": "没有找到杯器配置区"}
    vessel_record = struct.Struct("<I6I")
    preset_record = struct.Struct("<4B36s4xI6IQ")
    try:
        header = section + len(VESSEL_SECTION_TAG)
        hero_count, common_count, unique_count, preset_count, reserved = struct.unpack_from("<5H", data, header)
        if hero_count != len(HERO_NAMES) or common_count != 4 or unique_count > 1000 or preset_count > 100 or reserved:
            raise SaveFormatError("杯器区数量头部不受支持")
        cursor = header + 10
        end = cursor + hero_count * (8 + common_count * vessel_record.size) + unique_count * vessel_record.size + 4 + preset_count * preset_record.size
        if end > len(data):
            raise SaveFormatError("杯器区声明的记录数量超出数据长度")
        heroes = {}
        for _ in range(hero_count):
            hero_id, current_preset, current_vessel = struct.unpack_from("<BB2xI", data, cursor)
            if hero_id not in HERO_NAMES or hero_id in heroes:
                raise SaveFormatError("杯器区角色编号无效或重复")
            cursor += 8
            vessels = []
            for _ in range(common_count):
                vessel_id, *handles = vessel_record.unpack_from(data, cursor)
                vessels.append({"id": vessel_id, "relics": _loadout_relics(handles, relic_by_handle)})
                cursor += vessel_record.size
            heroes[hero_id] = {"heroId": hero_id, "name": HERO_NAMES[hero_id],
                               "currentPreset": None if current_preset == 255 else current_preset,
                               "currentVessel": current_vessel, "vessels": vessels, "presets": []}
        for _ in range(unique_count):
            vessel_id, *handles = vessel_record.unpack_from(data, cursor)
            owner = vessel_id // 1000
            if owner not in heroes:
                raise SaveFormatError("专属杯器没有对应角色")
            heroes[owner]["vessels"].append({"id": vessel_id, "relics": _loadout_relics(handles, relic_by_handle)})
            cursor += vessel_record.size
        if _u32(data, cursor) != 0:
            raise SaveFormatError("杯器与预设区的分隔标记无效")
        cursor += 4
        presets = []
        for _ in range(preset_count):
            active, hero_id, _unknown, _counter, raw_name, vessel_id, *tail = preset_record.unpack_from(data, cursor)
            cursor += preset_record.size
            if active == 0:
                continue
            if active != 1 or hero_id not in heroes:
                raise SaveFormatError("已启用预设的角色或状态无效")
            index = len(presets)
            name = raw_name.decode("utf-16-le", errors="ignore").split("\0", 1)[0].strip()
            preset = {"index": index, "heroId": hero_id, "heroName": HERO_NAMES[hero_id],
                      "name": name or f"预设 {index + 1}", "vesselId": vessel_id,
                      "relics": _loadout_relics(tail[:6], relic_by_handle), "timestamp": tail[6]}
            presets.append(preset)
            heroes[hero_id]["presets"].append(preset)
        return {"found": True, "heroes": list(heroes.values()), "presets": presets, "presetCount": len(presets)}
    except (struct.error, SaveFormatError) as exc:
        return {"found": False, "heroes": [], "presets": [], "message": f"杯器配置区不完整：{exc}"}


def parse_save(path: str | Path) -> dict:
    save_path = Path(path)
    data = save_path.read_bytes()
    refs = _refs(data)
    plains: dict[int, bytearray] = {}
    checksum_ok = True
    for ref in refs[:11]:
        plain = _decrypt(data, ref)
        plains[ref.index] = plain
        checksum_ok = checksum_ok and _checksum_ok(plain)

    occupied = _slot_flags(plains[10]) if 10 in plains else [True] * 10
    characters: list[dict] = []
    for slot in range(min(10, len(refs))):
        if not occupied[slot]:
            continue
        try:
            characters.append(_parse_character(slot, plains[slot]))
        except Exception as exc:
            characters.append(
                {"slot": slot, "name": f"槽位 {slot + 1}", "parseError": str(exc), "relics": [],
                 "currencies": {}, "loadouts": {"found": False, "heroes": [], "presets": []}}
            )
    shared = plains.get(10, bytearray())
    for character in characters:
        summary = _profile_summary(shared, int(character["slot"]), str(character["name"]))
        character.update(summary)
    steam_id = int.from_bytes(plains[10][8:16], "little") if 10 in plains and len(plains[10]) >= 16 else None
    first = characters[0] if characters else {}
    return {
        "fileName": save_path.name,
        "path": str(save_path),
        "size": len(data),
        "entryCount": len(refs),
        "checksumOk": checksum_ok,
        "steamId": str(steam_id) if steam_id else "",
        "characters": characters,
        "localData": {
            "playerName": first.get("name", ""),
            "currencies": first.get("currencies", {}),
            "selectedCharacter": first.get("lastHero"),
            "playTime": first.get("playTime"),
            "playTimeSeconds": first.get("playTimeSeconds"),
            "deepNightRating": first.get("deepNightRating"),
            "deepNightDepth": first.get("deepNightDepth"),
            "deepNightBestRating": first.get("deepNightBestRating"),
            "deepNightWinStreak": first.get("deepNightWinStreak"),
            "battleRecords": None,
            "notes": {
                "selectedCharacter": "来自档位当前角色编号，与游戏读取页面头像一致。",
                "playTime": "来自游戏读取页面使用的本地档位摘要。",
                "deepNightRating": "来自各档位本地数据。最高分仍未找到可靠字段。",
                "battleRecords": "存档含独立战果条目，但结构尚未完整确认。",
            },
        },
    }


def resign_steam_id(source: str | Path, target: str | Path, steam_id: int) -> dict:
    if not (0 < steam_id < 2**64):
        raise ValueError("SteamID64 必须是 1 到 18446744073709551615 之间的整数")
    source_path, target_path = Path(source), Path(target)
    raw = bytearray(source_path.read_bytes())
    refs = _refs(raw)
    if len(refs) <= 10:
        raise SaveFormatError("共享存档条目 USERDATA_10 缺失")
    shared = _decrypt(raw, refs[10])
    original = bytes(shared[8:16])
    replacement = steam_id.to_bytes(8, "little")
    changed_entries = 0
    replacements = 0
    for ref in refs:
        plain = _decrypt(raw, ref)
        count = plain.count(original)
        if not count:
            continue
        plain[:] = plain.replace(original, replacement)
        _patch_checksum(plain)
        iv = bytes(raw[ref.offset : ref.offset + 16])
        enc = Cipher(algorithms.AES(AES_KEY), modes.CBC(iv)).encryptor()
        ciphertext = enc.update(bytes(plain)) + enc.finalize()
        raw[ref.offset + 16 : ref.offset + ref.size] = ciphertext
        changed_entries += 1
        replacements += count
    if replacements == 0:
        raise SaveFormatError("未在存档中找到原 SteamID，未写入任何内容")
    target_path.parent.mkdir(parents=True, exist_ok=True)
    target_path.write_bytes(raw)
    check = parse_save(target_path)
    if not check["checksumOk"] or check["steamId"] != str(steam_id):
        target_path.unlink(missing_ok=True)
        raise SaveFormatError("写入后自检失败，输出文件已撤销")
    return {"path": str(target_path), "changedEntries": changed_entries, "replacements": replacements}
