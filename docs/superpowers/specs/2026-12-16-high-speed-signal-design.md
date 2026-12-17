# 高速信号设计（SI/EMC）调研与知识库落地

> 本文总结高速信号设计方法、验证手段，并说明如何把它落入 HardwareAgent 的分级知识库。
> 所有数值均标注来源；**已验证/待验证**严格分栏。调研日期 2026-12-16。

## 1. 结论速览

- 高速信号设计的核心是**阻抗连续 + 回流连续 + 端接匹配 + 串扰/EMC 控制**，可用确定性公式在设计期复算。
- 本次落地：新增可执行规则域 `hsi`（9 条，接入 `hwagent check/verify`）、叠层工件 `stackup`、制板后验证记录 `verification-record`、参考线索 `guidelines`，并把 18 个来源入库 RAG。
- **纪律**：RAG 命中恒为 `proposed`，只当线索；只有"抓到原文 + 公式复算 + 单测"的条目才升级为可执行规则。
- **未获取的数值**（等长 mil 容差、5W/2W、过孔 L/C、回波损耗/眼图/EMC 门限）一律标 `proposed`，只进 `guidelines/si_emc.yaml`。

## 2. 知识要点（已抓到权威来源）

| 主题 | 结论 | 关键数值 | 来源 |
|---|---|---|---|
| 特征阻抗 | 单端 50Ω、差分 100Ω | USB 90Ω±15%、HDMI 95Ω±15%、PCIe 85Ω±15%、DP 100Ω±20%、Cat5 100Ω±5Ω、LVDS 100Ω | [Signal integrity](https://en.wikipedia.org/wiki/Signal_integrity)、[Characteristic impedance](https://en.wikipedia.org/wiki/Characteristic_impedance) |
| 阻抗公式 | IPC-2141A 微带 `Z0=87/√(εr+1.41)·ln[5.98H/(0.8W+T)]`；带状线 `Z0=60/√εr·ln[1.9B/(0.8W+T)]` | εr=4、W/H≈2 → 约 50Ω | [MT-094](https://www.analog.com/media/en/training-seminars/tutorials/MT-094.pdf) |
| 传输线判据 | 单向延时 ≥ 上升时间一半即需端接 | `tr=0.35/fmax`；FR-4 约 1ns/15cm；经验 "2 inch/ns" | MT-094 |
| 传播延时 | 微带 εr=4 ≈ 136ps/in；带状线 ≈ 170ps/in | 复算：微带 5.36ps/mm、带状线 6.69ps/mm | MT-094 |
| 端接 | 源端串联 `R=Z0−Rdriver`；差分 100Ω 跨接；分支 stub < 0.5inch | LVDS 350mV / 共模 1.2V | [MT-097](https://www.analog.com/media/en/training-seminars/tutorials/MT-097.pdf) |
| 叠层 | 信号层紧贴参考平面、完整地平面、电源/地紧耦合、偶数层对称 | 介质公差 ±10–15%；薄介质 50–100µm 提高层间电容 | [protoexpress 叠层](https://www.protoexpress.com/blog/how-to-design-high-power-pcb-stack-up/) |
| 材料 | FR-4 εr 3.9–4.7、Df 0.02–0.03；RO4003C Df 0.0027 | 铜趋肤深度 1MHz 65.2µm / 10MHz 20.6µm / 100MHz 6.52µm | [FR-4](https://en.wikipedia.org/wiki/FR-4)、[Rogers](https://www.rogerscorp.com/advanced-electronics-solutions/ro4000-series-laminates)、[Skin effect](https://en.wikipedia.org/wiki/Skin_effect) |
| 等长/skew | `ΔL=Δt/v`；保持违规比建立违规更严重 | 1ps≈0.15mm；桩线反射 1inch≈320ps(0.4UI)、4inch≈1280ps(1.6UI)；112G+ 需严格 lane 间等长 | [Clock skew](https://en.wikipedia.org/wiki/Clock_skew)、[Eye pattern](https://en.wikipedia.org/wiki/Eye_pattern)、[protoexpress AI](https://www.protoexpress.com/blog/how-to-design-pcbs-for-data-centers-and-ai-servers/) |
| 差分对 | 紧耦合抗回流不连续；换层加回流地过孔；AC 耦合电容对称 | — | [Differential signaling](https://en.wikipedia.org/wiki/Differential_signaling)、[LVDS](https://en.wikipedia.org/wiki/LVDS) |
| 过孔/桩线 | 残桩 ≤ 谐振频率 λ/20；背钻；microvia 厚径比 0.8:1 | — | [Via](https://en.wikipedia.org/wiki/Via_(electronics))、[Stub](https://en.wikipedia.org/wiki/Stub_(electronics)) |
| 串扰 | 3W 间距规则；限制平行走线长度；相邻层垂直走线 | 间距 = 3×线宽 | [protoexpress SI](https://www.protoexpress.com/blog/signal-integrity-issues-in-pcb/)、[Crosstalk](https://en.wikipedia.org/wiki/Crosstalk) |
| EMC | 减小环路面积、避免环流天线、屏蔽、共模抑制 | 远场辐射：单端随频率线性、差分随频率平方 | [EMC](https://en.wikipedia.org/wiki/Electromagnetic_compatibility) |
| PDN | 目标阻抗 `Z=ΔV/ΔI`；每 IC ~100nF 陶瓷 + bulk；电容尽量靠近 | 小封装寄生更低；VRM 来不及响应由去耦供电 | [Power integrity](https://en.wikipedia.org/wiki/Power_integrity)、[Decoupling capacitor](https://en.wikipedia.org/wiki/Decoupling_capacitor) |

## 3. 验证方法

### 3.1 设计期（确定性，已落地为单测）

| 手段 | 做法 | 判据/复算值 | 状态 |
|---|---|---|---|
| 阻抗复算 | `calc.microstrip_z0/stripline_z0`（IPC-2141A） | εr=4.2,H=7.87mil,W=14.57mil,T=1.4mil → **47.1Ω** | **已验证**（tests/test_si_calc.py） |
| 传播延时 | `calc.prop_delay_ps_per_mm` | 微带 5.36ps/mm、带状线 6.69ps/mm | **已验证** |
| 传输线判据 | `calc.needs_termination`（延时 ≥ tr/2） | 300mm/tr3500ps 触发；100mm 不触发 | **已验证** |
| 等长换算 | `calc.skew_mm_from_ps` | 1ps ≈ 0.15mm（带状线） | **已验证** |
| 规则正负例 | `tests/rule_cases.py` 每条 HSI 规则 | 正例 `[]`、负例 `≥1` | **已验证** |

### 3.2 制板后（方法确定，判据部分待补）

| 项 | 测量 | 判据 | 状态 |
|---|---|---|---|
| TDR 阻抗 | 实测 Z(t) | `ρ=(Zt−Z0)/(Zt+Z0)`，\|ρ\|≤0.1 | 方法确定；限值待确认 |
| VNA S 参数 | S11/S21 | `RL=−20log\|S11\|`、`IL=−20log\|S21\|` | 公式确定；门限**未获取** |
| 眼图/BERT | 眼高/眼宽/抖动、误码率 | 协议模板 | **未获取** |
| EMC 预认证 | LISN/GTEM/暗室 | CISPR 32 / EN 55032 | **未获取** |

制板后结果记录在 `hardware-knowledge/verification/*.yaml`（`kind: verification-record`）。**纪律**：未执行项显式 `status: not_run` / `result: not_run`，绝不记 pass（由 `hwagent/knowledge/verification.py` 强制）。

### 3.3 已知限制（未获取权威数值）

等长容差 mil 级具体值、5W/2W 间距、guard trace 地过孔间距、过孔寄生 L/C 量级、回波损耗/眼图/EMC 门限数值、AC 耦合电容值。这些只进 `guidelines/si_emc.yaml`，不写进可执行规则。

## 4. 知识库落地

| 层 | 产物 | 接入 |
|---|---|---|
| 可执行规则 | [hardware-knowledge/interfaces/hsi/rules.yaml](../../hardware-knowledge/interfaces/hsi/rules.yaml)（9 条） | `hwagent check/verify` |
| 叠层工件 | [hardware-knowledge/stackups/fr4_4layer_50r.yaml](../../hardware-knowledge/stackups/fr4_4layer_50r.yaml) | `hwagent validate` |
| 验证记录 | [hardware-knowledge/verification/555_breathing_led_post_fab.yaml](../../hardware-knowledge/verification/555_breathing_led_post_fab.yaml) | `hwagent validate` |
| 参考线索 | [hardware-knowledge/guidelines/si_emc.yaml](../../hardware-knowledge/guidelines/si_emc.yaml) | 人工参考 |
| 确定性计算 | [hwagent/tools/calc.py](../../hwagent/tools/calc.py) | 被规则调用 |
| 检查算子 | [hwagent/knowledge/checks.py](../../hwagent/knowledge/checks.py) | 9 个 HSI 算子 |
| RAG | `hwagent learn`（18 来源，748 chunks，命中恒 proposed） | `hwagent search` |

### 可执行规则清单（HSI-001..009）

| id | 主题 | op | 证据 |
|---|---|---|---|
| HSI-001 | 单端 50R / 差分 100R 阻抗目标 | `impedance_target` | application-note-backed |
| HSI-002 | 延时 ≥ 上升时间一半需端接 | `transmission_line_termination` | application-note-backed |
| HSI-003 | 源端串联端接 R=Z0−Rdriver | `source_series_termination` | application-note-backed |
| HSI-004 | 差分对内等长 ≤0.15mm | `intra_pair_skew` | application-note-backed |
| HSI-005 | 过孔/分支桩线 ≤0.5inch | `stub_length` | application-note-backed |
| HSI-006 | 信号层需相邻参考平面 | `stackup_reference_plane` | application-note-backed |
| HSI-007 | 叠层偶数层对称 | `stackup_symmetric` | application-note-backed |
| HSI-008 | PDN 目标阻抗 Z=ΔV/ΔI | `pd_target_impedance` | application-note-backed |
| HSI-009 | 平行走线间距 ≥3W | `crosstalk_spacing` | application-note-backed |

### 复现

```bash
python3 -m hwagent validate hardware-knowledge        # 0 invalid
python3 -m hwagent rules --rules hardware-knowledge/interfaces --json  # count 34, 含 hsi
python3 -m hwagent check <带 net_attributes/stackup 的 board.yaml>
python3 -m pytest tests/test_si_calc.py tests/test_si_rules.py \
                 tests/test_stackup_schema.py tests/test_verification_record.py
```

## 5. 风险与边界

- **沉默通过**：无 SI 字段的板，HSI 算子返回 `[]`（不适用=通过）。需在 `board.assumptions` 显式声明"未做 SI 分析"，避免被误读为已验证。
- **字段靠人工声明**：`impedance_ohm`/`length_mm` 需与叠层几何复算互查，制板后 TDR 记录回填。
- **IPC-2141A 是近似公式**：适用约 50–100Ω 与特定几何；高频需场求解器。
- **RAG 命中≠约束**：`rag/store.py` 硬编码 `evidence: proposed`。
