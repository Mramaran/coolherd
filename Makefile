CC      ?= cc
CFLAGS  := -std=c11 -O2 -fPIC -ffp-contract=off -Wall -Wextra -Werror -Wdouble-promotion -Wfloat-conversion -Icore/include
SRCS    := $(wildcard core/*.c)
LIB     := build/libcoolherd.so

.PHONY: lib fwlib fw test broker emu dashboard
lib: $(LIB)

$(LIB): $(SRCS) $(wildcard core/*.h core/include/*.h)
	@mkdir -p build
	$(CC) $(CFLAGS) -shared -o $@ $(SRCS) -lm

FWSRCS  := $(wildcard fw/app/*.c)
FWLIB   := build/libchfw.so

fwlib: $(FWLIB)

$(FWLIB): $(FWSRCS) $(wildcard fw/app/*.h core/include/*.h)
	@mkdir -p build
	$(CC) $(CFLAGS) -Ifw/app -shared -o $@ $(FWSRCS)

# Board firmware (fw/Makefile): build/fw/coolherd.elf, coolherd-code.srec, size.txt. FWNAME=..., WDT=1.
fw:
	$(MAKE) -C fw

test: lib fwlib
	.venv/bin/pytest -q
	node --test dashboard/test/*.test.mjs

# Demo runners (host/link/README.md). The system broker holds 127.0.0.1:1883: a person stops it first.
broker:
	.venv/bin/python -m host.link.broker --dir build/broker --bind 0.0.0.0 --port 1883 --ws-port 9001

emu: lib
	.venv/bin/python -m host.link.emu --flash build/emu.flash

dashboard:
	.venv/bin/python -m http.server 8000 --directory dashboard
