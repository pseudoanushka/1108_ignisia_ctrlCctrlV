/* Fixed-size little-endian double vectors for x86 host and QNX guest. */
#include "lgbm_model.h"
#include <math.h>
#include <stdio.h>
#include <stdlib.h>

int main(void) {
    double x[LGBM_FEATURES] = {0}, target[2], raw = 0, cal = 0;
    lgbm_result result = {-1, -1};
    x[0] = INFINITY;
    if (!lgbm_predict_sepsis(x, LGBM_FEATURES, &result) ||
        !lgbm_predict_sepsis(x, LGBM_FEATURES-1, &result) || result.raw != -1) return 1;
    FILE *f = fopen("vectors.bin", "rb");
    if (!f) return 2;
    unsigned rows = 0;
    for (;;) {
        size_t bytes = fread(x, 1, sizeof x, f);
        if (!bytes && feof(f)) break;
        if (bytes != sizeof x || fread(target, sizeof(double), 2, f) != 2) return 3;
        if (lgbm_predict_sepsis(x, LGBM_FEATURES, &result)) return 4;
        if (!isfinite(result.raw) || !isfinite(result.calibrated) ||
            !isfinite(target[0]) || !isfinite(target[1])) return 5;
        raw = fmax(raw, fabs(result.raw - target[0]));
        cal = fmax(cal, fabs(result.calibrated - target[1]));
        if ((result.calibrated >= .05) != (target[1] >= .05) ||
            (result.calibrated < .03) != (target[1] < .03)) return 6;
        ++rows;
    }
    fclose(f);
    if (!rows || raw > 1e-5 || cal > 1e-5) return 7;
    printf("PARITY %u %.12g %.12g\n", rows, raw, cal);
    return 0;
}
