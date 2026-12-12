/* Synthetic VM benchmark only. Time batches to avoid per-call timer overhead. */
#define _POSIX_C_SOURCE 200809L
#include "monitor.h"
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/utsname.h>
#include <time.h>

enum { ROWS = 216, BATCHES = 20 };
static double input[ROWS][40];
static int reset[ROWS];

int main(void) {
    struct utsname os;
    if (uname(&os)) return 1;
    printf("GUEST %s %s %s\n", os.sysname, os.release, os.machine);
    for (int i = 0; i < ROWS; ++i) {
        if (scanf("%d", &reset[i]) != 1) return 2;
        for (int j = 0; j < 40; ++j) {
            char token[64];
            if (scanf("%63s", token) != 1) return 2;
            if (!strcmp(token, "NA")) input[i][j] = NAN;
            else {
                char *end;
                input[i][j] = strtod(token, &end);
                if (*end || !isfinite(input[i][j])) return 2;
            }
        }
    }
    int alerts = 0;
    struct timespec start, end;
    for (int batch = -1; batch < BATCHES; ++batch) {
        monitor_state state = {0};
        if (batch == 0 && clock_gettime(CLOCK_MONOTONIC, &start)) return 3;
        for (int i = 0; i < ROWS; ++i) {
            monitor_result result;
            if (reset[i]) state = (monitor_state){0};
            if (monitor_step(&state, input[i], &result)) return 4;
            if (batch >= 0) alerts += result.event.delivered;
        }
    }
    if (clock_gettime(CLOCK_MONOTONIC, &end)) return 3;
    double ns = 1e9 * (end.tv_sec - start.tv_sec) + end.tv_nsec - start.tv_nsec;
    printf("BENCH %d %d %.0f\n", BATCHES * ROWS, alerts, ns);
    return ns <= 0;
}
