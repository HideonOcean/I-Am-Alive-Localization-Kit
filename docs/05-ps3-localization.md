# 05 · PS3 版本地化：结构分析与可行性

> 对象：*I Am Alive* PS3 欧洲试玩版，编号 `NPEB00476`
> 对比基准：PC GOG 英文版；参考样本：哈萨克语（KAZ）PS3 补丁
> 结论日期：2026-12

---

## 1. 结论先行

| 问题 | 结论 |
| --- | --- |
| 能否汉化？ | **能**。容器与 PC 同构，文本与字库都可替换。 |
| 需要改 EBOOT？ | **不需要**。补丁只替换两个数据文件。 |
| 需要重签？ | **不需要**。`make_fself` 只用于「脱离授权分发」，本项目不做。 |
| 主要风险？ | 字库需扩容图集，**PS3 实机未验证**（PC 已验证）。 |
| 能否做成 pkg 补丁？ | 可以，但需要 PKG 打包工具链；本地无 gcc 与密钥，未实跑。 |

---

## 2. 包结构

```
<pkg>.DEC.EXT/
├── C00/                         PSN 元数据
├── TROPDIR/NPWR02038_00/        奖杯
└── USRDIR/Default/
    ├── loc-int.umd              84,178 B   EPCK，31 个 .int
    ├── loc-deu/esp/fra/ita.umd  其它语言
    ├── dynamic.umd              120,925 B
    └── UI.umd                   26,375,392 B  UEF，115 条目
```

EBOOT 是 `SCE\0` 加密 SELF，但**汉化不需要碰它**。

---

## 3. PS3 与 PC 的差异

### 3.1 文本

| 项 | PS3 欧版 | PC GOG |
| --- | ---: | ---: |
| `.int` 文件数 | 31 | 34 |
| 键数 | 3,461 | 3,977 |
| 缺失文件 | Achievements / Controls / SystemValidation | — |
| 缺失键 | 516 条，全部 `__PC__` 前缀 | — |
| 共用键值差异 | 20 条 | — |

20 条差异集中在 Credits（15）、Menus（4）、S01 对白（1），已整理为校订清单。
其中 `NAMES_37` 说明 PC 的 Credits 比 PS3 试玩版更新。

> 参考：KAZ PS3 补丁用的是**完整 3,977 键**（34 文件）。
> 所以「欧版试玩只有 3,461 键」只是该版本被裁剪，不是引擎限制。

### 3.2 字库

| 项 | PS3 | PC |
| --- | ---: | ---: |
| 码点/face | 178 | 178 |
| `Ford's_Folly_Latin.ffd` | 6,345 B | 6,345 B（仅 2 字节不同） |
| `UbiGame_Text_TMP3_Latin.ffd` | 6,375 B | 逐字节相同 |
| `Chainprinter_Latin.ffd` | **7,515 B XML 依赖清单** | 187 B 占位 |
| 图集尺寸 | 256×512 / 512×1024 / 256×256 | 同 |

**`Chainprinter_Latin.ffd` 不是描述符**，而是 `<Dependencies>` XML 清单，
列出各关卡的贴图路径。它不是字形数据，实际字体加载走
`Ford's_Folly` / `TMP3` / `Fonts.utx`。

**适配原则**：换字库时保留该 XML **逐字节不变**。

### 3.3 UI 条目

PS3 115 条，PC 117 条，少的 2 个是 `Mouse.dep.xml` / `Mouse.feu`（PS3 用手柄）。

---

## 4. 汉化流程（与 PC 同一套工具）

```bash
# 1. 解包
python scripts/rebuild_loc.py dump <PS3>/loc-int.umd work_ps3

# 2. 回填 GOG 译文（按裸键 + 出现次序，跳过 Credits）
python scripts/apply_gog_to_ps3.py --intdir work_ps3 --csvgog <CHS CSV>

# 3. 重打包
python scripts/rebuild_loc.py build work_ps3 loc-int.umd <PS3 原版 loc-int.umd>

# 4. 字库：以 PS3 UI.umd 为底座，只换 4 个条目为 PC v7.6
#    （Chainprinter XML 原样保留）
python scripts/pack_uef.py build work_ui UI_PS3_CHS.umd <PS3 原版 UI.umd>
```

本项目的实测结果：

| 产物 | 大小 | SHA256 |
| --- | ---: | --- |
| `loc-int.umd` | 75,545 | `e56a8f56…` |
| `UI_PS3_CHS.umd` | 37,329,772 | `643d0630…` |

