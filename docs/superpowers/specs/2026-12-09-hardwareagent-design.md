# HardwareAgent 设计文档

- **日期**: 2026-12-09
- **修订**: 2026-12-10 依据《硬件AI调研清单-20261209》优化（调研引用见第 11 节）；同日增补嵌入式软硬件协同（ESS）能力、系统测试场景 S1（按 DS-012 重设计：STM32H753 + BMI088/ICM-42688-P/ADIS16470）、§5.13 LLM 幻觉防御体系、§5.14 SPICE 仿真子系统、在线器件库主动查询（lib_query）与电源/FPGA/ARM 知识沉淀
- **比赛**: 嘉立创EDA AI生态热身赛
- **状态**: 已与需求方逐节确认
- **关联**: [goal.md](../../../goal.md)

---

## 1. 概述

**HardwareAgent** 是一个软硬件全栈设计智能体：

1. **硬件端**：从一句产品构想出发，自动拆解功能指标、器件选型、成本与结构约束，端到端生成**可编辑**的嘉立创EDA工程（原理图、PCB、BOM 与全套制造文件）；用户追加或变更需求后，在原工程上精准完成**增量改版**，完整保留已锁定的设计约束，并闭环复验电气规则（ERC）、可制造性（DFM）与受影响的关键指标。
2. **固件端（ESS 子系统）**：以同一份板级模型为**唯一事实源**，解析原理图网络连接与器件手册，自动生成引脚复用配置、板级支持包（BSP）、外设驱动与业务固件，打通自动编译、静态检查与软硬件在环联调；主控或外设跨平台换型后自动追踪时钟树、DMA/中断分配与 RTOS 任务时序影响，完成固件迁移与自动化回归。
3. **行业样机**：面向无人机飞控、无人车自动驾驶等场景提供模板化开发路径（硬件参考设计 + 板级配置/节点骨架 + 集成现成算法栈）。

设计哲学（三条不动摇的原则）：

1. **AI 只做拆解，不做画图/写码**——LLM 输出结构化需求规格与固件规格（JSON Schema 约束，机器可校验），原理图/PCB/代码生成全部为确定性模板代码，保证测试可复现。调研印证：让模型直接输出自然语言"图"易出错（JLCPCB 公开实测中出现双运放叠放、网络标签重叠短路、7 处边距违规，最终仍需自写网格布线器），**结构化中间产物 + 确定性执行**是当前唯一可靠路径。
2. **可信知识库**——规则的唯一来源是带溯源（来源、适用范围、验证状态、证据等级）的结构化知识工件；缺失信息时标记假设并请求补充，绝不编造约束。
3. **编辑器/工具链做裁判**——文件直写负责快速确定性构造，嘉立创EDA编辑器负责硬件最终裁决（ERC/DRC/DFM/导出），编译/静态检查/仿真或 HIL 负责固件最终裁决，各环节互为校验。

### 1.1 能力定位（调研 A~F 能力位 + 嵌入式 G）

调研结论：现成生态在"执行"（D）和"审查"（E）两端已扎实，中间"理解板子 + 推导接线"（B/C）几乎是空的。本项目聚焦填补 B/C，并向固件层延伸：

| 能力位 | 含义 | 现成生态 | 本项目 |
|--------|------|---------|--------|
| A 输入解析 | 板照片/PDF/规格书 → 结构化描述 | 半成品（识别到"元件+图上连接"，不到"可推理的板"） | 阶段 1：构想文本 + datasheet RAG（中英文 PDF）；照片/PDF 原理图识别列为后续 |
| B 板级语义模型 | 引脚复用、电压域、电流预算、连接器针位、必需外围、上电时序 | **空白，需自建** | **自建 `board.yaml`（核心差异化/护城河）** |
| C 方案推理 | 需求 → 选型 → 接线 → 外围计算 | 碎片化，无统一规则引擎 | 自建规则库 + 检查器（interface-check），LLM 只输出结构化规格 |
| D 实现 | 原理图/布局/布线/制造文件 | 成熟（KiCad MCP 系 6 个 + EasyEDA 系） | 文件直写 eprj3 + 自研规则布线器；接入 easyeda 系安全模式 |
| E 验证 | ERC/DRC/SPICE/EMC/热/固件仿真 | 可组合 | 嘉立创编辑器裁判 + 指标复算 + **SPICE 电路仿真（ngspice 外核，§5.14）**；固件仿真 Renode/QEMU（§6.4） |
| F 制造与机械 | Gerber/BOM/坐标/外壳 | 基本可用 | 导出 BOM/Gerber；外壳列为后续 |
| **G 嵌入式软件** | 原理图+手册 → 引脚/时钟/DMA/中断配置、BSP、驱动、固件；编译/静态检查/HIL；换型迁移 | **碎片化**（手写 BSP、厂商 IDE 锁定、换型靠人肉梳理） | **自建 silicon.yaml + 目标适配器 + HIL 闭环（ESS 子系统，§6）** |

### 1.2 调研实证支撑的架构选择

| 调研事实 | 对本项目的意义 |
|---------|--------------|
| 原理图写入是文件级操作（KiCad 9/10 IPC API 仅覆盖 PCB Editor，原理图 API 与 headless 要到 KiCad 11） | 证实**文件直写优先**路线正确；嘉立创 `.eprj3` 文本格式正好支持增量写与 Git diff |
| 学习型/agent 布线全面落后规则型路由器（PCBWorld 论文结论） | 证实**自研网格 A\* 规则布线器为主**的选择；编辑器布线仅作人工兜底 |
| "会做题"≠"会设计"（Razavi-Bench 已饱和 98.33%，但无基准测"给定开发板+需求，接线选型对不对"） | 不用做题类分数宣传；评估用自建案例 + 隐藏案例（第 10 节） |

---

## 2. 场景与痛点

硬件开发前期存在大量机械重复劳动：需求拆解、器件选型、原理图绘制、PCB 布局布线、导出制造文件——一个简单模块动辄占用工程师数小时到数天。需求变更（换器件、加功能、缩成本）后，工程师要在工程里手工找到所有受影响位置逐一修改，容易漏改约束（板框尺寸、已锁定布局、限价等），导致设计反复、交付延期。

更深层的痛点：设计知识散落在个人经验、论文网页和"某块板能工作"的个案里，**不可检索、不可追溯、不可复用**。AI 辅助设计若直接喂数据，会自信地编造规则。本产品面向硬件原型验证与简单模块设计环节，把「构想→工程→改版→复验→评审→沉淀」闭环自动化。

第二个断层在**软硬件交界**：原理图与固件各维护一套引脚/时钟事实，改板后固件配置漂移；主控或外设换型时，时钟树、DMA/中断分配、RTOS 任务时序的影响面靠人肉梳理，跨架构迁移几乎推倒重写。行业样机（飞控/无人车）开发还需把硬件参考设计、板级专有配置与现成算法栈集成打通——这些正是 ESS 子系统（§6）要解决的问题。

---

## 3. 核心功能

