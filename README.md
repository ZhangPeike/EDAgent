# HardwareAgent · 需求直出整板（嘉立创EDA AI生态热身赛）

> #嘉立创EDA AI生态热身赛 · AI Agent 赛道

从一句中文硬件构想出发，自动完成需求拆解、器件在线选型、原理图/PCB 生成、ERC/DRC 复验与
制造文件导出；支持在既有工程上做增量改版并保留锁定约束。

## 仓库结构

| 路径 | 内容 |
|---|---|
| `goal.md` | 项目目标与参赛口径 |
| `嘉立创EDA热身赛-项目执行计划-20261209.md` | 执行计划（窄域、目标、案例卡） |
| `docs/superpowers/specs/` | 系统设计文档与各案例设计文档 |
| `examples/555-breathing-led/` | **案例 1 实作**：Ø45mm 555 呼吸灯钥匙扣板（锂电+Type-C 充电），含 `.eprj3` 工程、Gerber、BOM、坐标、STEP、截图 |
| `hardware-knowledge/` | 可信设计知识库（证据分级；电源/FPGA/ARM） |

## 案例 1：555 呼吸灯板

- 输入（一句需求）：「做一块锂电池供电的 555 呼吸灯板，要能 Type-C 充电」
- 产出：26 器件 / 18 网络原理图（ERC 0 error），Ø45mm 圆形 2 层 PCB（0 飞线、几何 DRC 0 error），
  Gerber + BOM（19 个 C 号全部在线核验）+ 坐标 + STEP 已归档
- 详见 [examples/555-breathing-led/README.md](examples/555-breathing-led/README.md)

## 环境要求

- 嘉立创EDA专业版桌面客户端 **≥4.1.70**（CLI 仅在桌面版提供）
- 命令行调用前注意：VSCode 等环境会把 `ELECTRON_RUN_AS_NODE=1` 传给子进程，
  需用 `env -u ELECTRON_RUN_AS_NODE lceda-pro ...` 运行

## 已知 CLI 限制（实测 v4.1.126 headless）

- `importChanges` 在 headless 会话为空操作；PCB 组件需经 Canvas API 创建并逐 pad 赋网
- 制造文件导出前必须先打开并激活 PCB 标签页，否则返回空
- `saveFileToFileSystem` 需 `--ext-uuid eda` 才能通过外部交互权限
- 3D 预览截图为 WebGL 渲染，headless 下不可用（STEP 可正常导出）
