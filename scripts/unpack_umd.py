# -*- coding: utf-8 -*-
"""
LEAD Engine .umd 容器解包 / 文本提取工具（可复用）

支持两种已实测确认的 .umd 容器：
  1) EPCK 容器（例：loc-int.umd，本地化文本）
     布局：[0x00 "EPCK"][0x04 u32 每块解压大小=131072][0x08 u32 解压总大小]
           [0x0C u32 =17][0x10 u32 行数?][0x14 u32 =@0x10-129][0x18 u32 =0]
           [0x1C u8 =0][0x1D u8 分块数][其后每块 4 字节记录: [u16 ?][u8 级别(1-3)?][u8 01]]
           [分块 zlib 流……（起点随分块数变化：3 块→0x2A，5 块→0x31，自动探测）]
     每块 zlib（78 9C/78 DA…）解压后 131072 字节，最后一块可短；
     解压体 = 多个 UTF-16-LE 文本文件拼接 + 尾部文件表：
           文件表记录 = [u8 名称长度(含NUL)][名称][u32 偏移][u32 大小][u32 0]
           （与 UEF 目录同一套字段，只是名称在前、字段在后）
  2) UEF 容器（例：src/System/UI.umd，Flash/Scaleform UI 资源包）
     布局：文件头 + 若干 "UEF\x08" 记录 + 数据区 + 尾部目录；
     目录记录 = [u32 偏移][u32 大小][u32 0][u8 名称长度(含结尾NUL)][名称]
     条目类型：.utx(FlashType 纹理包) / .feu(Flash UI) / .xml(依赖清单) / .ffd(字体描述)
     注意：文本以 UTF-8 与 ASCII 存放；本容器无 UTF-16/GBK 中文（已实测反查验证）

用法：
    python script\\unpack_umd.py info   <file.umd>
    python script\\unpack_umd.py unpack <file.umd> <outdir>   # EPCK→合并解压；UEF→按条目导出
    python script\\unpack_umd.py text   <file.umd> <outdir>   # 提取文本（.txt/.tsv/条目文本清单）
    python script\\unpack_umd.py split  <file.umd> <outdir>   # EPCK→按内层文件表拆成多个 .int（+解码 .txt）

示例（IAA 项目，package\\3DM = 3DM 汉化版，package\\ENG = GOG 英文版）：
    python script\\unpack_umd.py info   package\\ENG\\loc-int.umd
    python script\\unpack_umd.py text   package\\ENG\\loc-int.umd package_out\\ENG
    python script\\unpack_umd.py split  package\\ENG\\loc-int.umd package_out\\ENG
    python script\\unpack_umd.py unpack package\\ENG\\UI.umd     package_out\\ENG
    python script\\unpack_umd.py text   package\\3DM\\UI.umd     package_out\\3DM
"""
import sys
import os
import re
import zlib
import struct

EPCK_MAGIC = b"EPCK"
UEF_MAGIC = b"UEF\x08"
NAME_OK = re.compile(rb"^[\x20-\x7e]{3,200}$")
STR_ASCII = re.compile(rb"[\x20-\x7e\t]{5,}")
XML_NODE = re.compile(r">\s*([^<>()\[\]{}=]{3,200}?)\s*<")
CJK = re.compile(r"[\u4e00-\u9fff]")


def u32(d, o):
    return int.from_bytes(d[o:o + 4], "little")


def detect(data):
    if data[:4] == EPCK_MAGIC:
        return "EPCK"
    if data[:4] == UEF_MAGIC:
        return "UEF"
    if data[:2] == b"\xff\xfe" or data[:3] == b"\xef\xbb\xbf":
        return "TEXT"
    return "UNKNOWN"


# ------------------------- EPCK -------------------------

def epck_find_data_start(data, chunk, lo=0x10, hi=0x200):
    """自动定位首个可用分块 zlib 流的起点（不同版本头部长度不同）"""
    for off in range(lo, min(hi, len(data) - 2)):
        if data[off] != 0x78 or data[off + 1] not in (0x01, 0x5E, 0x9C, 0xDA):
            continue
        do = zlib.decompressobj()
        try:
            out = do.decompress(data[off:], chunk + 4096)
        except Exception:
            continue
        if out:
            return off
    raise ValueError("未找到 zlib 流起点（0x%X..0x%X）" % (lo, hi))


