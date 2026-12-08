CC      ?= cc
CFLAGS  := -std=c11 -O2 -fPIC -ffp-contract=off -Wall -Wextra -Werror -Wdouble-promotion -Wfloat-conversion -Icore/include
SRCS    := $(wildcard core/*.c)
LIB     := build/libcoolherd.so

.PHONY: lib test
lib: $(LIB)

$(LIB): $(SRCS) $(wildcard core/*.h core/include/*.h)
	@mkdir -p build
	$(CC) $(CFLAGS) -shared -o $@ $(SRCS) -lm

test: lib
	.venv/bin/pytest -q
	node --test dashboard/test/*.test.mjs
