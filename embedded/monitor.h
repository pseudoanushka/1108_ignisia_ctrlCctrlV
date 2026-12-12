/* Offline replay only. Zero-initialize one state per encounter. */
#ifndef QNX_MONITOR_H
#define QNX_MONITOR_H
#include "risk.h"

typedef struct {
    double peak, previous;
    uint32_t hour, last_delivery;
    unsigned high, low, missing;
    int active, ever;
} episode_state;

typedef struct {
    int delivered, active, reentry, escalation, recovery, timeout, cooling;
} episode_event;

typedef struct { risk_state risk; episode_state episode; } monitor_state;
typedef struct { risk_result score; episode_event event; } monitor_result;

/* NAN denotes a missing score. timeout includes timeouts inside an implicit gap. */
int episode_step(episode_state *s, uint32_t hour, double score, episode_event *out);
/* Requires consecutive benchmark rows. On error discard output. */
int monitor_step(monitor_state *s, const double fields[40], monitor_result *out);
#endif