def epck_unpack(data):
    """返回 (每块解压大小, 解压总大小, 块数, 数据起点, 合并后的解压数据)"""
    chunk_out = u32(data, 0x04)
    total_out = u32(data, 0x08)
    start = epck_find_data_start(data, chunk_out)
    nblocks_hint = data[0x1D] if len(data) > 0x1D else 0
    parts = []
    off = start
    while off < len(data):
        do = zlib.decompressobj()
        out = do.decompress(data[off:], chunk_out + 4096)
        if not out:
            raise ValueError("0x%X 处 zlib 流解压失败" % off)
        used = len(data) - off - len(do.unused_data)
        if used <= 0:
            raise ValueError("0x%X 处块长度异常" % off)
        parts.append(out)
        off += used
    raw = b"".join(parts)
    if len(raw) != total_out:
        print("  ! 解压长度 %d != 头部声明 %d" % (len(raw), total_out))
    if nblocks_hint and nblocks_hint != len(parts):
        print("  ! 头部 @0x1D 块数 %d != 实际解压 %d 块" % (nblocks_hint, len(parts)))
    return chunk_out, total_out, len(parts), start, raw


def _epck_blocks(data):
    """返回 [(块起点, 压缩长度, 解压长度)]，供头部逆向/重打包参考"""
    chunk_out = u32(data, 0x04)
    res = []
    off = epck_find_data_start(data, chunk_out)
    while off < len(data):
        do = zlib.decompressobj()
        buf = do.decompress(data[off:], chunk_out + 4096)
        if not buf:
            break
        used = len(data) - off - len(do.unused_data)
        res.append((off, used, len(buf)))
        off += used
    return res


def epck_decode(raw):
    if raw[:2] == b"\xff\xfe":
        return raw[2:].decode("utf-16-le", "replace")
    if raw[:2] == b"\xfe\xff":
        return raw[2:].decode("utf-16-be", "replace")
    return raw.decode("utf-16-le", "replace")


def ini_parse(text):
    """解析 [Section] / Key=Value，; 为注释"""
    rows, cur, sects = [], "(头部)", []
    for line in text.splitlines():
        s = line.strip()
        if not s or s.startswith(";"):
            continue
        if s.startswith("[") and s.endswith("]"):
            cur = s[1:-1].strip()
            if cur not in sects:
                sects.append(cur)
            continue
        if "=" in s:
            k, v = s.split("=", 1)
            rows.append((cur, k.strip(), v.strip()))
    return sects, rows


def epck_index(payload):
    """解析 EPCK 解压体内的内层文件表。
    记录 = [u8 名称长度(含NUL)][名称][u32 偏移][u32 大小][u32 0]
    返回 (表起始偏移, [(name, off, size)])；失败返回 (None, [])。"""
    n = len(payload)
    cands = []
    i = 0
    while i + 6 < n:
        ln = payload[i]
        if 5 <= ln <= 200 and i + 1 + ln + 12 <= n:
            nm = payload[i + 1:i + 1 + ln]
            if (nm[-1:] == b"\x00" and NAME_OK.match(nm[:-1])
                    and (b"\\" in nm or b"/" in nm) and b"." in nm):
                off, size, zero = struct.unpack_from("<III", payload, i + 1 + ln)
                if zero == 0 and 0 < size <= n and off + size <= n:
                    cands.append((i, i + 1 + ln + 12))
        i += 1
    best, cur = [], []
    for s, nxt in cands:
        if cur and s == cur[-1][1]:
            cur.append((s, nxt))
        else:
            if len(cur) > len(best):
                best = cur
            cur = [(s, nxt)]
    if len(cur) > len(best):
        best = cur
    if not best:
        return None, []
    files = []
    for s, _ in best:
        ln = payload[s]
        nm = payload[s + 1:s + 1 + ln].rstrip(b"\x00").decode("ascii", "replace")
        off, size, _z = struct.unpack_from("<III", payload, s + 1 + ln)
        files.append((nm, off, size))
    return best[0][0], files


