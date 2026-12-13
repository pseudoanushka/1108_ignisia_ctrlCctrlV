#ifndef RULES_H
#define RULES_H
#include "shared_ring.h"
typedef struct {
    int sirs, qsofa, shock, sirs_known, qsofa_known;
    const char *level;
} assessment;

/* Counts are lower bounds. A positive OR is known even with one absent input. */
static inline assessment assess(const vitals_sample_t *v) {
    int breathing = v->resp>20 || v->paco2<32;
    int shock = v->map<65 || v->lactate>=2;
    assessment a = {
        .sirs=(v->temp>38 || v->temp<36)+(v->hr>90)+breathing+(v->wbc>12 || v->wbc<4),
        .qsofa=(v->resp>=22)+(v->sbp<=100)+(v->gcs<15),
        .shock=shock ? 1 : (isnan(v->map)||isnan(v->lactate) ? -1 : 0),
        .sirs_known=(!isnan(v->temp))+(!isnan(v->hr))+(!isnan(v->wbc))+
                    (breathing || (!isnan(v->resp)&&!isnan(v->paco2))),
        .qsofa_known=(!isnan(v->resp))+(!isnan(v->sbp))+(!isnan(v->gcs))
    };
    a.level = a.qsofa>=2 || shock ? "CRITICAL" :
              a.sirs>=2 || a.qsofa==1 ? "WARNING" :
              a.sirs_known<4 || a.qsofa_known<3 || a.shock<0 ? "UNKNOWN" : "NORMAL";
    return a;
}
#endif
