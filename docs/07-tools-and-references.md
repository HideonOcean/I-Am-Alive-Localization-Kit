# 07 · 第三方工具与开源参考

> 本仓库只包含自研脚本与源码；下列工具需自行获取，不随仓库分发。

---

## 1. 必需工具

| 工具 | 用途 | 备注 |
| --- | --- | --- |
| **Python 3.9+** | 运行 `scripts/` | 多数脚本仅用标准库 |
| [`py7zr`](https://pypi.org/project/py7zr/) | 读取 `.7z` 补丁包 | `pip install py7zr` |
| **snowb-bmf** | TTF → BMFont（`.fnt` + PNG） | Node.js CLI，见其仓库 |
| **FFDConverter** | `.fnt` ⇄ `.ffd` | Windows GUI/CLI，`--fnt2ffd` / `--ffd2fnt` |
| **DirectXTex `texconv`** | 检查 DDS | ⚠ **禁止**用于编码字体图集（会压坏 alpha） |
| **MSVC** | 编译 ASI 插件 | `src/asi/build.bat` |
| **MinHook** | inline hook 库 | 链接进 ASI 插件 |
| **Ultimate ASI Loader** | `dinput8.dll` 代理注入 | 随补丁分发 |

## 2. 逆向与观测

| 工具 | 用途 |
| --- | --- |
| **Process Monitor** | 查看游戏实际读取/探测了哪些文件 |
| **x64dbg** | 动态调试（headless 模式可脚本化） |
| **diaphora** | 两个 exe 的函数级比对 |
| **unumd**（Gildor UmdExtract） | 只解包，不能打包；必须加 `-unpack -noxor` |
| **`.UMD Unpack`** | 解包最准，不能打包 |
| **UModel** | LEAD 读取器源码可参考，二进制解不了这两个容器 |

## 3. PS3 工具链

| 工具 | 用途 | 接口 |
| --- | --- | --- |
| [PS-Multi-Tools](https://github.com/SvenGDK/PS-Multi-Tools) | PKG 信息/解包、PARAM.SFO、ISO | **纯 GUI**，不可脚本化 |
| [flatz-rif-rap-converters](https://github.com/windsurfer1122/flatz-rif-rap-converters) | `rap2rif` / `rap2rifkey` | C CLI |
| [Make_FSELF_GUI](https://github.com/cfwprpht/Make_FSELF_GUI) | EBOOT 重签 | GUI，底层调 `make_fself.exe` CLI |
| [ps3iso-utils](https://github.com/bucanero/ps3iso-utils) | `makeps3iso` | C CLI |
| `ps3dec` | ISO 解密 | CLI |

> 汉化补丁**不需要**这些工具；它们只用于制作 ISO 或免授权分发。

## 4. 开源参考实现

| 项目 | 参考价值 |
| --- | --- |
| [`gmutinel/misc-cpp`](https://github.com/gmutinel/misc-cpp) | Vash UMD 解包器；EPCK 字段布局的权威来源 |
| [`jonzlin95/UModel`](https://github.com/jonzlin95/UModel) | LEAD 读取器（`UnUbisoft.cpp`）；`Flags` 字段佐证 |
| [QuickBMS](https://aluigi.altervista.org/quickbms.htm) | 通用解包脚本框架（本作未采用） |
| [XeNTaX 社区](https://xentax.com/) | 格式讨论与线索 |

## 5. 已验证的格式结论来源

- EPCK 头部字段：第三方源码 `UnUbisoft.cpp` + 逐字节重建验证；
- UEF 尾部目录：本地实现 + 官方 3DM `UI.umd` 的逐字节复现；
- UTX 尺寸字段：ENG 与 3DM 六张纹理 24/24 交叉验证；
- FFD `table4.unk`：从实机可用样本统计分布，未解公式；
- 编码问题：运行时 hook 日志 + 原始字节比对。

> 所有「未实测」的结论在文档中都已明确标注。
