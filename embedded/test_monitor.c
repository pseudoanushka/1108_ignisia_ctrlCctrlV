#include "monitor.h"
#include <assert.h>
#include <math.h>
#include <stdio.h>

static episode_event step(episode_state *s, uint32_t hour, double score) {
    episode_event event;
    int status = episode_step(s, hour, score, &event);
    assert(status == 0);
    return event;
}

int main(void) {
    episode_state s = {0};
    episode_event e;
    assert(!step(&s, 1, .05).delivered);
    assert(!step(&s, 2, NAN).active);
    assert(!step(&s, 3, .05).delivered);
    assert(!step(&s, 5, .05).delivered);
    e = step(&s, 6, .05);
    assert(e.delivered && e.active && !e.escalation && !e.reentry);
    e = step(&s, 7, .10);
    assert(e.cooling && e.escalation && e.delivered && s.last_delivery == 7);
    assert(!step(&s, 8, .14).delivered);
    assert(!step(&s, 9, .17).delivered); /* peak, not last delivery */
    e = step(&s, 13, .17);
    assert(!e.cooling && !e.delivered && e.active);
    assert(step(&s, 14, .02).active);
    assert(step(&s, 15, .03).active);
    assert(step(&s, 16, .02).active);
    assert(step(&s, 18, .02).active);
    assert(step(&s, 19, .02).recovery);
    assert(!step(&s, 20, .06).delivered);
    assert(step(&s, 21, .06).reentry);
    step(&s, 22, .01);
    assert(step(&s, 23, .01).recovery);
    step(&s, 24, .06);
    e = step(&s, 25, .06);
    assert(e.delivered && e.reentry && !e.cooling);
    assert(step(&s, 30, NAN).active);
    assert(step(&s, 31, NAN).timeout);
    step(&s, 32, .1);
    assert(step(&s, 33, .1).delivered);
    e = step(&s, 40, .1);
    assert(e.timeout && !e.active && !e.delivered);
    assert(episode_step(&s, 40, .1, &e) != 0);
    assert(episode_step(&s, 39, .1, &e) != 0);
    assert(episode_step(&s, 41, INFINITY, &e) != 0);
    assert(step(&s, 41, .1).delivered);
    monitor_state patient = {0};
    monitor_result result;
    double fields[40] = {0};
    fields[39] = 1;
    assert(!monitor_step(&patient, fields, &result));
    assert(monitor_step(&patient, fields, &result) != 0);
    fields[39] = 3;
    assert(monitor_step(&patient, fields, &result) != 0);
    assert(patient.risk.hour == 1 && patient.episode.hour == 1);
    printf("Monitor tests passed. State bytes: %lu\n", (unsigned long)sizeof patient);
    return 0;
}
