"""Patch the game's ZSTD regulation.bin and write a KRAK-compressed mod copy."""

from __future__ import annotations

import ctypes
import struct
import zstandard as zstd
from pathlib import Path

from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

from app.core.nr_reload import ATTACH_EFFECT_TABLE, EQUIP_ANTIQUE, ITEM_TABLE, SHOP_LINEUP

# "AES/CBC/Null/Null": xmmword_142CC45F0 then xmmword_142CC45E0 (0x140F4DF45).
# The file is a 16-byte IV followed by zero-padded ciphertext.
KEY = bytes.fromhex("9A8EE90C4C01A43168A17D9D75E4A7D0" "2107EBCF43D5ACB0554F941601B57918")
KRAKEN = 8
KRAKEN_LEVEL = 6
BLOCK_SIZE = 0x40000
TABLES = {name: {field: (offset, fmt) for field, offset, fmt in fields}
          for name, _, fields in (ITEM_TABLE, ATTACH_EFFECT_TABLE, SHOP_LINEUP, EQUIP_ANTIQUE)}


class RegulationFormatError(ValueError):
    pass


class _Oodle:
    """Kraken compression with the game's Oodle library."""

    def __init__(self, path: Path):
        try:
            self.dll = ctypes.CDLL(str(path.resolve()))
        except OSError as exc:
            raise RuntimeError(f"无法加载游戏的 Oodle 压缩库，请验证游戏文件完整性：{path}") from exc
        ptr, size, integer = ctypes.c_void_p, ctypes.c_ssize_t, ctypes.c_int
        self.dll.OodleLZ_GetCompressedBufferSizeNeeded.argtypes = [integer, size]
        self.dll.OodleLZ_GetCompressedBufferSizeNeeded.restype = size
        self.dll.OodleLZ_Compress.argtypes = [integer, ptr, size, ptr, integer, ptr, ptr, ptr, ptr, size]
        self.dll.OodleLZ_Compress.restype = size

    def compress(self, data: bytes) -> bytes:
        # The loader reads independent 256 KiB blocks.
        capacity = self.dll.OodleLZ_GetCompressedBufferSizeNeeded(KRAKEN, BLOCK_SIZE)
        output = ctypes.create_string_buffer(capacity)
        blocks = []
        for start in range(0, len(data), BLOCK_SIZE):
            block = data[start:start + BLOCK_SIZE]
            written = self.dll.OodleLZ_Compress(KRAKEN, block, len(block), output, KRAKEN_LEVEL,
                                              None, None, None, None, 0)
            if written <= 0:
                raise RegulationFormatError("regulation KRAK 压缩失败")
            blocks.append(output.raw[:written])
        return b"".join(blocks)


def _cipher(iv: bytes) -> Cipher:
    return Cipher(algorithms.AES(KEY), modes.CBC(iv))


def _read(path: Path) -> tuple[bytes, bytearray, bytearray]:
    """Return the IV, the DCX header and the decompressed BND4."""
    raw = path.read_bytes()
    if len(raw) < 32 or len(raw) % 16:
        raise RegulationFormatError("regulation.bin 长度无效")
    decryptor = _cipher(raw[:16]).decryptor()
    dcx = decryptor.update(raw[16:]) + decryptor.finalize()
    if dcx[:4] != b"DCX\0" or dcx[0x24:0x2C] != b"DCP\0ZSTD":
        raise RegulationFormatError("不支持的 regulation 格式")
    # 0x140F4D689 sizes the DCX stream as header size (+0x14) + compressed size (+0x20).
    header_size, = struct.unpack_from(">I", dcx, 0x14)
    raw_size, packed_size = struct.unpack_from(">II", dcx, 0x1C)
    bnd = bytearray(zstd.ZstdDecompressor().decompress(dcx[header_size:header_size + packed_size], max_output_size=raw_size))
    if len(bnd) != raw_size or bnd[:4] != b"BND4":
        raise RegulationFormatError("regulation 解压结果无效")
    return raw[:16], bytearray(dcx[:header_size]), bnd


