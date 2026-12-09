# make fw (from the repository root) or make -C fw: the CoolHerd firmware for the BGK-RA6E2 (R7FA6E2BB3CFM).
#   FWNAME=ra6e2-p1   name reported in stat (default ra6e2-0.3, or ra6e2-0.3w with WDT=1)
#   WDT=1             keep the generated OFS0 (IWDT auto-start) and also write coolherd-ofs0.srec
#   PROBE=store       build fw/port/probe_store.c (data-flash probe, Task 12) instead of fw/port/main_loop.c
# From fw/local.mk (untracked, see fw/local.mk.example):
#   CH_MQTT_BROKER    the broker's host or IPv4 address, port 1883; required (no default)
#   CH_MQTT_USER      the MQTT user name, also the topic prefix <u>/ch/...; default coolherd
# The MQTT password is never in the build: it is entered by hand in the module (AT+NWMQLI, decision A).
# Outputs in build/fw/: coolherd.elf, coolherd.map, coolherd-code.srec, [coolherd-ofs0.srec], size.txt.

ROOT    := $(abspath ..)
E2      := $(ROOT)/fw/e2
B       := $(ROOT)/build/fw
OBJDIR  := $(B)/obj

-include $(ROOT)/fw/local.mk

CH_MQTT_USER ?= coolherd

