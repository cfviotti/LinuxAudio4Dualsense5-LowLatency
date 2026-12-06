CC = gcc
OUTPUT ?= ../../dist/lowlatency

.PHONY: all
all: $(OUTPUT)/continuous-probe

$(OUTPUT):
	mkdir -p "$@"

$(OUTPUT)/continuous-probe: continuous_pcm.c | $(OUTPUT)
	$(CC) -O2 -std=gnu11 -Wall -Wextra $(CFLAGS) $< `pkg-config --cflags --libs libpipewire-0.3` -lm $(LDFLAGS) -o "$@"
