# 01 · UMD 容器格式（EPCK / UEF / UTX / FFD）

> 本文所有数值均来自对实际文件的解析与逐字节重建验证。
> 工具：`scripts/unpack_umd.py`、`pack_epck.py`、`pack_uef.py`、`pack_utx.py`。

LEAD Engine 的 `.umd` 不是单一格式，而是若干种容器的统一扩展名：

| 扩展名 / 文件 | 容器 | 内容 |
| --- | --- | --- |
| `loc-int.umd` / `loc-*.umd` | **EPCK** | UTF-16-LE 的 `.int` 文本文件 |
| `UI.umd` | **UEF** | Scaleform/Flash 资源（`.feu` / `.xml` / `.utx` / `.ffd`） |
| `menu.umd` / `M0x_*.umd` | EPCK 变体（页表被压缩） | 关卡/菜单资源 |

---

## 1. EPCK（本地化文本）

### 1.1 头部

| 偏移 | 类型 | 字段 | 说明 |
| ---: | --- | --- | --- |
| `0x00` | char[4] | magic | `"EPCK"` |
| `0x04` | u32 | BufferSize | 每页解压大小，固定 `131072` |
| `0x08` | u32 | FileSize | 解压体总大小 |
| `0x0C` | u32 | SizeTableStart | 页表描述起点 |
| `0x10` | **u8** | Flags | `0x81` = `0x80`(有页表描述块) \| `0x01`(ZLIB) |
| `0x11` | u32 | DataSkip | 整张页表字节数 |
| `0x15` | u32 | TableSizeUncompr | 页表解压后大小 |
| `0x19` | u32 | TableSizeCompr | 页表压缩后大小（`0` = 原样存放） |
| `0x1D` | — | 页数 | 页表第一个变长整数，恰好占 1 字节 |

> ⚠ **最常见的解析错误**：把 `0x10` 当成 u32。它其实是 1 字节 `Flags`，
> 后面紧跟 `DataSkip`。用 u32 读会把多个字段串在一起，数值偶尔对得上但语义全错。

### 1.2 页表（FCompactIndex 变长整数）

单字节：`bit7`=符号，`bit6`=续位(0)，`bit5..0`=值。
多字节：首字节 `bit6`=1、`bit5..0`=低 6 位；后续字节 `bit7`=续位、`bit6..0`=高 7 位。

```
页表 = [n] [ (该页压缩字节数, 压缩标志) ] × n
```

- 数据起点 = 解完 n 组后的游标，**不能按 `0x1E + 4n` 计算**。
- 本作压缩标志恒为 `1`（zlib）。
- 数据区 = n 段 zlib 流首尾相接；每段解压 `131072`，末页取剩余。

### 1.3 解压体

```
[UTF-16-LE 文本正文，n 个 .int 首尾相接]   ← 长度由尾部 +4 处的 u32 给出
[1 字节 0x22 分隔符]
[内层文件表 n 条：
    [u8 名长(含 NUL)][名][u32 偏移][u32 大小][u32 0] ]
[20 字节尾：
    [4B magic a3c5e39f][u32 正文长][u32 解压体总长][u32 1][u32 0][u32 标识] ]
```

- 尾部标识**不被校验**（改成任意值仍可解包）。
- 改文本必须重算内层文件表的偏移，**禁止**按字节替换。

### 1.4 打包正确性判据

- `zlib.compress(page, 6)` **逐字节复现**原文件的每一页。
- 「原头 + 正确页表 + 重压数据」重建后，三份实测文件 **100% 逐字节相同**。

```bash
python scripts/rebuild_loc.py roundtrip path/to/loc-int.umd   # 必须逐字节还原
python scripts/rebuild_loc.py dump path/to/loc-int.umd work
# 修改 work/Localization/**.int（保持 UTF-16-LE）
python scripts/rebuild_loc.py build work out.umd path/to/loc-int.umd
```

---

## 2. UEF（UI 资源包）

### 2.1 布局

