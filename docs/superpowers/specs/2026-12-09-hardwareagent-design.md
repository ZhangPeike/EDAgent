# HardwareAgent 设计文档

- **日期**: 2026-12-09
- **比赛**: 嘉立创EDA AI生态热身赛
- **状态**: 已与需求方逐节确认
- **关联**: [goal.md](../../../goal.md)

---

## 1. 概述

**HardwareAgent** 是一个硬件设计智能体：从一句产品构想出发，自动拆解功能指标、器件选型、成本与结构约束，端到端生成**可编辑**的嘉立创EDA工程（原理图、PCB、BOM 与全套制造文件）；用户追加或变更需求后，在原工程上精准完成**增量改版**，完整保留已锁定的设计约束，并**闭环复验**电气规则（ERC）、可制造性（DFM）与受影响的关键指标。

设计哲学（三条不动摇的原则）：

1. **AI 只做拆解，不做画图**——LLM 输出结构化需求规格（JSON Schema 约束），原理图/PCB 生成全部为确定性代码，保证测试可复现。
2. **可信知识库**——规则的唯一来源是带溯源（来源、适用范围、验证状态）的结构化知识工件；缺失信息时标记假设并请求补充，绝不编造约束。
3. **编辑器做裁判**——文件直写负责快速确定性构造，嘉立创EDA编辑器负责最终裁决（ERC/DRC/DFM/导出），两条路径互为校验。

---

## 2. 场景与痛点

硬件开发前期存在大量机械重复劳动：需求拆解、器件选型、原理图绘制、PCB 布局布线、导出制造文件——一个简单模块动辄占用工程师数小时到数天。需求变更（换器件、加功能、缩成本）后，工程师要在工程里手工找到所有受影响位置逐一修改，容易漏改约束（板框尺寸、已锁定布局、限价等），导致设计反复、交付延期。

更深层的痛点：设计知识散落在个人经验、论文网页和"某块板能工作"的个案里，**不可检索、不可追溯、不可复用**。AI 辅助设计若直接喂数据，会自信地编造规则。本产品面向硬件原型验证与简单模块设计环节，把「构想→工程→改版→复验→评审→沉淀」闭环自动化。

---

## 3. 核心功能

| # | 功能 | 说明 |
|---|------|------|
| F1 | **构想→工程** | 一句产品描述 → 功能指标（电压/功耗/接口）、器件选型（对接立创商城料号）、成本与结构约束（板框/层数/限价）→ 端到端生成可编辑 `.eprj3` 工程：原理图（符号+连线+网络标号）、PCB（布局+布线）、BOM、Gerber 等全套制造文件 |
| F2 | **增量改版** | 追加需求后，基于约束台账精准 diff 受影响区域，只改动未锁定部分；锁定约束（板框尺寸、器件位置、选型、限价）完整保留，触碰锁定约束时阻断并请求用户解锁 |
| F3 | **闭环复验** | 改版/生成后自动重跑编辑器 ERC/DRC/DFM、网表比对、未连接检查与关键指标（BOM 成本、板面积、功耗）复算；不达标自动修正再验（≤3 轮），输出含评审包的 HTML 报告 |
| F4 | **可信设计知识库** | 规则工件含适用范围、来源、验证状态；缺失信息标记假设（Assumptions）并请求补充；RAG 学习的网页/本地内容只能以 `proposed` 状态入库 |
| F5 | **RAG 学习** | `hwagent learn` 支持网页 URL 与本地文件（中文 PDF、英文 PDF、MD、TXT），清洗分块+溯源入库，BM25（jieba 中文分词）+可选 embedding 检索；检索命中作为参考素材（带出处）进入规划上下文，不直接当可执行约束 |
| F6 | **机器可执行约束链** | 约束模型覆盖：层叠与回流、传输线阻抗、拓扑、分组时序预算、SerDes、串扰/EMC、电源完整性（PDN 目标阻抗/去耦）、可制造性——本次交付阶段 1 子集全链路，高阶 Schema 预留 |
| F7 | **评审反馈闭环** | 工程师评审标记（正确/部分错误/严重错误）+修正理由入库：规范缺失→知识库规则草案；推理问题→案例库+SFT 样本素材；计算错误→工具脚本修复记录；评审日志四元组（需求/输出/修正/结果）长期构成训练集素材 |
| F8 | **隐藏案例评估** | `hwagent eval` 对脱敏历史案例跑批，统计风险检出率、错误建议率（本次交付评估框架+示例用例） |

