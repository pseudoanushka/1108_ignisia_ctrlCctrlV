CC = qcc -Vgcc_ntox86_64
CFLAGS = -std=c11 -D_QNX_SOURCE -Wall -Wextra -Werror -O2 -I../../embedded
OUT = ../build
COMMON = shared_ring.h ../../embedded/risk.h
.PHONY: all components
all: $(OUT)/sepsis_rm $(OUT)/telemetry_sim
all: $(OUT)/ml_predictor $(OUT)/risk_bridge $(OUT)/fault_probe

$(OUT)/risk_bridge: risk_bridge.c
	$(CC) $(CFLAGS) risk_bridge.c -lssl -lcrypto -lsocket -o $@

$(OUT)/fault_probe: fault_probe.c
	$(CC) $(CFLAGS) fault_probe.c -o $@

MODEL = ../../embedded/risk.c lgbm_model.c
components: all
	$(CC) $(CFLAGS) -I. ../tests/device.c -o $(OUT)/device
	$(CC) $(CFLAGS) -I. -DRISK_MESH ../tests/components.c $(MODEL) -lm -o $(OUT)/components
	cd $(OUT) && mkifs ../tests/components.build components.ifs

$(OUT)/ml_predictor: ml_predictor.c $(COMMON) $(MODEL) lgbm_model.h
	$(CC) $(CFLAGS) -I. -DRISK_MESH ml_predictor.c $(MODEL) -lm -o $@

$(OUT)/sepsis_rm: sepsis_rm.c rules.h $(COMMON) ../../embedded/monitor.c ../../embedded/monitor.h
	$(CC) $(CFLAGS) -ffunction-sections -Wl,--gc-sections sepsis_rm.c ../../embedded/monitor.c -lm -o $@

$(OUT)/telemetry_sim: telemetry_sim.c $(COMMON)
	$(CC) $(CFLAGS) telemetry_sim.c -lm -o $@