```
0x0000 .. 0x9844   文件头（38,980 B，"UEF\x08" + 索引/名称表）  → 原样保留
0x9844 .. data_end 数据区：条目按 offset 依次排布
data_end .. dir     未登记字节（某些版本含一个内嵌 UE 包）
dir .. chain_end    尾部目录，每条：
                      [u32 偏移][u32 大小][u32 0][u8 名长(含NUL)][名+NUL]
chain_end .. EOF    全局尾：
                      [u32 数据区末尾][u32 内嵌包长][u32 0]
                      [4B magic a3c5e39f][u32 f1][u32 总长][u32 1][4B 标识]
```

### 2.2 要点

- **目录在文件尾部**，靠「最长平铺链」定位。
  记录长度 = `13 + 名称长度`（易错：会少算 1 字节）。
- 条目 offset 是**文件绝对偏移**。改任一条目大小，其后所有 offset、目录、尾部都要重算。
  `pack_uef.py build` 已自动处理。
- 条目类型：`.utx`（纹理包）、`.feu`（Flash UI）、`.xml` / `.dep.xml`（依赖清单）、
  `.ffd`（字体描述）。

### 2.3 黄金测试

把 3DM 汉化版的 4 个字体条目替换进 GOG 英文版容器，
输出应与官方 3DM `UI.umd` **SHA256 完全一致**。
这证明容器层重建是正确的。

```bash
python scripts/pack_uef.py roundtrip path/to/UI.umd
python scripts/pack_uef.py extract   path/to/UI.umd work_ui
python scripts/pack_uef.py build     work_ui out_UI.umd path/to/UI.umd
```

---

## 3. UTX（魔改 UE 纹理包）

`FLT-MenuSP-Default.utx` 存放三张字体图集。格式是 UE3 包的精简变体，
包含名称表、导入表、导出表和 58 字节的对象间隙。

**图集尺寸变化时必须同步 8 个字段**：

纹理对象内 6 个：

| 偏移 | 公式 | 含义 |
| --- | --- | --- |
| `+12` | `0x40000 + W*H/65536` | 负载长度编码 |
| `+88` | `(W << 16) \| 0x4017` | 宽 + 标志 |
| `+90` | `W` | 宽 |
| `+108` | `(H << 16) \| 0x4017` | 高 + 标志 |
| `+110` | `H` | 高 |
| `+168` | `W * H` | **引擎读 bulk 的字节数** |

58 字节属性对象内 2 个：

```
+5  : u8  序号 seq (1/2/3)
+28 : u16 固定 0x0022
+30 : u16 = W / 256
+37 : u16 固定 0x0022
+39 : u16 = H / 256
```

⚠ `seq = 2` 的对象藏在两个导出对象之间的间隙里，按导出表遍历会**漏掉**它。

### 3.1 `pack_utx.py` 的三个实现要点

1. `seg_start` 必须取 `imp_off`，不能取 `min(exp_off, imp_off)`。
2. 按**绝对偏移**拼接，保留间隙（否则整个导出表错位）。
3. `export_fields` 的末条边界：读到文件尾，再用 `vals[-2]/vals[-1]` 取 size/off。

**自检**：`repack(b, {})` 空变换必须逐字节还原原文件。

```bash
python scripts/pack_utx.py info path/to/FLT-MenuSP-Default.utx
python scripts/pack_utx.py repack in.utx out.utx --set chain=chain.dxt5 ...
```

---

## 4. FFD（字体描述符）

结构（解析见 `analyze_font.py`）：

```
header
table1 ... table3
table4 : count × [u8 unk][u8 xadvanceScale]
glyphs : 每字形 [codepoint][UV 框][像素框 w/h/x/y ...]
```

- `table4.unk` 语义**未解**，但实测**不能为 0**；必须从可用描述符按码点回填。
- `advance = table4.scale` 的**原值**，不除以 2。
- 纵向度量只有每字形的 `yoff` / `h`，没有独立字段。
  `yoff` = 字形框顶部到墨迹顶部的距离，基线位置 = `yoff + h`。

---

## 5. 其它容器变体

`unpack_epck_ctable.py` 处理「页表本身被 zlib 压缩」的 EPCK 变体
（`TableSizeCompr != 0`），用于 `menu.umd` / 关卡包。