---

## 4. 系统架构

### 4.1 混合模式管线（已确认：方案 C）

```
构想 + 追加需求
    │
    ▼
Planner (LLM, DeepSeek 默认 / OpenAI 兼容端点可插拔; 降级→确定性规则库)
    │ 结构化需求规格 (JSON Schema)     ──缺失信息──▶ Assumptions 假设清单
    ▼
Knowledge Resolver ◀──▶ hardware-knowledge/ (规则检索、出处校验、RAG 命中)
    │ 机器可执行约束集 + 选型规则
    ▼
Constraint Ledger (constraints.yaml: 锁定约束台账)
    │
    ▼
Part Selector ──(一次 headless 会话, LCSC 料号→parts_cache)──▶ Component DB (JSON)
    │
    ▼
Netlist Builder (纯 Python) → Schematic Writer (文本直写 .esch2)
    → PCB Writer (布局器 placer + 布线器 router, .epcb2)
    → lceda-pro format validate (写前校验)
    │
    ▼
EDA Session (headless): ERC / DRC / DFM / 网表比对 / BOM / Gerber 导出   [嘉立创EDA]
    │
    ▼
Verify Loop (≤3 轮: 失败分类→确定性修复→复验; 3 轮仍败→如实报告)
    │
    ▼
Report (HTML 评审包) + 工程目录 (.eprj3 + BOM + Gerber + 台账 + 报告)
```

### 4.2 产物工程目录

```
projects/blink1/
├── project.eprj3/        # 嘉立创EDA文件夹工程（可编辑、Git 友好）
├── constraints.yaml      # 约束台账
├── requirements.yaml     # 需求规格（AI 拆解产物，含假设清单）
├── reviews/              # 评审日志（四元组）
├── parts_cache/          # 器件数据缓存（LCSC 料号→符号/封装/引脚）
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

### 5.2 增量改版算法（六步）

1. **需求解析** → 变更意图（add/remove/modify 功能项）
2. **知识解析** → 映射到设计实体（器件/网络/约束），规则出处校验
3. **冲突检测** → 触碰 `locked` 约束？→ 阻断并报告，请求用户解锁（绝不静默修改锁定约束）
4. **最小编辑计划** → 只列受影响实体
5. **增量应用** → `.eprj3` 日志式格式：对受影响图元追加新 ticket 记录，其余文件字节不动（Git diff 可读）
6. **闭环复验** → 重跑 ERC/DRC/DFM + 受影响指标（成本增量/板面积/功耗）

### 5.3 闭环复验（Verify Loop）

```
format validate → ERC → DRC → DFM → 网表比对 → 未连接检查 → 指标门槛 (成本≤限价/面积≤限值)
     │ 全过 → PASS
     ├ 有失败 → 错误分类 → 确定性修复策略（间距违规→重布；未连通→重走线；
     │         超成本→按知识库替代规则换料）→ 复验，≤3 轮
     └ 3 轮仍失败 → 如实报告失败项+根因（不粉饰）
