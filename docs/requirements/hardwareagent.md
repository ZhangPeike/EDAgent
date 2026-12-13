# HardwareAgent 需求规格（dev-pipeline Phase 1）

- **日期**: 2026-12-10
- **上游**: [设计文档](../superpowers/specs/2026-12-09-hardwareagent-design.md)（已逐节确认）
- **比赛**: 嘉立创EDA AI生态热身赛（[goal.md](../../goal.md)）
- **状态**: 范围已裁决（广域需求规格为准）；首切片=可信知识库+规则引擎+RAG 文本层；待 Gate 1 最终确认

---

## 1. 产品愿景

从一句产品构想出发，端到端生成**可编辑**的嘉立创EDA工程（原理图、PCB、BOM、全套制造文件）；支持带约束保留的增量改版与闭环复验；以板级模型为唯一事实源延伸至固件生成与验证（ESS）。所有 AI 参与的结论必须可校验、可溯源、可降级。

## 2. 功能需求

需求编号 R<n>，与设计文档 F<n> 对应；每个需求给出可测的验收锚点（V-model 测试计划阶段映射到具体测试 ID）。

### R1 构想→工程（F1）

| ID | 需求 | 验收锚点 |
|----|------|---------|
| R1.1 | `hwagent new "构想"` 解析功能指标/成本/结构约束，输出结构化需求规格（JSON Schema 校验），缺失信息进假设清单 | 案例①规格文件生成且 schema 校验通过 |
| R1.2 | 生成可编辑 `.eprj3` 工程：原理图（符号/连线/网络标号）+ PCB（布局/布线）+ BOM + Gerber | 案例①嘉立创EDA专业版可打开；ERC/DRC/DFM PASS；Gerber 完整 |
| R1.3 | 器件选型经 lib_query 在线主动查询（候选评分矩阵），结果缓存 parts_cache 带 fetched_at 溯源；无会话时降级读缓存并标注"未在线核对" | 案例①③ BOM 含真实 LCSC 料号与成本合计；断网/无 EDA 时报告含标注 |

### R2 增量改版（F2）

| ID | 需求 | 验收锚点 |
|----|------|---------|
| R2.1 | `hwagent revise` 六步算法：需求解析→知识解析→冲突检测→最小编辑计划→checkpoint→原子应用；触碰 locked 约束必须阻断并请求解锁 | 案例②触碰锁定项时阻断（注入测试）；正常改版通过 |
| R2.2 | 锁定约束完整保留：改版后板框/锁定选型/锁定位置零改动 | 案例②555 主电路与锁定板框零改动，报告含保留清单 |
| R2.3 | checkpoint 快照 + `hwagent restore` 回滚；写入失败/新增 DRC 自动回滚并留痕 | safety 单测（原子提交/回滚）；案例② checkpoint 存在 |

### R3 闭环复验（F3/F17）

| ID | 需求 | 验收锚点 |
|----|------|---------|
| R3.1 | verify 管线：format validate → interface-check → ERC → DRC → DFM → 网表比对 → 未连接检查 → 指标门槛 | 案例①③全过；单测覆盖每级判定 |
| R3.2 | 失败分类→确定性修复→复验（≤3 轮）；3 轮仍败如实报告失败项+根因（不粉饰） | verify loop 单测（mock 注入失败场景） |
| R3.3 | 可选 SPICE 关卡：模型可用才跑 DC/瞬态断言；无模型/ngspice 缺失→标注"未验证（SPICE）"不阻塞 | sim 单测（deck golden/解析）；555 案例振荡频率断言 |
| R3.4 | HTML 报告含评审包：验证矩阵/锁定保留清单/变更 diff/假设清单/未验证项/证据等级统计/三分法呈现 | 案例①report.html 含全部要素 |

### R4 可信知识库 + 学习（F4/F5/5.12）

