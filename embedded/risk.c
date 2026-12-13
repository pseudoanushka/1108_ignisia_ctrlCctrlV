#include "risk.h"
#include <math.h>
#ifdef RISK_MESH
#include "lgbm_model.h"
#else
#ifdef RISK_LIGHTGBM
#include "trees.inc"
#else
#include "weights.inc"
#endif

static double sigmoid(double x) {
    double z = exp(-fabs(x));
    return x >= 0 ? 1 / (1 + z) : z / (1 + z);
}
#endif

/* Oldest to newest. Time offsets are relative to the current row. */
static int stats(const risk_state *s, unsigned col, unsigned window, double *f) {
    unsigned n = 0, len = s->count < window ? s->count : window;
    double x[24], t[24], lo = INFINITY, hi = -INFINITY;
    long double avg = 0, center = 0, var = 0, cov = 0, denom = 0;
    for (unsigned back = len; back > 0; --back) {
        double v = s->history[(s->hour - (back-1)) % 24][col];
        if (isnan(v)) continue;
        x[n] = v;
        t[n++] = (double)len - back;
        if (v < lo) lo = v;
        if (v > hi) hi = v;
    }
    f[0] = n;
    if (!n) {
        for (int i = 1; i < 6; ++i) f[i] = NAN;
        return 0;
    }
    for (unsigned i = 0; i < n; ++i) {
        avg += x[i] / n;
        center += t[i];
    }
    center /= n;
    for (unsigned i = 0; i < n; ++i) {
        double dx = x[i] - (double)avg, dt = t[i] - (double)center;
        var += dx * dx / n;
        cov += dx * dt;
        denom += dt * dt;
    }
    f[1] = (double)avg;
    f[2] = sqrt((double)var);
    f[3] = lo;
    f[4] = hi;
    f[5] = n > 1 ? (double)cov / (double)denom : NAN;
    return isfinite(f[1]) && isfinite(f[2]) && (n == 1 || isfinite(f[5])) ? 0 : -1;
}

int risk_step(risk_state *state, const double fields[40], risk_result *out) {
    if (!state || !fields || !out) return -1;
    double h = fields[39];
    if (!isfinite(h) || h < 1 || h > UINT32_MAX || h != floor(h) ||
        (state->hour && h != (double)state->hour + 1)) return -1;
    for (int i = 0; i < 40; ++i)
        if (isinf(fields[i])) return -1;

    risk_state next = *state;
    next.hour = (uint32_t)h;
    if (next.count < 24) ++next.count;
    double features[522];
    unsigned k = 0;
    for (unsigned i = 0; i < 34; ++i) {
        next.history[next.hour % 24][i] = fields[i];
        if (!isnan(fields[i])) {
            next.last[i] = fields[i];
            next.seen[i] = next.hour;
        }
        features[k++] = next.seen[i] ? next.last[i] : NAN;
        features[k++] = next.seen[i] ? (double)(next.hour - next.seen[i]) : NAN;
        features[k++] = !isnan(fields[i]);
        if (stats(&next, i, 6, features+k) ||
            stats(&next, i, 24, features+k+6)) return -2;
        k += 12;
    }
    for (int i = 34; i < 40; ++i) {
        features[k++] = fields[i];
        features[k++] = !!isnan(fields[i]);
    }
#ifdef RISK_MESH
    lgbm_result prediction;
    if (lgbm_predict_sepsis(features, k, &prediction)) return -2;
    *out = (risk_result){prediction.raw, prediction.calibrated};
#else
#ifdef RISK_LIGHTGBM
    double logit = tree_margin(features);
#else
    long double dot = 0;
    for (unsigned i = 0; i < 522; ++i) {
        int missing = !!isnan(features[i]);
        double v = all_missing[i] ? 0 : (missing ? median[i] : features[i]);
        double z = (v - mean[i]) / scale[i];
        if (!isfinite(z)) return -2;
        dot += z * weights[i];
        if (missing) dot += weights[522+i];
    }
    double logit = (double)dot + bias;
#endif
    if (!isfinite(logit)) return -2;
    double raw = sigmoid(logit);
    double p = fmin(1-cal_epsilon, fmax(cal_epsilon, raw));
    double calibrated = sigmoid(cal_slope * (log(p) - log1p(-p)) + cal_intercept);
    if (!isfinite(calibrated)) return -2;
    *out = (risk_result){raw, calibrated};
#endif
    *state = next;
    return 0;
}