```

HTML 报告含评审包要素：验证结果矩阵、锁定约束保留清单、变更 diff、未验证项、假设清单、评审历史。

### 5.4 布局布线器（确定性）

- **布局**: 接口器件锚定板边、按功能簇分组、去耦电容贴近 IC、规则来自知识库
- **布线**: 网格 A\* 迷宫布线（双层：顶层信号+底层信号，电源/地覆铜），障碍图含焊盘/过孔/禁区，设计规则（线宽/间距/孔径）取自 stackup 知识，按关键度排序，rip-up-retry 兜底
- **编辑器布线的定位**: 仅作人工兜底——自研布线器 3 轮仍未连通时，工程交付用户在编辑器内布线，报告中如实列出未连通网络；该路径不进自动化链路（阶段 1）

### 5.5 可信设计知识库

```
hardware-knowledge/
├── standards/      # 设计规范、命名、图框、评审归档标准
├── components/     # 选型规则、参考设计、生命周期/采购风险
├── libraries/      # 受控符号、封装、引脚映射、库校验记录
├── interfaces/     # USB/UART/I2C/… 接口设计指南（低速先行，高速模板预留）
├── stackups/       # 板材、层叠、铜厚、阻抗、厂家能力
├── constraints/    # 拓扑/间距/阻抗/过孔/区域规则模板（机器可执行）
├── verification/   # ERC/DRC/DFM/bring-up 检查表
├── cases/          # 脱敏案例：问题单、改版原因、实测结论
└── references/     # RAG 学习池（proposed 状态素材）
```

规则 Schema 统一元数据：`applies_to`（接口/芯片/层叠）、`source`（原厂 design guide / datasheet / 实测报告；绝不收"听说能跑"）、`verification_status`（verified / tested / proposed）、`scope`。**规则即数据**，Agent 执行时只引用有出处的规则。

### 5.6 RAG 学习子系统

- **命令**: `hwagent learn <url|文件>...`、`hwagent search "<查询>"`、`hwagent learn status`
- **抽取链**: 网页（HTML→文本）；本地 PDF（中英文文本层：`pdftotext` 优先、pypdf 兜底；扫描件提示需 OCR，不静默丢弃）；MD/TXT 直读
- **索引**: BM25/TF-IDF（零外部依赖、可复现），中文分词 jieba，英文按词切分；可选 embedding（OpenAI 兼容 API，配置了才启用）
- **可信分级**: 网络来源内容永远以 `proposed` 入库，仅可被检索引用；工程师评审或附原厂出处后升级 `verified`——"来源不明不入生产库"由机制强制

### 5.7 评审反馈闭环

```
hwagent review projects/blink1 --verdict partial --note "R3阻值选大了" --correction-type spec_gap
```

| 修正类型 | 入库去向 | 处理 |
|---------|---------|------|
| spec_gap（规范缺失） | 知识库新增规则工件 | `proposed` 状态规则草案，验证后升级 |
| reasoning（推理习惯） | `cases/` + `sft/` 样本目录 | 记录四元组（需求/输出/修正/结果） |
| calculation（计算错误） | 工具脚本修复记录 | 附复现输入 |

### 5.8 分阶段能力验证

| 阶段 | 范围 | 状态 | 晋级门槛 |
|------|------|------|---------|
| 1 基础 | 电源/LED/低速接口；选型、BOM、引脚分配 | ✅ 本次交付（3 案例） | ERC/DRC/DFM 全过 + 评审通过率 ≥90% |
| 2 中级 | USB2.0/普通差分/时钟；叠层、阻抗、回流、端接 | 架构就绪（Schema/stackup/模板支持） | 约束链可执行 + 阻抗计算接入 |
| 3 高速 | DDR/PCIe/SerDes；等长/拓扑/PDN/跨分割 | Schema 预留 | 分组时序预算引擎 + 场求解器接入 |
| 4 仿真对齐 | Agent 预判 vs SI 仿真对比 | verify 层留 `sim_align` 插槽 | 风险判断一致率指标定义 |

**诚实边界声明**（写入 README）：本次交付实现阶段 1 全链路；阶段 2~4 交付 Schema、模板与门槛定义，不是可用功能。

---

## 6. EDA 接入方案

以**嘉立创EDA专业版（≥4.1.70，实测 4.1.126）**为执行内核，通过其内置 CLI 驱动：

| CLI 能力 | 用途 |
|---------|------|
| `open --headless` | 建立会话（`.eprj3` 文件夹工程双向同步） |
| `invoke` | 调用编辑器扩展 API：`lib_Device.getByLcscIds`（按料号取器件）、`sch_Drc.check`（ERC）、`pcb_Drc`/`pcb_Dfm.checkDfm`（DRC/DFM）、`sch/pcb_ManufactureData`（BOM/Gerber 导出） |
| `format validate` | `.eprj3` 源文本写前校验（结构/JSON/文档头/必填字段/交叉引用） |
| `doc api` / `doc format` | 运行时查询 API 与格式规范（不依赖记忆） |
| `--mcp stdio\|http` | MCP 服务器模式，对接 AI 编码助手生态 |

EDA 适配器分层：`hwagent/eda/base.py` 定义 `EduAdapter` 接口，`lceda.py` 为嘉立创实现；KiCad 等开源后端可后续接入做交叉验证。

**环境要点**：`lceda-pro` 在本环境需以 `env -u ELECTRON_RUN_AS_NODE` 调用——hwagent spawn 时自动清理该变量，用户无感。会话管理：`doctor` 探活、失败重试、用完 `session close`。

---

## 7. 仓库结构

```
HardwareAgent/
├── README.md              # 含 "#嘉立创EDA AI生态热身赛" 标题
├── goal.md
├── pyproject.toml         # pip install -e . (deps: pyyaml/jsonschema/rich/jinja2/httpx/pypdf/jieba)
├── hwagent/               # 主包
│   ├── cli.py             # new / revise / verify / export / status / learn / search / review / eval
│   ├── planner/           # llm.py (DeepSeek, OpenAI 兼容) + rules_fallback.py + schema.py
│   ├── knowledge/         # 知识库加载/检索/出处校验 + rag/ (learn/index/search)
│   ├── ledger.py          # 约束台账
│   ├── parts.py           # 选型 + parts_cache
│   ├── netlist.py         # 网表构建
│   ├── schgen/            # 原理图生成（符号布局+连线）
│   ├── pcbgen/            # placer.py + router.py + board.py
│   ├── eprj3/             # 日志格式读写 + atoms + 校验
│   ├── eda/               # base.py (适配器接口) + lceda.py + session.py
│   ├── verify/            # 闭环复验循环 + 指标
│   ├── feedback/          # 评审日志 + 反馈分流
│   └── report/            # HTML 报告
├── hardware-knowledge/    # 知识库（9 目录，见 5.5）
├── examples/              # 3 测试案例（构想输入 + 期望结果说明）
│   ├── case1_blinker/
│   ├── case2_blinker_rev/
│   └── case3_usb_uart/
├── eval/hidden_cases/     # 隐藏案例评估（框架+示例用例）
├── tests/                 # pytest：单测 + 3 案例 e2e
└── docs/
```

---

## 8. CLI 规格

```
hwagent new      "构想" -o projects/x     # 从零生成
hwagent revise   projects/x "追加需求"     # 增量改版
hwagent verify   projects/x               # 仅闭环复验
hwagent export   projects/x --all         # BOM/Gerber
hwagent status   projects/x               # 台账/验证状态
hwagent learn    <url|文件>...            # RAG 学习入库
hwagent search   "查询词"                 # 知识检索
hwagent review   projects/x --verdict ok|partial|bad --note … --correction-type spec_gap|reasoning|calculation
hwagent eval     eval/hidden_cases/       # 隐藏案例跑批
```

全局配置 `~/.config/hwagent/config.yaml`：`llm.base_url` / `llm.api_key`（缺省 DeepSeek；未配置自动降级规则引擎并打印提示）。

---

## 9. 测试案例与验收标准

| 案例 | 命令 | 预期结果 |
|------|------|---------|
| ① 从零生成 | `hwagent new "设计一个5V USB供电的555 LED呼吸灯，成本不超过10元，板子不大于30x20mm" -o projects/blink1` | 工程 5~6 器件；ERC/DRC/DFM 全过；Gerber 完整（含钻孔/坐标）；report.html PASS；嘉立创EDA专业版可打开编辑 |
| ② 增量改版 | `hwagent revise projects/blink1 "LED换成RGB三色，并增加停止/启动按键"` | 新增器件（RGB LED + 3 电阻 + 按键 + 上拉）接入网络；555 主电路与锁定板框/位置零改动；报告中显示锁定约束保留清单；复验 PASS |
| ③ 多IC电路 | `hwagent new "USB Type-C转串口模块，用CH340N，带电源指示灯和TX/RX指示灯" -o projects/u2s1` | 连接器+CH340N+指示灯电路全自动布通；ERC/DRC/DFM 全过；BOM 含 LCSC 料号与成本合计 |

测试分层：

- **单元测试**（无需编辑器）：eprj3 读写器、planner 降级、台账、网表、布局/布线器（golden 文件）
- **端到端测试**（需嘉立创EDA）：3 案例跑真实管线，编辑器 ERC/DRC/DFM 判定 PASS；无编辑器环境自动 skip 并明示
- **验证真实性**：所有 PASS 判定以编辑器返回结果为准，工具自身不伪造

---

## 10. README 要求

- 首部含标题 `# 嘉立创EDA AI生态热身赛`
- 四段式项目简述（场景痛点/核心功能/EDA 接入/交付验证）
- 安装步骤：Python 3.10+、嘉立创EDA专业版 ≥4.1.70、`pip install -e .`、可选 LLM Key 配置
- 每个案例：运行命令 + 预期结果（产物路径、验证结论、报告要点）
- 架构图、知识库与 RAG 说明、约束台账示例、能力阶梯与诚实边界声明
- 比赛要求映射表（goal.md 各条 → 交付物位置）

