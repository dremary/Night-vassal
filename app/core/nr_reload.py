#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
黑夜君临 param 仓库内存诊断工具(只读为主，可选的写回测试需显式开启)。

作用：
  1. 定位 nightreign.exe 进程并校验 Smithbox NR 偏移在 1.3.3.0 下是否仍然有效；
  2. 按 Smithbox SoulsMemoryHandler 的指针链，读取 ItemTableParam /
     AttachEffectTableParam 的内存行数据(行 ID 顺序、itemId、chanceWeight 等)；
  3. 可选 --set 写回测试：把某个行 ID 的 chanceWeight 写进游戏内存并读回验证。

用途(判定"ItemTableParam 热重载无结果"的根因)：
  - 若内存行序与 Smithbox 表格一致、写回落在正确行 => 游戏侧忽略仓库(预烘焙)，
    需要走"重启生效"或动态定位烘焙副本；
  - 若写回落在同 ID 的其它行 => 行序错位，需要把重载器改为按物理行匹配；
  - 若 AOB 找不到 / 读不到数据 => 偏移过期，需要重新校准。

前置条件：游戏必须由 me3 启动(直启 nightreign.exe、无 EAC)，否则 OpenProcess 会被拒绝。
只读模式不会修改游戏内存。写回测试请先备份/离线使用。
"""

import ctypes
import ctypes.wintypes as wt
import json
import struct
import sys
from collections import defaultdict

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

# ---------- Win32 ----------

PROCESS_VM_READ = 0x0010
PROCESS_VM_WRITE = 0x0020
PROCESS_VM_OPERATION = 0x0008
PROCESS_QUERY_INFORMATION = 0x0400
PROCESS_ALL = PROCESS_VM_READ | PROCESS_VM_WRITE | PROCESS_VM_OPERATION | PROCESS_QUERY_INFORMATION

TH32CS_SNAPPROCESS = 0x00000002
TH32CS_SNAPMODULE = 0x00000008
INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value

k32 = ctypes.WinDLL("kernel32", use_last_error=True)


class PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [
        ("dwSize", wt.DWORD),
        ("cntUsage", wt.DWORD),
        ("th32ProcessID", wt.DWORD),
        ("th32DefaultHeapID", ctypes.POINTER(ctypes.c_ulong)),
        ("th32ModuleID", wt.DWORD),
        ("cntThreads", wt.DWORD),
        ("th32ParentProcessID", wt.DWORD),
        ("pcPriClassBase", ctypes.c_long),
        ("dwFlags", wt.DWORD),
        ("szExeFile", ctypes.c_wchar * 260),
    ]


class MODULEENTRY32W(ctypes.Structure):
    _fields_ = [
        ("dwSize", wt.DWORD),
        ("th32ModuleID", wt.DWORD),
        ("th32ProcessID", wt.DWORD),
        ("GlblcntUsage", wt.DWORD),
        ("ProccntUsage", wt.DWORD),
        ("modBaseAddr", ctypes.POINTER(ctypes.c_byte)),
        ("modBaseSize", wt.DWORD),
        ("hModule", wt.HMODULE),
        ("szModule", ctypes.c_wchar * 256),
        ("szExePath", ctypes.c_wchar * 260),
    ]


def process_snapshot():
    """Return one Toolhelp process snapshot as ``{pid: executable_name}``.

    This is intentionally reusable by the UI status poller. Spawning
    ``tasklist.exe`` several times on the GUI thread every two seconds caused
    a persistent, visible hitch after the first game launch.
    """
    snap = k32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
    if snap == INVALID_HANDLE_VALUE:
        return {}
    result = {}
    try:
        pe = PROCESSENTRY32W()
        pe.dwSize = ctypes.sizeof(PROCESSENTRY32W)
        if not k32.Process32FirstW(snap, ctypes.byref(pe)):
            return result
        while True:
            result[int(pe.th32ProcessID)] = pe.szExeFile
            if not k32.Process32NextW(snap, ctypes.byref(pe)):
                return result
    finally:
        k32.CloseHandle(snap)


def find_process(name):
    wanted = name.casefold()
    return next((pid for pid, executable in process_snapshot().items()
                 if executable.casefold() == wanted), None)


def get_main_module(pid):
    snap = k32.CreateToolhelp32Snapshot(TH32CS_SNAPMODULE, pid)
    if snap == INVALID_HANDLE_VALUE:
        return None
    try:
        me = MODULEENTRY32W()
        me.dwSize = ctypes.sizeof(MODULEENTRY32W)
        if not k32.Module32FirstW(snap, ctypes.byref(me)):
            return None
        return ctypes.cast(me.modBaseAddr, ctypes.c_void_p).value, me.modBaseSize, me.szModule
    finally:
        k32.CloseHandle(snap)


def get_main_module_psapi(pid):
    """备选：用 psapi.EnumProcessModulesEx 找主模块(Toolhelp 失败时使用)。"""
    psapi = ctypes.WinDLL("psapi", use_last_error=True)
    h = k32.OpenProcess(PROCESS_QUERY_INFORMATION | PROCESS_VM_READ, False, pid)
    if not h:
        return None
    try:
        cb = ctypes.c_ulong(0)
        if not psapi.EnumProcessModulesEx(h, None, 0, ctypes.byref(cb), 0x03):
            return None
        count = cb.value // ctypes.sizeof(ctypes.c_void_p)
        if count == 0:
            return None
        hmods = (ctypes.c_void_p * count)()
        if not psapi.EnumProcessModulesEx(h, hmods, len(hmods) * ctypes.sizeof(ctypes.c_void_p),
                                          ctypes.byref(cb), 0x03):
            return None
        buf = ctypes.create_unicode_buffer(260)
        for hm in hmods:
            if not hm:
                continue
            n = psapi.GetModuleBaseNameW(h, ctypes.c_void_p(hm), buf, 260)
            if n and buf.value.lower() == "nightreign.exe":
                class MODULEINFO(ctypes.Structure):
                    _fields_ = [("lpBaseOfDll", ctypes.c_void_p),
                                ("SizeOfImage", wt.DWORD),
                                ("EntryPoint", ctypes.c_void_p)]
                info = MODULEINFO()
                if psapi.GetModuleInformation(h, ctypes.c_void_p(hm), ctypes.byref(info),
                                              ctypes.sizeof(MODULEINFO)):
                    return info.lpBaseOfDll, info.SizeOfImage, buf.value
        return None
    finally:
        k32.CloseHandle(h)


class MemReader:
    def __init__(self, pid):
        self.h = k32.OpenProcess(PROCESS_ALL, False, pid)
        if not self.h:
            err = ctypes.get_last_error()
            hint = ("请确认游戏由 me3 启动(无 EAC)，并且本 PowerShell 与游戏在同一个用户/会话下运行"
                    "(例如不要在远程/服务会话里跑)。" if err == 5 else "请确认游戏进程存在。")
            raise OSError("OpenProcess 失败(err=%d)。%s" % (err, hint))

    def close(self):
        if self.h:
            k32.CloseHandle(self.h)
            self.h = None

    def read(self, addr, size):
        buf = ctypes.create_string_buffer(size)
        n = ctypes.c_size_t(0)
        ok = k32.ReadProcessMemory(self.h, ctypes.c_void_p(addr), buf, size, ctypes.byref(n))
        if not ok or n.value != size:
            raise OSError("ReadProcessMemory 失败 @0x%x (err=%d)" % (addr, ctypes.get_last_error()))
        return buf.raw

    def read_ptr(self, addr):
        return struct.unpack("<Q", self.read(addr, 8))[0]

    def read_int(self, addr):
        return struct.unpack("<i", self.read(addr, 4))[0]

    def write(self, addr, data):
        n = ctypes.c_size_t(0)
        ok = k32.WriteProcessMemory(self.h, ctypes.c_void_p(addr), data, len(data), ctypes.byref(n))
        if not ok:
            raise OSError("WriteProcessMemory 失败 @0x%x (err=%d)" % (addr, ctypes.get_last_error()))


# ---------- AOB 扫描 ----------

def build_pattern(spec):
    pat, mask = [], []
    for tok in spec.split(","):
        tok = tok.strip()
        if tok in ("??", "0x??"):
            pat.append(0)
            mask.append(False)
        else:
            pat.append(int(tok, 16))
            mask.append(True)
    return bytes(pat), bytes(mask)


AOB_BASE1 = "0x48,0x8B,0x0D,0x??,0x??,0x??,0x??,0x45,0x33,0xC0,0x41,0x8D,0x50,0x01,0xE8"
AOB_BASE2 = "0x48,0x8B,0x0D,0x??,0x??,0x??,0x??,0xBA,0x01,0x00,0x00,0x00,0x48,0x83,0xC4,0x28"


def scan_aob(mem, base, size, pat, mask, chunk=1 << 20):
    """在模块内存中找 AOB 模式，返回命中处的模块内偏移。"""
    plen = len(pat)
    # Python byte-by-byte matching across Nightreign's ~130 MB image took most
    # of a hot apply. Search by the longest concrete run first, then validate
    # only those few candidates against the wildcard mask.
    runs = []
    start = None
    for index, concrete in enumerate(mask):
        if concrete and start is None:
            start = index
        elif not concrete and start is not None:
            runs.append((start, index))
            start = None
    if start is not None:
        runs.append((start, plen))
    anchor_start, anchor_end = max(runs, key=lambda item: item[1] - item[0])
    anchor = pat[anchor_start:anchor_end]
    for off in range(0, size - plen + 1, chunk - plen + 1):
        seg = mem.read(base + off, min(chunk, size - off))
        found_at = seg.find(anchor)
        while found_at >= 0:
            candidate = found_at - anchor_start
            if 0 <= candidate <= len(seg) - plen and all(
                not mask[index] or seg[candidate + index] == pat[index]
                for index in range(plen)
            ):
                return off + candidate
            found_at = seg.find(anchor, found_at + 1)
    return None


def rel_offset(module_base, match_off, mem):
    """48 8B 0D disp32：取 disp，返回 [rip+disp] 目标的模块内偏移。"""
    disp = struct.unpack("<i", mem.read(module_base + match_off + 3, 4))[0]
    return match_off + 7 + disp


# ---------- param 结构 ----------

# (名称, 仓库内偏移 pOffset, 行结构定义)
# 行结构：(字段名, 偏移, 格式)
ITEM_TABLE = (
    "ItemTableParam",
    0x6B8,
    [
        ("itemCategory", 4, "<i"),
        ("itemId", 8, "<i"),
        ("chanceWeight", 12, "<H"),
        ("quantity", 14, "<B"),
        ("onlyForClass", 15, "<B"),
        ("eventFlagId", 16, "<i"),
        ("weaponTypeDiscovery", 32, "<i"),
    ],
)
ATTACH_EFFECT_TABLE = (
    "AttachEffectTableParam",
    0x34D8,
    [
        ("unknown_0", 0, "<i"),
        ("attachEffectId", 4, "<i"),
        ("chanceWeight", 8, "<H"),
        ("chanceWeight_dlc", 10, "<h"),
    ],
)
SHOP_LINEUP = (
    "ShopLineupParam",
    0x8B0,
    [
        # SHOP_LINEUP_PARAM: four bytes of flags/padding precede equipId.
        ("equipId", 4, "<i"),
        ("value", 8, "<i"),
    ],
)
EQUIP_ANTIQUE = (
    "EquipParamAntique",
    0x3BE0,
    [(f"attachEffectTableId_{slot}", 12 + slot * 4, "<i") for slot in (1, 2, 3)]
    + [(f"attachEffectTableId_curse{slot}", 28 + slot * 4, "<i") for slot in (1, 2, 3)],
)

PARAM_COUNT_OFFSET = 0xA
PARAM_DATA_OFFSET = 0x40
ROW_HEADER_SIZE = 0x18
ROW_POINTER_OFFSET = 0x8
INNER_PATH = (0x80, 0x80)


def get_param_ptr(mem, repo_global, p_offset):
    """复刻 SoulsMemoryHandler.GetParamPtr64Bit。"""
    p = mem.read_ptr(repo_global)          # 仓库对象
    p = mem.read_ptr(p + p_offset)         # 条目指针
    for part in INNER_PATH:
        p = mem.read_ptr(p + part)
    return p


def param_row_size(fields):
    return max(foff + struct.calcsize(fmt) for _, foff, fmt in fields)


def scan_rows(mem, repo_global, param_def, only_ids=None, min_row=None, max_row=None,
              item_id=None, index_limit=None):
    """扫描 param 内存(行头批量读取)，按行 ID / 索引过滤，返回 (row_count, 行列表)。"""
    name, p_offset, fields = param_def
    row_size = param_row_size(fields)
    p = get_param_ptr(mem, repo_global, p_offset)
    row_count = mem.read_int(p + PARAM_COUNT_OFFSET)
    hdrs = mem.read(p + PARAM_DATA_OFFSET, row_count * ROW_HEADER_SIZE)
    rows = []
    limit = row_count if index_limit is None else min(row_count, index_limit)
    for i in range(limit):
        row_id = struct.unpack_from("<i", hdrs, i * ROW_HEADER_SIZE)[0]
        row_ptr = struct.unpack_from("<i", hdrs, i * ROW_HEADER_SIZE + ROW_POINTER_OFFSET)[0]
        if row_id < 0 or row_ptr < 0:
            continue
        if only_ids is not None and row_id not in only_ids:
            continue
        if min_row is not None and row_id < min_row:
            continue
        if max_row is not None and row_id > max_row:
            continue
        data = mem.read(p + row_ptr, row_size)
        row = {"index": i, "rowId": row_id, "rowPtr": row_ptr}
        for fname, foff, fmt in fields:
            row[fname] = struct.unpack_from(fmt, data, foff)[0]
        if item_id is not None and row.get("itemId") != item_id:
            continue
        rows.append(row)
    return row_count, rows


def format_row(param_def, r):
    return " | ".join(str(r[f[0]]) for f in param_def[2])


def locate_row(mem, p, param_def, row_id, item_id=None, match_field=None, match_value=None):
    """按 rowId(可加任意字段精确匹配)定位行数据基址；返回 (数据基址, 错误信息)。"""
    fields = param_def[2]
    row_count = mem.read_int(p + PARAM_COUNT_OFFSET)
    rows_base = p + PARAM_DATA_OFFSET
    if item_id is not None and match_field is None:
        match_field, match_value = "itemId", item_id
    selected_field = next((f for f in fields if f[0] == match_field), None) if match_field else None
    for i in range(row_count):
        hdr = rows_base + i * ROW_HEADER_SIZE
        rid = mem.read_int(hdr)
        rptr = mem.read_int(hdr + ROW_POINTER_OFFSET)
        if rid != row_id or rptr < 0:
            continue
        if match_field is not None:
            if selected_field is None:
                return None, "该 param 没有 %s 字段" % match_field
            _, foff, fmt = selected_field
            actual = struct.unpack(fmt, mem.read(p + rptr + foff, struct.calcsize(fmt)))[0]
            if actual != int(match_value):
                continue
        return p + rptr, None
    extra = "(%s=%s)" % (match_field, match_value) if match_field is not None else ""
    return None, "行 ID %s%s 未找到" % (row_id, extra)


def apply_change_batch(mem, repo_global, changes):
    """Resolve each target table once, then write and verify requested fields.

    Smithbox reads a param's row-header array once. The old implementation
    called ``locate_row`` for every change, producing tens of millions of
    cross-process reads for a normal merchant plan. This keeps the same
    rowId+matchField semantics while reducing lookup work to one header read
    and one discriminator read per candidate row.
    """
    all_params = {
        "ItemTableParam": ITEM_TABLE,
        "AttachEffectTableParam": ATTACH_EFFECT_TABLE,
        "ShopLineupParam": SHOP_LINEUP,
        "EquipParamAntique": EQUIP_ANTIQUE,
    }
    successes = 0
    unchanged = 0
    failures = []
    writes = 0
    for pname, grouped in _group_changes(changes):
        pd = all_params.get(pname)
        if pd is None:
            failures.extend("未知 param：%s" % pname for _ in grouped)
            continue
        fields = {field[0]: field for field in pd[2]}
        p = get_param_ptr(mem, repo_global, pd[1])
        if pname == "EquipParamAntique":
            # Verify the new target against its PARAM type before any live write.
            # A repository offset from a different game build must fail closed.
            type_offset = mem.read_ptr(p + 0x10)
            expected_type = b"EQUIP_PARAM_ANTIQUE_ST\0"
            if not 0x40 <= type_offset <= 0x1000000 or mem.read(p + type_offset, len(expected_type)) != expected_type:
                failures.extend("EquipParamAntique 类型校验失败，未写入" for _ in grouped)
                continue
        row_count = mem.read_int(p + PARAM_COUNT_OFFSET)
        header_bytes = mem.read(p + PARAM_DATA_OFFSET, row_count * ROW_HEADER_SIZE)
        rows_by_id = defaultdict(list)
        for index in range(row_count):
            row_id = struct.unpack_from("<i", header_bytes, index * ROW_HEADER_SIZE)[0]
            row_ptr = struct.unpack_from("<i", header_bytes, index * ROW_HEADER_SIZE + ROW_POINTER_OFFSET)[0]
            if row_id >= 0 and row_ptr >= 0:
                rows_by_id[row_id].append(p + row_ptr)

        wanted_discriminators = defaultdict(set)
        for change in grouped:
            match_field = change.get("matchField")
            if match_field:
                wanted_discriminators[int(change["rowId"])].add(str(match_field))
        matched_rows = defaultdict(list)
        for row_id, match_fields in wanted_discriminators.items():
            for row_base in rows_by_id.get(row_id, ()):
                for match_field in match_fields:
                    definition = fields.get(match_field)
                    if definition is None:
                        continue
                    _, offset, fmt = definition
                    actual = struct.unpack(fmt, mem.read(row_base + offset, struct.calcsize(fmt)))[0]
                    matched_rows[(row_id, match_field, int(actual))].append(row_base)

        for change in grouped:
            row_id = int(change["rowId"])
            field = str(change.get("field", "chanceWeight"))
            definition = fields.get(field)
            if definition is None:
                failures.append("%s 无字段 %s" % (pname, field))
                continue
            match_field = change.get("matchField")
            if match_field:
                targets = matched_rows.get(
                    (row_id, str(match_field), int(change.get("matchValue"))), ())
            else:
                targets = rows_by_id.get(row_id, ())
            if not targets:
                extra = "(%s=%s)" % (match_field, change.get("matchValue")) if match_field else ""
                failures.append("%s rowId=%s%s 未找到" % (pname, row_id, extra))
                continue
            _, offset, fmt = definition
            expected = int(change["value"])
            change_ok = True
            changed_target = False
            for row_base in targets:
                address = row_base + offset
                previous = struct.unpack(fmt, mem.read(address, struct.calcsize(fmt)))[0]
                if previous != expected:
                    mem.write(address, struct.pack(fmt, expected))
                    writes += 1
                    changed_target = True
                actual = struct.unpack(fmt, mem.read(address, struct.calcsize(fmt)))[0]
                if actual != expected:
                    change_ok = False
                    failures.append(
                        "%s rowId=%s %s=%s，读回=%s" % (pname, row_id, field, expected, actual)
                    )
            if change_ok:
                successes += 1
                if not changed_target:
                    unchanged += 1
    return {
        "requested": len(changes), "successes": successes, "failures": failures,
        "writes": writes, "unchanged": unchanged,
    }


def _group_changes(changes):
    groups = []
    positions = {}
    for change in changes:
        name = str(change.get("param") or "")
        if name not in positions:
            positions[name] = len(groups)
            groups.append((name, []))
        groups[positions[name]][1].append(change)
    return groups


def save_snapshot(path, snap):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(snap, f, ensure_ascii=False, indent=1)
    print("[保存] 基线已写入 %s" % path)


def diff_report(param_def, row_count, rows, saved_rows):
    """对比当前内存行与已保存基线，按索引逐行比较字段，打印变化。"""
    name, p_offset, fields = param_def
    cur = {r["index"]: r for r in rows}
    old = {r["index"]: r for r in saved_rows}
    changed = 0
    for idx in sorted(set(cur) | set(old)):
        if idx in cur and idx not in old:
            print("  [新增] idx=%d rowId=%d：%s" % (idx, cur[idx]["rowId"], format_row(param_def, cur[idx])))
            changed += 1
        elif idx in old and idx not in cur:
            print("  [消失] idx=%d rowId=%d(基线有，当前无)" % (idx, old[idx]["rowId"]))
            changed += 1
        else:
            diffs = []
            for fname, _, _ in fields:
                if cur[idx].get(fname) != old[idx].get(fname):
                    diffs.append("%s %s -> %s" % (fname, old[idx].get(fname), cur[idx].get(fname)))
            if diffs:
                print("  [变化] idx=%d rowId=%d：%s" % (idx, cur[idx]["rowId"], "；".join(diffs)))
                changed += 1
    print("===== %s：共 %d 行发生变化(范围内 %d 行)=====" % (name, changed, len(rows)))


# ---------- 主流程 ----------

def main():
    import argparse
    ap = argparse.ArgumentParser(description="Nightreign param 仓库内存诊断")
    ap.add_argument("--dump", nargs="*", default=None,
                    help="要读取的 param 名(诊断模式默认两个都读；批量热应用默认不转储)")
    ap.add_argument("--only", nargs="+", type=int, metavar="ROWID",
                    help="只显示指定行 ID 及其重复行(可多个)")
    ap.add_argument("--min-row", type=int, default=None, metavar="ROWID",
                    help="只显示 rowId >= 该值的行(例如 49000)")
    ap.add_argument("--max-row", type=int, default=None, metavar="ROWID",
                    help="只显示 rowId <= 该值的行")
    ap.add_argument("--item-id", type=int, default=None, metavar="ITEMID",
                    help="进一步按 itemId 过滤(写回测试时精确指定某一行)")
    ap.add_argument("--save", metavar="PATH",
                    help="把过滤结果存成 JSON 基线(供 --diff 对比)")
    ap.add_argument("--diff", metavar="PATH",
                    help="与之前 --save 的基线对比，只打印变化")
    ap.add_argument("--set", nargs=4, metavar=("PARAM", "ROWID", "FIELD", "VALUE"),
                    help="写回测试：把某行某字段改成指定值并读回(默认不写)")
    ap.add_argument("--apply", metavar="PATH",
                    help="批量热应用：读取 JSON 变更清单并全部写入游戏内存(含验证)")
    ap.add_argument("--pid", type=int, default=0,
                    help="显式指定本容器启动的 nightreign.exe PID")
    ap.add_argument("--max-rows", type=int, default=200)
    args = ap.parse_args()

    pid = args.pid or find_process("nightreign.exe")
    if pid is None:
        print("[错误] 未找到 nightreign.exe 进程。请先用 me3 启动游戏(无 EAC)再运行。")
        return 1
    import time
    mod = None
    for attempt in range(3):
        mod = get_main_module(pid) or get_main_module_psapi(pid)
        if mod:
            break
        time.sleep(1)
    if mod is None:
        print("[错误] 无法枚举进程模块(权限或会话问题)。请确认本窗口与游戏在同一用户/会话下运行。")
        return 1
    mod_base, mod_size, mod_name = mod
    print("进程 PID=%d  主模块 %s @0x%x (size=0x%x)" % (pid, mod_name, mod_base, mod_size))

    mem = MemReader(pid)
    try:
        # 1) AOB 校验
        found = {}
        for label, spec in (("base1", AOB_BASE1), ("base2", AOB_BASE2)):
            pat, mask = build_pattern(spec)
            off = scan_aob(mem, mod_base, mod_size, pat, mask)
            if off is None:
                print("[%s] AOB 未命中 —— 偏移表与当前 exe 不匹配" % label)
                continue
            target = rel_offset(mod_base, off, mem)
            print("[%s] AOB 命中 @模块偏移 0x%x，仓库全局变量 @0x%x" % (label, off, mod_base + target))
            found[label] = mod_base + target

        if "base1" not in found:
            print("[结论] Smithbox 偏移在 1.3.3.0 下已失效，需要重新校准(AOB 都找不到)。")
            return 1

        repo_global = found["base1"]

        # 2) 读取目标 param
        all_params = {
            "ItemTableParam": ITEM_TABLE,
            "AttachEffectTableParam": ATTACH_EFFECT_TABLE,
            "ShopLineupParam": SHOP_LINEUP,
            "EquipParamAntique": EQUIP_ANTIQUE,
        }
        filter_active = bool(args.only or args.min_row is not None or args.max_row is not None)
        snapshot = {}
        dump_names = args.dump if args.dump is not None else (
            [] if args.apply else ["ItemTableParam", "AttachEffectTableParam"]
        )
        for pname in dump_names:
            if pname not in all_params:
                print("[跳过] 未知 param：%s" % pname)
                continue
            pd = all_params[pname]
            row_count, rows = scan_rows(
                mem, repo_global, pd,
                only_ids=set(args.only) if args.only else None,
                min_row=args.min_row, max_row=args.max_row, item_id=args.item_id,
                index_limit=None if filter_active else args.max_rows)

            if args.diff:
                with open(args.diff, "r", encoding="utf-8") as f:
                    base = json.load(f)
                saved_rows = base.get(pname, {}).get("rows", [])
                print("\n===== diff %s(基线 %s)=====" % (pname, args.diff))
                diff_report(pd, row_count, rows, saved_rows)
                continue

            snapshot[pname] = {"rowCount": row_count, "rows": rows}
            if filter_active:
                print("\n===== %s：内存行数=%d，过滤后命中 %d 行(rowId 范围 %s~%s)=====" % (
                    pname, row_count, len(rows),
                    args.min_row if args.min_row is not None else "-∞",
                    args.max_row if args.max_row is not None else "+∞"))
            else:
                print("\n===== %s：内存行数=%d(前 %d 行)=====" % (pname, row_count, len(rows)))
            if not rows:
                print("  (无行数据——指针链可能已失效)")
                continue
            print("  idx | rowId | " + " | ".join(f[0] for f in pd[2]))
            for r in rows:
                vals = " | ".join(str(r[f[0]]) for f in pd[2])
                print("  %4d | %7d | %s" % (r["index"], r["rowId"], vals))

        if args.save and not args.diff:
            save_snapshot(args.save, snapshot)

        # 3) 可选写回测试
        if args.set:
            pname, row_id, field, value = args.set
            if pname not in all_params:
                print("[错误] 未知 param：%s" % pname)
                return 1
            fields = {f[0]: f for f in all_params[pname][2]}
            if field not in fields:
                print("[错误] 未知字段：%s(可用：%s)" % (field, list(fields)))
                return 1
            p = get_param_ptr(mem, repo_global, all_params[pname][1])
            rows_base = p + PARAM_DATA_OFFSET
            row_count = mem.read_int(p + PARAM_COUNT_OFFSET)
            item_id_field = next((f for f in all_params[pname][2] if f[0] == "itemId"), None)
            target_addr = None
            for i in range(row_count):
                hdr = rows_base + i * ROW_HEADER_SIZE
                rid = mem.read_int(hdr)
                rptr = mem.read_int(hdr + ROW_POINTER_OFFSET)
                if rid != int(row_id) or rptr < 0:
                    continue
                if args.item_id is not None:
                    if item_id_field is None:
                        print("[错误] 该 param 没有 itemId 字段，无法按 itemId 过滤")
                        return 1
                    fname, foff, fmt = item_id_field
                    actual = struct.unpack(fmt, mem.read(p + rptr + foff, struct.calcsize(fmt)))[0]
                    if actual != args.item_id:
                        continue
                target_addr = p + rptr + fields[field][1]
                break
            if target_addr is None:
                extra = "(itemId=%s)" % args.item_id if args.item_id is not None else ""
                print("[错误] 行 ID %s%s 未找到" % (row_id, extra))
                return 1
            fmt = fields[field][2]
            raw = struct.pack(fmt, int(value))
            print("\n[写回测试] %s rowId=%s %s=%s @0x%x" % (pname, row_id, field, value, target_addr))
            mem.write(target_addr, raw)
            back = struct.unpack(fmt, mem.read(target_addr, len(raw)))[0]
            print("[写回测试] 读回=%s —— %s" % (back, "写入命中正确位置" if back == int(value) else "写入失败/被立即还原"))

        # 4) 批量热应用(热更新商店权重：一份 JSON 清单 → 全部写入内存并验证)
        if args.apply:
            with open(args.apply, "r", encoding="utf-8") as f:
                changes = json.load(f)
            print("\n[批量热应用] 共 %d 条变更" % len(changes))
            result = apply_change_batch(mem, repo_global, changes)
            for failure in result["failures"][:20]:
                print("  [失败] " + failure)
            if len(result["failures"]) > 20:
                print("  …另有 %d 条失败" % (len(result["failures"]) - 20))
            print("[批量热应用] 完成：请求 %d，验证成功 %d，实际写入 %d，原值已相同 %d，失败 %d" % (
                result["requested"], result["successes"], result["writes"],
                result["unchanged"], len(result["failures"])))
            if result["failures"]:
                return 1
    finally:
        mem.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