| ID | 需求 | 验收锚点 |
|----|------|---------|
| R4.1 | 规则工件带 applies_to/source/evidence/verification_status；执行只引用有出处规则 | 知识库加载器校验出处头（单测） |
| R4.2 | `hwagent learn` 阶段 1：网页/中英文 PDF/MD/TXT → 分块+溯源入库；`hwagent search` BM25 检索带出处；一切 `proposed` | learn/search 单测（中文+英文 PDF fixture） |
| R4.3 | 图形理解（阶段 2/3 规划）：图→图结构 + 一致性校验器（每网≥2引脚/位号唯一/引脚数比对） | 5.12 fixture 测试（矢量 PDF 小样本） |
| R4.4 | 知识库沉淀：interfaces/ 按 power/fpga/arm 域组织；DS-012/ADIS16470 对照数据带出处 | fmuv6x_standard.yaml/adis16470.yaml 存在且 schema 校验通过（已完成） |
| R4.5 | SFT 监督微调（阶段 2+）：评审四元组→`knowledge/sft/` 训练样本；资深工程师标注正确/错误/误因；DPO 可选；**微调不替代 RAG 与仿真**（学范式非精确计算）。详见 §5B | sft 样本 schema + 标注字段单测；`knowledge/sft/` 目录与样例；微调不得绕过确定性计算/规则校验的门禁单测 |

### R5 伴生集成（F8/5.11）

| ID | 需求 | 验收锚点 |
|----|------|---------|
| R5.1 | SKiDL 可选交叉验证：`export --netlist skidl`；未安装自动跳过并标注 | skidl 导出 golden 单测（未装 skip） |
| R5.2 | kicad-happy EMC/检查表内容级导入（带 MIT 出处标记） | 导入文件出处头校验 |
| R5.3 | AuditProvider 接口预留 MCP 客户端 | 接口存在 + mock 测试 |

### R6 ESS 嵌入式软硬件协同（F11-F15）

| ID | 需求 | 验收锚点 |
|----|------|---------|
| R6.1 | silicon.yaml 生成：引脚复用（网表交叉核对冲突即阻断）、时钟树约束求解（越界报错）、DMA/IRQ 冲突检测 | 案例④ silicon.yaml 正确；冲突注入单测 |
| R6.2 | BSP/驱动/固件骨架确定性模板生成；LLM 只产结构化固件规格 | 案例④生成产物 + golden 渲染快照 |
| R6.3 | 构建门禁：arm-none-eabi-gcc 编译 + clang-tidy/cppcheck 0 error；工具链缺失优雅降级标注 | 案例④编译通过；缺工具链 skip 明示 |
| R6.4 | 换型迁移：影响面 diff（时钟/引脚/DMA/IRQ）→ 重算 → 同一测试套件回归；不支持项进"人工迁移清单" | 案例⑤差异清单 + 回归通过 |
| R6.5 | HIL/仿真闭环（阶段 2+）：实时性/抗干扰/自恢复测试，同一套件跨目标复用 | HilBackend 接口 + mock 测试（阶段 1） |
| R6.6 | 行业模板（演示级）：drone-fc / ugv-av 骨架，不自研算法，报告明示演示级 | 案例⑥骨架产物 |

### R7 系统场景 S1（F15，E3 阶段）

| ID | 需求 | 验收锚点 |
|----|------|---------|
| R7.1 | FMUv6X 参考工程增量改版：IMU3 槽位 ICM-42649→ADIS16470，保持 BMI088/ICM-42688-P 三域 | 案例⑦变更 diff；DS-012 合规（连接器 34pin/电源域使能） |
| R7.2 | ADIS16470 约束检查：SCLK 上限/CS/DRDY/电源域独立；模块尺寸冲突暴露+替代路径 | interface-check 触发尺寸冲突并给 alternatives |
| R7.3 | PX4 板级配置生成（stm32h7+px4）与 px4_fmu-v6x 参考结构化 diff（未解释差异=0）+ 最小构建/静态检查 | 案例⑦ diff=0；构建通过 |

### R8 幻觉防御（F16）

| ID | 需求 | 验收锚点 |
|----|------|---------|
| R8.1 | L1 输入约束：LLM 只产 JSON Schema 提案；上下文只放带出处素材 | planner 单测（schema 校验） |
| R8.2 | L2 确定性校验：器件存在性（lib_query live 优先）/引脚存在性/数值重算（tools/calc.py）/规则引用校验；失败≥2 次→降级 | **幻觉注入测试**：不存在料号/伪规则/不合法网络必须被拒绝 |
| R8.3 | L3 事实源：LLM 不持有持久状态，落盘只经确定性代码 | 架构审查 + safety 单测 |
| R8.4 | L4 溯源三分法：报告区分确定性结论/模型提案（已校验）/未验证 | 报告含分类统计 |
| R8.5 | L5 幻觉拒绝率进 eval 指标 | eval 注入用例定义 |

## 3. 非功能需求

