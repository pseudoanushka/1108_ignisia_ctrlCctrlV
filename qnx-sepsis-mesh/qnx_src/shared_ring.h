#ifndef SHARED_RING_H
#define SHARED_RING_H
#include <stdatomic.h>
#include <stdint.h>
#include <string.h>
#include <math.h>
#include "risk.h"

#define RING_NAME "/bed_01_ring"
#define DEVICE "/dev/sepsis/"
#define HOURS 12u
typedef struct {
    uint32_t patient_id, icu_hour, replay_interval_ms;
    union {
        double fields[40];
        struct {
            double hr,o2sat,temp,sbp,map,dbp,resp,etco2,base,hco3,fio2,ph,
                   paco2,sao2,ast,bun,alk,ca,cl,creatinine,bili_d,glucose,
                   lactate,mg,phos,k,bili_t,trop,hct,hgb,ptt,wbc,fib,plt,
                   age,gender,unit1,unit2,admission,iculos;
        };
    };
    double gcs;
} vitals_sample_t;

typedef struct {
    uint64_t generation;
    uint32_t write_idx, count;
    vitals_sample_t samples[HOURS];
    risk_state prior; /* model history through the preceding hour */
} bed_snapshot;
typedef struct {
    uint64_t generation;
    uint32_t hour, pid;
    double score;
} prediction;
typedef _Atomic uint32_t atomic_uint32_t;
#define WORDS (sizeof(bed_snapshot)/sizeof(uint32_t))
_Static_assert(sizeof(bed_snapshot)%4 == 0 && ATOMIC_INT_LOCK_FREE == 2, "requires lock-free words");
typedef struct {
    atomic_uint32_t seq;
    atomic_uint32_t data[WORDS];
} sepsis_ring_t;

static inline const vitals_sample_t *latest(const bed_snapshot *b) {
    return &b->samples[(b->write_idx+HOURS-1)%HOURS];
}

static inline int append_hour(bed_snapshot *b, const vitals_sample_t *v) {
    const vitals_sample_t *prev = latest(b);
    if (!v->patient_id || !v->icu_hour || v->iculos != v->icu_hour ||
        isinf(v->gcs) || (b->count && (prev->patient_id != v->patient_id ||
        v->icu_hour != prev->icu_hour+1))) return -1;
    for (unsigned i=0;i<40;i++) if (isinf(v->fields[i])) return -1;
    if (b->count) {
        risk_state *s = &b->prior;
        s->hour = prev->icu_hour;
        if (s->count < 24) s->count++;
        for (unsigned i=0;i<34;i++) {
            double x = prev->fields[i];
            s->history[s->hour%24][i] = x;
            if (!isnan(x)) { s->last[i]=x; s->seen[i]=s->hour; }
        }
    }
    b->samples[b->write_idx] = *v;
    b->write_idx = (b->write_idx+1)%HOURS;
    if (b->count < HOURS) b->count++;
    return 0;
}

/* Single writer. Atomic payload avoids a data race even on failed reads. */
static inline void publish(sepsis_ring_t *r, const bed_snapshot *b) {
    uint32_t words[WORDS];
    memcpy(words,b,sizeof words);
    atomic_fetch_add(&r->seq,1);
    for (size_t i=0;i<WORDS;i++) atomic_store(&r->data[i],words[i]);
    atomic_fetch_add(&r->seq,1);
}
static inline int snapshot(const sepsis_ring_t *r, bed_snapshot *b) {
    uint32_t words[WORDS], seq=atomic_load(&r->seq);
    if (seq&1) return -1;
    for (size_t i=0;i<WORDS;i++) words[i]=atomic_load(&r->data[i]);
    if (atomic_load(&r->seq)!=seq) return -1;
    memcpy(b,words,sizeof words);
    return 0;
}
#endif
