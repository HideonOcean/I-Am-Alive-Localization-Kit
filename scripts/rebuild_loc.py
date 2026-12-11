# -*- coding: utf-8 -*-
"""
EPCK 本地化文本重建工具：读 loc-*.umd → 拆出 .int → 允许改文本 → 重打包。

解压体的完整结构（已由 Unpack.exe 反汇编 + 实测确认）：

    [UTF-16-LE 文本正文，各 .int 首尾相接]      ← 长度 = 尾部 -0x10 字段
    [1 字节 0x22 分隔符]
    [内层文件表：34 条 [u8 名长][名][u32 偏移][u32 大小][u32 0]]
    [固定 16 字节尾：u32 正文长 | u32 解压体总长 | u32 1 | u32 0]

    ↑ 最后 16 字节是压缩包级元数据，不是文件表的一部分。重建时必须重算前两个 u32。

用法：
    python script\\rebuild_loc.py dump   <in.umd> <outdir>
    python script\\rebuild_loc.py build  <srcdir> <out.umd> <模板.umd>
    python script\\rebuild_loc.py roundtrip <in.umd>          # 不改内容，验证重建无损
"""
import sys
import os
import struct
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pack_epck import unpack, pack
from unpack_umd import epck_index

TAIL = 20


def split_payload(payload):
    """拆解压体 → (文件列表, 分隔符, 尾部20字节)。

    文件列表 = [(name, blob)]，按表中顺序。
    """
    tab_off, files = epck_index(payload)
    if not files:
        raise ValueError('找不到内层文件表')
    body_end = sum(s for _, _, s in files)
    gap = payload[body_end:tab_off]
    tail = payload[-TAIL:]
    blobs = [(name, payload[off:off + size]) for name, off, size in files]
    return blobs, gap, tail


def build_payload(blobs, gap, const_tail):
    """blobs=[(name, bytes)] → 解压体（重算偏移与尾部）。

    尾部 20 字节 = [4B 魔数 a3c5e39f][u32 正文长][u32 解压体总长][u32 1][u32 0][4B 标识]
      · 魔数与末 4 字节原样沿用（实测末 4 字节不被校验）
      · 中间两个 u32 必须重算，Unpack.exe / 引擎按它们定位文件表
    """
    body = bytearray()
    table = bytearray()
    for name, blob in blobs:
        off = len(body)
        body += blob
        nb = name.encode('ascii') + b'\x00'
        table += bytes([len(nb)]) + nb
        table += struct.pack('<III', off, len(blob), 0)
    total = len(body) + len(gap) + len(table) + TAIL
    tail = const_tail[:4] + struct.pack('<II', len(body), total) + const_tail[12:20]
    return bytes(body) + gap + bytes(table) + tail


def cmd_dump(inp, outdir):
    inp = Path(inp)
    payload = unpack(inp.read_bytes())[3]
    blobs, gap, tail = split_payload(payload)
    outdir = Path(outdir)
    for name, blob in blobs:
        p = outdir / name.replace('\\', os.sep)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(blob)
    print('拆出 %d 个文件 → %s' % (len(blobs), outdir))
    print('  分隔符 %r，尾部 %s' % (gap, tail.hex(' ')))
    magic = tail[:4].hex()
    body = struct.unpack_from('<I', tail, 4)[0]
    total = struct.unpack_from('<I', tail, 8)[0]
    c1, c2 = struct.unpack_from('<II', tail, 12)
    print('  尾部 魔数=%s 正文长=%d 总长=%d 常量=%d,%d 标识=%s'
          % (magic, body, total, c1, c2, tail[16:20].hex()))
    return blobs, gap, tail


def cmd_build(srcdir, out, template):
    srcdir = Path(srcdir)
    tmpl = Path(template).read_bytes()
    payload = unpack(tmpl)[3]
    blobs, gap, tail = split_payload(payload)

    new_blobs = []
    changed = 0
    for name, blob in blobs:
        p = srcdir / name.replace('\\', os.sep)
        if not p.exists():
            raise SystemExit('缺文件: %s' % p)
        nb = p.read_bytes()
        if nb != blob:
            changed += 1
            print('  改动 %-46s %7d -> %7d (%+d)' % (
                name, len(blob), len(nb), len(nb) - len(blob)))
        new_blobs.append((name, nb))

    new_payload = build_payload(new_blobs, gap, tail)
    out_bytes = pack(new_payload, tmpl)
    Path(out).write_bytes(out_bytes)
    print('重建 %d 个文件（%d 个有改动）' % (len(new_blobs), changed))
    print('  解压体 %d -> %d 字节，EPCK %d 字节 → %s' % (
        len(payload), len(new_payload), len(out_bytes), out))
    _, _, _, back = unpack(out_bytes)
    print('  回读校验: %s' % ('通过' if back == new_payload else '失败'))


def cmd_roundtrip(inp):
    inp = Path(inp)
    payload = unpack(inp.read_bytes())[3]
    blobs, gap, tail = split_payload(payload)
    rebuilt = build_payload(blobs, gap, tail)
    print('解压体 %d 字节，重建 %d 字节：%s' % (
        len(payload), len(rebuilt), '逐字节一致' if rebuilt == payload else '有差异'))
    if rebuilt != payload:
        n = min(len(payload), len(rebuilt))
        d = [i for i in range(n) if payload[i] != rebuilt[i]]
        print('  差异 %d 字节，首个 0x%X' % (len(d), d[0] if d else -1))


def main():
    if len(sys.argv) < 3:
        print(__doc__)
        return
    cmd = sys.argv[1]
    if cmd == 'dump':
        cmd_dump(sys.argv[2], sys.argv[3])
    elif cmd == 'build':
        cmd_build(sys.argv[2], sys.argv[3], sys.argv[4])
    elif cmd == 'roundtrip':
        cmd_roundtrip(sys.argv[2])
    else:
        print('未知命令 %r' % cmd)


if __name__ == '__main__':
    main()
