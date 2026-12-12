/* Offline benchmark only. This interface must not drive patient care. */
#ifndef SEPSIS_RISK_H
#define SEPSIS_RISK_H
#include <stdint.h>

typedef struct {
    double history[24][34], last[34];
    uint32_t seen[34], hour;
    unsigned count;
} risk_state;

typedef struct { double raw, calibrated; } risk_result;

/* Zero initialize a separate state per encounter. NaN denotes an absent field.
 * Success returns 0. On failure the state and result are unchanged. */
int risk_step(risk_state *state, const double fields[40], risk_result *out);
#endif