---

## 11. 风险与缓解

| 风险 | 缓解 |
|------|------|
| `.eprj3` 格式细节逆向偏差 | `doc format` 官方参考 + `format validate` 写前校验 + 编辑器打开实测，三层兜底 |
| 布线器对复杂电路不收敛 | 案例电路选型保守（555/CH340N）；rip-up-retry；失败如实报告不粉饰 |
| LLM 不可用/无 Key | 确定性规则引擎降级，全链路测试不依赖网络 |
| 编辑器会话不稳定 | `doctor` 探活、超时重试、会话清理；单测不依赖会话 |
| 中英文 PDF 抽取质量 | pdftotext/pypdf 双路；抽取失败显式列出（报告"未入库文件"），不静默吞掉 |

---

## 12. 已确认决策记录

| 决策点 | 结论 |
|--------|------|
| AI 层 | 可插拔 LLM（默认 DeepSeek）+ 确定性降级 |
| 技术栈 | Python 主控 + JS 片段驱动 EDA（`invoke --code-file`） |
| PCB 策略 | 自研确定性布局布线 + 编辑器自动布线为辅 |
| 测试案例 | 555 闪灯从零生成 / 同工程增量改版 / CH340N USB 转串口 |
| 交付形态 | `hwagent` CLI + HTML 报告 |
| 架构 | 混合模式（方案 C）：构造走文件、验证走编辑器 |
| 知识层 | 可信知识库（8+1 目录、规则 Schema 带溯源）+ RAG（中英文 PDF/网页，proposed→verified 分级） |
| 反馈 | 评审日志四元组 + 三类修正分流 + 隐藏案例评估框架 |
| 能力定位 | 四阶能力阶梯，本次交付阶段 1 全链路 + 高阶 Schema 预留 |
