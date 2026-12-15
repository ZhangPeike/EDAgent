#!/usr/bin/env bash
# Vendor a pinned subset of ST HAL + CMSIS into vendor/.
# Reproducible: every source is fetched at an exact commit. Idempotent.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
VENDOR="$ROOT/vendor"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

F1_HAL_SHA=a56ee24aeeff053494f33c4e8fc9598cf569f0d0
F1_CMSIS_SHA=c8e9a4a4f16b6d2cb2a2083cbe5161025280fb22
G4_HAL_SHA=a6001282dfacfff57e9710250f15e4333b578865
G4_CMSIS_SHA=626ee412334a5ed2e5b320af5a8d77d69f03a558
CMSIS_CORE_SHA=55b19837f5703e418ca37894d5745b1dc05e4c91

fetch() { # url sha dest
  local url="$1" sha="$2" dest="$3"
  mkdir -p "$dest"
  git -C "$dest" init -q
  git -C "$dest" remote add origin "$url" 2>/dev/null || true
  git -C "$dest" fetch -q --depth 1 origin "$sha"
  git -C "$dest" checkout -q FETCH_HEAD
}

fetch https://github.com/STMicroelectronics/stm32f1xx_hal_driver.git "$F1_HAL_SHA" "$TMP/f1hal"
fetch https://github.com/STMicroelectronics/cmsis_device_f1.git "$F1_CMSIS_SHA" "$TMP/f1cmsis"
fetch https://github.com/STMicroelectronics/stm32g4xx_hal_driver.git "$G4_HAL_SHA" "$TMP/g4hal"
fetch https://github.com/STMicroelectronics/cmsis_device_g4.git "$G4_CMSIS_SHA" "$TMP/g4cmsis"
fetch https://github.com/ARM-software/CMSIS_5.git "$CMSIS_CORE_SHA" "$TMP/cmsis5"

mkdir -p "$VENDOR/cmsis/Core" "$VENDOR/stm32/f1/Inc" "$VENDOR/stm32/f1/Src" \
         "$VENDOR/stm32/f1/cmsis/Include" "$VENDOR/stm32/f1/cmsis/Source/Templates/gcc/linker" \
         "$VENDOR/stm32/g4/Inc" "$VENDOR/stm32/g4/Src" \
         "$VENDOR/stm32/g4/cmsis/Include" "$VENDOR/stm32/g4/cmsis/Source/Templates/gcc"

cp "$TMP/cmsis5/CMSIS/Core/Include/"*.h "$VENDOR/cmsis/Core/Include/" 2>/dev/null || {
  mkdir -p "$VENDOR/cmsis/Core/Include"; cp "$TMP/cmsis5/CMSIS/Core/Include/"*.h "$VENDOR/cmsis/Core/Include/"; }
cp "$TMP/cmsis5/CMSIS/LICENSE.txt" "$VENDOR/cmsis/LICENSE" 2>/dev/null || \
  cp "$TMP/cmsis5/LICENSE.txt" "$VENDOR/cmsis/LICENSE"

# --- F1 HAL
cp "$TMP/f1hal/LICENSE.md" "$VENDOR/stm32/f1/LICENSE.md"
cp "$TMP/f1cmsis/License.md" "$VENDOR/stm32/f1/License.md"
cp "$TMP/f1hal/Inc/"*.h "$VENDOR/stm32/f1/Inc/"
mkdir -p "$VENDOR/stm32/f1/Inc/Legacy"
cp "$TMP/f1hal/Inc/Legacy/"*.h "$VENDOR/stm32/f1/Inc/Legacy/"
for f in stm32f1xx_hal.c stm32f1xx_hal_cortex.c stm32f1xx_hal_dma.c \
         stm32f1xx_hal_gpio.c stm32f1xx_hal_gpio_ex.c \
         stm32f1xx_hal_rcc.c stm32f1xx_hal_rcc_ex.c stm32f1xx_hal_uart.c; do
  cp "$TMP/f1hal/Src/$f" "$VENDOR/stm32/f1/Src/"
done
cp "$TMP/f1cmsis/Include/stm32f1xx.h" "$TMP/f1cmsis/Include/stm32f103xb.h" \
   "$TMP/f1cmsis/Include/system_stm32f1xx.h" "$VENDOR/stm32/f1/cmsis/Include/"
cp "$TMP/f1cmsis/Source/Templates/system_stm32f1xx.c" "$VENDOR/stm32/f1/cmsis/Source/Templates/"
cp "$TMP/f1cmsis/Source/Templates/gcc/startup_stm32f103xb.s" "$VENDOR/stm32/f1/cmsis/Source/Templates/gcc/"
cp "$TMP/f1cmsis/Source/Templates/gcc/linker/STM32F103XB_FLASH.ld" "$VENDOR/stm32/f1/cmsis/Source/Templates/gcc/linker/"

# --- G4 HAL
cp "$TMP/g4hal/LICENSE.md" "$VENDOR/stm32/g4/LICENSE.md"
cp "$TMP/g4cmsis/LICENSE.md" "$VENDOR/stm32/g4/LICENSE-cmsis.md"
cp "$TMP/g4hal/Inc/"*.h "$VENDOR/stm32/g4/Inc/"
mkdir -p "$VENDOR/stm32/g4/Inc/Legacy"
cp "$TMP/g4hal/Inc/Legacy/"*.h "$VENDOR/stm32/g4/Inc/Legacy/"
for f in stm32g4xx_hal.c stm32g4xx_hal_cortex.c stm32g4xx_hal_dma.c \
         stm32g4xx_hal_dma_ex.c stm32g4xx_hal_gpio.c \
         stm32g4xx_hal_rcc.c stm32g4xx_hal_rcc_ex.c stm32g4xx_hal_uart.c \
         stm32g4xx_hal_uart_ex.c; do
  cp "$TMP/g4hal/Src/$f" "$VENDOR/stm32/g4/Src/"
done
cp "$TMP/g4cmsis/Include/stm32g4xx.h" "$TMP/g4cmsis/Include/stm32g431xx.h" \
   "$TMP/g4cmsis/Include/system_stm32g4xx.h" "$VENDOR/stm32/g4/cmsis/Include/"
cp "$TMP/g4cmsis/Source/Templates/system_stm32g4xx.c" "$VENDOR/stm32/g4/cmsis/Source/Templates/"
cp "$TMP/g4cmsis/Source/Templates/gcc/startup_stm32g431xx.s" "$VENDOR/stm32/g4/cmsis/Source/Templates/gcc/"

echo "vendored ST HAL/CMSIS into $VENDOR"
du -sh "$VENDOR"