# ------------------------- UEF -------------------------

def uef_read_record(d, r):
    if r + 13 > len(d):
        return None
    off, size, zero = struct.unpack_from("<III", d, r)
    if zero != 0 or off == 0 or size == 0 or size > len(d) or off + size > len(d) + 1:
        return None
    ln = d[r + 12]
    if ln < 4 or ln > 200 or r + 13 + ln > len(d):
        return None
    nm = d[r + 13:r + 13 + ln]
    if not NAME_OK.match(nm.rstrip(b"\x00")) or nm[-1:] != b"\x00":
        return None
    return r + 13 + ln, off, size, nm.rstrip(b"\x00").decode("ascii", "replace")


def uef_entries(d):
    """用「最长平铺链」定位尾部目录，返回 [(name, off, size)]"""
    starts, p = [], 0
    while True:
        q = d.find(b"\x00\x00\x00\x00", p)
        if q == -1:
            break
        r = q - 8
        if r >= 0 and uef_read_record(d, r):
            starts.append(r)
        p = q + 1
    best, cur = [], []
    for s in starts:
        if cur and s == cur[-1][1]:
            cur.append((s, s + 13 + d[s + 12]))
        else:
            if len(cur) > len(best):
                best = cur
            rec = uef_read_record(d, s)
            cur = [(s, rec[0])] if rec else []
    if len(cur) > len(best):
        best = cur
    out = []
    for s, _next in best:
        rec = uef_read_record(d, s)
        if rec:
            _, off, size, name = rec
            out.append((name, off, size))
    return out


