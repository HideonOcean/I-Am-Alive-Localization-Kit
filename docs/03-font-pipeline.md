# 03 · 字库链路：TTF → BMFont → DXT5/UTX → FFD → UI.umd

> 总控脚本：`scripts/rebuild_fonts.py`。参数固化在脚本里，不要临时改。
> 本文解释每一步「为什么这么做」以及踩过的坑。

---

## 1. 数据流

```
译文 CSV 的「译文」列
        │ scan_charset / rebuild_fonts 统计（并回英文原版 178 码点）
        ▼
码点集 (charset_chs.txt)
        │ 思源黑体 SourceHanSansSC-VF.ttf
        │ ① snowb-bmf CLI  ：TTF → .fnt + PNG 图集
        │ ② bmf-generate   ：按三档字号生成度量
        │ ③ dxt5_encode.py ：PNG → DXT5（只编码 alpha，RGB 恒白）
        │ ④ pack_utx.py    ：写入 FLT-MenuSP-Default.utx（8 字段联动）
        │ ⑤ FFDConverter   ：.fnt → .ffd 描述符
        │ ⑥ 回填 table4.unk
        ▼
pack_uef.py build → UI.umd（只替换 4 个条目）
```

---

## 2. UI.umd 里只有 4 个条目会变

| 条目 | 作用 |
| --- | --- |
| `Ford's_Folly_Latin.ffd` | 等宽/标题字体描述符 |
| `UbiGame_Text_TMP3_Latin.ffd` | 正文字体描述符 |
| `FLT-MenuSP-Fonts.utx` | 描述符配套纹理包 |
| `FLT-MenuSP-Default.utx` | 三张图集本体 |

其余条目（`.feu` / `.xml` / 其它 `.utx`）逐字节不动。
**推论**：任何「布局/图标位置」问题都不可能来自 `.feu`/`.xml`，只能来自字体度量。

---

## 3. 三档图集

| face | 描述符 | 英文原版 | 汉化版 |
| --- | --- | ---: | ---: |
| Chainprinter | `Ford's_Folly_Latin.ffd` | 512×1024 | 4096×2048 |
| Ford's Folly | `UbiGame_Text_TMP3_Latin.ffd` | 256×512 | 2048×1024 |
| UbiGame TMP3 | `FLT-MenuSP-Fonts.utx` | 256×256 | 1024×1024 |

> 表中的对应关系来自实际图集反解（DXT5 为 1 B/px），不是名字直觉。

**容量**：1024×1024 的 tmp3 实测上限 **1,611** 字符（二分法）。
当前字符集 **1,543**，余量 68。

**扩容不可行**：把 tmp3 扩到 2048×1024 的两类实验（v7.3、P5）分别 GPF 与挂死，
且 P5 已排除构建错误（元数据 18/18、像素长度全部正确）。
→ 只能削减字符集，不能扩图集。

---

## 4. 必须守住的字体规则

| # | 规则 | 违反后果 |
| --- | --- | --- |
| 1 | `table4.unk` 不能为 0 | 启动闪退 |
| 2 | `advance = table4.scale` 原值，不除以 2 | 字距整体偏大 |
| 3 | 汉字 xadvance 全角统一 | 中文排版忽宽忽窄 |
| 4 | 图集 RGB 恒 255，字形只放 alpha | 文字黑底 |
| 5 | 空格字形不能 `w/h = 0` | 排版异常 |
| 6 | 禁止用 texconv 编码 DXT5 | alpha 被压坏，字形丢失 |
| 7 | 换图集尺寸必须改 8 个字段 | GPF / 越界 |
| 8 | 模板回填 unk 时不要覆盖英文原版码点 | 闪退 |

### 4.1 `unk` 回填

`table4` = `count × [u8 unk][u8 xadvanceScale]`。`unk` 恒为 4 的倍数，
同一 face 内高度统一，但公式未解。做法：

- 模板 = 上一版**实机可用**的描述符；
- 新码点用该 face 的众数填充（Chainprinter 204 / Ford 172 / TMP3 109）；
- 模板中已有的英文原版 178 个码点保持原值。

### 4.2 `yoff` 的语义

`yoff` = 字形框顶部到墨迹顶部的距离，**不是基线偏移**。
基线位置 = `yoff + h`。例如 `|` 的 `yoff` 比 `.` 小，但它更高。

### 4.3 为什么自己写 DXT5 编码器

`texconv -f BC3_UNORM` 会把 alpha 段几乎全部压成 255；
而字体信息全在 alpha 通道。`dxt5_encode.py` 只编码 alpha，颜色段恒定纯白，
不依赖外部工具。

---

## 5. 运行

```bash
python scripts/rebuild_fonts.py
```

脚本内建强制校验，失败即中止：

- 字符集非空，且包含英文原版码点；
- 三档图集容量足够；
- `pack_utx.repack` 空变换逐字节还原；
- 输出 `UI.umd` 的条目数与非字体条目逐字节一致。

---

## 6. 已知不可修

「图标与文字不齐」：布局与原版逐字节相同，度量已调到 ±1，
剩余差异来自**字形设计**（原版字母高度 23~35 有分布，思源黑体几乎同高）。
调字号会让所有字母一起缩放，无法复现该分布。3DM 当年的汉化版也有同样问题。