| # | 功能 | 说明 |
|---|------|------|
| F1 | **构想→工程** | 一句产品描述 → 功能指标（电压/功耗/接口）、器件选型（**lib_Device 在线主动查询**：关键词/属性搜索→多候选评分矩阵，缓存留痕，见 §7）、成本与结构约束（板框/层数/限价）→ 端到端生成可编辑 `.eprj3` 工程：原理图（符号+连线+网络标号）、PCB（布局+布线）、BOM、Gerber 等全套制造文件 |
| F2 | **增量改版** | 追加需求后，基于约束台账精准 diff 受影响区域，只改动未锁定部分；锁定约束（板框尺寸、器件位置、选型、限价）完整保留，触碰锁定约束时阻断并请求用户解锁；每次改动前打 **checkpoint**，写入失败/新增 DRC 自动回滚（见 5.4） |
| F3 | **闭环复验** | 改版/生成后自动重跑编辑器 ERC/DRC/DFM、网表比对、未连接检查与关键指标（BOM 成本、板面积、功耗）复算；**写前**跑接口兼容规则检查（电平/上拉/去耦/时序，见 5.2/5.7）；**可选 SPICE 电路仿真关卡**（DC 工作点/瞬态，ngspice 外核，见 5.14）；支持 MCP 类检查设计，如 [Konnect-EDA](https://github.com/Orchis-ai-LLC/Konnect-EDA) 的审查工具形态与 [kicad-happy](https://github.com/aklofas/kicad-happy) 的 PDF 原理图解析/EMC 规则（均为形态参考，不嵌入）；可选 SKiDL 网表交叉验证（见 5.11）；不达标自动修正再验（≤3 轮），输出含评审包的 HTML 报告 |
| F4 | **可信设计知识库** | 规则工件含适用范围、来源、验证状态与**证据等级**（`datasheet-backed` / `application-note-backed` / `inferred` / `proposed`，借鉴 kicad-happy 的 trust gate 概念）；缺失信息标记假设（Assumptions）并请求补充；RAG 学习的网页/本地内容只能以 `proposed` 状态入库 |
| F5 | **RAG 学习（文档+视频）** | `hwagent learn` 支持网页 URL、中文/英文 PDF、MD、TXT（阶段 1）；视频/音频（字幕优先→本地 ASR）、扫描件/图片（OCR）、Office 文档与原理图截图（视觉模型）为阶段 2+ 可选抽取器；统一清洗分块+溯源（含页码/时间码）入库，BM25（jieba）+可选 embedding 检索；检索命中作为参考素材（带出处与证据等级）进入规划上下文，**一律 `proposed`，不直接当可执行约束**；`--batch` 清单批量学习；框图/原理图等图形按**结构化图**学习（图→图结构+一致性校验，见 5.12） |
| F6 | **机器可执行约束链** | 约束模型覆盖：层叠与回流、传输线阻抗、拓扑、分组时序预算、SerDes、串扰/EMC、电源完整性（PDN 目标阻抗/去耦）、可制造性——本次交付阶段 1 子集全链路，高阶 Schema 预留 |
| F7 | **评审反馈闭环** | 工程师评审标记（正确/部分错误/严重错误）+修正理由入库：规范缺失→知识库规则草案；推理问题→案例库+SFT 样本素材；计算错误→工具脚本修复记录；评审日志四元组（需求/输出/修正/结果）长期构成训练集素材 |
| F8 | **隐藏案例评估** | `hwagent eval` 对脱敏历史案例跑批，统计风险检出率、错误建议率、**一次通过率与多次尝试成功率**（采纳 PCBWorld-Bench 的多尝试口径，如实报告尝试次数；见第 10 节） |
| F9 | **板级语义模型** | 每个工程维护 `board.yaml`：引脚复用表、电压域与电平标准、逐脚/整板电流预算、连接器针位、必需外围（晶振/去耦/上拉/复位/BOOT）、上电时序；是方案推理与规则检查的输入，缺失信息记入假设清单（调研 B 层生态空白，本项目自建——核心差异化） |
| F10 | **安全写入模式** | 借鉴 easyeda-pro-mcp 的"批量原子提交 + 自动回滚"：一批图元变更要么全应用要么全不应用；写入后立即快检，出现网络短路/新增 DRC 错误自动回滚至 checkpoint（与 EDA 无关的通用安全模式） |
| F11 | **芯片配置模型（silicon.yaml）** | 从 board.yaml/eprj3 网表 + 器件手册（RAG）提取：引脚复用（pin mux）、时钟树（源/PLL/分频/总线时钟）、DMA 通道分配、中断优先级、电源/上电时序、RTOS 任务表——硬件与固件的唯一事实源（§6.2） |
| F12 | **BSP/驱动/固件生成** | 基于目标适配器（STM32 HAL/ESP-IDF/Zephyr 预留）确定性生成 BSP（时钟/引脚/DMA/IRQ 初始化、链接脚本、启动文件）、外设驱动与业务固件骨架；LLM 只产出结构化固件规格；自动编译 + 静态检查（clang-tidy/cppcheck + 可选 MISRA 子集）门禁（§6.3） |
| F13 | **软硬件在环（HIL）闭环** | 仿真优先（Renode/QEMU/Wokwi，CI 可跑）+ 实板可选（SWD/OpenOCD/pyOCD + 串口）；自动化测试覆盖硬实时响应（中断延迟/任务抖动）、总线抗干扰（错误注入/恢复）、故障自恢复（看门狗/重启恢复）；同一测试套件跨目标复用（§6.4） |
| F14 | **跨平台换型迁移** | 主控/外设换型 → 自动追踪受影响时钟树、DMA/中断分配与 RTOS 任务时序 → 外设等效映射 + HAL 抽象适配 → 同一测试套件回归；阶段 2 同厂跨系列，阶段 3 跨架构（§6.5） |
| F15 | **行业应用样机模板** | 无人机飞控（PX4/ArduPilot 板级配置适配方向）、无人车自动驾驶（ROS2/TROS 节点骨架 + Nav2 集成）；硬件参考设计 + 板级配置/节点骨架 + 集成文档，算法栈集成现成（§6.6）；飞控系统级验证场景 S1（Pixhawk FMUv6X 标准 + STM32H753 + BMI088/ICM-42688-P/ADIS16470 三域 IMU 集 + PX4 板级适配）见 §6.7 |
| F16 | **LLM 幻觉防御体系** | 六层防御：输入约束（Schema 强约束提案）→ 输出确定性校验（器件存在性 live 查询/引脚比对/数值重算/规则引用校验）→ 事实源原则（LLM 不持有持久状态）→ 溯源审计（确定性结论/模型提案/未验证 三分法）→ 幻觉拒绝率评估 → 确定性降级链；LLM 输出永远视为待验证提案，永不直接落盘（§5.13） |
| F17 | **SPICE 电路仿真** | 网表→SPICE deck 确定性生成 + ngspice（BSD 类许可）外部内核；模型双轨（自建理想模型 + 带出处厂商模型，无模型显式标记不可仿真）；DC 工作点/瞬态断言进闭环复验；阶段 2 AC/容差分析，阶段 3 sim_align 预判对齐（§5.14） |

---

## 4. 系统架构

### 4.1 总体管线（硬件主链路 + ESS 分支）

```
构想 + 追加需求
    │
    ▼
Planner (LLM, DeepSeek 默认 / OpenAI 兼容端点可插拔; 降级→确定性规则库)
    │ 结构化需求规格 (JSON Schema, 机器可校验)   ──缺失信息──▶ Assumptions 假设清单
    ▼
Board Model Builder (board.yaml: 引脚复用/电压域/电流预算/连接器针位/上电时序)
    │
    ▼
Knowledge Resolver ◀──▶ hardware-knowledge/ (规则检索、出处与证据等级校验、RAG 命中、
    │                     interface-check: 电平/上拉/去耦/时序兼容性)
    │ 机器可执行约束集 + 选型规则
    ▼
Constraint Ledger (constraints.yaml: 锁定约束台账)
    │
    ▼
Part Selector ──(一次 headless 会话, LCSC 料号→parts_cache)──▶ Component DB (JSON)
    │
    ▼
Netlist Builder (纯 Python + 规则检查器：电平兼容/上拉范围/去耦/总线终端)
    │ checkpoint 快照
    ▼
Schematic Writer → PCB Writer (placer + router) → lceda-pro format validate
    │ 原子提交（整批应用或整体回滚）
    │ 写后立即快检：新增短路/网络冲突/DRC 错误？──是──▶ 自动回滚至 checkpoint
    ▼
EDA Session (headless): ERC / DRC / DFM / 网表比对 / BOM / Gerber 导出   [嘉立创EDA]
    │
    ▼
Verify Loop (≤3 轮: 失败分类→确定性修复→复验; 3 轮仍败→如实报告+回滚可用)
    │
    ▼
Report (HTML 评审包) + 工程目录 (.eprj3 + BOM + Gerber + 台账 + board.yaml + 报告)
    │
    └──▶（可选，解耦）ESS 固件管线（§6）：
         board.yaml/网表 → silicon.yaml → BSP/驱动/固件 → 构建/静态检查 → 仿真/HIL → 换型迁移
```

### 4.2 产物工程目录

```
projects/blink1/
├── project.eprj3/        # 嘉立创EDA文件夹工程（可编辑、Git 友好）
├── board.yaml            # 板级语义模型（引脚/电压域/电流预算/连接器/外围/时序）
├── constraints.yaml      # 约束台账
├── requirements.yaml     # 需求规格（AI 拆解产物，含假设清单）
├── checkpoints/          # 改动前快照（可一键回滚）
├── reviews/              # 评审日志（四元组）
├── parts_cache/          # 器件数据缓存（LCSC 料号→符号/封装/引脚）
├── silicon.yaml          # [ESS] 芯片配置模型（引脚复用/时钟树/DMA/中断/RTOS）
├── firmware/             # [ESS] 生成的 BSP/驱动/固件（确定性模板）
├── tests/fw/             # [ESS] 固件测试套件（仿真/HIL 同一套）
├── bom/                  # BOM 导出
├── gerber/               # Gerber/坐标/钻孔等制造文件
└── report.html           # HTML 验证报告（评审包）
```

---

## 5. 关键机制

### 5.1 约束台账（Constraint Ledger）

每工程一份 `constraints.yaml`，每条约束带锁定标志与溯源：

```yaml
- id: CONST-BOARD-001
  type: board_outline
  value: {width_mm: 30, height_mm: 20}
  locked: true                 # 增量改版不可触碰
  source: user                 # user | derived | knowledge
  origin: "用户构想指定"
- id: CONST-SEL-U1
  type: component_selection
  value: {ref: U1, lcsc: C17414}
  locked: true
- id: CONST-COST-001
  type: cost_limit
  value: {cny: 10.0}
  locked: false
```

约束类型：`board_outline` / `layer_count` / `component_selection` / `component_position` / `cost_limit` / `net_rule`（线宽/阻抗）/ `stackup`。

### 5.2 板级语义模型（board.yaml）

调研指出的生态空白层。不是"约束台账"的重复——台账是**用户意图的锁定项**，board.yaml 是**电路自身可被推理的语义**：

```yaml
board:
  name: blink1
  supply:
    rails: [{name: 5V, source: USB_VBUS, budget_ma: 100, tolerance: ±5%}]
    power_tree: []                          # 有稳压链时必填（from/to/method/part/压降）
  connectors:
    - ref: J1
      type: USB_A
      pins: {1: VBUS, 2: D-, 3: D+, 4: GND}
  pins: []                                  # 带 MCU 时：引脚复用与冲突表（mcu_pin/signal/shared_bus）
  peripherals:                              # 必需外围，规则引擎按此检查是否缺失
    - {kind: decoupling, for: U1, value: 100nF, placement: "≤3mm"}
    - {kind: timing_rc, for: U1, expr: "t=1.1·R·C"}   # 555 定时网络
  power_on_sequence: []                     # 上电时序与使能链
  assumptions: []                           # 未能确认项（进报告"假设清单"，防编造）
```

用途：① 作为接口规则检查的输入（见 5.7 interface-check 规则）；② 增量改版时判断"变更影响面"；③ ESS 生成 silicon.yaml 的上游事实源（§6）；④ 报告中呈现"系统理解"给评审者核对。

### 5.3 增量改版算法（七步）

1. **需求解析** → 变更意图（add/remove/modify 功能项）
2. **知识解析** → 映射到设计实体（器件/网络/约束/board.yaml 语义），规则出处与证据等级校验
3. **冲突检测** → 触碰 `locked` 约束？→ 阻断并报告，请求用户解锁（绝不静默修改锁定约束）
4. **最小编辑计划** → 只列受影响实体
5. **checkpoint 快照** → 改动前保存工程目录副本（时间戳命名，可一键回滚）
6. **增量应用（原子提交）** → `.eprj3` 日志式格式：对受影响图元追加新 ticket 记录，其余文件字节不动（Git diff 可读）；一批变更要么全应用要么整体回滚
7. **闭环复验** → 重跑 ERC/DRC/DFM + 受影响指标（成本增量/板面积/功耗）；失败按 5.5 修复，超限回滚至 checkpoint；若涉及 MCU 引脚变更，同步重算 silicon.yaml 并提示固件需重新生成/迁移（§6）

### 5.4 安全写入模式（原子提交 + 自动回滚）

借鉴 easyeda-pro-mcp 的批量原子模式与 ProtoFlow 的 checkpoint 模式，与具体 EDA 无关：

```
写前  → lceda-pro format validate（校验不过不落盘）
写入  → 临时目录生成 → 校验 → 原子替换（杜绝半写状态）
写后  → 立即快检（网表比对 + ERC/DRC 轻量档）
          ├ 通过 → 继续
          └ 出现网络短路/命名冲突/新增 DRC 错误 → 自动回滚至最近 checkpoint 并报告原因
回滚  → hwagent restore projects/x --to <checkpoint>（用户也可手动触发）
```

原则：**失败必须可见**——回滚在报告中留痕（改了什么、为何回滚），不留"看起来成功"的假象。

### 5.5 闭环复验（Verify Loop）

```
format validate → 接口规则检查(interface-check) → ERC → DRC → DFM
→ 网表比对 → 未连接检查 → [可选 SPICE 关卡: DC 工作点/瞬态断言，模型可用才跑，见 5.14]
→ 指标门槛 (成本≤限价/面积≤限值)
     │ 全过 → PASS
     ├ 有失败 → 错误分类 → 确定性修复策略（间距违规→重布；未连通→重走线；
     │         超成本→按知识库替代规则换料）→ 复验，≤3 轮
     └ 3 轮仍失败 → 如实报告失败项+根因+已回滚状态（不粉饰）
```

补充原则（采纳 ProtoFlow "边写边查"）：**不做"最后一把梭"**——每写完一个功能簇先跑轻量检查（网表连续性/命名冲突），全板写完后才跑完整 ERC/DRC/DFM。

HTML 报告含评审包要素：验证结果矩阵、锁定约束保留清单、变更 diff、**假设清单**、**未验证项**、**规则证据等级统计**（多少条结论 datasheet-backed / inferred / proposed）、评审历史。

### 5.6 布局布线器（确定性）

- **布局**: 接口器件锚定板边、按功能簇分组、去耦电容贴近 IC、热/电气规则来自知识库
- **布线**: 网格 A\* 迷宫布线（双层：顶层信号+底层信号，电源/地覆铜），障碍图含焊盘/过孔/禁区，设计规则（线宽/间距/孔径）取自 stackup 知识，按关键度排序，rip-up-retry 兜底
- **调研印证**: 学习型/agent 布线全面落后规则型路由器（PCBWorld 论文；JLCPCB 公开实测最终也自写网格布线器）——本阶段坚持规则型，自研布线器 3 轮仍未连通时，工程交付用户在编辑器内布线，报告中如实列出未连通网络；该路径不进自动化链路（阶段 1）

### 5.7 可信设计知识库

```
hardware-knowledge/
├── standards/      # 设计规范、命名、图框、评审归档标准
├── components/     # 选型规则、参考设计、生命周期/采购风险、mcu_equivalence/（换型等效表）、
│                   # px4_fmu/（DS-012 FMUv6X 标准约束与对照数据，见 6.7）、adis16470.yaml（接口约束）、
│                   # spice_models/（SPICE 模型来源与校验状态，见 5.14）
├── libraries/      # 受控符号、封装、引脚映射、库校验记录
├── interfaces/     # 接口设计指南 + interface-check 规则模板，按域组织：
│                   #   usb/ uart/ i2c/ spi/ can/（通信接口）
│                   #   power/（LDO vs DCDC 选型、纹波与 PSRR、上电时序与使能链、去耦网络、防反接/ESD/保险丝）
│                   #   fpga/（电源时序与核电压轨、配置电路 JTAG/QSPI Flash、bank 电压、去耦阵列、时钟管理——Schema 就绪，案例后置）
│                   #   arm/（最小系统：时钟/复位/BOOT、SWD/JTAG 调试与调试 UART、外设接口模板 STM32/ESP32/RT、上电复位时序）
├── stackups/       # 板材、层叠、铜厚、阻抗、厂家能力
├── constraints/    # 拓扑/间距/阻抗/过孔/区域规则模板（机器可执行）+ drafts/（规则草案）
├── verification/   # ERC/DRC/DFM/bring-up/HIL 检查表、EMC 一阶预判检查表（含 kicad-happy 适配导入，MIT 出处标记）
├── cases/          # 脱敏案例：问题单、改版原因、实测结论
├── sft/            # 训练样本素材（需求/输出/修正/结果 四元组，proposed）
└── references/     # RAG 学习池（proposed 状态素材）
```

**规则 Schema** 统一元数据：`applies_to`（接口/芯片/层叠）、`source`（原厂 design guide / datasheet / 实测报告；绝不收"听说能跑"）、`evidence`（`datasheet-backed` / `application-note-backed` / `inferred` / `proposed`）、`verification_status`（verified / tested / proposed）、`scope`。**规则即数据**，Agent 执行时只引用有出处的规则。

**阶段 1 必备规则集（目标 25 条起；按调研优先级，评审闭环向 20~50 条高频接线规则演进）**，覆盖调研 SheetsData `interface-check` 概念：

| 组 | 规则示例 | 案例相关性 |
|----|---------|-----------|
| 电平兼容 | Vih/Vol 交叉检查；3.3V 与 5V 器件共总线的电平转换/串联电阻 | CH340N 与 USB 5V |
| 上拉/下拉 | I2C 上拉阻值范围与上升时间；按键/复位上拉 | 案例②按键 |
| 去耦 | 每个 IC 电源脚就近 100nF；容值/距离检查 | 555/CH340N |
| 定时/外围 | 555 定时网络 t=1.1·R·C 计算；LED 限流电阻 E24 一档 | 案例①② |
| 总线终端 | UART TX/RX 交叉连接检查 | CH340N |
| 电源树 | 压降与电流预算；逐脚电流合计 vs 电源能力 | 全部 |
| **电源模板（power/）** | LDO vs DCDC 选型（压差/效率/热耗）、纹波与 PSRR、上电时序与使能链、防反接/ESD/保险丝 | 案例①③；电源模块板储备 |
| **ARM 最小系统（arm/）** | 时钟/复位/BOOT 配置、SWD 调试与调试 UART、外设接口模板（STM32/ESP32/RT）、上电复位时序 | 案例④；ESS 生成联动 |
| **FPGA（fpga/，模板）** | 电源时序与核电压轨、配置电路 JTAG/QSPI Flash、bank 电压规划、去耦阵列密度、时钟管理 | Schema/模板就绪，无 FPGA 案例（不宣称可用） |
| SPI 传感器接口 | SPI 模式/时钟上限按器件 datasheet 校验（如 ADIS16470 SCLK 上限约 1MHz 量级，以手册为准）、CS/DRDY 独立性、安装旋转标注 | S1（6.7） |
| 保护 | 防反接/ESD/保险丝（按接口模板） | 后续 |
| EMC 一阶 | 地平面完整性、I/O 滤波、板边辐射（一阶预判，非场求解） | 后续 |

### 5.8 学习子系统（RAG + 文档/视频抽取）

**命令**: `hwagent learn <url|文件>...`、`hwagent learn --batch sources.yaml`、`hwagent search "<查询>"`、`hwagent learn --status`

**可插拔抽取器（Ingestor）**——所有抽取器统一产出「文本块 + 溯源 + `evidence: proposed`」：

```
knowledge/rag/ingest
├── text    # HTML/MD/TXT/PDF 文本层（阶段 1 默认：pdftotext 优先、pypdf 兜底）
├── office  # docx/pptx/xlsx（阶段 1.5，可选 python-docx/python-pptx/openpyxl）
├── ocr     # 扫描 PDF/图片 → OCR（阶段 2，可选 extra：rapidocr 等，中文友好）
├── asr     # 视频/音频：字幕优先（yt-dlp 拉取平台字幕）→ faster-whisper 本地转写兜底（阶段 2，可选 extra）
└── vlm     # 幻灯片/原理图截图理解（视觉模型，阶段 3，可选，需配置视觉 LLM；管线见 5.12）
```

**溯源 Schema**（每条知识块强制）：`{source_type, uri, fetched_at, locator(页码/章节/时间码区间 00:12:34–00:15:10), extractor, confidence, content_hash, evidence: proposed}`。视频知识可按时间码回查原片，文档知识可按页码回查原文——**无溯源不入库**。

**质量与门禁**：

- ASR/OCR 置信度低于阈值 → 标记"低置信"，进人工复核队列，不静默采用
- 抽取失败显式列出（报告"未入库文件/链接"及原因：无字幕/扫描件/乱码/平台拒绝）
- 去重（content_hash）与语言检测；中文分词 jieba，英文按词切分
- 索引：BM25/TF-IDF（零外部依赖、可复现）；可选 embedding（OpenAI 兼容 API，配置了才启用）
- **可信分级不变**：一切网络/媒体来源内容永远以 `proposed` 入库，仅可被检索引用；工程师评审或附原厂出处后升级 `verified`，并标注证据等级
- **规则草案抽取**（阶段 2）：LLM 从命中块生成规则草案（`constraints/drafts/*.yaml`，`evidence: proposed`，附原文摘录与时间码/页码），只能经 `hwagent review` 升级为可执行规则——学习永不绕过评审
- **批量/订阅式学习**（阶段 2）：`--batch sources.yaml` 按清单定时拉取（cron 友好）；自主网络检索（搜索 API）列为阶段 3，需先解决 ToS/版权合规
- **内容政策**：只处理用户提供或明确授权的内容；遵守平台 ToS；只存"规则/要点 + 必要摘录 + 出处"，不整篇转载视频文稿或 datasheet

**数据表示原则**（调研 PCB-QA 结论：文件表示方式显著影响模型理解效果）：面向模型的数据一律结构化（YAML/JSON/eprj3 原子），不喂整页自由文本。

**阶段划分**：阶段 1 = 文本层（网页/PDF/MD/TXT）；阶段 2 = OCR/ASR/Office/规则草案抽取/批量学习；阶段 3 = 视觉模型读图与自主检索。重依赖一律可选 extra，未安装自动降级并标注。

### 5.9 评审反馈闭环

```
hwagent review projects/blink1 --verdict partial --note "R3阻值选大了" --correction-type spec_gap
```

| 修正类型 | 入库去向 | 处理 |
|---------|---------|------|
| spec_gap（规范缺失） | 知识库新增规则工件 | `proposed` 状态规则草案，验证后升级 |
| reasoning（推理习惯） | `cases/` + `sft/` 样本目录 | 记录四元组（需求/输出/修正/结果） |
| calculation（计算错误） | 工具脚本修复记录 | 附复现输入 |

### 5.10 分阶段能力验证（硬件主链路）

| 阶段 | 范围 | 状态 | 晋级门槛 |
|------|------|------|---------|
| 1 基础 | 电源/LED/低速接口；选型、BOM、引脚分配 | ✅ 本次交付（3 案例） | ERC/DRC/DFM 全过 + 评审通过率 ≥90% |
| 2 中级 | USB2.0/普通差分/时钟；叠层、阻抗、回流、端接 | 架构就绪（Schema/stackup/模板支持） | 约束链可执行 + 阻抗计算接入 |
| 3 高速 | DDR/PCIe/SerDes；等长/拓扑/PDN/跨分割 | Schema 预留 | 分组时序预算引擎 + 场求解器接入 |
| 4 仿真对齐 | Agent 预判 vs SI 仿真对比 | verify 层留 `sim_align` 插槽 | 风险判断一致率指标定义 |

**诚实边界声明**（写入 README）：

- 本次交付实现阶段 1 全链路；阶段 2~4 交付 Schema、模板与门槛定义，不是可用功能
- 照片/PDF 原理图识别（A 层重活）不在阶段 1；阶段 1 只处理"构想文本 + datasheet PDF（RAG）"
- 视频/音频/扫描件/幻灯片学习（ASR/OCR/视觉模型抽取）不在阶段 1 交付；阶段 2 起以可选 extra 提供，全部以 `proposed` 入库并评审后升级
- SI/PI/EMC 当前只做一阶规则预判（调研：同类工具一阶估算精度约 5~10%，不是场求解器），不承诺"能过 FCC"类结论
- 不使用外部做题类基准（如 Razavi-Bench）分数宣传；评估口径见第 10 节

### 5.11 伴生集成层（可选，调研 1000+ 星 MCP/Skill）

集成原则：**内容级（知识导入）优先，进程级（可选外部命令）其次，运行时强依赖禁止**。所有导入内容保留出处与许可声明；外部工具一律为可选 extra，未安装时自动降级并在报告中标注。

```
verify/AuditProvider（审计提供者接口）
├── rules_engine      # 内置：接口/电气/成本规则（默认，见 5.7）
├── skidl_check       # 可选：SKiDL 独立网表交叉验证（MIT）
├── kicad_happy_kb    # 内容级：EMC 一阶/手册陷阱/评审检查表（MIT，带出处适配）
└── mcp_client        # 预留（阶段 2）：外部审计 MCP 服务器，非默认依赖
```

**kicad-happy 知识导入**（1,960★，MIT，内容级，阶段 1）：

- 将其 11 个 skill 中与硬件审查相关的规则清单（EMC 44 条一阶预判、datasheet 陷阱、设计评审检查表）**适配导入** `hardware-knowledge/verification/`，文件头保留出处与 MIT 声明、`evidence: application-note-backed`
- 可机器执行的子集由本项目规则引擎原生实现（不直接运行其 KiCad 代码，规避形态锁定）；其余作为报告"人工检查项"
- 其 `datasheets` skill 的"按章节抽取 + 打分 + trust gate"思路已在 5.8 证据分级中采纳

**SKiDL 交叉验证**（1,749★，MIT，可选进程级，阶段 1）：

- `hwagent export projects/x --netlist skidl` 输出可 diff、可回归的 `netlist.py`（器件来自 parts_cache，连接来自 Netlist Builder）
- 安装 `pip install -e ".[skidl]"` 后，verify 阶段运行 SKiDL 独立检查（未连接引脚/电源冲突等连通性级），与本项目检查器结果比对；差异项写入报告"交叉验证差异"
- 不计入必需依赖；未安装时该检查自动跳过并在报告标注"未执行（可选组件未安装）"

**阶段 2+ 预留**（不引入运行时依赖）：

- mixelpixx/KiCAD-MCP-Server（3,851★，MIT，维护模式）与 KiCad 系 MCP：经 `EdaAdapter` 接入 KiCad 后端做交叉验证
- neka-nat/freecad-mcp（3,663★，MIT）：F 层外壳生成，外部 FreeCAD 进程调用（ToolsAdapter 预留）
- easyeda2kicad.py（1,799★，AGPL-3.0）：**不嵌入**，仅文档提示用户可自行安装做逐件核对
- 原 Konnect（1,466★，AGPL，已归档）：仅模式参考，不集成

### 5.12 图形理解：框图/原理图的结构化学习

回答"如何确保 RAG/Agent 看懂设计文档中的框图、原理图"——不依赖模型自觉，靠**三条硬机制**：结构化源优先、图→图结构、图一致性校验器强制兜底。

**核心原则**：

1. **结构化源优先，视觉只作兜底**：本项目自产工程（`.eprj3` 原子/网表）与文本层直接解析，**不经过视觉**；视觉管线只处理无结构来源（PDF 图形、截图、照片）。对自产工程不存在"看不懂"问题
2. **图 → 图结构，而不是图 → 文字描述**：输出由节点/边/属性组成的机器可校验图（JSON/YAML），自然语言只作辅助注记；Agent 消费的是图，不是形容词
3. **一切推断带证据**：页码 + bbox + 抽取器 + 置信度；低置信进人工复核队列；一律 `proposed`

**管线**：

```
PDF/图片 → 版面分析（文本块/图片/矢量图分离，图注关联：图号+标题绑定）
        → 图元分类（框图 / 原理图 / 表格 / 波形 / 照片）→ 路由
        ▼
框图：VLM 按 Schema 抽取（box/arrow/label → nodes/edges JSON）→ 确定性校验
原理图：矢量路径优先（文本层位号/网标坐标 + PyMuPDF drawings 线段/连接点 → 图重建）
        → 栅格/照片路径兜底（符号检测 + OCR + 交叉点/跨接判定 + VLM 辅助）
        → 图一致性校验（强制，见下）
表格：结构化参数表抽取（引脚表/时序表/电气参数表）——引脚数据首选通道
```

**原理图理解细节**：

- **矢量 PDF 路径**（阶段 2）：文本层给出位号/网标坐标，`drawings` API 给出线段与连接点圆，按"导线端点吸附 + 连接点优先"重建网络；对嘉立创/Altium 导出的矢量 PDF 效果最好
- **栅格/照片路径**（阶段 3）：符号检测（调研 circuit-recognition 的 10 类器件 YOLO、SINA 的连通域 + VLM 位号指派为**参考与评估对标**，不直接嵌入）；**交叉线 vs 连接点**判定是经典错误源（SINA 专门处理）；OCR 位号/参数；重建后仍须通过一致性校验
- **图一致性校验器**（所有路径强制，这是"确保看懂"的关键）：
  - 每个网络 ≥2 引脚；无悬空网络标号
  - 位号唯一且与正文/图注互证；电源网络命名规范
  - 每个符号的引脚数/编号与已知器件一致（parts_cache/知识库比对）
  - 任一项不通过 → 降低置信、标注 `unresolved`、进人工复核队列，**不得静默采用**

**学习产物 Schema**（进入 references/，可由检索命中）：

```yaml
diagram_id: DG-SCH-001
type: schematic            # block | schematic | table | chart | photo
source: {uri: ".../datasheet.pdf", page: 12, bbox: [x0,y0,x1,y1], render_png: cache/...}
extractor: vector          # vector | cv | vlm
confidence: 0.86
graph:
  nodes: [{id: U1, type: ic, value: "NE555", bbox: [...]}]
  edges: [{net: OUT, pins: ["U1.3", "R1.2", "LED1.A"]}]
checks: {net_consistency: pass, caption_match: pass, pin_count_match: pass, unresolved: []}
evidence: proposed
```

**Agent 的消费方式**：

- 检索命中返回结构化图 + 缩略图 + 证据；配置视觉 LLM 时按 bbox 裁剪送模型二次确认（**双通道交叉**：矢量/规则结果 vs 视觉结果，不一致即降置信）
- 结构化图可作"参考设计"进入 Planner/Netlist Builder（`proposed`，评审后升级）
- ESS 引脚配置优先取手册引脚**表格**；仅当只有引脚图时走本管线（§6.2）

**评估**（阶段 2 起）：

- 指标：符号/模块召回率、网络连通准确率（与人工标注网表做**图同构比对**）、图注关联准确率、幻觉率（图中不存在的断言）、人工复核工作量
- 参考基准：调研 circuit-recognition、SINA、kicad-happy（形态参考与评估对标，不嵌入代码）

**阶段**：

- 阶段 2：矢量 PDF 原理图 + 框图 + 表格抽取（含校验）
- 阶段 3：栅格截图/照片原理图（符号检测 + OCR + VLM 辅助）

**诚实边界**：视觉理解不追求 100%；低置信一律人工复核；照片级原理图识别只作辅助录入，不宣称替代人工抄图或自动保证正确性。

### 5.13 LLM 幻觉防御体系（六层）

核心立场：**LLM 输出永远视为待验证提案（proposal），永不直接落盘**。幻觉不是靠提示词约束解决的，而是靠架构——把模型能"编造"的空间压缩到零：

| 层 | 机制 | 说明 |
|----|------|------|
| L1 输入约束 | LLM 只产出 **JSON Schema 强约束的结构化提案**（温度低、少样本提示）；上下文只放**带出处的检索结果**，并在提示中明确"不知道就标 `unknown`，缺数据进假设清单"；模型不做自由文本画图/写码 | 压缩输出空间（§1 原则①） |
| L2 输出确定性校验 | 模型断言**零信任**，逐项复核：① jsonschema 校验不过→重试→降级；② **器件存在性**：料号必须经 `lib_Device.getByLcscIds` live 查询查实（缓存只作降级），查不到即提案作废；③ **引脚存在性**：所有引脚引用与 parts_cache 符号引脚表比对；④ **数值复核**：电阻/分频/波特率等数值全部由 `tools/calc.py` 确定性重算，不一致即拒绝；⑤ **规则引用校验**：引用的规则 ID 必须存在于知识库且 `verification_status` 允许 | 校验失败≥2 次→L6 降级 |
| L3 事实源原则 | LLM **不持有任何持久状态**；board.yaml / silicon.yaml / constraints.yaml / eprj3 只由确定性代码写入；提案经校验链（proposals → validators → 落盘）才生效 | 与 §5.4 安全写入模式衔接 |
| L4 溯源与可审计 | 每条模型参与的结论记录（模型版本、检索命中、置信度、prompt 指纹）；报告**三分法**呈现：**确定性结论 / 模型提案（已校验）/ 未验证**——评审者一眼可辨证据强度 | 报告评审包（§5.5） |
| L5 评估与回归 | eval 指标新增**幻觉拒绝率**：故意注入不存在料号/伪规则/不合法网络，检验系统拒绝比例；同输入同输出回归（温度与请求缓存），防模型升级导致漂移 | §10.3 / eval 框架 |
| L6 降级链 | 提案校验连续失败→确定性规则引擎（rules_fallback）接管，降级事件如实进报告——**宁可降级，不可编造** | §9 rules_fallback |

**与既有机制的关系**：§5.7 可信知识库（规则即数据）是 L2⑤ 的输入；§5.8 RAG `proposed` 门禁是 L4 的素材侧；§5.12 图一致性校验器是 L2 在图形域的实例；§7 lib_query 是 L2② 的执行通道。

### 5.14 SPICE 电路仿真子系统

定位：闭环复验的第三支柱（ERC/DRC 之外加**电路行为验证**），并兑现阶段 4「仿真对齐」的 `sim_align` 插槽。

**架构**（`hwagent/sim/`）：

- `spice.py`：网表 → SPICE deck **确定性生成器**（器件/网络来自 Netlist Builder 与 parts_cache，参数来自需求规格）
- `models.py`：模型解析——**双轨带溯源**：① 自建理想/行为模型库（R/C/L/LED/二极管/555 行为模型等，本仓库自写，无许可风险，`evidence: behavioral-ideal`）；② 厂商模型经知识库 `components/spice_models/` 记录**来源链接 + 版本 + 校验状态**（是否随仓分发以其许可为准，默认只存链接，`evidence: datasheet-backed`）；**无模型的器件 → 行为级等效或显式标记"不可仿真"，绝不伪造模型**
- `runner.py`：ngspice（BSD 类许可）**外部子进程**驱动 + 输出解析；未安装时跳过并在报告标注"未验证（SPICE：ngspice 缺失）"。**不嵌入 PySpice / SPICEBridge（GPL）**；kicad-happy 的 SPICE skill 仅作检查表内容级参考
- `checks.py`：断言比对（判据来自需求规格，确定性）：DC 工作点电压域合理性、555 振荡频率/占空比 vs t=1.1·R·C 规格、LED 电流 vs 限值

**分析类型（分阶段）**：

- 阶段 1：DC 工作点 + Transient——只仿**模拟子电路**（电源/LED/定时网络）；数字 IC 无模型则划出仿真范围并在报告声明
- 阶段 2：AC 扫频（PDN 阻抗）、容差分析（Monte Carlo）、温度扫描
- 阶段 3：**sim_align 对齐**——Agent 预判（interface-check 规则结论）vs SPICE 结果一致性比对，不一致项进人工复核（§5.10 阶段 4 的落地通道）

**接入与命令**：verify 管线可选关卡（§5.5，模型可用才跑，不可用不阻塞）；`hwagent sim projects/x [--analysis op|tran|ac] [--subckt power|timer]`。

**诚实边界**：SPICE 结论依赖模型质量，报告逐条标注 model provenance（datasheet-backed / behavioral-ideal / 不可仿真）；SPICE 不替代 ERC/DRC/DFM。

---

## 6. 嵌入式软硬件协同子系统（ESS）

定位：以板级模型为唯一事实源的固件生成与验证系统。**与硬件主链路解耦**——硬件三案例不依赖 ESS；ESS 独立验收，失败不阻塞主赛交付。目标是消除两个行业顽疾：① 原理图与固件各维护一套引脚/时钟事实导致的配置漂移；② 换型迁移靠人肉梳理。

### 6.1 ESS 管线

```
板级事实源（唯一）: board.yaml + project.eprj3 网表 + 器件手册(RAG) + 需求/固件规格
        │
        ▼
Silicon Model Builder → silicon.yaml（引脚复用/时钟树/DMA 通道/中断分配/电源时序/RTOS 任务）
        │ 换型时由 Migration Engine 重算（6.5）
        ▼
Target Abstraction（目标适配器）
  ├── stm32     # STM32 HAL/LL（CubeMX 兼容初始化代码形态）；含 h7 子族（S1 FMUv6X 场景，6.7）
  ├── esp32     # ESP-IDF（FreeRTOS）
  ├── zephyr    # devicetree overlay（阶段 2+；DTS 为板级描述参考格式，调研 3.10.1）
  ├── nxp_imxrt # i.MX RT1062（任务计算机/伴生板方向）：NuttX 板级配置生成 — 未来目标，非 S1
  └── linux_rdk # RDK 类 SoC：设备树片段 + GPIO/字符设备（阶段 3，复用 RDK 文档通道）
        │
        ▼
BSP Generator      （时钟/引脚/DMA/IRQ 初始化、链接脚本、启动文件、分区表）
Driver Generator   （GPIO/UART/I2C/SPI/PWM/ADC/CAN/USB；参数来自手册 RAG + silicon.yaml）
Firmware Skeleton  （任务划分/状态机/通信协议骨架；确定性模板生成，LLM 只产出固件规格 JSON）
        │
        ▼
Build Adapters（cmake + arm-none-eabi-gcc / idf.py / west / pio）
Static Analysis（clang-tidy / cppcheck / 可选 MISRA 子集）—— 0 error 门禁
        │
        ▼
HIL & Simulation（Renode/QEMU/Wokwi 仿真优先；实板 SWD(OpenOCD/pyOCD)+串口可选）
测试指标：硬实时（中断延迟/任务抖动）、总线抗干扰（错误注入/恢复）、故障自恢复（看门狗/状态恢复）
        │
        ▼
Migration Engine（换型影响面 → 等效映射 → HAL 适配 → 同一测试套件回归）
```

### 6.2 silicon.yaml 芯片配置模型

```yaml
mcu:
  part: STM32F103C8T6
  family: stm32f1            # 决定目标适配器
  clock_tree:
    sources: {hse: 8MHz}
    sysclk: {freq: 72MHz, source: "PLL(HSE x9)"}
    buses: {AHB: 72MHz, APB1: 36MHz, APB2: 72MHz}
pins:
  - {mcu_pin: PA9,  signal: USART1_TX, mode: AF_PP, alternate: USART1}
  - {mcu_pin: PA10, signal: USART1_RX, mode: INPUT_FLOATING}
  - {mcu_pin: PC13, signal: LED1,      mode: OUTPUT_PP, init: HIGH}
dma:
  - {peripheral: USART1_TX, stream: DMA1_Channel4, direction: M2P, priority: high}
irq:
  - {name: USART1_IRQn, preempt: 3, sub: 0}
  - {name: SysTick_IRQn, preempt: 255}
rtos:
  kernel: FreeRTOS
  tasks:
    - {name: comm, period_ms: 10, wcet_ms: 2.0, priority: 3}
    - {name: ctrl, period_ms: 1,  wcet_ms: 0.3, priority: 5}
power_on_sequence: []
```

生成规则：

- 引脚映射来自 board.yaml 引脚复用表 + eprj3 网表（信号名 ↔ 网络名交叉核对，冲突即阻断）
- 时钟树由器件手册参数 + 外设需求（波特率/采样率）约束求解，不合法组合（如超频/分频越界）显式报错
- DMA/IRQ 分配冲突检测（同一流/向量被两外设占用 → 阻断并给替代方案）
- RTOS 任务表来自固件规格（周期/优先级/WCET 预估），阶段 2 起用测量值回填
- 手册引脚/封装数据优先取结构化**表格**；仅当手册只有引脚**图**时，走图形理解管线（5.12，产物需复核）
- 一切推断项进 assumptions（如手册未给出某参数），报告中标注

### 6.3 BSP/驱动/固件生成与构建门禁

- **生成策略**：确定性模板库（按目标适配器/外设类型组织）+ 参数化填充；**LLM 只产出结构化固件规格**（任务、状态机、IO 绑定、协议字段），不直接写 C 代码
- **BSP 内容**：时钟初始化、GPIO 复用配置、DMA/IRQ 配置、链接脚本、启动文件、分区表（如适用）
- **驱动生成**：按外设模板（轮询/中断/DMA 三种模式）+ 手册参数（波特率范围、时序、去抖）生成，含单元测试桩
- **固件骨架**：任务/状态机/通信协议骨架 + 板级初始化钩子；业务逻辑占位符标注 `TODO(business)`
- **构建门禁**：目标工具链编译通过（0 warning 目标）+ clang-tidy/cppcheck 0 error（MISRA 子集可选）才允许进入 HIL/仿真
- **工具链缺席处理**：启动时检测版本；缺失时 ESS 功能优雅降级并显式标注"未构建"，不伪造成功

### 6.4 软硬件在环（HIL）与仿真闭环

```
验证层级：静态检查 → 仿真（CI 默认） → 实板 HIL（可选） → 长期稳定性（阶段 3）
```

| 测试类 | 方法 | 指标与判据 |
|--------|------|-----------|
| 硬实时响应 | 仿真内 DWT/cycle 计数插桩；实板 GPIO 翻转 + 逻辑分析仪（可选） | 中断延迟上限、任务抖动（max/mean）、周期任务超时次数 = 0 |
| 总线抗干扰 | 注入 UART 帧错误/溢出、CAN 错误帧、I2C NACK；观察重试与恢复 | 错误注入后通信恢复时间、丢帧率、无挂死 |
| 故障自恢复 | 停止喂看门狗/触发 HardFault；观察复位与状态恢复 | 复位时间、状态恢复完整性、恢复后功能自检通过 |
| 业务回归 | 同一套测试用例（pytest 驱动）跨目标复用 | 全部通过；报告按目标分列 |

- **仿真后端**：Renode（Cortex-M 首选）、QEMU、Wokwi（调研提及官方实验性 MCP，阶段 2 适配为可选后端）；仿真后端实现统一 `HilBackend` 接口
- **实板后端**：OpenOCD/pyOCD + 串口（调研 nff/esp-mcp 形态可借鉴）；无实板时报告标注"仅仿真验证"
- 测试套件与工程同目录（`tests/fw/`），换型迁移后原样重跑（6.5）

### 6.5 跨平台换型迁移

```
输入: 当前工程 + 目标主控/外设（如 STM32F103C8T6 → STM32G431CB）
  │
  ▼
影响面分析（silicon.yaml diff）
  ├── 时钟树差异（PLL 参数/总线频率上限/时钟源）
  ├── 引脚重映射（复用功能差异/冲突检测）
  ├── DMA/中断重分配（流/通道数量与映射差异）
  ├── 外设等效（知识库 components/mcu_equivalence/ 等效表；缺失项→显式不支持清单）
  └── RTOS 任务时序影响（优先级/周期/WCET 需复测）
  │
  ▼
自动迁移：silicon.yaml 重算 → BSP/驱动重新生成 → 业务逻辑经 HAL 抽象层适配
  │
  ▼
回归：同一测试套件（6.4）在新目标上重跑 → 报告差异与遗留项
```

**范围阶梯**：

- 阶段 2：同厂跨系列（STM32F1 → G4）与 ESP32（FreeRTOS）第二目标
- 阶段 3：跨架构（ARM ↔ Xtensa ↔ RISC-V），Zephyr/linux_rdk 适配器；系统场景 S1 由 stm32(h7)+px4 支撑（6.7）；nxp_imxrt 为未来独立目标（任务计算机方向）

**原则**：语义差异（外设存在性、时钟能力、DMA 数量）必须显式报告，**不假装迁移成功**；不支持项列入"人工迁移清单"随报告交付。

### 6.6 行业应用样机模板

| 模板 | 内容 | 与现成生态的边界 |
|------|------|----------------|
| **无人机飞控** `hwagent app new drone-fc` | 硬件参考设计（MCU+IMU+气压计+磁力计+PWM/DShot 输出+电源监控）+ 板级配置适配骨架（PX4/ArduPilot board config 方向：引脚/传感器总线/输出映射） | **不自研姿态控制/导航算法**；集成 PX4/ArduPilot；阶段 2 演示板级配置生成 |
| **无人车自动驾驶** `hwagent app new ugv-av` | 感知接口板参考设计（相机/GMSL 或 USB/CAN/以太网/电源）+ ROS2/TROS 节点骨架（传感器驱动节点、底盘控制节点、Nav2 集成）+ 集成文档 | **不自研感知/规划算法**；集成 ROS2/TROS/Nav2（本环境已具备 RDK 文档通道与 ROS 工作区，阶段 2 演示节点骨架） |

交付形态：模板 + 生成器 + 集成文档 + 仿真 demo；样机深度随 ESS 阶段推进，报告中明示"演示级，非量产产品"。飞控方向的**系统级验证场景 S1**（Pixhawk FMUv6X 标准 + STM32H753 + BMI088/ICM-42688-P/ADIS16470 + PX4 板级适配）见 6.7。

### 6.7 系统测试场景 S1：PX4 飞控板（FMUv6X 标准 + STM32H753 + 三域 IMU 集）

**目标**：端到端检验「硬件标准基线上的定制变体 + ESS 板级适配 + PX4 固件构建验证」全链路。这是本项目**最有分量的系统级场景**：飞控对传感器冗余、总线独立性与板级配置正确性要求极严，正好检验我们的约束检查与配置生成能力。

**设计输入**（修正说明：早期版本误将 FMUv6X 主控写作 i.MX RT1062；经 DS-012 官方标准核实，FMUv6X 主控为 STM32H753）：

- **参考基线**：Pixhawk **FMUv6X Standard**（DS-012 rev 0.4.0，2022-12-08）——**STM32H753K**（FMU，2MB Flash/1MB RAM）+ **STM32F103**（IO 协处理器，64KB/20KB），三板堆叠（IMU 板 + FMUM + Base）经 IMU FPC 连接器（34pin，BM20B(0.8)-34DP-0.4V3）与 PAB（DS-010）连接；三冗余域独立 LDO 与电源使能（VDD_3V3_SENSORS1-4_EN @ PI11/PD15/PE7/PG8）；标准中的 Sensor Sets（Rev1~5）、IMU 连接器引脚、Full FMUv6X Pinout 作为**结构化对照数据**入库（`hardware-knowledge/components/px4_fmu/`，每条带 DS-012 出处），不整篇转载标准原文、不提交原始 PDF
- **定制变体（三冗余域保持，用户指定）**：IMU 传感器集 = **BMI088 + ICM-42688-P + ADIS16470**——
  - BMI088：按标准 Rev1/3/5 位于 SPI3（ACCEL CS1 / GYRO CS2，INT1/INT3），不变
  - ICM-42688-P：按标准位于 SPI2（CS1，DRDY2 INT2），不变
  - **ADIS16470 替换 IMU3 槽位**（原 ICM-42649，SPI1 + 独立 CS/DRDY，电源域 1）：ADI 战术级模块，interface-check 必检其接口约束（SCLK 上限约 1MHz 量级、DRDY、独立电源域；精确值以 ADI datasheet 为准入库）；其模块机械尺寸（~42×33mm）与 FMUM 外壳上限（≤31.8×38.8mm，DS-012 Mechanical Design）**冲突**——由 interface-check 暴露，进假设清单并给替代路径（装于 IMU 子板经 FPC 连接 / Base 板 SPI5 外部传感器总线），这正是工具"发现 AI 会漏掉的坑"的价值展示
- **PX4 适配目标**：px4_fmu-v6x 板级配置（`default.px4board` Kconfig、`board_config.h`、`rc.board_sensors`、传感器驱动使能清单）

**硬件侧（走增量改版能力，非从零全自动）**：

- 在 FMUv6X 参考工程上执行 `hwagent revise`：器件替换（IMU3 槽位 ICM-42649 → ADIS16470）、SPI1/CS/DRDY 网络调整、BOM 与约束台账更新——这正是"原工程精准增量改版"核心卖点的系统级展示
- interface-check：SPI 模式/时钟上限按器件 datasheet（含 ADIS16470 SCLK 约束）、**三域总线独立性**（禁止共用 CS/总线、中断引脚冲突检查、电源域使能独立）、IMU 连接器 34pin 引脚符合 DS-012、RC/PWM/CAN/UART 接口规则
- 交付关键子电路（IMU 冗余域 + IMU 连接器）原理图、约束台账、BOM 成本与变更 diff；**不承诺整板高密度高速自动布线**（明示边界：参考基线 + 关键网络修订）

**ESS/PX4 侧**：

- `silicon.yaml`（STM32H753，stm32/h7 族）：HSE 16MHz（PH0/PH1，DS-012 引脚表）、SPI1/2/3/5 分配（ADIS16470/ICM-42688-P/BMI088×2 通道/FRAM）、I2C1~4（GPS/磁力计/气压计/SE050/EEPROM）、CAN1/2、TIM1/3/4/8/12 → FMU_CH1-8、遥测/GPS/Debug UART、eDMA 分配、三域电源使能 GPIO、上电时序；DS-012 未给出的参数（如 SYSCLK 目标频率）→ assumptions 标注，以 STM32H753 datasheet 为准入库
- 生成 PX4 板级配置：`default.px4board`、`board_config.h` 片段、`rc.board_sensors`（三 IMU 含旋转参数与驱动清单）
- 与 PX4 仓库 FMUv6X 板级文件做**结构化 diff**（引脚/Kconfig/启动条目），**未解释差异 = 0** 才算通过
- 构建验证：PX4 工具链下板级配置解析与最小构建（完整 PX4 构建为重量级可选，报告标注）；静态检查 0 error 门禁

**验证与验收**：

| 项 | 判据 |
|----|------|
| 三域 IMU 冗余拓扑 | BMI088/ICM-42688-P/ADIS16470 各占独立总线/CS/中断/电源域；旋转配置与安装标注一致；无总线冲突 |
| ADIS16470 接口约束 | SPI 时钟配置 ≤ datasheet 上限；DRDY/CS 独立；机械尺寸冲突已暴露且给出替代路径（假设清单） |
| DS-012 合规 | IMU 连接器 34pin 引脚、电源域使能、传感器总线分配与标准对照数据一致 |
| 板级配置一致性 | 与 PX4 FMUv6X 参考结构化 diff 无未解释差异 |
| 构建/静态检查 | 配置解析+最小构建通过；静态检查 0 error |
| 仿真/HIL | 无实板：构建+配置单测+SITL 冒烟（通用栈）并标注；有实板：传感器检测、电机输出、看门狗复位测试 |
| 报告 | 变更 diff、假设清单、未验证项、"非量产/非安全认证"声明 |

**阶段**：E3（系统级）；依赖顺序 E1（生成链）→ E2（仿真/迁移）→ S1。与主链路解耦，独立验收；PX4 软件 BSD-3-Clause、NuttX Apache-2.0、DS-012 按 Pixhawk SIG 标准许可使用（仅存约束与对照数据）。

### 6.8 ESS 分阶段与诚实边界

| ESS 阶段 | 内容 | 状态 |
|---------|------|------|
| E1 | silicon.yaml + BSP/驱动/固件生成 + 真实编译 + 静态检查（MCU 最小系统案例） | 阶段 1 加分目标（与主链路解耦，可独立验收） |
| E2 | 仿真测试闭环（实时性/抗干扰/自恢复）+ 同厂跨系列迁移 + ESP32 第二目标 + 行业模板骨架 | 阶段 2 |
| E3 | 跨架构迁移（Zephyr/RISC-V）+ **系统场景 S1（PX4 飞控板，stm32h7+px4，6.7）** + 部分实板 HIL；nxp_imxrt 为未来独立目标 | 阶段 3 |
| E4 | 实板 HIL 矩阵 + 行业样机深入（UGV 节点集成 / 飞控实板联调） | 阶段 3+ |

**诚实边界**（写入 README）：

- 实时性结论以测量为准；不承诺安全认证（DO-178/ISO 26262 不在范围），不宣称量产级
- 无实板时以仿真验证为准并标注"未上实板"；生成固件为骨架+示例业务逻辑，非完整产品
- 行业模板不包含姿态控制/自动驾驶算法自研，算法栈集成现成（PX4/ArduPilot、ROS2/TROS/Nav2）
- 厂商 SDK 使用遵守其许可（ST HAL BSD-3、ESP-IDF Apache-2.0、FreeRTOS MIT）

---

## 7. EDA 接入方案

以**嘉立创EDA专业版（≥4.1.70，实测 4.1.126）**为执行内核，通过其内置 CLI 驱动：

| CLI 能力 | 用途 |
|---------|------|
| `open --headless` | 建立会话（`.eprj3` 文件夹工程双向同步） |
| `invoke` | 调用编辑器扩展 API：**`lib_Device` 查询族（已实测可用：`search` / `getByLcscIds` / `searchByProperties` / `searchBySupplierPart` / `batchSearchDevices` / `fetchSupplierPartDevices`）**、`sch_Drc.check`（ERC）、`pcb_Drc`/`pcb_Dfm.checkDfm`（DRC/DFM）、`sch/pcb_ManufactureData`（BOM/Gerber 导出） |
| `format validate` | `.eprj3` 源文本写前校验（结构/JSON/文档头/必填字段/交叉引用） |
| `doc api` / `doc format` | 运行时查询 API 与格式规范（不依赖记忆） |
| `--mcp stdio\|http` | MCP 服务器模式，对接 AI 编码助手生态 |

EDA 适配器分层：`hwagent/eda/base.py` 定义 `EdaAdapter` 接口，`lceda.py` 为嘉立创实现；KiCad 等开源后端可后续接入做交叉验证（调研中 KiCad MCP 系工具仅作**模式参考**，不嵌入本产品）。

**在线器件库主动查询（lib_query 能力族，已实测 `lib_Device` 系列 API 可用）**：适配器封装四个查询原语——关键词搜索（`search`）、料号精确取（`getByLcscIds`）、属性/规格搜索（`searchByProperties`）、批量查询（`batchSearchDevices`，减少往返）。主动查询场景：① 选型阶段按功能指标搜索多候选并出评分矩阵（价格/库存/封装/生命周期）；② interface-check 超成本/缺货时的**替代料发现**；③ 幻觉防御 L2 **器件存在性校验**（live 查询优先于缓存，见 5.13）；④ 查询结果结构化沉淀 parts_cache 与 components 知识（带 fetched_at 溯源）。降级：无 EDA 会话时只读缓存并在报告标注"未在线核对"；查询失败重试、结果一律写 provenance。

**借鉴的姊妹实现**：easyeda-pro-mcp（npm）验证了"编辑器内置极小扩展只执行 JS + 全部工具逻辑在服务端 + 批量原子提交自动回滚"的可行模式——本项目用 lceda-pro CLI 的 invoke 实现同类能力，并采纳其**原子回滚安全模式**（5.4）与"改 bug 不用重装插件"的架构思路（工具逻辑在 Python 侧，编辑器侧只执行片段）。

**环境要点**：`lceda-pro` 在本环境需以 `env -u ELECTRON_RUN_AS_NODE` 调用——hwagent spawn 时自动清理该变量，用户无感。会话管理：`doctor` 探活、失败重试、用完 `session close`。

---

## 8. 仓库结构

```
HardwareAgent/
├── README.md              # 含 "#嘉立创EDA AI生态热身赛" 标题
├── goal.md
├── pyproject.toml         # pip install -e . (deps: pyyaml/jsonschema/rich/jinja2/httpx/pypdf/jieba; 可选 extra: [skidl])
├── hwagent/               # 主包
│   ├── cli.py             # new / revise / verify / export / status / restore / learn / search / review / eval / board
│   │                      # parts / sim / fw {init,build,check,test,migrate} / app {new}
│   ├── planner/           # llm.py (DeepSeek, OpenAI 兼容) + rules_fallback.py + schema.py
│   ├── board.py           # 板级语义模型（board.yaml 读写与校验）
│   ├── knowledge/         # 知识库加载/检索/出处与证据校验 + interface_check.py + rag/{ingest,extract,index,search}（extract: text/office/ocr/asr/vlm）+ diagram/{layout,classify,block,schematic,validate}（5.12）
│   ├── ledger.py          # 约束台账
│   ├── parts.py           # 选型 + lib_query 主动查询 + parts_cache
│   ├── netlist.py         # 网表构建
│   ├── schgen/            # 原理图生成（符号布局+连线）
│   ├── pcbgen/            # placer.py + router.py + board.py
│   ├── eprj3/             # 日志格式读写 + atoms + 校验
│   ├── safety.py          # checkpoint / 原子提交 / 自动回滚
│   ├── sim/               # [5.14] SPICE：spice.py(deck 生成) + models.py(模型双轨) + runner.py(ngspice) + checks.py(断言)
│   ├── integrations/      # 伴生集成：kicad_happy_kb.py / skidl_export.py / audit_base.py（MCP 客户端预留）
│   ├── eda/               # base.py (适配器接口) + lceda.py（含 lib_query 查询原语）+ session.py
│   ├── ess/               # [ESS] 嵌入式软硬件协同
│   │   ├── silicon.py     # silicon.yaml 模型（引脚/时钟/DMA/IRQ/RTOS）
│   │   ├── targets/       # 目标适配器：stm32 / esp32 / zephyr / nxp_imxrt / linux_rdk
│   │   ├── bspgen.py      # 时钟/引脚/DMA/IRQ 初始化 + 链接脚本 + 启动文件
│   │   ├── drvgen.py      # 外设驱动生成（模板 + 手册参数）
│   │   ├── fwgen.py       # 固件骨架（任务/状态机/协议）
│   │   ├── build.py       # 构建适配器（cmake/idf.py/west/pio）
│   │   ├── static_check.py# clang-tidy / cppcheck / MISRA 子集
│   │   ├── hil.py         # HilBackend：Renode/QEMU/Wokwi 仿真 + 实板 SWD/串口
│   │   ├── migration.py   # 换型影响分析 + 适配 + 回归
│   │   └── verticals/     # drone_fc / ugv_av 行业模板
│   ├── tools/calc.py      # 常驻计算器：功率预算/分压/555定时/去耦建议（借鉴 oh-my-embedded 形态）
│   ├── verify/            # 闭环复验循环 + 指标
│   ├── feedback/          # 评审日志 + 反馈分流
│   └── report/            # HTML 报告
├── hardware-knowledge/    # 知识库（10 目录，见 5.7；含 components/mcu_equivalence/）
├── examples/              # 测试案例（构想输入 + 期望结果说明）
│   ├── case1_blinker/
│   ├── case2_blinker_rev/
│   ├── case3_usb_uart/
│   ├── case4_mcu_min/     # [ESS] STM32 最小系统
│   ├── case5_migration/   # [ESS] 换型迁移
│   └── case6_vertical/    # [ESS] 行业模板（演示级）
├── eval/hidden_cases/     # 隐藏案例评估（框架+示例用例）
├── tests/                 # pytest：单测 + 案例 e2e + ESS 编译/仿真测试
└── docs/
```

---

## 9. CLI 规格

```
hwagent new      "构想" -o projects/x     # 从零生成
hwagent revise   projects/x "追加需求"     # 增量改版（自动 checkpoint）
hwagent verify   projects/x               # 仅闭环复验
hwagent export   projects/x --all [--netlist skidl]   # BOM/Gerber；可选 SKiDL 网表导出
hwagent status   projects/x               # 台账/board.yaml/验证状态
hwagent board    projects/x               # 查看/编辑板级语义模型
hwagent parts    <关键词|--lcsc C123>     # 在线器件库主动查询（lib_query，候选评分矩阵；无会话时读缓存并标注）
hwagent restore  projects/x --to <checkpoint>   # 回滚
hwagent sim      projects/x [--analysis op|tran|ac] [--subckt power|timer]   # SPICE 仿真（ngspice 缺失时标注跳过）
hwagent learn    <url|文件>... [--batch sources.yaml]   # 学习入库（网页/中英文 PDF/MD/TXT；OCR/ASR/Office 为可选 extra）
hwagent search   "查询词"                 # 知识检索（带出处与证据等级）
hwagent validate <路径>... [--kind auto|knowledge|rule|spec|board|ledger|proposal] [--rules <目录>] [--board <文件>] [--json] [--strict]   # schema+证据门禁+L2 引用校验（确定性，无 EDA 会话）
hwagent rules    [--rules <目录>] [--group <组>] [--executable] [--json]   # 规则目录（出处/证据/验证状态）
hwagent check    <board.yaml> [--rules <目录>] [--json] [--strict]   # 接口规则检查（确定性，无 EDA 会话）
hwagent review   projects/x --verdict ok|partial|bad --note … --correction-type spec_gap|reasoning|calculation
hwagent eval     eval/hidden_cases/       # 隐藏案例跑批
# —— ESS ——
hwagent fw init  projects/x --mcu STM32F103C8T6   # 生成 silicon.yaml + BSP/驱动/固件骨架
hwagent fw build projects/x               # 编译（目标工具链）
hwagent fw check projects/x               # 静态检查（0 error 门禁）
hwagent fw test  projects/x --target sim|hil [--suite tests/fw]   # 仿真/实板测试（实时性/抗干扰/自恢复）
hwagent fw migrate projects/x --to STM32G431CB    # 换型迁移 + 回归
hwagent app new  drone-fc|ugv-av -o projects/y    # 行业应用模板
```

> 退出码：`0` 通过；`1` 校验/检查失败（存在 error 级 finding 或被 schema/证据门禁拒绝）；`2` 用法/IO/解析错误；`3` 本切片未实现的 §9 命令。所有命令支持 `--json`（稳定字段，`ensure_ascii=False`）。

全局配置 `~/.config/hwagent/config.yaml`：`llm.base_url` / `llm.api_key`（缺省 DeepSeek；未配置自动降级规则引擎并打印提示）；`ess.toolchain`（工具链路径与版本约束）。

---

## 10. 测试案例与验收标准

### 10.1 测试案例

| 案例 | 命令 | 预期结果 |
|------|------|---------|
| ① 从零生成 | `hwagent new "设计一个5V USB供电的555 LED呼吸灯，成本不超过10元，板子不大于30x20mm" -o projects/blink1` | 工程 5~6 器件；board.yaml 生成（电源域/去耦/定时网络）；接口规则检查全过；ERC/DRC/DFM 全过；Gerber 完整（含钻孔/坐标）；report.html PASS；嘉立创EDA专业版可打开编辑 |
| ② 增量改版 | `hwagent revise projects/blink1 "LED换成RGB三色，并增加停止/启动按键"` | 新增器件（RGB LED + 3 电阻 + 按键 + 上拉）接入网络；555 主电路与锁定板框/位置零改动；checkpoint 生成；报告中显示锁定约束保留清单；复验 PASS |
| ③ 多IC电路 | `hwagent new "USB Type-C转串口模块，用CH340N，带电源指示灯和TX/RX指示灯" -o projects/u2s1` | 连接器+CH340N+指示灯电路全自动布通；UART 交叉/去耦/电平规则检查过；ERC/DRC/DFM 全过；BOM 含 LCSC 料号与成本合计 |
| ④ MCU 最小系统+固件（ESS） | `hwagent new "STM32F103C8T6 最小系统板：LED、按键、UART 日志" -o projects/mcu1 && hwagent fw init projects/mcu1 --mcu STM32F103C8T6 && hwagent fw build projects/mcu1 && hwagent fw check projects/mcu1` | 原理图/PCB/BOM + silicon.yaml（72MHz 时钟树/PLL/GPIO 复用/UART1 DMA+IRQ）；BSP/驱动/固件骨架生成；arm-none-eabi-gcc 编译通过；clang-tidy/cppcheck 0 error；报告含引脚映射与时钟树对照表 |
| ⑤ 换型迁移（ESS） | `hwagent fw migrate projects/mcu1 --to STM32G431CB` | 时钟树/DMA/中断差异清单；silicon.yaml 重算；驱动经 HAL 抽象适配；同一测试套件仿真回归通过；不支持项列入"人工迁移清单" |
| ⑥ 行业样机（ESS，演示级） | `hwagent app new ugv-av -o projects/ugv1`（或 `drone-fc`） | 硬件参考设计 + 板级配置/节点骨架 + 集成文档；仿真 demo 跑通部分链路；报告明示"演示级，非产品" |
| ⑦ 系统测试场景 S1：PX4 飞控板（E3，FMUv6X 标准） | FMUv6X 参考工程上 `hwagent revise` 定制（IMU3 槽位 ICM-42649 → ADIS16470，保持 BMI088/ICM-42688-P）→ `hwagent fw init --mcu STM32H753 --target px4` → `hwagent fw build/check` | 关键子电路（IMU 冗余域+连接器）+ 约束/BOM 变更 diff；silicon.yaml（STM32H753：HSE 16MHz/SPI1-5/I2C1-4/CAN/TIM→FMU_CH1-8/三域电源使能）；PX4 板级配置与 px4_fmu-v6x 参考 diff 无未解释差异；构建/静态检查通过；ADIS16470 SCLK 约束检查过、模块尺寸冲突进假设清单并给替代路径；DS-012 合规（IMU 连接器 34pin/电源域使能）；报告含未验证项（详见 6.7） |

### 10.2 测试分层

- **单元测试**（无需编辑器）：eprj3 读写器、planner 降级、board.yaml 校验、台账、网表、规则检查器（interface-check）、布局/布线器（golden 文件）、safety（原子提交/回滚）、SKiDL 网表导出（golden；未装 skidl 时 skip）、知识导入出处头校验、抽取器接口（text/office/ocr/asr 小样本 fixture；依赖未装时 skip）、图形理解（矢量 PDF 原理图/框图小样本 fixture，golden 图结构与校验结果；依赖未装时 skip）、lib_query 原语（会话 fixture + 缓存降级）、SPICE deck 生成 golden 与结果解析、**幻觉注入**（不存在料号/伪规则/不合法网络必须被 L2 拒绝）
- **ESS 单元测试**：silicon.yaml 校验（时钟合法性/DMA 冲突/IRQ 冲突）、BSP/驱动生成 golden 文件、模板渲染快照
- **ESS 集成测试**：编译 + 静态检查（需工具链，缺失时 skip 并明示）、仿真测试（Renode/QEMU，CI 可跑）、SPICE 集成测试（ngspice 可用时跑；缺失 skip 并明示）
- **系统场景 S1（E3）**：参考基线约束回归 + PX4 板级配置结构化 diff + 构建验证（参考工程/PX4 工具链缺失时 skip 并明示）
- **端到端测试**（需嘉立创EDA）：案例①~③跑真实管线，编辑器 ERC/DRC/DFM 判定 PASS；无编辑器环境自动 skip 并明示
- **CLI 契约测试**：退出码 0/1/2/3 与 `--json` 稳定字段（无需编辑器/网络）
- **验证真实性**：所有 PASS 判定以编辑器/工具链/仿真返回结果为准，工具自身不伪造；回滚、失败与"未验证"项如实进报告

### 10.3 评估指标（采纳多尝试口径）

| 指标 | 定义 | 阶段 1 目标 |
|------|------|------------|
| 一次通过率 | 首轮 verify PASS 的案例比例 | 3/3（硬件）；ESS 独立验收 |
| 多次尝试成功率 | ≤3 轮内 PASS 的比例，**如实报告尝试次数**（不报"单次最好成绩"） | 3/3（硬件） |
| ESS 生成-构建成功率 | silicon.yaml→构建→静态检查全过比例 | 案例④ 1/1 |
| PX4 板级配置一致性（S1） | 与 px4_fmu-v6x 参考的结构化 diff 未解释差异数 = 0 | E3 场景目标 |
| 幻觉拒绝率 | 故意注入不存在料号/伪规则/不合法网络后被 L2 校验拒绝的比例 | eval 注入用例定义；目标 100% 拒绝或进假设清单 |
| 风险检出率 | 隐藏案例中知识库应检出项的实际检出比例 | eval 框架定义并演示 |
| 错误建议率 | 人工评审判定的错误建议占比 | eval 框架定义并演示 |
| 人工评审项 | 接线正确性 / 选型合理性 / BOM 可采购性 / 固件可读性 | 每案例记录评审日志 |

评估纪律：不采用外部做题类基准的自报成绩作宣传（Razavi-Bench 已饱和；商业自报成绩未独立复现）；隐藏案例须脱敏且授权。

---

## 11. 调研结论采纳记录

来源：《硬件AI调研清单-20261209》（调研日期 2026-12-09，50+ 条目）。采纳原则：**模式与知识可借鉴，执行内核保持嘉立创EDA（比赛要求）**。

| 调研结论/条目 | 采纳方式 | 位置 |
|--------------|---------|------|
| B 层板级语义模型生态空白（Zephyr DTS/PlatformIO 只服务固件；无 AI 侧通用 schema） | 自建 `board.yaml`，作为核心差异化；Zephyr DTS 作为板级描述格式参考 | 5.2 / F9 / 6.1 |
| 原理图写入是文件级操作（KiCad IPC 覆盖 PCB 至 v11） | 确认文件直写优先路线 | 1.2 / 4.1 |
| 学习型布线落后规则型路由器（PCBWorld；JLCPCB 实测最终自写网格布线器） | 自研网格 A\* 规则布线器为主 | 5.6 |
| easyeda-pro-mcp 批量原子提交 + 自动回滚 | 采纳为写入安全模式 | 5.4 / F10 |
| easyeda-pro-mcp 架构（编辑器侧极小扩展 + 服务端全部逻辑） | 采纳：Python 侧全部逻辑，invoke 只执行片段 | 7 |
| ProtoFlow checkpoint 回滚 + 边写边查 | 采纳 | 5.3 / 5.4 / 5.5 |
| kicad-happy `datasheet-backed` trust gate；11 skills（PDF 原理图/SPICE/44 条 EMC/手册抽取） | 采纳证据等级标签；其 EMC 规则清单作一阶检查表参考（MIT，可参考） | 5.7 / F4 |
| SheetsData `interface-check`（电平/时序/上拉/电平转换）与 `check_design_fit` | 采纳为 interface-check 规则组 | 5.7 / F3 |
| oh-my-embedded 5 个常驻计算器（功率/分压/阻抗/引脚映射/去耦） | 采纳为 `tools/calc.py`；引脚映射检查归入 board.yaml/silicon.yaml | 8 / F9 / 6.2 |
| SKiDL：LLM 输出结构化代码而非自然语言；可 diff/可 ERC/可回归 | 采纳结构化中间产物原则；并做可选网表交叉验证 | 1 原则① / 5.11 |
| PCBWorld-Bench 多尝试成功率口径；99 块 D3-A 零样本回归思路 | 采纳评估口径；回归集扩展列为阶段 2 | 10.3 / F8 |
| PCB-QA：PCB 文件表示方式显著影响 LLM 理解 | 采纳"面向模型结构化表示"原则 | 5.8 |
| circuit-recognition（10 类器件 YOLO+SAM+OCR）、SINA（连通域+VLM 位号指派、交叉点/跨接判定） | 原理图理解管线的形态参考与评估对标（不嵌入代码）；交叉点误判列为经典错误源 | 5.12 |
| Zephyr Board Porting/devicetree（板级描述现成格式） | ESS Zephyr 目标适配器的 DTS overlay 参考 | 6.1 / 6.5 |
| Wokwi MCP（官方实验性）、nff（真板/串口 MCP） | ESS 仿真/实板 HIL 后端候选（阶段 2），`HilBackend` 接口预留 | 6.4 |
| 一阶估算精度约 5~10%，非场求解器 | 写入诚实边界 | 5.10 |
| Razavi-Bench 饱和（98.33%）；"会做题"≠"会设计" | 不做题类分数宣传 | 1.2 / 10.3 |
| 20~50 条高频接线规则优先 | 阶段 1 目标 25 条起 | 5.7 |

### 11.1 许可与依赖纪律

| 类别 | 调研示例 | 本项目用法 |
|------|---------|-----------|
| 宽松（MIT/BSD/Apache） | kicad-happy（MIT）、JLC2KiCad_lib（MIT）、SKiDL（MIT）、ngspice（BSD 类）、本仓库依赖库（pyyaml/jsonschema/rich/jinja2/httpx/pypdf/jieba 均为宽松许可） | 可集成/可参考，保留声明；ngspice 以外部进程调用，PySpice（GPL-3.0）不嵌入 |
| 厂商 SDK | ST HAL（BSD-3）、ESP-IDF（Apache-2.0）、FreeRTOS（MIT） | 生成的 BSP/驱动代码按其许可链接/分发，保留声明 |
| 厂商 SPICE 模型 | TI/ADI 等器件模型（许可各异） | 默认只存来源链接+版本+校验状态，是否随仓分发以其许可为准（5.14） |
| 传染（GPL/AGPL） | easyeda2kicad.py（AGPL）、SPICEBridge（GPL-3.0）、PCBWorld 布线引擎（GPL-3.0）、kicad-mcp-pro（AGPL） | **不嵌入本产品**；仅作研究参考 |
| 闭源商业 | Konnect-EDA、Altium MCP、SheetsData 服务、Inductive/Flux/ProtoFlow | 只作形态参考，不依赖 |
| 无许可证 | Seeed kicad-mcp-server、nexar-mcp 等 | 默认不用；商用前必须澄清 |
| 知识内容（版权） | datasheet / 原厂 design guide | 知识库只存"自写规则 + 出处链接 + 必要摘录"，不整篇转载；入仓内容须为自写或授权 |
| 公开参考设计/标准 | PX4（BSD-3-Clause）、DS-012 Pixhawk Autopilot v6X Standard（Pixhawk SIG，rev 0.4.0） | 仅存约束与对照数据（结构化 YAML 带出处），不整篇转载、不提交原始 PDF；生成产物保留出处声明 |
| 嘉立创EDA CLI | 客户端 EULA | 以外部程序方式调用，不逆向不分发 |

### 11.2 1000+ 星 MCP/Skill 集成决策

筛选原则：星数只是入围门槛；**相关性、许可证、维护状态优先**（如已停更的 528★ 项目不选、闭源商业不可依赖）。集成方式：内容级（知识导入）> 进程级（可选外部命令）> 运行时强依赖（禁止）。

| 工具 | 星数 | 许可 | 定位 | 决策与方式 |
|------|------|------|------|-----------|
| mixelpixx/KiCAD-MCP-Server | 3,851 | MIT（维护模式） | KiCad 全流程 MCP | 不设运行时依赖；阶段 2 经 `EdaAdapter` 接 KiCad 后端做交叉验证 |
| neka-nat/freecad-mcp | 3,663 | MIT | FreeCAD 机械 | 阶段 2+ 的 F 层外壳路径，外部进程调用，非嵌入 |
| aklofas/kicad-happy | 1,960 | MIT | 设计审查 Skill（11 skills） | **阶段 1 集成（内容级）**：EMC 一阶/手册陷阱/评审检查表适配导入 knowledge/verification，带出处与 MIT 声明；可执行子集原生实现（5.11） |
| easyeda2kicad.py | 1,799 | AGPL-3.0 | LCSC→KiCad 库转换 | **不嵌入**（AGPL 传染）；仅文档提示用户可自行安装做逐件核对 |
| SKiDL | 1,749 | MIT | Python 网表描述 + ERC | **阶段 1 集成（可选进程级）**：`export --netlist skidl` 导出可 diff 网表脚本；`[skidl]` extra 安装后跑独立连通性交叉验证（5.11） |
| 原 Konnect（已归档） | 1,466 | AGPL-3.0 | KiCad AI 代理 | 不集成；仅审查工具形态参考 |

---

## 12. README 要求

- 首部含标题 `# 嘉立创EDA AI生态热身赛`
- 四段式项目简述（场景痛点/核心功能/EDA 接入/交付验证）
- 安装步骤：Python 3.10+、嘉立创EDA专业版 ≥4.1.70、`pip install -e .`、可选 LLM Key 配置；ESS 可选工具链（arm-none-eabi-gcc/Renode/OpenOCD）
- 每个案例：运行命令 + 预期结果（产物路径、验证结论、报告要点）
- 架构图、board.yaml/silicon.yaml 与知识库/RAG 说明、图形/原理图学习管线（图→图结构+一致性校验）、约束台账示例、能力阶梯（硬件 + ESS）与诚实边界声明、许可纪律
- ESS 快速上手：从原理图到固件的完整命令序列（案例④）
- 比赛要求映射表（goal.md 各条 → 交付物位置）

---

## 13. 风险与缓解

| 风险 | 缓解 |
|------|------|
| `.eprj3` 格式细节逆向偏差 | `doc format` 官方参考 + `format validate` 写前校验 + 编辑器打开实测，三层兜底 |
| 布线器对复杂电路不收敛 | 案例电路选型保守（555/CH340N）；rip-up-retry；多尝试成功率如实报告；失败项不粉饰 |
| LLM 不可用/无 Key | 确定性规则引擎降级，全链路测试不依赖网络 |
| **LLM 幻觉（编造料号/引脚/规则/数值）** | **§5.13 六层防御**：Schema 强约束提案 + L2 确定性校验（lib_query live 存在性/引脚比对/数值重算/规则引用校验）+ 事实源原则（LLM 不落盘）+ 溯源三分法 + 幻觉拒绝率评估 + 降级链 |
| 模型能力依赖（复杂任务需强模型，小模型会退化） | 结构化规格约束 LLM 输出空间；关键判定全部由确定性检查器/编辑器完成，模型只提供候选 |
| SPICE 模型缺失/质量差（数字 IC 无模型、厂商模型许可受限） | 模型双轨（自建理想模型 + 带出处厂商模型）；无模型显式标记"不可仿真"，行为级等效需标注；SPICE 关卡可选不阻塞；结论逐条标 provenance |
| 编辑器会话不稳定 | `doctor` 探活、超时重试、会话清理；单测不依赖会话 |
| 中英文 PDF 抽取质量 | pdftotext/pypdf 双路；抽取失败显式列出（报告"未入库文件"），不静默吞掉 |
| 许可证污染 | 11.1 许可纪律表；GPL/AGPL 不嵌入；依赖全部为宽松许可 |
| 版权内容风险 | 知识库只存规则+出处+必要摘录；隐藏案例须脱敏且授权 |
| 评估过度宣传 | 只用自建评估指标；如实报告多尝试成功率；不用外部做题类基准 |
| 伴生集成上游漂移（kicad-happy/SKiDL 版本变化、KiCad MCP 维护模式） | 知识快照记录上游版本/commit 并带出处；可选依赖锁定最低版本；外部工具失败仅降级不阻塞主链路 |
| 媒体学习质量（ASR 口误、OCR 识别错、视觉模型臆读） | 低置信进复核队列不静默采用；一切 `proposed` 门禁；关键结论须回查时间码/页码原文 |
| 视频平台 ToS 与版权 | 只处理用户提供/授权内容；遵守平台 ToS；只存要点+摘录+出处，不整篇转载文稿 |
| 图形/视觉理解出错（符号误检、交叉点误判、VLM 臆读） | 图一致性校验器强制（每网≥2引脚/无悬空网标/位号唯一/引脚数比对）；双通道交叉（矢量/规则 vs 视觉）；低置信人工复核；结构化源优先不依赖视觉 |
| ESS 工具链不可用（arm-none-eabi-gcc/Renode/OpenOCD 版本差异） | 启动时版本检测；缺失时优雅降级并标注"未构建/未测试"；文档锁定版本并提供容器化说明 |
| 生成固件正确性/安全性 | 编译+静态检查 0 error 门禁；仿真/实板测试门禁；明确非量产级、无安全认证 |
| 换型语义差异（DMA/时钟数量、外设存在性） | `mcu_equivalence` 等效表 + 显式"不支持清单/人工迁移清单"；失败不假装成功 |
| 行业期望管理 | 模板=参考设计+板级配置/节点骨架+文档；算法栈集成现成；报告明示"演示级" |
| PX4 构建重量级与工具链复杂（NuttX 工具链、构建耗时） | 配置解析+最小构建+结构化 diff 为主，完整构建可选并标注；工具链缺失 skip 明示；绝不伪造构建结果 |

---

## 14. 已确认决策记录

| 决策点 | 结论 |
|--------|------|
| AI 层 | 可插拔 LLM（默认 DeepSeek）+ 确定性降级 |
| 技术栈 | Python 主控 + JS 片段驱动 EDA（`invoke --code-file`） |
| PCB 策略 | 自研确定性布局布线 + 编辑器自动布线为辅 |
| 测试案例 | 硬件：555 闪灯从零生成 / 同工程增量改版 / CH340N USB 转串口；ESS：STM32 最小系统+固件 / 换型迁移 / 行业模板（演示级） |
| 交付形态 | `hwagent` CLI + HTML 报告 |
| 架构 | 混合模式（方案 C）：构造走文件、验证走编辑器 |
| 知识层 | 可信知识库（9+1 目录、规则 Schema 带溯源与证据等级）+ RAG（中英文 PDF/网页，proposed→verified 分级） |
| 板级模型 | `board.yaml` 为阶段 1 核心资产（调研 B 层生态空白 = 差异化护城河） |
| 写入安全 | checkpoint + 原子提交 + 自动回滚（采纳 easyeda-pro-mcp / ProtoFlow 模式） |
| 反馈 | 评审日志四元组 + 三类修正分流 + 隐藏案例评估框架 |
| 能力定位 | 四阶能力阶梯，本次交付阶段 1 全链路 + 高阶 Schema 预留 |
| 调研采纳 | 文件级写入与规则布线器获实证支持；采纳 kicad-happy 证据标签、SheetsData interface-check、oh-my-embedded 计算器、SKiDL 结构化中间产物、PCBWorld 多尝试指标（第 11 节） |
| 伴生集成 | 1000+ 星工具按"内容级 > 进程级 > 禁止强依赖"接入：kicad-happy(MIT) 知识导入、SKiDL(MIT) 可选交叉验证；KiCad MCP/FreeCAD 阶段 2 预留；AGPL 不嵌入（5.11 / 11.2） |
| 学习媒介 | 文档（阶段 1，网页/PDF/MD/TXT）→ 视频/音频/扫描件（阶段 2，ASR/OCR 可选 extra，字幕优先）→ 视觉模型读图（阶段 3）；一切媒体知识 `proposed` 门禁 + 时间码/页码溯源；规则草案只能经评审升级（5.8） |
| 图形理解 | 结构化源优先（eprj3 原子/文本层不经过视觉）；图→图结构 + 一致性校验器强制（不靠模型自觉）；矢量路径优先、视觉兜底；阶段 2 矢量 PDF/框图/表格，阶段 3 栅格照片（5.12） |
| ESS 事实源 | 板级模型（board.yaml + eprj3 网表 + 手册 RAG）为硬件与固件唯一事实源，防原理图/固件漂移 |
| ESS 生成策略 | 确定性模板生成 BSP/驱动/固件骨架；LLM 只产出结构化固件规格；编译+静态检查+仿真/HIL 门禁 |
| ESS 目标序 | STM32(HAL) 首目标 → ESP-IDF(FreeRTOS) 第二目标 → Zephyr / linux_rdk(RDK) 预留；迁移先同厂跨系列、后跨架构 |
| ESS 验证 | 仿真优先（Renode/QEMU/Wokwi，CI 可跑），实板 HIL 可选；实时性以测量为准；不承诺安全认证 |
| 行业模板 | 飞控=PX4/ArduPilot 板级配置适配方向；UGV=ROS2/TROS+Nav2 节点骨架；不自研姿态控制/自驾算法；演示级交付 |
| 系统场景 S1 | PX4 飞控板（**DS-012 FMUv6X 标准：STM32H753 + STM32F103 IO**；IMU 集 = BMI088 + ICM-42688-P + **ADIS16470**，三冗余域保持，用户指定）：FMUv6X 参考工程增量改版 + stm32(h7)/px4 板级配置生成 + diff/构建验证；ADIS16470 尺寸冲突由 interface-check 暴露并给替代路径；不承诺整板高速自动布线；E3 阶段（6.7）；RT1062 保留为未来目标（任务计算机方向） |
| 幻觉防御 | LLM 输出=待验证提案，永不直接落盘；六层防御（输入约束/确定性校验/事实源/溯源三分法/拒绝率评估/降级链），LLM 幻觉靠架构解决不靠提示词（5.13） |
| SPICE | ngspice（BSD 类）外部内核子进程调用；PySpice/SPICEBridge（GPL）不嵌入；模型双轨带溯源（自建理想 + 厂商链接），无模型显式"不可仿真"；阶段 1 DC+瞬态，阶段 3 sim_align 对齐（5.14） |
| 在线器件库 | lib_Device 查询族（已实测可用）封装为 lib_query 四原语；用于选型评分/替代料发现/幻觉防御存在性校验；live 优先、缓存降级并标注（7） |
| 知识沉淀 | interfaces/ 按域组织 power/fpga/arm 三组规则模板：阶段 1 交付 ARM 最小系统+电源基础（服务案例①③④），FPGA 组仅 Schema+模板（不宣称可用） |