| ID | 需求 | 验收锚点 |
|----|------|---------|
| N1 | **可复现**：无 LLM Key 时确定性降级，全链路测试不依赖网络；同输入同输出 | 无 Key 环境 3 案例全跑通 |
| N2 | **验证真实性**：PASS 判定以编辑器/工具链/仿真返回为准，不伪造；skip 必须显式标注 | e2e 测试断言判定来源 |
| N3 | **失败可见**：回滚/降级/未验证项一律留痕进报告 | safety/verify 单测 + 报告检查 |
| N4 | **许可纪律**：GPL/AGPL 不嵌入；无许可默认不用；datasheet/标准只存规则+出处；原始 PDF 不入库 | 依赖审查；.gitignore |
| N5 | **诚实边界**：阶段 2~4 只交付 Schema/模板/门槛；能力阶梯与限制写入 README | README 对照 |
| N6 | **性能**：案例① 端到端 ≤10 分钟（含 EDA 会话）；单测套件 ≤2 分钟 | CI 计时 |

## 4. 用户故事（= CLI 命令）

```
hwagent new "构想" -o projects/x        # 作为硬件工程师，我要从一句话得到可下单的工程
hwagent revise projects/x "追加需求"     # 作为硬件工程师，我要安全地改版而不破坏锁定约束
hwagent verify projects/x               # 作为评审者，我要看闭环验证结果与证据
hwagent export projects/x --all         # 作为采购/生产，我要 BOM/Gerber/坐标
hwagent status / board / restore        # 作为工程师，我要查状态/板级模型/回滚
hwagent parts "关键词"                  # 作为选型者，我要在线查器件候选与评分
hwagent sim projects/x                  # 作为硬件工程师，我要 SPICE 验证电路行为
hwagent learn / search                  # 作为知识管理者，我要喂文档并检索
hwagent check board.yaml --rules hardware-knowledge/interfaces   # 作为评审者，我要用规则集确定性检查板级模型并拿到 findings
hwagent validate hardware-knowledge/ --json                      # 作为知识管理者，我要校验知识/规则 schema 与出处证据门禁
hwagent rules --group decoupling --executable                    # 作为规则维护者，我要查看规则出处、证据等级与验证状态
hwagent review projects/x --verdict …   # 作为评审工程师，我要把修正沉淀进知识库
hwagent eval eval/hidden_cases/         # 作为维护者，我要跑隐藏案例评估
hwagent fw {init,build,check,test,migrate} / app new   # 作为嵌入式工程师，我要固件与迁移
```

## 5. 范围与边界

**本次（阶段 1）交付**：R1~R4、R5.1-5.2、R6.1-6.3、R8 全部；案例①②③④；S1（R7）为 E3 规划场景——交付其知识库数据与规则模板，不交付端到端自动化。

**不在范围**：照片/扫描件原理图识别（阶段 2/3）；ASR/OCR 学习（阶段 2）；FPGA 案例（仅 Schema）；安全认证（DO-178/ISO 26262）；量产级固件；姿态控制/自驾算法自研。

## 5A. 第一实现切片：可信知识库 + 规则引擎 + RAG 文本层

**裁决依据（2026-12-10）**

- 范围以本需求规格（广域）为准；《嘉立创EDA热身赛-项目执行计划》仅提供比赛合规红线、排期与社区节奏，其 §四（工具调用）/§五（RAG 优先、SFT 补充）方法论并入本规格。
- 实现顺序：**知识库+规则引擎优先** →（后续）生成链 → ESS → PX4 S1。
- RAG 文本层纳入首切片。
- 规则数量口径统一：设计 §5.7「≥25」与执行计划 G2「≥50」→ 首切片 ≥25（覆盖现有 fixtures），阶段 1 收口 ≥50。
- **CLI 严格对齐设计文档 §9《CLI 规格》**：首切片必须交付可运行命令。RAG 复用既有 `hwagent learn`/`search`；新增 3 个扁平动词 `hwagent validate`（知识库/规则/spec/board/台账/提案 schema+证据门禁与 L2 引用校验）、`hwagent rules`（规则目录）、`hwagent check <board.yaml>`（interface-check）。三者均确定性、无 LLM、无 EDA 会话，命名遵循 §9 扁平动词风格（仅 `fw`/`app` 分组）。

**目标**：建立「只引用有出处规则」的可信底座 + 可检索学习通道，供 interface-check 与后续生成链消费；先做**确定性、无 LLM、无 EDA 会话**的一层。

**做（首切片验收范围）**

