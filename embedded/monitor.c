#include "monitor.h"
#include <math.h>

/* Exact binary64 representations of Python's 0.05 and 0.03 even on x87. */
static const double high = 0x1.999999999999ap-5;
static const double low = 0x1.eb851eb851eb8p-6;

static void close_episode(episode_state *s) {
    s->active = 0;
    s->last_delivery = 0;
    s->peak = 0;
}

/* Strict gap handling in constant time, even for large hour jumps. */
static void missing_hours(episode_state *s, uint32_t count, episode_event *e) {
    s->high = s->low = 0;
    s->missing = count >= 6 - s->missing ? 6 : s->missing + count;
    if (s->active && s->missing == 6) {
        e->timeout = 1;
        close_episode(s);
    }
}

int episode_step(episode_state *s, uint32_t hour, double p, episode_event *out) {
    if (!s || !out || hour <= s->hour || p < 0 || p > 1) return -1;
    episode_event e = {0};
    if (s->hour && hour - s->hour > 1)
        missing_hours(s, hour - s->hour - 1, &e);
    if (isnan(p)) {
        missing_hours(s, 1, &e);
    } else {
        s->missing = 0;
        s->high = p >= high ? s->high + 1 : 0;
        s->low = p < low ? s->low + 1 : 0;
        if (s->active && s->low >= 2) {
            close_episode(s);
            e.recovery = 1;
        }
    }
    e.cooling = s->active && hour - s->last_delivery < 6;
    /* Episode-only mode permits peak escalations even during cooldown. */
    if (s->high >= 2) {
        e.escalation = s->active && p > s->previous && (double)(p - s->peak) >= high;
        e.reentry = !s->active && s->ever;
        e.delivered = !s->active || e.escalation;
    }
    if (e.delivered) {
        s->last_delivery = hour;
        s->ever = s->active = 1;
    }
    if (s->active && p > s->peak) s->peak = p;
    s->hour = hour;
    s->previous = p;
    e.active = s->active;
    *out = e;
    return 0;
}

int monitor_step(monitor_state *s, const double fields[40], monitor_result *out) {
    if (!s || !out || s->episode.hour != s->risk.hour) return -1;
    monitor_result result;
    int status = risk_step(&s->risk, fields, &result.score);
    if (status) return status;
    /* risk_step already validated the hour and returned a finite probability. */
    status = episode_step(&s->episode, s->risk.hour, result.score.calibrated, &result.event);
    if (status) return status;
    *out = result;
    return 0;
}
