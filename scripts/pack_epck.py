# -*- coding: utf-8 -*-
"""
EPCK 容器打包 / 解包工具（LEAD Engine 本地化文本，loc-*.umd）

格式（三份实测文件 CN/ENG/FR 全部吻合，且经 Unpack.exe 反汇编确认）：

    0x00  "EPCK"
    0x04  u32  BufferSize       每页解压大小 = 131072 (0x20000)
    0x08  u32  FileSize         解压总大小
    0x0C  u32  SizeTableStart   页表描述起点 = 17 (0x11)
    0x10  u8   Flags            0x81 = 0x80(页表被压缩标记) | 0x01(ZLIB)
    0x11  u32  DataSkip         = 整张页表字节数（**含 0x1D 的页数字节**）
    0x15  u32  TableSizeUncompr 页表解压后大小（= DataSkip）
    0x19  u32  TableSizeCompr   页表压缩后大小；0 = 页表未压缩
    0x1D  u8   页数 n           （也是页表第一个 FCompactIndex）
    0x1E  **页表：n 组 FCompactIndex 对**（不是定长结构！）
            每组 = [FCompactIndex 该页压缩字节数][FCompactIndex 压缩标志]
            压缩标志：1 = zlib（本作全部）｜2 = LZX｜0 = 不压缩
    ...   数据区：n 段压缩流首尾相接，每段解压 131072（末页可短）
          数据起点 = 0x1D + DataSkip   （等价于源码的 DataStart+DataSkip+12）

    ↑ 字段语义由 UnUbisoft.cpp（UModel 的 LEAD 读取器）确认：
      `*Reader << BufferSize << FileSize << DirectoryOffset << Flags;`
      其中 Flags 是 **byte**，随后才读 DataSkip/TableSizeUncompr/TableSizeCompr 三个 u32。
      旧版把 0x10/0x14/0x18 当三个独立的 u32 常量，是跨字段的错位读法。

FCompactIndex 是 UE 的变长整数：
    单字节：bit7=符号, bit6=续位(0), bit5..0 = 值
    多字节：首字节 bit6=1, bit5..0 = 低 6 位；后续字节 bit7=续位, bit6..0 = 高 7 位

**关键**：页表长度随数值大小变化（CN 12 字节 / EN 19 字节 / FR 20 字节），
所以数据起点必须靠「解完 n 组 FCompactIndex 后的游标」得到，不能按 n×4 算。

压缩参数：zlib.compress(payload, level=6) 可**逐字节复现**三份原文件。

用法：
    python script\\pack_epck.py info    <file.umd>
    python script\\pack_epck.py unpack  <file.umd> <out.bin>
    python script\\pack_epck.py pack    <payload.bin> <out.umd> [模板.umd]
    python script\\pack_epck.py verify  <原.umd> [payload.bin]
    python script\\pack_epck.py verify-split <原.umd> <解出的目录> <out.umd>
"""
import sys
import os
import zlib
import struct

PAGE = 131072
SIZE_TABLE_START = 17           # 0x0C：页表描述起点（固定值）
HDR_FLAG_TABLE_COMPRESSED = 0x80
HDR_FLAG_ZLIB = 0x01
DEFAULT_HDR_FLAGS = HDR_FLAG_TABLE_COMPRESSED | HDR_FLAG_ZLIB   # 0x81，本作三份文件均为此
FLAG_NONE, FLAG_ZLIB, FLAG_LZX = 0, 1, 2


# ------------------------------------------------------------ FCompactIndex

def read_compact(buf, off):
    """解一个 FCompactIndex，返回 (值, 新游标)。符号位按无符号处理（本作全为非负）。"""
    b = buf[off]
    val = b & 0x3F
    if not (b & 0x40):
        return val, off + 1
    shift = 6
    i = off + 1
    while True:
        b = buf[i]
        val |= (b & 0x7F) << shift
        shift += 7
        i += 1
        if not (b & 0x80):
            break
    return val, i