| ID | 需求 | 验收锚点 |
|----|------|---------|
| S-A1 知识库 Schema + 证据门禁 | 为 boards/circuits/components/templates 定义 JSON-Schema（schema_version/类别/status/source(doc+evidence)/证据等级枚举）；loader 校验并拒绝 `inferred`/`proposed` 作为可执行约束；缺出处报错 | 现有 6 个 YAML 100% 过 schema；伪缺出处被拒单测 |
| S-A2 规则 Schema | 规则字段 `id`/`applies_to`/`source`/`evidence`/`verification_status`/`scope`/`check`(可判定) | 规则 schema 校验单测 |
| S-A3 首批规则集 ≥25 条 | 组：电平兼容 / 上下拉 / 去耦 / 555 定时 `t=1.1·R·C` / UART 交叉 / 电源树降额 / ADIS16470 SPI(SCLK/CS/DRDY/电源域) | 每条 ≥1 正例 + ≥1 反例单测全绿 |
| S-A4 interface-check 引擎 | 输入 board.yaml(fixture)+规则集；输出 findings(`rule_id`/severity/evidence/explanation/alternatives) | 555 fixture 全过；注入漏去耦/电平冲突报出对应 `rule_id` |
| S-A5 spec/board/ledger schema | spec.yaml 九类字段(G1)；board.yaml(§5.2)；constraints 台账样例 | schema 校验单测 |
| S-A6 RAG 文本层（R4.2） | 网页/中英文 PDF/MD/TXT → 分块+溯源(`content_hash`/locator/uri/fetched_at)入库，一律 `proposed`；BM25(jieba) 检索带出处 | 中+英 PDF fixture 入库 + 检索单测；`proposed` 门禁 |
| S-A7 包骨架 + 命令入口 | `hwagent` 包 + pyproject；实现 `learn`/`search`/`validate`/`rules`/`check` 可运行 CLI（argparse，human 与 `--json` 双输出）及库 API | 五命令退出码 0/1/2 正确；库 API 单测覆盖；pytest ≤2 分钟 |
| S-A8 幻觉防御种子 L1/L2 | L2 规则引用校验（`rule_id` 必须存在且 `verification_status` 允许）；幻觉注入 fixture（伪规则/伪料号/非法网络）必须被拒 | 注入用例 100% 被拒 |

**不做（本切片）**：生成链（sch/pcb/BOM/Gerber）、ESS（R6）、PX4 S1 端到端（R7）、LLM planner、EDA 会话（EDA 归 verify 阶段）、图形理解（R4.3）。

**依赖**：pyyaml / jsonschema / jieba / pypdf（可选 httpx）；全部宽松许可；本切片不引入 ngspice / skidl。

---

## 5B. SFT 监督微调（补充，阶段 2+）

**定位**：RAG（路线 A）的**补充**，不替代规范检索、工具计算与仿真。微调学的是「思考范式与表达范式」，**不是精确物理计算**——数值一律仍走 `tools/calc.py` 与验证器确定性重算（R8 L2）。首切片不做实际微调，仅定义样本 schema 与目录占位。

**训练样本格式**

- 输入：设计需求 + 叠层 + 接口速率 + 约束
- 输出：原理图拓扑建议 / 叠层方案 / 阻抗目标 / 布线约束 / 风险点 / 评审结论

**标注纪律**

- 必须由资深硬件工程师标注，区分「正确方案 / 错误方案 / 错误原因」；**禁止用网上聊天数据训练**。
- 数据来源：F7 评审反馈四元组（需求 / 输出 / 修正 / 结果）长期积累 → `knowledge/sft/`，一律 `proposed`，经评审后升级；与 §5.8 RAG 的 `proposed` 门禁一致。

**进阶：DPO 偏好优化**

- 以「工程师更喜欢的、更安全保守的设计」为优选样本，降低激进、冒险的设计建议（与 R8 幻觉防御的保守取向一致）。

**验收锚点**：sft 样本 schema（输入/输出/标注正误及误因/evidence/source）定义并单测；`knowledge/sft/` 目录与样例存在；门禁单测确保微调产物不得绕过确定性计算与规则校验。

---

## 6. 关键约束

- 嘉立创EDA专业版 ≥4.1.70（实测 4.1.126）为硬件执行内核；`lceda-pro` 需清理 `ELECTRON_RUN_AS_NODE`（用户无感）
- Python 3.10+ 主控；JS 片段经 `invoke --code-file` 驱动 EDA
- 依赖宽松许可：pyyaml/jsonschema/rich/jinja2/httpx/pypdf/jieba；可选 extra [skidl]；ngspice 外部进程