def clean_line(s):
    """过滤二进制噪声：字母占比过低、路径下划线过多的丢掉"""
    s = s.strip("\t ")
    if len(s) < 5:
        return None
    letters = sum(1 for c in s if c.isalpha())
    if letters < max(3, len(s) // 4):
        return None
    if s.count("_") + s.count("/") + s.count("\\") > len(s) // 3:
        return None
    return s


def safe_name(name):
    return re.sub(r"[^\w\.\-]+", "_", name.replace("\\", "/"))


# ------------------------- 命令 -------------------------

def cmd_info(path):
    with open(path, "rb") as f:
        d = f.read()
    kind = detect(d)
    print("文件: %s  大小: %d  容器: %s" % (path, len(d), kind))
    if kind == "EPCK":
        print("  每块解压大小 = %d，头部声明解压总大小 = %d" % (u32(d, 4), u32(d, 8)))
        print("  未知字段 @0x0C=%d @0x10=%d @0x14=%d @0x18=%d（重打包前需验证语义）" % (
            u32(d, 0x0C), u32(d, 0x10), u32(d, 0x14), u32(d, 0x18)))
        chunk, total, nblk, start, raw = epck_unpack(d)
        text = epck_decode(raw)
        sects, rows = ini_parse(text)
        cn = sum(1 for r in rows if CJK.search(r[2]))
        print("  数据起点 0x%02X，分块 %d 块（头部 @0x1D=%d），解压成功 %d 字节；文本 %d 字符；段落 %d；键值 %d；含中文 %d" % (
            start, nblk, d[0x1D], len(raw), len(text), len(sects), len(rows), cn))
        tab_off, files = epck_index(raw)
        if files:
            print("  内层文件表 @0x%X，条目 %d（可用 split 拆成子文件）" % (tab_off, len(files)))
        print("  分块明细（起点/压缩长/解压长）:")
        for off, used, outlen in _epck_blocks(d):
            print("    0x%08X %8d %8d" % (off, used, outlen))
    elif kind == "UEF":
        es = uef_entries(d)
        stat = {}
        for name, off, size in es:
            e = name.rsplit(".", 1)[-1].lower()
            st = stat.setdefault(e, [0, 0])
            st[0] += 1
            st[1] += size
        print("  目录条目: %d，覆盖 %d / %d 字节" % (
            len(es), sum(s for _, _, s in es), len(d)))
        for e, (c, tot) in sorted(stat.items(), key=lambda x: -x[1][1]):
            print("    .%-5s %3d 条 %12d 字节" % (e, c, tot))
        print("  最大 8 条:")
        for name, off, size in sorted(es, key=lambda x: -x[2])[:8]:
            print("    %-52s 0x%08X %10d" % (name, off, size))


def cmd_unpack(path, outdir):
    os.makedirs(outdir, exist_ok=True)
    with open(path, "rb") as f:
        d = f.read()
    kind = detect(d)
    base = os.path.splitext(os.path.basename(path))[0]
    if kind == "EPCK":
        chunk, total, nblk, start, raw = epck_unpack(d)
        p = os.path.join(outdir, base + ".decompressed.bin")
        open(p, "wb").write(raw)
        print("EPCK → 合并解压 %d 字节（%d 块，起点 0x%02X）→ %s" % (len(raw), nblk, start, p))
    elif kind == "UEF":
        es = uef_entries(d)
        ed = os.path.join(outdir, base + "_entries")
        os.makedirs(ed, exist_ok=True)
        lst = os.path.join(outdir, base + "_entries.tsv")
        with open(lst, "w", encoding="utf-8-sig", newline="\n") as f:
            f.write("Name\tOffsetHex\tOffsetDec\tSize\tExt\n")
            for name, off, size in sorted(es):
                f.write("%s\t0x%X\t%d\t%d\t%s\n" % (
                    name, off, off, size, name.rsplit(".", 1)[-1].lower()))
                with open(os.path.join(ed, safe_name(name)), "wb") as fe:
                    fe.write(d[off:off + size])
        print("UEF → %d 条目导出 → %s\n清单 → %s" % (len(es), ed, lst))
    else:
        print("未知容器类型，未处理")


def cmd_text(path, outdir):
    os.makedirs(outdir, exist_ok=True)
    with open(path, "rb") as f:
        d = f.read()
    kind = detect(d)
    base = os.path.splitext(os.path.basename(path))[0]
    if kind == "EPCK":
        raw = epck_unpack(d)[4]
        text = epck_decode(raw)
        p_txt = os.path.join(outdir, base + ".txt")
        open(p_txt, "w", encoding="utf-8").write(text)
        sects, rows = ini_parse(text)
        p_tsv = os.path.join(outdir, base + ".键值表.tsv")
        p_no = os.path.join(outdir, base + ".未翻译清单.tsv")
        with open(p_tsv, "w", encoding="utf-8-sig", newline="\n") as f, \
                open(p_no, "w", encoding="utf-8-sig", newline="\n") as g:
            f.write("Section\tKey\tValue\n")
            g.write("Section\tKey\tValue\n")
            for sec, k, v in rows:
                v1 = v.replace("\t", " ")
                f.write("%s\t%s\t%s\n" % (sec, k, v1))
                if v and not CJK.search(v):
                    g.write("%s\t%s\t%s\n" % (sec, k, v1))
        cn = sum(1 for r in rows if CJK.search(r[2]))
        print("EPCK 文本：%d 字符，段落 %d，键值 %d，含中文 %d (%.1f%%)" % (
            len(text), len(sects), len(rows), cn, 100.0 * cn / max(1, len(rows))))
        print("  → %s\n  → %s\n  → %s" % (p_txt, p_tsv, p_no))
    elif kind == "UEF":
        es = uef_entries(d)
        od = os.path.join(outdir, base + "_文本")
        os.makedirs(od, exist_ok=True)
        uniq, per = {}, {}
        for name, off, size in sorted(es):
            if not name.lower().endswith((".feu", ".xml", ".ffd", ".dep")):
                continue
            blob = d[off:off + size]
            text = blob.decode("latin-1", "ignore")
            lines = []
            for m in XML_NODE.finditer(text):
                s = clean_line(m.group(1))
                if s:
                    lines.append(s)
            for m in STR_ASCII.finditer(blob):
                s = clean_line(m.group().decode("ascii", "replace"))
                if s:
                    lines.append(s)
            lines = list(dict.fromkeys(lines))
            per[name] = lines
            for s in lines:
                uniq[s] = uniq.get(s, 0) + 1
            open(os.path.join(od, safe_name(name) + ".txt"), "w", encoding="utf-8").write(
                "# %s  0x%X  %d 字节  %d 行\n\n%s\n" % (name, off, size, len(lines),
                                                       "\n".join(lines)))
        p = os.path.join(outdir, base + "_文本汇总.txt")
        with open(p, "w", encoding="utf-8") as f:
            f.write("条目 %d，文本行去重 %d\n\n次数\t文本\n" % (len(per), len(uniq)))
            for s, c in sorted(uniq.items(), key=lambda kv: (-kv[1], kv[0])):
                f.write("%d\t%s\n" % (c, s.replace("\t", " ")))
        n_cn = sum(1 for s in uniq if CJK.search(s))
        print("UEF 文本：条目 %d，去重文本行 %d，其中含中文 %d" % (len(per), len(uniq), n_cn))
        print("  → %s\n  → %s" % (od, p))
    else:
        print("未知容器类型，未处理")


def cmd_split(path, outdir):
    """EPCK：按解压体内的内层文件表，把合并文本拆回多个子文件（如 Localization\\*.int）"""
    with open(path, "rb") as f:
        d = f.read()
    kind = detect(d)
    base = os.path.splitext(os.path.basename(path))[0]
    if kind != "EPCK":
        print("split 仅支持 EPCK 容器（本文件为 %s）" % kind)
        return
    _, _, _, _, raw = epck_unpack(d)
    tab_off, files = epck_index(raw)
    if not files:
        print("未找到内层文件表，只有合并文本")
        return
    print("内层文件表 @0x%X（文本区 0x0..0x%X，共 %d 字节）：条目 %d" % (
        tab_off, tab_off, tab_off, len(files)))
    od = os.path.join(outdir, base + "_split")
    os.makedirs(od, exist_ok=True)
    lst = os.path.join(outdir, base + "_内层文件表.tsv")
    covered = 0
    tot_keys = 0
    tot_cn = 0
    with open(lst, "w", encoding="utf-8-sig", newline="\n") as f:
        f.write("Name\tOffsetHex\tSize\tChars\tSections\tKeys\tKeysWithCJK\n")
        for name, off, size in sorted(files):
            blob = raw[off:off + size]
            covered += size
            rel = name.replace("\\", os.sep).replace("/", os.sep)
            fp = os.path.join(od, rel)
            os.makedirs(os.path.dirname(fp), exist_ok=True)
            open(fp, "wb").write(blob)
            text = epck_decode(blob)
            sects, rows = ini_parse(text)
            cn = sum(1 for r in rows if CJK.search(r[2]))
            tot_keys += len(rows)
            tot_cn += cn
            open(fp + ".txt", "w", encoding="utf-8").write(text)
            f.write("%s\t0x%X\t%d\t%d\t%d\t%d\t%d\n" % (
                name, off, size, len(text), len(sects), len(rows), cn))
            print("  %-46s 0x%08X %8d  段落 %3d 键 %5d 中文 %5d" % (
                name, off, size, len(sects), len(rows), cn))
    print("合计：条目 %d，覆盖 %d / %d 字节（%.1f%%）；键 %d，含中文 %d" % (
        len(files), covered, tab_off, 100.0 * covered / max(1, tab_off),
        tot_keys, tot_cn))
    print("  → 子文件 %s\n  → 表清单 %s" % (od, lst))


def main():
    if len(sys.argv) < 3:
        print(__doc__)
        return
    cmd, path = sys.argv[1], sys.argv[2]
    outdir = sys.argv[3] if len(sys.argv) > 3 else "temp\\umd_out"
    if cmd == "info":
        cmd_info(path)
    elif cmd == "unpack":
        cmd_unpack(path, outdir)
    elif cmd == "text":
        cmd_text(path, outdir)
    elif cmd == "split":
        cmd_split(path, outdir)
    else:
        print("未知命令 %r，支持 info / unpack / text / split" % cmd)


if __name__ == "__main__":
    main()