# The image always holds the AT layer, so a missing or malformed broker stops the build here instead of giving
# an image that stays silent (at_init refuses names outside these sets).
ifneq ($(filter-out clean,$(or $(MAKECMDGOALS),all)),)
ifeq ($(strip $(CH_MQTT_BROKER)),)
$(error CH_MQTT_BROKER is not set: copy fw/local.mk.example to fw/local.mk and set the broker's address there)
endif
ifneq ($(shell printf '%s' '$(CH_MQTT_BROKER)' | grep -Ex '[A-Za-z0-9.-]{1,64}'),$(CH_MQTT_BROKER))
$(error CH_MQTT_BROKER '$(CH_MQTT_BROKER)' must be 1-64 characters from [A-Za-z0-9.-])
endif
ifneq ($(shell printf '%s' '$(CH_MQTT_USER)' | grep -Ex '[A-Za-z0-9._-]{1,32}'),$(CH_MQTT_USER))
$(error CH_MQTT_USER '$(CH_MQTT_USER)' must be 1-32 characters from [A-Za-z0-9._-])
endif
endif

CROSS   ?= arm-none-eabi-
CC      := $(CROSS)gcc
OBJCOPY := $(CROSS)objcopy
OBJDUMP := $(CROSS)objdump
PYTHON  ?= python3

WDT     ?= 0
ifeq ($(WDT),1)
FWNAME  ?= ra6e2-0.3w
OFS0_CFLAGS :=
else
FWNAME  ?= ra6e2-0.3
# Board value read in B0 (IWDT and WDT stopped after reset), so this ELF carries no watchdog start in OFS0.
OFS0_CFLAGS := -DBSP_CFG_OPTION_SETTING_OFS0=0xFFFFFFFFU
endif

# From fw/e2/build_reference/compile_commands.json and coolherd_fsp.elf.in (e2 studio build, GCC 15.3.1).
TARGET  := -mcpu=cortex-m33 -mthumb -mfloat-abi=hard -mfpu=fpv5-sp-d16
E2CODE  := -fmessage-length=0 -fsigned-char -fno-strict-aliasing -g \
           -Wno-stringop-overflow -Wno-format-truncation --param=min-pagesize=0
E2DEFS  := -D_RENESAS_RA_ -D_RA_CORE=CM33 -D_RA_ORDINAL=1
# "-I." of the e2 build is its Debug/ directory (bsp_linker_info.h); the copy is in build_reference/.
E2INC   := -I$(E2)/ra_cfg/fsp_cfg/bsp -I$(E2)/build_reference -I$(E2)/ra_gen -I$(E2)/ra_cfg/fsp_cfg \
           -I$(E2)/src -I$(E2)/ra/fsp/inc -I$(E2)/ra/fsp/inc/api -I$(E2)/ra/fsp/inc/instances \
           -I$(E2)/ra/arm/CMSIS_6/CMSIS/Core/Include
LIBC    := --specs=nano.specs

# Plan flags (Task 8 Step 3).
PLAN    := -std=c11 -O2 -ffunction-sections -fdata-sections -Wall -Wextra -Wdouble-promotion -ffp-contract=off \
           -I$(ROOT)/core/include -I$(ROOT)/fw/app -I$(ROOT)/fw/port

CFLAGS  := $(TARGET) $(E2CODE) $(E2DEFS) $(PLAN) $(E2INC) $(OFS0_CFLAGS) -DCH_FW_NAME='"$(FWNAME)"' \
           -DCH_MQTT_BROKER='"$(CH_MQTT_BROKER)"' -DCH_MQTT_USER='"$(CH_MQTT_USER)"'
OWNWARN := -Werror

FSP_SRCS := $(shell find $(E2)/ra -name '*.c') $(wildcard $(E2)/ra_gen/*.c) $(E2)/src/hal_warmstart.c
# Exactly one hal_entry: fw/port/main_loop.c, or with PROBE=<name> fw/port/probe_<name>.c instead.
PROBE   ?=
ifeq ($(PROBE),)
ENTRY   := $(ROOT)/fw/port/main_loop.c
else ifeq ($(PROBE),store)
ENTRY   := $(ROOT)/fw/port/probe_store.c
else
$(error PROBE '$(PROBE)' is not known (only store))
endif
PORT_SRCS := $(filter-out $(ROOT)/fw/port/main_loop.c $(ROOT)/fw/port/probe_%.c,$(wildcard $(ROOT)/fw/port/*.c))
OWN_SRCS := $(PORT_SRCS) $(ENTRY) $(wildcard $(ROOT)/fw/app/*.c) $(wildcard $(ROOT)/core/*.c)
FSP_OBJS := $(patsubst $(ROOT)/%.c,$(OBJDIR)/%.o,$(FSP_SRCS))
OWN_OBJS := $(patsubst $(ROOT)/%.c,$(OBJDIR)/%.o,$(OWN_SRCS))

ELF     := $(B)/coolherd.elf
MAP     := $(B)/coolherd.map
CODE    := $(B)/coolherd-code.srec
OFS0    := $(B)/coolherd-ofs0.srec
STAMP   := $(B)/build-options.txt
RANGES  := $(PYTHON) $(ROOT)/tools/fw/srec_ranges.py

OUTPUTS := $(CODE) $(B)/size.txt
ifeq ($(WDT),1)
OUTPUTS += $(OFS0)
endif

.PHONY: all clean FORCE
all: $(OUTPUTS)

# Rebuild everything when the name, the watchdog variant, the probe or the MQTT settings change.
OPTIONS := FWNAME=$(FWNAME) WDT=$(WDT) PROBE=$(PROBE) CC=$(CC) CH_MQTT_BROKER=$(CH_MQTT_BROKER) CH_MQTT_USER=$(CH_MQTT_USER)
$(STAMP): FORCE
	@mkdir -p $(B)
	@echo "$(OPTIONS)" | cmp -s - $@ || echo "$(OPTIONS)" > $@

$(FSP_OBJS): $(OBJDIR)/%.o: $(ROOT)/%.c $(STAMP) Makefile
	@mkdir -p $(dir $@)
	$(CC) $(CFLAGS) -MMD -MP -c -o $@ $<

$(OWN_OBJS): $(OBJDIR)/%.o: $(ROOT)/%.c $(STAMP) Makefile
	@mkdir -p $(dir $@)
	$(CC) $(CFLAGS) $(OWNWARN) -MMD -MP -c -o $@ $<

$(ELF): $(FSP_OBJS) $(OWN_OBJS) $(E2)/script/fsp.ld $(E2)/build_reference/memory_regions.ld \
        $(E2)/build_reference/fsp_gen.ld
	$(CC) $(TARGET) -g -T fsp.ld -L $(E2)/script -L $(E2)/build_reference -Wl,--gc-sections \
	    -Wl,-Map,$(MAP) $(LIBC) -o $@ -Wl,--start-group $(FSP_OBJS) $(OWN_OBJS) -lm -Wl,--end-group
	$(OBJDUMP) -h $@ > $(B)/sections.txt

# Code flash only: drop every section whose load address is at or above 0x01000000 (option words, data flash).
$(CODE): $(ELF) $(ROOT)/tools/fw/srec_ranges.py
	$(OBJCOPY) -O srec $$($(OBJDUMP) -h $< | \
	    awk '$$1 ~ /^[0-9]+$$/ && substr($$5,1,2) != "00" {printf "-R %s ", $$2}') $< $@.tmp
	$(RANGES) $@.tmp --within 00000000-0003FFFF
	mv $@.tmp $@
	$(if $(filter 1,$(WDT)),,rm -f $(OFS0))

# The OFS0 word only: the one section loaded at 0x0100A100 (named __option_setting_ofs0_reg$$ by fsp_gen.ld).
$(OFS0): $(ELF) $(ROOT)/tools/fw/srec_ranges.py
	sec=$$($(OBJDUMP) -h $< | awk '$$1 ~ /^[0-9]+$$/ && $$5 == "0100a100" {print $$2}'); \
	    test -n "$$sec" && $(OBJCOPY) -O srec -j "$$sec" $< $@.tmp
	$(RANGES) $@.tmp --exact 0100A100-0100A103
	mv $@.tmp $@

$(B)/size.txt: $(ELF) $(ROOT)/tools/fw/map_size.py
	$(PYTHON) $(ROOT)/tools/fw/map_size.py $(MAP) > $@.tmp
	mv $@.tmp $@
	cat $@

clean:
	rm -rf $(B)

FORCE:

-include $(FSP_OBJS:.o=.d) $(OWN_OBJS:.o=.d)