def _write(path: Path, iv: bytes, header: bytearray, bnd: bytes, oodle: _Oodle) -> int:
    body = oodle.compress(bytes(bnd))
    header[0x28:0x2C] = b"KRAK"
    header[0x30] = KRAKEN_LEVEL
    struct.pack_into(">I", header, 0x20, len(body))
    plain = bytes(header) + body
    plain += bytes(-len(plain) % 16)
    encryptor = _cipher(iv).encryptor()
    data = iv + encryptor.update(plain) + encryptor.finalize()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return len(data)


def _param_offsets(bnd: bytearray) -> dict[str, int]:
    """Map each binder file's base name to its data offset."""
    count, = struct.unpack_from("<I", bnd, 0x0C)
    entry_size, = struct.unpack_from("<Q", bnd, 0x20)
    unicode, fmt = bnd[0x30], bnd[0x31]
    if not unicode or not fmt & 0x30:
        raise RegulationFormatError("regulation 文件表格式无效")
    result = {}
    for index in range(count):
        entry = 0x40 + index * entry_size
        # 0x1421630E0/0x142163150: optional uncompressed size, u32/u64 offset, optional ID, name offset.
        position = 0x18 if fmt & 4 else 0x10
        offset = struct.unpack_from("<Q" if fmt & 8 else "<I", bnd, entry + position)[0]
        position += (8 if fmt & 8 else 4) + (4 if fmt & 0x40 else 0)
        name_start = name_end = struct.unpack_from("<I", bnd, entry + position)[0]
        while bnd[name_end:name_end + 2] != b"\0\0":
            name_end += 2
        name = bnd[name_start:name_end].decode("utf-16-le")
        result[name.rsplit("\\", 1)[-1].removesuffix(".param")] = offset
    return result


def _rows(bnd: bytearray, base: int) -> dict[int, list[int]]:
    """Map row IDs to absolute row data offsets; IDs may repeat."""
    version, flags = bnd[base + 0x2D], bnd[base + 0x2E]
    # 0x140E78218: only these versions use 24-byte headers with 64-bit data offsets.
    if not flags & 2 or not ((version & 0x7F) == 4 or ((version & 0x7F) == 5 and version & 0x80)):
        raise RegulationFormatError("不支持的 param 行格式")
    count, = struct.unpack_from("<H", bnd, base + 0x0A)
    rows: dict[int, list[int]] = {}
    for index in range(count):
        row_id, _, data = struct.unpack_from("<iIQ", bnd, base + 0x40 + index * 0x18)
        rows.setdefault(row_id, []).append(base + data)
    return rows


def apply_changes(source: Path, output: Path, changes: list[dict]) -> dict:
    """Patch matching rows in the installed game's regulation and write a mod copy."""
    if source.resolve() == output.resolve():
        raise ValueError("安全限制：输出不能覆盖输入 regulation.bin")
    iv, header, bnd = _read(source)
    offsets = _param_offsets(bnd)
    rows_by_param: dict[str, dict[int, list[int]]] = {}
    matched = changed = 0
    for change in changes:
        param = change["param"]
        fields = TABLES.get(param)
        if fields is None or param not in offsets:
            raise ValueError(f"拒绝修改未授权的参数表：{param}")
        if param not in rows_by_param:
            rows_by_param[param] = _rows(bnd, offsets[param])
        field_offset, field_format = fields[change["field"]]
        match = change.get("matchField")
        for row in rows_by_param[param].get(int(change["rowId"]), []):
            if match:
                match_offset, match_format = fields[match]
                if struct.unpack_from(match_format, bnd, row + match_offset)[0] != int(change["matchValue"]):
                    continue
            matched += 1
            value = int(change["value"])
            if struct.unpack_from(field_format, bnd, row + field_offset)[0] != value:
                struct.pack_into(field_format, bnd, row + field_offset, value)
                changed += 1
    if changes and not matched:
        raise ValueError("变更清单没有命中任何参数行")
    oodle = _Oodle(source.parent / "oo2core_9_win64.dll")
    size = _write(output, iv, header, bnd, oodle)
    return {"output": str(output), "matched": matched, "changed": changed, "bytes": size}
