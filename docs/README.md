# 文档索引

| 文档 | 内容 |
| --- | --- |
| [00-work-pipeline.zh-CN.md](00-work-pipeline.zh-CN.md) | 提炼版工作要点：链路、SOP、关键数值、禁忌 |
| [01-umd-containers.md](01-umd-containers.md) | EPCK / UEF / UTX / FFD 字节级格式与工具用法 |
| [02-text-pipeline.md](02-text-pipeline.md) | CSV ⇄ `.int` ⇄ `loc-int.umd` |
| [03-font-pipeline.md](03-font-pipeline.md) | TTF → BMFont → DXT5/UTX → FFD → `UI.umd` |
| [04-pc-runtime-hook.md](04-pc-runtime-hook.md) | ASI + MinHook UTF-8 桥 |
| [05-ps3-localization.md](05-ps3-localization.md) | PS3 版分析、汉化流程与可行性 |
| [06-bugs.zh-CN.md](06-bugs.zh-CN.md) | 缺陷记录：现象 / 根因 / 修复 |
| [07-tools-and-references.md](07-tools-and-references.md) | 第三方工具与开源参考 |

阅读顺序建议：

1. 先读仓库根目录的 `README.md`（英文）或 `README.zh-CN.md`（中文）；
2. 想了解整体流程 → `00-work-pipeline.zh-CN.md`；
3. 想改代码/复用格式 → `01` → `02` / `03`；
4. 想在 PS3 上用 → `05`，同时必读 `06` 的 B28/B29；
5. 遇到崩溃/异常 → 先查 `06-bugs.zh-CN.md` 的索引表。