def write_compact(value):
    """编码一个非负 FCompactIndex。"""
    if value < 0:
        raise ValueError('只支持非负值')
    if value < 0x40:
        return bytes([value])
    out = bytearray([0x40 | (value & 0x3F)])
    value >>= 6
    while value:
        out.append(0x80 | (value & 0x7F))
        value >>= 7
    out[-1] &= 0x7F
    return bytes(out)


# ------------------------------------------------------------ 解析

def read_header(d):
    if d[:4] != b'EPCK':
        raise ValueError('不是 EPCK 容器')
    return {
        'page_size': struct.unpack_from('<I', d, 0x04)[0],
        'total_size': struct.unpack_from('<I', d, 0x08)[0],
        'size_table_start': struct.unpack_from('<I', d, 0x0C)[0],
        'flags': d[0x10],
        'data_skip': struct.unpack_from('<I', d, 0x11)[0],
        'table_size_uncompr': struct.unpack_from('<I', d, 0x15)[0],
        'table_size_compr': struct.unpack_from('<I', d, 0x19)[0],
        'n_pages': d[0x1D],
    }


def read_page_table(d):
    """返回 ([(压缩长度, 标志)], 数据起点)。"""
    n = d[0x1D]
    off = 0x1E
    table = []
    for _ in range(n):
        size, off = read_compact(d, off)
        flag, off = read_compact(d, off)
        table.append((size, flag))
    return table, off


def unpack(data):
    """返回 (header, 页表, 数据起点, 解压后的 bytes)"""
    h = read_header(data)
    table, start = read_page_table(data)
    h['data_start'] = start
    parts = []
    off = start
    for i, (size, flag) in enumerate(table):
        if flag != FLAG_ZLIB:
            raise ValueError('第 %d 页压缩标志 %d 非 zlib，本工具暂不支持' % (i, flag))
        do = zlib.decompressobj()
        out = do.decompress(data[off:off + size], h['page_size'] + 4096)
        if len(out) == 0:
            raise ValueError('第 %d 页解压失败' % i)
        parts.append(out)
        off += size
    payload = b''.join(parts)
    if len(payload) != h['total_size']:
        print('  ! 解压总长 %d != 头部声明 %d' % (len(payload), h['total_size']))
    return h, table, start, payload


# ------------------------------------------------------------ 打包

def pack(payload, template=None, level=6, page_size=PAGE):
    """把解压体重打成 EPCK。

    DataSkip / TableSizeUncompr / TableSizeCompr 三个字段**必须按本次页表实际长度重算**，
    不能从模板照抄：页数一变，页表长度就变，照抄会让头部声明的数据起点错位。
    （旧版从模板拷 0x10/0x14/0x18 三个 u32，恰好对三份原文件成立，但改动载荷后即失效。）
    """
    flags = DEFAULT_HDR_FLAGS
    if template is not None:
        t = read_header(template)
        page_size = t['page_size']
        flags = t['flags']

    comps = [zlib.compress(payload[i:i + page_size], level)
             for i in range(0, len(payload), page_size)]

    table = bytearray([len(comps)])          # 0x1D：页数 = 页表第一个 FCompactIndex
    for c in comps:
        table += write_compact(len(c))
        table += write_compact(FLAG_ZLIB)
    table_bytes = bytes(table)

    # 页表本身可再压一层；本作三份文件 TableSizeCompr 恒为 0，即页表原样存放。
    # DataSkip = 页表总字节数（含 0x1D 的页数字节），三份原文件实测：19+1/12+1/20+1。
    table_uncompr, table_compr = len(table_bytes), 0
    data_skip = len(table_bytes)

    out = bytearray(b'EPCK')
    out += struct.pack('<III', page_size, len(payload), SIZE_TABLE_START)
    out += bytes([flags])
    out += struct.pack('<III', data_skip, table_uncompr, table_compr)
    out += table_bytes
    out += b''.join(comps)
    return bytes(out)


def repack_like(original, payload, level=6):
    """按原文件头部常量重建，用于往返校验。"""
    h = read_header(original)
    return pack(payload, template=original, level=level, page_size=h['page_size'])


# ------------------------------------------------------------ CLI

