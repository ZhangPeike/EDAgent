# 一款面向嘉立创EDA的AI Agent

> 从一句硬件构想出发，自动完成需求拆解、器件在线选型、原理图设计/PCB生成、ERC/DRC复验与制造文件导出；支持在既有工程上做增量改版并保留锁定约束。

## 仓库结构

| 路径 | 内容 |
|---|---|
| `goal.md` | 项目目标与参赛口径 |
| `嘉立创EDA热身赛-项目执行计划-20261209.md` | 执行计划（窄域、目标、案例卡） |
| `docs/superpowers/specs/` | 系统设计文档与各案例设计文档 |
| `examples/555-breathing-led/` | **案例 1 实作**：Ø45mm 555 呼吸灯钥匙扣板（锂电+Type-C 充电），含 `.eprj3` 工程、Gerber、BOM、坐标、STEP、截图 |
| `hardware-knowledge/` | 可信设计知识库（证据分级；电源/FPGA/ARM） |

## 快速开始（真实 EDA 工程）

```bash
pip install -e .

# 默认驱动嘉立创EDA：创建 .eprj3、写原理图/PCB、跑 ERC/DRC、导出制造文件
hwagent new "设计一个5V USB供电的555 LED呼吸灯，成本不超过10元，板子不大于30x20mm" \
  -o projects/blink1 --no-llm

# 只跑离线确定性核心（不启动编辑器）
hwagent new "555 呼吸灯" -o projects/blink1 --no-llm --offline

# 复验 / 导出 / 增量改版 / 其它
hwagent verify projects/blink1
hwagent export projects/blink1 --all
hwagent revise projects/blink1 "LED换成RGB三色，并增加停止/启动按键"
hwagent parts --lcsc C2977777
hwagent status projects/blink1
hwagent restore projects/blink1 --to projects/blink1/checkpoints/<快照目录>
```

`new` 默认使用编辑器；`--offline` 强制离线确定性核心，`--no-export` 跳过制造文件导出。
当 `lceda-pro` 不可用时，`new` 如实降级为离线核心并把 EDA 相关项标为未执行，不会伪报通过。

## ESS 固件（Slice 3）

以 `board.yaml` + 网表 + MCU 手册为唯一事实源，确定性生成 `silicon.yaml`（引脚复用/时钟树/
DMA/中断/RTOS）与 `firmware/`（ST HAL BSP + HAL 形态驱动 + 固件骨架），工具链做裁判。

```bash
# 案例 ④：STM32F103C8T6 最小系统（LED/按键/UART 日志）
hwagent new "STM32F103C8T6 最小系统板：LED、按键、UART 日志" -o projects/mcu1 --no-llm
hwagent fw init projects/mcu1 --mcu STM32F103C8T6   # silicon.yaml + firmware/ + tests/fw/
hwagent fw build projects/mcu1                        # arm-none-eabi-gcc 真实编译
hwagent fw check projects/mcu1                        # clang-tidy + cppcheck 0-error 门禁
hwagent fw test  projects/mcu1 --target host          # 同一测试套件（host）
hwagent fw test  projects/mcu1 --target sim           # QEMU 仿真（需 qemu-system-arm）

# 案例 ⑤：同厂换型迁移
hwagent fw migrate projects/mcu1 --to STM32G431CB
```

生成物：`silicon.yaml`、`firmware-spec.json`、`firmware/`、`tests/fw/`、`ess.json`、
`migration.json`、`firmware/build.json`、`firmware/check.json`。

依赖：`arm-none-eabi-gcc` + `cmake` + `ninja`（构建）、`clang-tidy` + `cppcheck`（检查）、
`qemu-system-arm`（仿真，可选）。ST HAL/CMSIS 已按固定 commit 存入 `vendor/`（BSD-3 /
Apache-2.0），离线可构建。

> 案例④ 的 STM32 MCU/晶振/20pF 料号已由嘉立创EDA 在线库实测入库
> （`STM32F103C8T6` = C8734、`STM32G431CBT6` = C529355、8MHz 3225 晶振 = C9900005188、
> 20pF C0G 0805 = C326845）；未实测的料号绝不会用占位 LCSC 伪造。

**ESS 诚实边界**：生成固件是骨架 + 示例业务逻辑，非量产；STM32 目标使用 ST HAL/CMSIS
（非完整 CubeMX 工程）；实时性以实板测量为准，不承诺安全认证；工具链/仿真器缺失时
明确标注“未构建/未检查/未仿真”，绝不伪报通过。

## ESS E2/E3（仿真闭环 / 第二目标 / 跨架构 / S1）

- **HIL 测试闭环（E2）**：`fw test --target host|sim|hil`
  - host：周期调度抖动/截止期（`T-SCHED-001`）、总线错误注入恢复（`T-BUS-001`，软件注入）、看门狗恢复模型（`T-WDG-001`）；
  - sim：QEMU 下追加 `T-RT-001`（SysTick 推进、无 2ms 卡死）并输出 `HWAGENT_METRIC:*`；
  - `fw test --target hil` 探测 openocd/pyocd/st-flash，缺调试器/实板时如实 `unverified`。
