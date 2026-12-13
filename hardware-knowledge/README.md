# hardware-knowledge —— 可信设计知识库

规则与电路模板的唯一来源。每个工件是带**溯源与证据等级**的结构化文件，HardwareAgent 只把
`datasheet-backed` / `application-note-backed` / `verified-by-build` 级内容当作可执行约束；
`inferred` / `proposed` 级只作参考，不得直接进入生成物而不经验证。

## 目录

| 路径 | 内容 |
|---|---|
| `components/` | 器件级约束（接口、电源、机械）——如 `adis16470.yaml`、`px4_fmu/` |
| `circuits/` | 电路级拓扑与参数（带计算式与实测记录） |
| `boards/` | 完整板级设计记录（选型 + 在线核验 C 号 + 验证结果） |
| `templates/` | 域模板骨架（电源/FPGA/ARM），未经案例验证时为 `proposed` |
| `interfaces/<domain>/` | interface-check 规则（`kind: rule-set`），按 decoupling/level/pullup/timer/uart/power/spi 域组织 |

## 证据等级（evidence）

| 等级 | 含义 | 是否可作可执行约束 |
|---|---|---|
| `datasheet-backed` | 数值/拓扑有厂商 datasheet 依据 | 是（注明文档与页码/版本） |
| `application-note-backed` | 原厂应用笔记 / 通用设计惯例 | 是（规则用，注明出处） |
| `verified-by-build` | 经本项目实际生成 + ERC/DRC/打样验证 | 是（附案例路径） |
| `inferred` | 由 datasheet/应用笔记推导，未单独验证 | 仅参考，需验证后升级 |
| `proposed` | 经验/设想，未经任何验证 | 否，只能作为待办线索 |

## 字段约定

```yaml
schema_version: 1
kind: knowledge | board-record | rule | rule-set   # 判别器；缺省按路径/根键推断
part/board: <名称>
category: <分类>
status: draft | verified | proposed
source: {doc: <来源>, evidence: <证据等级>}
# 其余按域自定义：interface / power / timing / topology / params / checks
```

`hwagent validate <路径>` 按 `kind`（或路径/根键推断）选择 schema 并执行证据门禁；`interfaces/<domain>/` 下的规则文件（`kind: rule-set`）同样纳入校验。

## 在线器件核验约定

任何 BOM 行不得凭记忆写立创 C 号。必须用 EDA CLI 在线接口核验并把结果留痕：

- 模糊选型：`LIB_Device.search(keyword)`
- C 号精确核验：`LIB_Device.getByLcscIds('Cxxxxx')`（top 层 `supplierId` 字段）
- 注意：`batchSearchDevices` 在 v4.1.126 半离线模式返回结构异常，勿用

留痕文件示例：`boards/555_breathing_led.yaml` → `bom_verified` 段。
