# -*- coding: utf-8 -*-
"""
不依赖 texconv 的 DXT5/BC3 编码器 —— 只编码 alpha 段，颜色段恒定纯白。

为什么自己写
------------
实测 texconv 从「RGB 全白 + alpha 承载字形」的 RGBA PNG 转 BC3 时，
**alpha 段被压成了全 255**（`alpha0==0` 的块占比 0.0%），导致游戏里字形全白看不见。

同一张图转 **未压缩 R8G8B8A8** 时 alpha 完全正常（0 占 69.8%），
说明 texconv 读 PNG 没问题，问题出在它的 BC3 压缩路径。

而 3DM 的图集 alpha0 分布是「0 为主（透明）、255 次之（不透明）」，
我们只需保证 **全透明块 encode 成 alpha0=alpha1=0**、
**不透明块 encode 成 alpha0=alpha1=255**，中间值用 8 级插值。

DXT5 块结构（16 字节）：
    [0] alpha0  [1] alpha1  [2:8] 48-bit 3bit alpha 索引
    [8:10] c0   [10:12] c1  [12:16] 32-bit 2bit 颜色索引
颜色段：c0 = c1 = 0xFFFF（纯白），索引全 0 → 整块纯白。
"""
import sys


def encode_alpha_block(vals):
    """16 个 0..255 的 alpha 值 → 8 字节 alpha 段。

    若全 0 → alpha0=alpha1=0（全透明块，与 3DM 一致）。
    若全 255 → alpha0=alpha1=255（全不透明块）。
    否则用 8 值调色板（alpha0 > alpha1 的 8 值模式）。
    """
    lo = min(vals)
    hi = max(vals)
    if hi == 0:
        return bytes([0, 0, 0, 0, 0, 0, 0, 0])
    if lo == 255:
        return bytes([255, 255, 0, 0, 0, 0, 0, 0])
    a0, a1 = hi, lo
    if a0 == a1:
        # 全同值：用最接近的量化
        return bytes([a0, a1, 0, 0, 0, 0, 0, 0])
    pal = [a0, a1] + [((6 - i) * a0 + (1 + i) * a1) // 7 for i in range(6)]
    idx = 0
    for k, v in enumerate(vals):
        best = min(range(8), key=lambda j: abs(pal[j] - v))
        idx |= best << (3 * k)
    return bytes([a0, a1, idx & 0xFF, (idx >> 8) & 0xFF, (idx >> 16) & 0xFF,
                  (idx >> 24) & 0xFF, (idx >> 32) & 0xFF, (idx >> 40) & 0xFF])


def encode_dxt5_alpha_only(alpha, W, H):
    """alpha = W*H 的灰度字节串 → DXT5 像素段（颜色段全白）。"""
    out = bytearray()
    bw = W // 4
    for by in range(H // 4):
        for bx in range(bw):
            vals = []
            for j in range(16):
                x = bx * 4 + j % 4
                y = by * 4 + j // 4
                vals.append(alpha[y * W + x])
            out += encode_alpha_block(vals)
            out += b'\xff\xff\xff\xff'          # c0=c1=0xFFFF
            out += b'\x00\x00\x00\x00'          # 颜色索引全 0 → 纯白
    return bytes(out)


def main():
    from PIL import Image
    if len(sys.argv) < 4:
        print(__doc__)
        return
    src, dst = sys.argv[1], sys.argv[2]
    im = Image.open(src).convert('RGBA')
    W, H = im.size
    a = im.split()[3].tobytes()
    pix = encode_dxt5_alpha_only(a, W, H)
    with open(dst, 'wb') as f:
        f.write(pix)
    print('%s -> %s  %dx%d  %d 字节' % (src, dst, W, H, len(pix)))


if __name__ == '__main__':
    main()