- **ESP32 第二目标（E2）**：`hwagent fw init projects/x --mcu ESP32` 生成 ESP-IDF 工程（FreeRTOS 任务、UART/GPIO、`sdkconfig.defaults`、`partitions.csv`）；`fw build` 需 `idf.py`，缺失标 `unverified`。
- **行业模板（E2，演示级）**：
  - `hwagent app new drone-fc -o projects/drone` → PX4 板级配置骨架 + manifest（不含姿态控制/导航算法）；
  - `hwagent app new ugv-av -o projects/ugv` → ROS2/TROS 节点骨架 + Nav2 参数 + manifest（不含感知/规划算法）。
- **跨架构迁移（E3）**：`hwagent fw migrate projects/mcu1 --to ESP32C3 --target zephyr`
  - 生成 Zephyr 工程（`CMakeLists.txt`/`prj.conf`/devicetree overlay/`src/main.c`），diff 含 arch/clock/DMA/IRQ/引脚；
  - DMA/IRQ/HAL/构建/实板列入人工迁移清单；`west` 缺失时构建/仿真为 `unverified`。
- **S1 / PX4（E3）**：
  - `hwagent s1 new -o projects/s1` → FMUv6X 参考工程（DS-012 rev5 三域 IMU 子系统）；
  - `hwagent s1 revise projects/s1` → IMU3 槽位 ICM42649→ADIS16470，暴露机械尺寸冲突并给出替代路径；
  - `hwagent fw init projects/s1 --mcu STM32H753 --target px4` → `silicon.yaml`（HSE 16MHz/SPI1-5/I2C4/三域电源使能）+ `px4/default.px4board`/`board_config.h`/`rc.board_sensors`，与参考结构 diff 未解释差异=0；
  - PX4 无工具链/参考仓库时构建与真实仓库 diff 如实 `unverified`。

> E2/E3 诚实边界：ESP-IDF/Zephyr/PX4 工具链本机未安装时只做确定性生成与结构校验，构建一律 `unverified`；QEMU 不是实芯片；行业模板为演示级；实板 HIL 未执行。

### 已安装工具链与实测（本机）

- **ESP-IDF v5.3.2**（`~/esp/esp-idf`，`~/.local/bin/idf.py` 包装；工具链 `~/.espressif`）：
  `fw init --mcu ESP32` + `fw build` → 真实 `idf.py set-target esp32` / `idf.py build` **通过**。
- **Zephyr v4.1.0 + Zephyr SDK 0.17.0（riscv64-zephyr-elf）**（`~/zephyrproject`、`~/zephyr-sdk-0.17.0`）：
  `fw migrate --to ESP32C3 --target zephyr` → `west build -b qemu_riscv32` **通过**，`west build -t run` 在 `qemu-system-riscv32` 下输出 `HWAGENT BOOT`。
- **QEMU**：`qemu-system-arm`、`qemu-system-riscv32`、`qemu-system-xtensa` 可用（riscv/xtensa 来自 `qemu-system-misc` 用户态解压）。
- 仍为 `unverified`：PX4 完整构建（无 PX4 工具链/参考仓库）、实板 HIL（无 openocd/pyocd/实板）、Renode/Wokwi。


## 产出与路径

| 路径 | 内容 |
|---|---|
| `project.eprj3/*.eprj3` | 嘉立创EDA 工程（原理图 + PCB） |
| `sch/`、`pcb/` | 编辑器工程内的原理图/PCB 源文件 |
| `design_map.json` | 原理图图元映射（ref/pin/componentId/wireId/labelId/flagId），供增量改版精确删改 |
| `gerber/gerber.zip` | Gerber 制造文件 |
| `gerber/board.step` | STEP 3D 模型 |
| `bom/bom.xlsx` | BOM |
| `bom/pick-and-place.xlsx` | 贴片坐标 |
| `screenshots/pcb-2d.png` | PCB 2D 预览图 |
| `requirements.yaml` / `board.yaml` / `constraints.yaml` / `netlist.json` | 需求、板级模型、约束台账、网表 |
| `parts_cache.json` | 器件在线解析缓存（价格来源逐项标注） |
| `verify.json` / `eda.json` / `report.html` | 复验结果、EDA 构建摘要、HTML 评审包 |

快照由 `new`（`initial`）、`revise`（`revise`）和 verify 修复（`verify-repair-*`）创建。

## 案例②：增量改版

`revise` 在既有工程上做受控增量：RGB 三色 LED（D2/R10-R12）与停止/启动按键（SW2/R13），
并把 `U1.4` 由 `+5V` 改为 `RESET`。锁定约束（板框、层数等）不可通过修订修改。

