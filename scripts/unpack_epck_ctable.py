# -*- coding: utf-8 -*-
"""EPCK 变体：**页表本身被 zlib 压缩**（TableSizeCompr != 0）。

`script/pack_epck.py` 只处理 `TableSizeCompr == 0` 的那种（loc-*.umd / UI.umd）。
游戏的关卡与菜单容器（`menu.umd` / `IAMALIVE.umd` / `M0x_*.umd`）用的是这一种：

    0x00 "EPCK" | u32 BufferSize | u32 FileSize | u32 SizeTableStart
    0x10 u8 Flags | u32 DataSkip | u32 TableSizeUncompr | u32 TableSizeCompr
    0x1D **zlib 流**：压缩内容 = [n_pages][n 组 FCompactIndex(长度,标志)...]
         解压后长度 = TableSizeUncompr
    数据区从 0x1D + DataSkip 开始

用法：
    python script/unpack_epck_ctable.py info    <file.umd>
    python script/unpack_epck_ctable.py list    <file.umd>
    python script/unpack_epck_ctable.py unpack  <file.umd> <outdir>
"""
import os
import struct
import sys
import zlib
from pathlib import Path

PAGE = 131072


def read_compact(b, off):
    v = b[off] & 0x3F
    if not (b[off] & 0x40):
        return v, off + 1
    sh = 6
    i = off + 1
    while True:
        v |= (b[i] & 0x7F) << sh
        sh += 7
        i += 1
        if not (b[i - 1] & 0x80):
            break
    return v, i


def header(d):
    if d[:4] != b'EPCK':
        raise ValueError('不是 EPCK')
    return {
        'page_size': struct.unpack_from('<I', d, 0x04)[0],
        'total_size': struct.unpack_from('<I', d, 0x08)[0],
        'size_table_start': struct.unpack_from('<I', d, 0x0C)[0],
        'flags': d[0x10],
        'data_skip': struct.unpack_from('<I', d, 0x11)[0],
        'table_uncompr': struct.unpack_from('<I', d, 0x15)[0],
        'table_compr': struct.unpack_from('<I', d, 0x19)[0],
    }


def page_table(d):
    h = header(d)
    if h['table_compr']:
        tbl = zlib.decompress(d[0x1D:0x1D + h['data_skip']])
        start = 0x1D + h['data_skip']
    else:
        tbl = d[0x1D:0x1D + h['data_skip']]
        start = 0x1D + h['data_skip']
    # ⚠ 页数本身也是 **FCompactIndex**，不是单字节：
    #   menu.umd 的 165 页编码为 `65 02`（0x25 | 2<<6）。
    #   按单字节取会把 0x65 当成 101 页，之后整张表错位。
    n, off = read_compact(tbl, 0)
    out = []
    for _ in range(n):
        size, off = read_compact(tbl, off)
        flag, off = read_compact(tbl, off)
        out.append((size, flag))
    return h, out, start, tbl


def unpack(d):
    h, table, start, tbl = page_table(d)
    parts = []
    off = start
    for size, flag in table:
        raw = d[off:off + size]
        if flag == 1:
            parts.append(zlib.decompress(raw))
        elif flag == 0:
            parts.append(raw)
        else:
            raise ValueError('压缩标志 %d 不支持' % flag)
        off += size
    return h, table, start, b''.join(parts)


def inner_index(payload):
    """尾部内层文件表：[u8 名长][名 NUL][u32 off][u32 size][u32 0] × N"""
    tail = payload[-20:]
    body_len, total = struct.unpack_from('<II', tail, 4)
    pos = body_len
    files = []
    while pos < len(payload) - 20:
        ln = payload[pos]
        if ln == 0 or pos + 1 + ln + 12 > len(payload):
            break
        name = payload[pos + 1:pos + 1 + ln].rstrip(b'\x00').decode('latin1')
        off, size, _ = struct.unpack_from('<III', payload, pos + 1 + ln)
        files.append((name, off, size))
        pos += 1 + ln + 12
    return files


def main():
    if len(sys.argv) < 3:
        print(__doc__)
        return
    cmd, path = sys.argv[1], Path(sys.argv[2])
    d = path.read_bytes()
    if cmd == 'info':
        h, table, start, tbl = page_table(d)
        print('%s  %d 字节' % (path.name, len(d)))
        for k, v in h.items():
            print('  %-16s %s' % (k, hex(v) if k == 'flags' else v))
        print('  页数 %d，数据起点 0x%X，页表解压 %d 字节'
              % (len(table), start, len(tbl)))
    elif cmd == 'list':
        h, table, start, payload = unpack(d)
        files = inner_index(payload)
        print('%s  payload %d 内层文件 %d' % (path.name, len(payload), len(files)))
        for n, o, s in files:
            print('   %-58s %9d' % (n, s))
    elif cmd == 'unpack':
        out = Path(sys.argv[3])
        h, table, start, payload = unpack(d)
        files = inner_index(payload)
        for n, o, s in files:
            p = out / n.replace('\\', os.sep)
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(payload[o:o + s])
        print('解出 %d 个文件 → %s' % (len(files), out))
    else:
        print(__doc__)


if __name__ == '__main__':
    main()
