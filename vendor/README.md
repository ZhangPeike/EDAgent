# vendor/ — ST HAL + ARM CMSIS（固定 commit，可复现）

本目录只嵌入生成固件所需的**最小子集**，全部来自 STMicroelectronics 与 ARM
官方仓库，按固定 commit 抓取。许可允许嵌入（HAL BSD-3、CMSIS Apache-2.0），
原始许可证见各目录的 `LICENSE.md` / `License.md` / `cmsis/LICENSE`。

## 固定 commit

| 来源 | commit | 许可 |
|---|---|---|
| `STMicroelectronics/stm32f1xx_hal_driver` | `a56ee24aeeff053494f33c4e8fc9598cf569f0d0` | BSD-3 |
| `STMicroelectronics/cmsis_device_f1` | `c8e9a4a4f16b6d2cb2a2083cbe5161025280fb22` | Apache-2.0 |
| `STMicroelectronics/stm32g4xx_hal_driver` | `a6001282dfacfff57e9710250f15e4333b578865` | BSD-3 |
| `STMicroelectronics/cmsis_device_g4` | `626ee412334a5ed2e5b320af5a8d77d69f03a558` | Apache-2.0 |
| `ARM-software/CMSIS_5`（`CMSIS/Core/Include`） | `55b19837f5703e418ca37894d5745b1dc05e4c91` | Apache-2.0 |

## 再获取

```bash
./scripts/vendor_stm32.sh
```

脚本对每个仓库执行 `git fetch --depth 1 origin <sha>` + `git checkout FETCH_HEAD`，
再裁剪到本目录。不要在运行时下载：离线测试与构建只依赖本目录。

## 目录

```
vendor/
├── cmsis/Core/Include/          ARM CMSIS 核心头（core_cm3.h 等）
└── stm32/
    ├── f1/                      STM32F1 HAL + CMSIS 设备（LQFP48/F103xB）
    │   ├── Inc/ Src/            HAL 头/源（仅启用模块）
    │   └── cmsis/               device 头、system_*.c、startup_*.s、linker
    └── g4/                      STM32G4 HAL + CMSIS 设备（G431，迁移用）
```

## 使用边界

- 生成代码通过 `HWAGENT_VENDOR_DIR` 引用本目录，不复制进工程。
- 未使用完整 CubeMX 工程；`stm32f1xx_hal_conf.h` 由 hwagent 生成。
- G4 仅用于换型迁移验证，DMA/DMAMUX 映射未核对，见
  `hardware-knowledge/components/mcu_equivalence/stm32f1_to_g4.yaml`。