- 离线确定性核心先更新 `board.yaml` / `constraints.yaml` / 网表；
- 若 `project.eprj3` 存在且编辑器可用，则按 `design_map.json` **只删除变更引脚的线/标签/符号**，
  再补充新器件与新引脚；变更引脚（如 `U1.4`）留在原图页 `P1`，新增器件放到同一原理图的第二张
  A4 图页 `P2`（与基础网格一致，全部在 0..1170 × 0..825 内，不再产生 `OBJECTOUTSIDESHEET`）；
  `design_map.json` 每条新映射都记录所在 `page`；
- 新增 PCB 器件放在既有布局的空闲区，不会移动原器件；板框/层数保持锁定；
- 布线并不是“只补增量网络”：编辑器自动布线以 `existingPrimitiveMode=REMOVE` 运行，会**拆除整板
  既有铜箔后整板重布**；板框、器件布局与焊盘网络保持不变，最终结果由 ERC/DRC/飞线与 pad-net
  比对复验；
- 重布前按焊盘表重建 USB-C 本体与焊盘间隙禁布区；`eda.json` 的 `keepouts` 记录编辑器**实际创建**
  的禁布区数量（JS 返回 `createdKeepouts`）。若板上有 USB 连接器却拿不到其焊盘、焊盘不足 12 个
  或实际未创建任何禁布区，则**失败关闭**，不以空/不完整禁布区继续布线；
- 无新增/变更时不触发自动布线（不做无意义的拆线重布）；
- 补丁任意一步失败都会标记 `eda_revision` 失败，不会伪报成功。

## 案例 1：555 呼吸灯板

本节 DRC 结果指已归档的 EDA 工程 `examples/555-breathing-led/`：几何/间距/板边 0 error，
另余 1 条 headless `importChanges` 空操作导致的已知 `Netlist Error`，并非完整 DRC 0-error 通过。

- 输入（一句需求）：「做一块锂电池供电的 555 呼吸灯板，要能 Type-C 充电」
- 产出：26 器件 / 18 网络原理图（ERC 0 error），Ø45mm 圆形 2 层 PCB（0 飞线、几何/间距 DRC 0 error、
  1 条已知 Netlist Error 由 PCB pad-net 比对独立核验），Gerber + BOM（19 个 C 号全部在线核验）+ 坐标 + STEP 已归档
- 详见 [examples/555-breathing-led/README.md](examples/555-breathing-led/README.md)

## ERC 口径

ERC 的 warning 与 error 分开处理：`verify.json` 的 `eda_erc.details` 会记录规则名、总数、
warning 数（例如 `ATTRMATCHCODE`），但只有 `fatalError`/`error` 会使 `eda_erc` 失败；warning
不再阻断构建。增量改版把新增器件放在 `P2` 后，`OBJECTOUTSIDESHEET` 应完全消失；若仍有其它
warning，会在 `verify.json` / `report.html` 中如实列出。

## 已知限制（如实声明）

- **1 条 headless Netlist Error**：`importChanges` 在 headless 会话为空操作，DRC 会报一条
  `Netlist Error`。它单独标记为未验证 `eda_netlist_error`；连接性由 PCB pad-net 比对
  (`eda_netlist_compare`) 独立核验，几何/间距错误仍会让 `eda_drc` 失败。
- **DFM 仅私有构建可用**：headless CLI 无法取得可靠的 DFM 结论，保持 `unverified`，绝不伪报通过。
- **3D 截图不可用**：3D 预览为 WebGL 渲染，headless 下不可用；STEP 可正常导出，PCB 2D PNG 可用。
- **编辑器自动布线回退（整板重布）**：当确定性 A* 路由器留下未布通飞线时，使用编辑器自动布线；
  它是整板重布（先拆除既有走线/过孔再全局布通），不是仅补布增量网络。板框、器件与焊盘网络保留，
  但既有铜箔会被重画。`eda.json` 记录 `used_editor_fallback` 与实际飞线（`ratlines`/`rats`），不隐藏。
- **价格为估算**：`price_source` 逐项标注；连接在线库刷新成功前，下单前必须复核。
- `revise` 目前只支持 555 呼吸灯项目的 RGB + 按键增量；其它改版请求会明确拒绝。

## 环境要求

- 在仓库根目录执行 `pip install -e .`，以便从仓库根目录找到 `hardware-knowledge/`
- 嘉立创EDA专业版桌面客户端 **≥4.1.70**（CLI 仅在桌面版提供）
- 命令行调用前注意：VSCode 等环境会把 `ELECTRON_RUN_AS_NODE=1` 传给子进程，
  需用 `env -u ELECTRON_RUN_AS_NODE lceda-pro ...` 运行（适配器内部已自动剥离）
- 测试：无编辑器时 E2E 自动跳过；设置 `HWAGENT_EDA=0` 可显式禁用编辑器测试

## 已知 CLI 限制（实测 v4.1.126 headless）

- `importChanges` 在 headless 会话为空操作；PCB 组件需经 Canvas API 创建并逐 pad 赋网
- 制造文件导出前必须先打开并激活 PCB 标签页，否则返回空
- `saveFileToFileSystem` 需 `--ext-uuid eda` 才能通过外部交互权限
- 3D 预览截图为 WebGL 渲染，headless 下不可用（STEP 可正常导出）