def cmd_info(path):
    d = open(path, 'rb').read()
    h, table, start, payload = unpack(d)
    print('文件: %s  大小: %d' % (path, len(d)))
    print('  每页解压 %d，解压总长 %d，页数 %d' % (
        h['page_size'], h['total_size'], h['n_pages']))
    print('  头部 0x0C=SizeTableStart %d  Flags=0x%02X  DataSkip=%d  '
          'TableSizeUncompr=%d  TableSizeCompr=%d' % (
              h['size_table_start'], h['flags'], h['data_skip'],
              h['table_size_uncompr'], h['table_size_compr']))
    print('  页表 %d 字节 @0x1E..0x%X，数据起点 0x%X' % (start - 0x1E, start, start))
    print('    页  压缩长度  标志  解压长度')
    off = start
    for i, (size, flag) in enumerate(table):
        do = zlib.decompressobj()
        out = do.decompress(d[off:off + size], h['page_size'] + 4096)
        print('    %-3d %8d  %4d  %8d' % (i, size, flag, len(out)))
        off += size
    print('  校验: Σ压缩=%d，数据区=%d，文件尾=%d' % (
        sum(s for s, _ in table), len(d) - start, len(d)))
    return h, table, start, payload


def main():
    if len(sys.argv) < 3:
        print(__doc__)
        return
    cmd = sys.argv[1]
    if cmd == 'info':
        cmd_info(sys.argv[2])

    elif cmd == 'unpack':
        h, table, start, payload = unpack(open(sys.argv[2], 'rb').read())
        open(sys.argv[3], 'wb').write(payload)
        print('EPCK → %d 字节（%d 页）→ %s' % (len(payload), h['n_pages'], sys.argv[3]))

    elif cmd == 'pack':
        payload = open(sys.argv[2], 'rb').read()
        tmpl = open(sys.argv[4], 'rb').read() if len(sys.argv) > 4 else None
        out = pack(payload, tmpl)
        open(sys.argv[3], 'wb').write(out)
        print('打包 %d 字节 → %s（%d 字节）' % (len(payload), sys.argv[3], len(out)))

    elif cmd == 'verify':
        orig = open(sys.argv[2], 'rb').read()
        h, table, start, payload = unpack(orig)
        tmpl = orig
        if len(sys.argv) > 3:
            payload = open(sys.argv[3], 'rb').read()
        rebuilt = repack_like(tmpl, payload)
        ok = rebuilt == orig
        print('重建 %d vs 原 %d：%s' % (
            len(rebuilt), len(orig), '逐字节一致 [OK]' if ok else '有差异'))
        if not ok:
            n = min(len(rebuilt), len(orig))
            diffs = [i for i in range(n) if rebuilt[i] != orig[i]]
            print('  差异 %d 字节，首个 0x%X' % (len(diffs), diffs[0] if diffs else -1))

    elif cmd == 'verify-split':
        # 从「已拆出的 .int 目录」重建 EPCK：目录必须含有内层文件表所描述的全部文件
        orig = open(sys.argv[2], 'rb').read()
        srcdir = sys.argv[3]
        h, table, start, payload = unpack(orig)
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        from unpack_umd import epck_index
        tab, files = epck_index(payload)
        if not files:
            print('原解压体里找不到内层文件表，无法按目录重建')
            return
        chunks = []
        for name, off, size in files:
            p = os.path.join(srcdir, name.replace('\\', os.sep))
            if not os.path.exists(p):
                print('缺文件: %s' % p)
                return
            blob = open(p, 'rb').read()
            chunks.append(blob)
            print('  %-50s %8d -> %8d' % (name, size, len(blob)))
        body = b''.join(chunks)
        gap = payload[sum(size for _, _, size in files):tab]
        new_payload = body + gap + payload[tab:]
        out = pack(new_payload, orig)
        open(sys.argv[4], 'wb').write(out)
        print('重建 %d 字节 → %s' % (len(out), sys.argv[4]))

    else:
        print('未知命令 %r（info / unpack / pack / verify / verify-split）' % cmd)


if __name__ == '__main__':
    main()
