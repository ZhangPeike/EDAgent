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

## 离线确定性核心（Slice 2A）

```bash
pip install -e .
hwagent new "设计一个5V USB供电的555 LED呼吸灯，成本不超过10元，板子不大于30x20mm" -o projects/blink1 --no-llm
hwagent revise projects/blink1 "LED换成RGB三色，并增加停止/启动按键"
hwagent verify projects/blink1
hwagent parts --lcsc C2977777
hwagent status projects/blink1
hwagent restore projects/blink1 --to projects/blink1/checkpoints/<快照目录>
```

快照由 `new`（`initial`）、`revise`（`revise`）和 verify 修复（`verify-repair-*`）创建。

产出：`requirements.yaml` / `board.yaml` / `constraints.yaml` / `netlist.json` /
`parts_cache.json` / `verify.json` / `report.html`。

**本切片边界（如实声明）**：

- 已实现：需求解析（确定性降级 + 可选 LLM 提案）、器件目录与选型、板级语义模型、
  网表与一致性检查、约束台账与锁定、checkpoint/原子写入/回滚、接口规则复验、HTML 评审包、
  案例②增量改版。
- **未实现**：`.eprj3` 工程写入、GUI 原理图/PCB 生成、编辑器 ERC/DRC/DFM、Gerber/BOM 导出。
  这些由 Slice 2B 完成；报告中的对应项显示为“未执行”，不视为通过。
- 价格字段为估算值，报告逐项标注 `price_source`；下单前必须在线复核。

## 案例 1：555 呼吸灯板

本节 DRC 结果指已归档的 EDA 工程 `examples/555-breathing-led/`，而非 Slice 2A 离线核心（后者将编辑器检查报告为未验证）：几何/间距/板边 0 error，另余 1 条 headless `importChanges` 空操作导致的已知 `Netlist Error`，并非完整 DRC 0-error 通过。

- 输入（一句需求）：「做一块锂电池供电的 555 呼吸灯板，要能 Type-C 充电」
- 产出：26 器件 / 18 网络原理图（ERC 0 error），Ø45mm 圆形 2 层 PCB（0 飞线、几何/间距 DRC 0 error、
  1 条已知 Netlist Error 由 PCB pad-net 比对独立核验），Gerber + BOM（19 个 C 号全部在线核验）+ 坐标 + STEP 已归档
- 详见 [examples/555-breathing-led/README.md](examples/555-breathing-led/README.md)

## 环境要求

- 在仓库根目录执行 `pip install -e .`，以便从仓库根目录找到 `hardware-knowledge/`
- 嘉立创EDA专业版桌面客户端 **≥4.1.70**（CLI 仅在桌面版提供）
- 命令行调用前注意：VSCode 等环境会把 `ELECTRON_RUN_AS_NODE=1` 传给子进程，
  需用 `env -u ELECTRON_RUN_AS_NODE lceda-pro ...` 运行

## 已知 CLI 限制（实测 v4.1.126 headless）

- `importChanges` 在 headless 会话为空操作；PCB 组件需经 Canvas API 创建并逐 pad 赋网
- 制造文件导出前必须先打开并激活 PCB 标签页，否则返回空
- `saveFileToFileSystem` 需 `--ext-uuid eda` 才能通过外部交互权限
- 3D 预览截图为 WebGL 渲染，headless 下不可用（STEP 可正常导出）
