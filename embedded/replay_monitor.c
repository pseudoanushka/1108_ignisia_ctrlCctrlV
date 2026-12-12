/* Offline stdin protocol: reset bit then 40 fields. No labels or patient IDs. */
#include "monitor.h"
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

int main(void) {
    monitor_state state = {0};
    char line[4096];
    unsigned long row = 0;
    while (fgets(line, sizeof line, stdin)) {
        ++row;
        if (!strchr(line, '\n') && !feof(stdin)) return 1;
        const char *sep = " \t\r\n";
        char *token = strtok(line, sep);
        if (!token) return 1;
        if (!strcmp(token, "1")) state = (monitor_state){0};
        else if (strcmp(token, "0") || row == 1) return 1;
        double fields[40];
        for (unsigned i = 0; i < 40; ++i) {
            token = strtok(NULL, sep);
            if (!token) return 1;
            if (!strcmp(token, "NA")) fields[i] = NAN;
            else {
                char *end;
                fields[i] = strtod(token, &end);
                if (*end || !isfinite(fields[i])) return 1;
            }
        }
        if (strtok(NULL, sep)) return 1;
        monitor_result result;
        if (monitor_step(&state, fields, &result)) {
            fprintf(stderr, "Invalid observation at row %lu\n", row);
            return 2;
        }
        episode_event e = result.event;
        if (printf("%.17g %.17g %d %d %d %d %d %d\n",
                   result.score.raw, result.score.calibrated, e.delivered, e.active,
                   e.reentry, e.escalation, e.recovery, e.timeout) < 0) return 3;
    }
    return !row || ferror(stdin) || fflush(stdout) != 0;
}
