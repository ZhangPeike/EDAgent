# 555 呼吸灯板（锂电 + Type-C 充电）· 案例 1

> #嘉立创EDA AI生态热身赛 · 由 HardwareAgent 通过嘉立创EDA专业版 CLI（v4.1.126）端到端产出

Ø45mm 圆形钥匙扣板：1S 锂聚合物电池供电，Type-C 500mA 充电，TLC555 纯模拟呼吸灯（约 2.2 秒一个呼吸周期）。无 MCU、无固件。

![PCB 2D](screenshots/pcb-2d.png)

## 目录

| 路径 | 内容 |
|---|---|
| `project/555呼吸灯板-锂电TypeC充电/` | `.eprj3` 工程文件夹原始产物（可直接用桌面客户端打开编辑） |
| `manufacture/gerber.zip` | Gerber + 钻孔 + 飞针文件（嘉立创下单可直接用） |
| `manufacture/bom.xlsx` | BOM（含立创 C 号） |
| `manufacture/pick-and-place.xlsx` | SMT 坐标文件（mm） |
| `manufacture/board-step.zip` | 整板 3D STEP（含器件模型） |
| `screenshots/sch.png` | 原理图截图 |
| `screenshots/pcb-2d.png` | PCB 2D 截图 |
| `bom-verified.json` | 逐项在线核验记录（C 号 / 型号 / 封装 / 查询方式） |

## 电路概要

```
Type-C 16P ─ TP4056(500mA, RPROG=2.4k) ─ 电池焊盘 B+/B−
                 │
       DW01A + FS8205A 低边保护
                 │
          拨动开关 SW1 ─ TLC555 自振(RA=100k,RB=1.5M,CT=1µF, T≈2.15s)
                 │
         定时电容三角波 → AO3400A 栅极 → 红色 LED（0805 + 5mm 双层封装焊盘）
```

设计要点（含两次拓扑纠错）见 [设计文档](../../docs/superpowers/specs/2026-12-10-555-breathing-led-design.md)。

## 验证结果

| 项 | 结果 |
|---|---|
| 原理图 ERC | **0 error**（余 5 条良性警告：网格对齐 4 + Type-C 有意悬空 NC 脚 1） |
| 原理图网表 | 26 器件 / 18 网络 / 71 条引线与设计文档逐项核对一致，无重复线段 |
| PCB 飞线 | **0 条未布通**（编辑器自动布线：信号与 GND 同布，GND 归入 32mil 电源类；双面 GND 铺铜辅助连通，不使用 GND via-in-pad） |
| PCB DRC | **几何/间距/板边 0 error**；余 1 条「Netlist Error（Import Changes）」为 headless CLI 下 `importChanges` 空操作的已知限制，见下 |
| 制造文件 | Gerber(76KB zip)、BOM、坐标、STEP 均成功导出并归档 |
| BOM 在线核验 | 19 个料号逐条经 `LIB_Device` 在线接口核验（18 个唯一 C 号，TP1/TP2 共用） |

### 已知限制

- **Netlist Error**：PCB 组件由 Canvas API 手工创建（headless 下 `importChanges` 返回 true 但无动作），DRC 的「原理图↔PCB 网表比对」因此保留 1 条提示。几何/间距/板边校验已全绿；网表本身由 PCB pad-net 比对独立核验，与原理图一致。这是已知限制，不视为完整 DRC 0-error 通过。
- **3D 截图**：headless 会话无 WebGL，`openPcb3DPreview` 渲染图不可取；3D 证据以 STEP 文件为准。
- **Type-C 外观外伸**：连接器焊盘在板内，塑胶本体外伸于圆周外，插线时正常受力。

## 复现

1. 嘉立创EDA专业版 ≥4.1.70 打开 `project/555呼吸灯板-锂电TypeC充电/*.eprj3`
2. 原理图 → 设计规则检查；PCB → DRC，均与上表一致
3. 制造文件已归档，可直接在嘉立创下单打样（Gerber + BOM + 坐标）