- 回填 30 个文件 / 2,955 行，含中文 2,952 / 3,461（85.3%）；
- Credits 整文件跳过；
- 字符集 1,432 ∪ 英文 = 1,440，PC v7.6 字库 1,543 **零缺字**。

---

## 5. 安装方式

### 5.1 文件替换（已验证路径）

把两个 `.umd` 放入 `USRDIR/Default/` 覆盖同名文件即可。
原版文件先备份。EBOOT 不动。

**还原**：放回原版 `loc-int.umd` / `UI.umd`。

### 5.2 做成 pkg 补丁（未实跑）

理论上可以把两个文件打进一个覆盖式 PKG：

1. 解包原 pkg 得到文件树；
2. 替换 `USRDIR/Default/{loc-int,UI}.umd`；
3. 生成 `PARAM.SFO`（content_id 与原包一致）；
4. `makeps3iso -p0` 打包，或用 PKG 工具重封。

**限制**：本机无 gcc / makeps3iso / make_fself / NPDRM 密钥，**未实跑**。
此外零售 PKG 的签名无法伪造，覆盖式补丁只能在 CFW/HEN 环境安装。

---

## 6. PKG → ISO 工具链

| 步骤 | 工具 | 可脚本化 |
| --- | --- | --- |
| PKG 解包 | PS-Multi-Tools（GUI） | ❌ 纯 GUI |
| rap → rif | `rap2rif`（flatz） | ✅ CLI |
| EBOOT 重签 | `make_fself` | ✅ CLI |
| 文件夹 → ISO | `makeps3iso`（bucanero） | ✅ CLI |
| ISO 解密 | `ps3dec` | ✅ CLI |

PS-Multi-Tools 虽然有 PKG/ISO 功能，但入口是 Avalonia 桌面 GUI，
只接受单文件参数，**不能无人值守**。可脚本化的是下面三个底层工具。

### 6.1 汉化不需要走这条链路

`make_fself` 改写的是**执行身份签名**，不影响游戏读数据文件。
我们的补丁只换 `USRDIR/Default/*.umd`，EBOOT 保持原样即可。

需要重签的唯一场景是「做成免授权可分发 ISO」——会牺牲授权兼容、
可能引发存档不识别、正版机拒绝，本项目不做。

---

## 7. 字库风险与可选方案

| 方案 | 图集 | 码点 | 风险 |
| --- | --- | --- | --- |
| PS3 原版 | 256×512 / 512×1024 / 256×256 | 178 | 最低 |
| 哈萨克语补丁 | **不改尺寸** | 243（+82 西里尔） | 低（实机可用） |
| 本项目 v7.6 复用 | 4096×2048 / 2048×1024 / 1024×1024 | 1,543 | ⚠ 未验证 |

**关键参照**：KAZ 证明了「图集尺寸不变、只加码点」是可行的。
但 1,543 个汉字塞不进 256×512 / 512×1024 / 256×256，扩容不可避免。
PC 上 4096×2048 已验证可用，PS3 引擎上限未知。

若 PS3 实机拒绝扩容：
- 优先尝试只扩 tmp3（1024×1024），保持 chain/ford 原尺寸；
- 仍失败则必须削减字符集（按使用频率取舍），或在 PC 侧做字体 hook 的等价方案。

---

## 8. 其它注意事项

- PS3 的 `.int` 可能使用 **LF 行尾**（KAZ 版就是），解析前必须先归一化，
  否则整文件会被读成一个键。
- KAZ 的 `UI.umd` 尾部目录布局与 ENG/3DM 不同，
  `pack_uef.parse()` 的固定尾长回推会失败，需用「最长平铺链」检测
  （`unpack_umd.uef_entries()`）。
- `dynamic.umd` 可能是动态音频资源，与文本汉化无关。

---

## 9. 结论

PS3 版本的本地化在**技术上是可行的**，且与 PC 共用绝大部分工具：

- 容器格式同构 → 解包/重打包工具直接复用；
- 文本按键回填 → 已有 85% 译文可直接迁移；
- 字库可直接复用 PC 成品 → 零缺字；
- 不触碰 EBOOT → 安装与还原都很简单。

唯一未决项是**扩容图集在 PS3 实机上的兼容性**。
在实机验证前，建议先做「只改文本、不改字库」的英文文本替换测试，
以分离「容器/文本」与「字库」两类风险。
