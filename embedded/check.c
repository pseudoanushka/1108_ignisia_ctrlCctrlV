/* Offline synthetic test harness. Reads vectors from stdin. */
#include "risk.h"
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#ifndef EXPECT_ROWS
#define EXPECT_ROWS 216
#endif

int main(void) {
    risk_state s = {0};
    risk_result r;
    int reset, n = 0;
    double fields[40], raw, cal, max_raw = 0, max_cal = 0;
    while (scanf("%d", &reset) == 1) {
        if (reset) s = (risk_state){0};
        for (int i = 0; i < 40; i++) {
            char token[64];
            if (scanf("%63s", token) != 1) return 1;
            fields[i] = strcmp(token, "NA") ? strtod(token, NULL) : NAN;
        }
        if (scanf("%lf%lf", &raw, &cal) != 2 || risk_step(&s, fields, &r)) return 2;
        max_raw = fmax(max_raw, fabs(raw-r.raw));
        max_cal = fmax(max_cal, fabs(cal-r.calibrated));
        if ((cal >= .05) != (r.calibrated >= .05) ||
            (cal < .03) != (r.calibrated < .03)) return 3;
        if (!risk_step(&s, fields, &r)) return 4;
        fields[39] += 2;
        if (!risk_step(&s, fields, &r)) return 5;
        ++n;
    }
    printf("rows %d, state bytes %lu, max errors raw %.12g calibrated %.12g\n",
           n, (unsigned long)sizeof s, max_raw, max_cal);
    return n == EXPECT_ROWS && max_raw < 1e-9 && max_cal < 1e-9 ? 0 : 6;
}
