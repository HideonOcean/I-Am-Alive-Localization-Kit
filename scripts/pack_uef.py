# -*- coding: utf-8 -*-
"""
UEF 容器打包 / 解包工具（LEAD Engine Scaleform UI 资源包，UI.umd）

两版实测同构（ENG 27,646,996 / 3DM 38,598,541），均可逐字节重建：

    0x00 .. head_end       文件头（两版均 38,980 字节 = 0x9844）
                             0x00 "UEF\\x08"，其后是内置索引/名称表（含字体名等）
                             重打包时**原样保留**
    head_end .. gap_start  数据区：117 个条目按目录里的 offset 依次排布
    gap_start .. dir_start 未登记字节（仅 ENG 有，384,745 字节，一个内嵌 UE 包）
                             · 不在目录里，不被任何条目引用
                             · 重建时整段原样搬到数据区末尾即可
    dir_start .. chain_end 尾部目录：每条
                             [u32 偏移][u32 大小][u32 0][u8 名长(含NUL)][名+NUL]
    chain_end .. EOF       全局尾（ENG 32 字节 / 3DM 20 字节）：
                             [u32 目录区起点][u32 目录区长度][u32 0]   ← 仅 ENG 有这 12 字节
                             [4B 魔数 a3 c5 e3 9f]
                             [u32 未解][u32 文件总长][u32 1][4B 标识]

    ⚠ 条目 offset 是**文件绝对偏移**。改某条目大小 → 其后所有 offset、目录、尾部全部要重算。

用法：
    python script\\pack_uef.py info      <UI.umd>
    python script\\pack_uef.py extract   <UI.umd> <outdir>
    python script\\pack_uef.py build     <srcdir> <out.umd> <模板.umd>
    python script\\pack_uef.py roundtrip <UI.umd>
"""
import sys
import os
import struct
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from unpack_umd import uef_read_record, safe_name

MAGIC_TAIL = b'\xa3\xc5\xe3\x9f'
PRE_TAIL_LEN = 12


# ---------------------------------------------------------------- 解析

def find_dir_start(d, min_entries=100):
    best = None
    lo = max(0, len(d) - 0x80000)
    for i in range(lo, len(d) - 1):
        if not uef_read_record(d, i):
            continue
        r, cnt = i, 0
        while cnt < min_entries + 40:
            rr = uef_read_record(d, r)
            if not rr:
                break
            r = rr[0]
            cnt += 1
        if cnt >= min_entries and (best is None or cnt > best[1]):
            best = (i, cnt, r)
    if not best:
        raise ValueError('找不到 UEF 尾部目录')
    return best


def parse(d):
    """解析成 dict。entries = [[name, off, size]]，按目录顺序。"""
    dir_start, cnt, chain_end = find_dir_start(d)
    ents, r = [], dir_start
    for _ in range(cnt):
        nxt, off, size, name = uef_read_record(d, r)
        ents.append([name, off, size])
        r = nxt
    head_end = min(e[1] for e in ents)
    data_end = max(e[1] + e[2] for e in ents)
    return {
        'header': d[:head_end],
        'head_end': head_end,
        'entries': ents,
        'data_end': data_end,
        'gap': d[data_end:dir_start],          # 未登记字节（可能为空）
        'dir_start': dir_start,
        'chain_end': chain_end,
        'tail': d[chain_end:],
        'size': len(d),
    }


def parse_tail(tail):
    """拆全局尾 → dict（保留原始字段以便重建）。"""
    pos = 0
    pre = None
    if len(tail) >= PRE_TAIL_LEN + 20 and tail[PRE_TAIL_LEN:PRE_TAIL_LEN + 4] == MAGIC_TAIL:
        pre = struct.unpack_from('<III', tail, 0)
        pos = PRE_TAIL_LEN
    if tail[pos:pos + 4] != MAGIC_TAIL:
        raise ValueError('尾部魔数不对: %s' % tail[:32].hex(' '))
    a, b, c = struct.unpack_from('<III', tail, pos + 4)
    return {'pre': pre, 'f1': a, 'file_total': b, 'one': c,
            'ident': tail[pos + 16:pos + 20], 'pos': pos}


# ---------------------------------------------------------------- 打包

