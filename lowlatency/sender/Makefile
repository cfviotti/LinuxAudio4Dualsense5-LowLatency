CC = gcc
PKGS = libpipewire-0.3 opus
REFERENCE_DEFINES = -DEDGE_RESEARCH_MATCHED_SLOT -DRESEARCH_WORKER -DRESEARCH_CHUNK_DIAG \
	-DEDGE_EXPERIMENT_EXACT_RATIO -DEDGE_EXPERIMENT_SETUP_GATE \
	-DEDGE_EXPERIMENT_SETUP_COLLISION_CAS -DEDGE_EXPERIMENT_QUIT_FAIL_EXIT \
	-DEDGE_EXPERIMENT_SIGNAL_QUIT_FAIL_EXIT -DEDGE_LOCAL_PACKET_TELEMETRY

OUTPUT ?= ../../dist/lowlatency
.PHONY: all labs

all: $(OUTPUT)/sender-bin $(OUTPUT)/sender-adjustable

labs: $(OUTPUT)/sender-optional

$(OUTPUT):
	mkdir -p "$@"

$(OUTPUT)/sender-bin: final_fe24.c | $(OUTPUT)
	$(CC) -O2 $(CPPFLAGS) $(CFLAGS) $(REFERENCE_DEFINES) $< `pkg-config --cflags --libs $(PKGS)` -lz -lm -lpthread $(LDFLAGS) -o "$@"

$(OUTPUT)/adjustable.c: final_fe24.c make_adjustable.py | $(OUTPUT)
	python3 -B make_adjustable.py $< "$@"

$(OUTPUT)/sender-adjustable: $(OUTPUT)/adjustable.c
	$(CC) -O2 $(CPPFLAGS) $(CFLAGS) $(REFERENCE_DEFINES) $< `pkg-config --cflags --libs $(PKGS)` -lz -lm -lpthread $(LDFLAGS) -o "$@"

$(OUTPUT)/optional.c: final_fe24.c $(wildcard optional/*.py optional/*.c) | $(OUTPUT)
	python3 -B optional/generate.py $< "$@"

$(OUTPUT)/sender-optional: $(OUTPUT)/optional.c
	$(CC) -O2 $(CPPFLAGS) $(CFLAGS) $(REFERENCE_DEFINES) $< `pkg-config --cflags --libs $(PKGS)` -lz -lm -lpthread $(LDFLAGS) -o "$@"
