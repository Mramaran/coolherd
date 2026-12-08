CC      = arm-none-eabi-gcc
OBJCOPY = arm-none-eabi-objcopy
CFLAGS  = -mcpu=cortex-m33 -mthumb -mfloat-abi=soft -O1 -g -ffreestanding -fno-builtin \
          -Wall -Wextra -Werror -std=c11
LDFLAGS = -nostdlib -T link.ld -Wl,--gc-sections -Wl,-Map=build/da16600.map

all: build/da16600.bin

build/da16600.elf: main.c link.ld
	mkdir -p build
	$(CC) $(CFLAGS) $(LDFLAGS) -o $@ main.c

build/da16600.bin: build/da16600.elf
	$(OBJCOPY) -O binary $< $@
	arm-none-eabi-nm $< | grep -E ' (_start|g_res|__stack_top__)$$'

clean:
	rm -rf build

.PHONY: all clean
