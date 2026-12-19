# HardwareAgent 实施计划索引

上游设计：[`docs/superpowers/specs/2026-12-09-hardwareagent-design.md`](../specs/2026-12-09-hardwareagent-design.md)

设计覆盖硬件主链路、ESS、PX4 系统场景、RAG/图形理解与 SPICE。按“每个计划独立可测试”的原则拆分为以下切片；**按顺序执行**，前一切片未绿不进入下一片。

| 切片 | 计划文件 | 范围 | 状态 |
|---|---|---|---|
| Slice 1（已完成） | — | 可信知识库 + interface-check 规则引擎 + RAG 文本层 + `validate/rules/check/learn/search` | ✅ 已合并 |
| Slice 2A | [`2026-12-13-slice2a-deterministic-core.md`](./2026-12-13-slice2a-deterministic-core.md) | 确定性规划 → board.yaml → 选型 → 网表 → 台账 → checkpoint/回滚 → 离线复验 → HTML 报告 → `new/revise/verify/status/board/restore/parts`；案例①②③离线验收 | ✅ 已完成（离线核心；153+ tests） |
| Slice 2B | [`2026-12-13-slice2b-eda-execution.md`](./2026-12-13-slice2b-eda-execution.md) | 嘉立创EDA 执行层：session/invoke、`.eprj3` 工程创建、Source API 原理图、Canvas API PCB、焊盘赋网、2 层网格 A* 布线器、编辑器 ERC/DRC/DFM、Gerber/BOM/坐标导出、live lib_query 价格刷新 | ✅ 已完成（live E2E ①②③；1 条 headless Netlist Error 已知限制） |
| Slice 3 | [`2026-12-14-slice3-ess.md`](./2026-12-14-slice3-ess.md) | ESS：`silicon.yaml`、STM32 HAL BSP/驱动/固件生成、构建/静态检查、仿真/HIL、同厂迁移；案例④⑤；**E2/E3**：HIL 测试闭环、ESP32 目标、行业模板、Zephyr/RISC-V 跨架构迁移、S1/PX4 场景 | ✅ 已完成（真实编译 + 0-error 静态检查 + QEMU 5/5 + 案例④ live EDA + F1→G4 迁移；E2/E3 生成与结构校验完成，缺工具链的 ESP-IDF/Zephyr/PX4/实板构建如实标 `unverified`） |
| Slice 4 | 待编写 | E3/S1：FMUv6X 参考工程、ADIS16470 增量改版、PX4 板级配置生成与结构化 diff、构建验证；案例⑦ | 依赖 2B/3 |
| Slice 5 | 待编写 | RAG 阶段 2/3（Office/OCR/ASR/VLM + 图一致性校验）、SPICE（ngspice 外部子进程）、隐藏案例 eval、评审反馈闭环 | 依赖 2A |

## Slice 2A 交付边界

**做**：需求解析（确定性降级 + 可选 LLM 提案校验）、器件目录与选型、板级语义模型、网表与一致性检查、约束台账与锁定、checkpoint/原子写入/回滚、接口规则复验、HTML 评审包、案例② RGB+按键增量改版。

**不做**：`.eprj3` 写入、原理图/PCB 图形生成、ERC/DRC/DFM、Gerber/BOM 导出。报告必须把对应项标为“未执行”，不得宣称通过。这部分是 Slice 2B。

## 已实测的 EDA 接入事实（供 Slice 2B 直接使用）

实测环境：嘉立创EDA专业版 `4.1.126`，Linux，CLI 位于 `/usr/local/bin/lceda-pro`。

- 调用前必须清理 `ELECTRON_RUN_AS_NODE`：`env -u ELECTRON_RUN_AS_NODE lceda-pro ...`。
- `lceda-pro open --path <项目.eprj3 文件> --headless true` 返回 `{"ok":true,"value":{"sessionId":...}}`；**路径必须是 `.eprj3` 文件，不能是工程文件夹**。
- `lceda-pro invoke --session <id> --code-file <js> --timeout <ms>` 执行异步函数体；返回信封 `{ok, value, error}`。`ok:true` 只代表代码执行，业务结果必须由 JS 自己判断并在不满足时 `throw`。
- `lceda-pro session close <id>` 收尾；`doctor` 探活；`format validate --file <esch2/epcb2>` 做写前格式门禁。
- `dmt_Project.createProject` 只在编辑器工作区创建工程（不带路径参数）；工程名仅允许 `[a-zA-Z0-9-]`。工作流：创建 → 等待 `waitForReady` → 复制整个 `.eprj3` 文件夹到 `projects/x/project.eprj3/` → 用 `open --path` 打开副本。
- `importChanges` 在 headless 下为空操作（返回 true 但无动作）；PCB 器件必须经 Canvas API `pcb_PrimitiveComponent.create` 创建，再逐焊盘 `pcb_PrimitivePad.modify({primitiveId, net})` 赋网。
- 制造文件导出前必须先打开并激活 PCB 标签页，否则返回空；3D 预览在 headless 下无 WebGL，截图不可用（STEP 可导出）。
- 器件引脚与库 UUID 可通过 `lib_Device.getByLcscIds` + `lib_Symbol.getGeometry(symbolUuid, libraryUuid)` 在线取，**不要凭记忆写引脚号**。

已验证的新器件（2026-12-13，`lib_Device.search` + `lib_Symbol.getGeometry`）：

| 用途 | LCSC | MPN | 封装 |
|---|---|---|---|
| USB 转串口 | C2977777 | CH340N | SOP-8 |
| 4P 2.54 排针 | C2894927 | PZ254-1-04-Z-8.5 | HDR-TH-4P |
| 0606 RGB LED | C5162234 | E6C0606RGYC3UDA | LED-SMD-4P |
| 轻触开关 | C2885180 | TS-1187A-B-E-B | SW-SMD-4P |
| 10k 0805 | C269742 | RMC080510K1%N | 0805 |

## 执行纪律

- 每个任务先写失败测试，再实现，再跑绿，再提交；不要跳过测试。
- 所有数值由 `hwagent/tools/calc.py` 或模板确定性计算；LLM 只产出经 Schema 校验的提案。
- 所有料号/价格带 provenance；`estimate` 必须在报告中可见。
- 失败、回滚、未执行项必须如实写入 `verify.json` 与 `report.html`。
- 许可证：只嵌入 MIT/BSD/Apache；GPL/AGPL 工具仅作外部可选进程或不集成。
