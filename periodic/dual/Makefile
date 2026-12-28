# Standalone GNU Make project for STM32CubeIDE or the Arm GNU toolchain.
# Select the role, speed and payload in periodic_config.h, then rebuild.
ROOT := ../..
HAL := $(ROOT)/Drivers/STM32H7xx_HAL_Driver
CMSIS := $(ROOT)/Drivers/CMSIS
DEVICE := $(CMSIS)/Device/ST/STM32H7xx
LD_FILE := $(ROOT)/tools/stm32h753vi.ld
CC := arm-none-eabi-gcc
CPU := -mcpu=cortex-m7 -mthumb -mfpu=fpv5-d16 -mfloat-abi=hard
FLAGS := $(CPU) -Os -g3 -ffunction-sections -fdata-sections -fno-common \
  -DUSE_HAL_DRIVER -DSTM32H753xx -DUSE_PWR_LDO_SUPPLY -DHSE_VALUE=20000000UL -DPERIODIC_FDCAN=1 \
  -I. -I$(ROOT)/Core/Inc -I$(HAL)/Inc -I$(HAL)/Inc/Legacy -I$(DEVICE)/Include -I$(CMSIS)/Include
VPATH := $(ROOT)/Core/Src:$(HAL)/Src:$(DEVICE)/Source/Templates/gcc
HAL_NAMES := cortex fdcan rcc rcc_ex flash flash_ex gpio hsem dma dma_ex mdma pwr pwr_ex
HAL_EXTRA := i2c i2c_ex exti spi spi_ex tim tim_ex
OBJECTS := main.o stm32h7xx_it.o stm32h7xx_hal_msp.o \
  $(addprefix stm32h7xx_hal_,$(addsuffix .o,$(HAL_NAMES))) stm32h7xx_hal.o \
  $(addprefix stm32h7xx_hal_,$(addsuffix .o,$(HAL_EXTRA))) system_stm32h7xx.o startup_stm32h753xx.o periodic.o

.PHONY: all clean
all: Dual_H753.hex

%.o: %.c Makefile
	$(CC) $(FLAGS) -MMD -MP -c $< -o $@

startup_stm32h753xx.o: startup_stm32h753xx.s Makefile
	$(CC) $(CPU) -c $< -o $@

Dual_H753.elf: $(OBJECTS) $(LD_FILE)
	$(CC) $(CPU) -nostartfiles "$(shell $(CC) $(CPU) -print-file-name=crti.o)" $(OBJECTS) \
	  "$(shell $(CC) $(CPU) -print-file-name=crtn.o)" -T $(LD_FILE) --specs=nano.specs \
	  -Wl,--undefined=periodic_settings,--gc-sections,--fatal-warnings,--build-id=none -o $@

Dual_H753.hex: Dual_H753.elf
	arm-none-eabi-objcopy --gap-fill 0xff -O ihex $< $@

clean:
	$(RM) $(OBJECTS) $(OBJECTS:.o=.d) Dual_H753.elf Dual_H753.hex

-include $(OBJECTS:.o=.d)