def build(info, blobs):
    """blobs = {name: bytes}。返回新的 UEF bytes。"""
    out = bytearray(info['header'])
    new_ents = []
    for name, off, size in info['entries']:
        if name not in blobs:
            raise KeyError('缺条目: %s' % name)
        blob = blobs[name]
        new_ents.append([name, len(out), len(blob)])
        out += blob

    data_end = len(out)                 # 数据区末尾（gap 之前）——尾部 pre[0] 用这个
    # 未登记字节整段搬到数据区末尾
    out += info['gap']

    dir_start = len(out)
    for name, off, size in new_ents:
        nb = name.encode('ascii') + b'\x00'
        out += struct.pack('<III', off, size, 0) + bytes([len(nb)]) + nb
    chain_end = len(out)

    # 尾部：pre[0] = 数据区末尾；f1 = 目录区起点 - 61（最后一条记录结束处）；
    #       magic 段的 file_total = 文件总长
    t = parse_tail(info['tail'])
    tail = bytearray()
    if t['pre'] is not None:
        # pre[1] 是 gap 内那个内嵌 UE 包的自述总长（它在包内 0x2C 处写着自身长度）
        gap = info['gap']
        embedded = struct.unpack_from('<I', gap, 0x2C)[0] if len(gap) > 0x30 else 0
        tail += struct.pack('<III', data_end, embedded, t['pre'][2])
    magic_pos = len(tail)
    tail += MAGIC_TAIL                      # 4 字节魔数
    f1 = data_end + embedded                # 两版实测：f1 - data_end == 内嵌 UE 包自述长度
    tail += struct.pack('<I', f1)           # magic_pos+4  = f1
    tail += struct.pack('<I', 0)            # magic_pos+8  = file_total（占位）
    tail += struct.pack('<I', t['one'])
    tail += t['ident']
    total = len(out) + len(tail)
    struct.pack_into('<I', tail, magic_pos + 8, total)

    out += tail
    return bytes(out), new_ents


# ---------------------------------------------------------------- CLI

def cmd_info(path):
    d = Path(path).read_bytes()
    info = parse(d)
    t = parse_tail(info['tail'])
    print('文件 %s  大小 %d' % (path, len(d)))
    print('  文件头 %d 字节，数据区 0x%X..0x%X' % (
        info['head_end'], info['head_end'], info['data_end']))
    print('  未登记字节 %d 字节（0x%X..0x%X）' % (
        len(info['gap']), info['data_end'], info['dir_start']))
    print('  目录 %d 条，0x%X..0x%X（%d 字节）' % (
        len(info['entries']), info['dir_start'], info['chain_end'],
        info['chain_end'] - info['dir_start']))
    print('  尾部 %d 字节：前段=%s 总长字段=%d 校验=%s' % (
        len(info['tail']), t['pre'], t['file_total'],
        '通过' if t['file_total'] == len(d) else '不符'))
    stat = {}
    for n, o, s in info['entries']:
        e = n.rsplit('.', 1)[-1].lower()
        st = stat.setdefault(e, [0, 0])
        st[0] += 1
        st[1] += s
    print('  条目类型:')
    for e, (c, tot) in sorted(stat.items(), key=lambda x: -x[1][1]):
        print('    .%-6s %3d 条 %11d 字节' % (e, c, tot))


def cmd_extract(path, outdir):
    d = Path(path).read_bytes()
    info = parse(d)
    od = Path(outdir)
    for name, off, size in info['entries']:
        # unpack_umd.safe_name() keeps dots, so the exported name already has
        # the extension.  Appending it again produces "*.feu.feu".
        p = od / safe_name(name)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(d[off:off + size])
    print('导出 %d 条目 → %s' % (len(info['entries']), outdir))


def cmd_roundtrip(path):
    d = Path(path).read_bytes()
    info = parse(d)
    blobs = {n: d[o:o + s] for n, o, s in info['entries']}
    out, _ = build(info, blobs)
    print('原文 %d 字节，重建 %d 字节：%s' % (
        len(d), len(out), '逐字节一致' if out == d else '有差异'))
    if out != d:
        n = min(len(out), len(d))
        diffs = [i for i in range(n) if out[i] != d[i]]
        print('  差异 %d 字节，首个 0x%X' % (len(diffs), diffs[0] if diffs else -1))


def cmd_build(srcdir, out_path, template):
    tmpl = Path(template).read_bytes()
    info = parse(tmpl)
    blobs = {}
    changed = 0
    for name, off, size in info['entries']:
        # Keep this in sync with unpack_umd.py and cmd_extract(): safe_name()
        # preserves the extension, so don't append it a second time.
        p = Path(srcdir) / safe_name(name)
        if not p.exists():
            legacy = Path(srcdir) / (safe_name(name) + '.' + name.rsplit('.', 1)[-1])
            if legacy.exists():
                p = legacy
            else:
                raise SystemExit('缺条目文件: %s' % p)
        b = p.read_bytes()
        blobs[name] = b
        if b != tmpl[off:off + size]:
            changed += 1
            print('  改动 %-50s %9d -> %9d (%+d)' % (name, size, len(b), len(b) - size))
    out, _ = build(info, blobs)
    Path(out_path).write_bytes(out)
    print('重建 %d 条目（%d 个有改动）→ %s（%d 字节，原 %d）' % (
        len(info['entries']), changed, out_path, len(out), len(tmpl)))


def main():
    if len(sys.argv) < 3:
        print(__doc__)
        return
    cmd = sys.argv[1]
    if cmd == 'info':
        cmd_info(sys.argv[2])
    elif cmd == 'extract':
        cmd_extract(sys.argv[2], sys.argv[3])
    elif cmd == 'roundtrip':
        cmd_roundtrip(sys.argv[2])
    elif cmd == 'build':
        cmd_build(sys.argv[2], sys.argv[3], sys.argv[4])
    else:
        print('未知命令 %r' % cmd)


if __name__ == '__main__':
    main()
