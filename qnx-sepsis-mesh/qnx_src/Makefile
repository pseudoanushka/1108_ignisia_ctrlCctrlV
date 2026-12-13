CC = qcc -Vgcc_ntox86_64
CFLAGS = -std=c11 -D_QNX_SOURCE -Wall -Wextra -Werror -O2 -I../../embedded
OUT = ../build
COMMON = shared_ring.h ../../embedded/risk.h
.PHONY: all
all: $(OUT)/sepsis_rm $(OUT)/telemetry_sim

$(OUT)/sepsis_rm: sepsis_rm.c rules.h $(COMMON) ../../embedded/monitor.c ../../embedded/monitor.h
	$(CC) $(CFLAGS) -ffunction-sections -Wl,--gc-sections sepsis_rm.c ../../embedded/monitor.c -lm -o $@

$(OUT)/telemetry_sim: telemetry_sim.c $(COMMON)
	$(CC) $(CFLAGS) telemetry_sim.c -lm -o $@
