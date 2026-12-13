#include <sys/iofunc.h>
#include <sys/dispatch.h>
#include <sys/mman.h>
#include <fcntl.h>
#include <errno.h>
#include <stdio.h>
#include <time.h>
#include <unistd.h>
#include "rules.h"
#include "monitor.h"

enum { RISK, STATUS, TREND, INGEST, RESULT, NDEV };
static iofunc_attr_t attr[NDEV];
static bed_snapshot bed;
static sepsis_ring_t *ring;
static assessment rules;
static episode_state episode;
static episode_event event;
static prediction last;
static uint64_t ml_ns, sample_ns, max_ns;
static unsigned restarts;
static double trend[HOURS];

static uint64_t now(void) {
    struct timespec ts;
    if (clock_gettime(CLOCK_MONOTONIC,&ts)) _exit(1);
    return (uint64_t)ts.tv_sec*1000000000+ts.tv_nsec;
}

static int ingest(const vitals_sample_t *v) {
    uint64_t start=now();
    if (append_hour(&bed,v)) return EINVAL;
    sample_ns=start;
    rules=assess(v);
    trend[(bed.write_idx+HOURS-1)%HOURS]=NAN;
    publish(ring,&bed);
    uint64_t elapsed=now()-start;
    if (elapsed>max_ns) max_ns=elapsed;
    return EOK;
}

static int result(const prediction *p) {
    if (!bed.count || p->generation!=bed.generation || p->hour!=latest(&bed)->icu_hour)
        return ESTALE;
    if (!isfinite(p->score) || p->score<0 || p->score>1) return EINVAL;
    if (p->hour!=last.hour) {
        if (episode_step(&episode,p->hour,p->score,&event)) return EINVAL;
        trend[(bed.write_idx+HOURS-1)%HOURS]=p->score;
    } else if (p->score!=last.score) return EINVAL;
    if (last.pid && last.pid!=p->pid) restarts++;
    last=*p;
    ml_ns=now();
    return EOK;
}

/* One dispatcher, fixed pool, one immutable JSON snapshot per open. */
typedef struct {
    iofunc_ocb_t ocb;
    int used, len;
    char body[4096];
} reader;
static reader pool[32];
static iofunc_ocb_t *reserve(resmgr_context_t *ctx, iofunc_attr_t *a) {
    (void)ctx; (void)a;
    for (size_t i=0;i<32;i++) if (!pool[i].used) {
        pool[i]=(reader){.used=1};
        return &pool[i].ocb;
    }
    return NULL;
}
static void release(iofunc_ocb_t *o) { ((reader *)o)->used=0; }
static const char *number(double x, char buf[40]) {
    if (!isfinite(x)) return "null";
    snprintf(buf,40,"%.17g",x);
    return buf;
}

static int render(reader *r, int id) {
    char value[40];
    uint64_t t=now();
    const vitals_sample_t *v=latest(&bed);
    int fresh=ml_ns && t-ml_ns<=2000000000ULL && last.hour==v->icu_hour;
    if (id==STATUS)
        return snprintf(r->body,sizeof r->body,
            "{\"last_ml_update_ms_ago\":%lld,\"sample_ms_ago\":%lld,\"ml_restart_count\":%u,"
            "\"ml_pid\":%u,\"ring_count\":%u,\"icu_hour\":%u,\"ml_fresh\":%d}\n",
            ml_ns?(long long)((t-ml_ns)/1000000):-1LL,
            sample_ns?(long long)((t-sample_ns)/1000000):-1LL,restarts,last.pid,
            bed.count,v->icu_hour,fresh);
    if (id==TREND) {
        int n=snprintf(r->body,sizeof r->body,"{\"trend\":[");
        for (unsigned i=0;i<bed.count;i++) {
            unsigned j=(bed.write_idx+HOURS-bed.count+i)%HOURS;
            int k=snprintf(r->body+n,sizeof r->body-n,
                "%s{\"icu_hour\":%u,\"ml_risk\":%s}",i?",":"",
                bed.samples[j].icu_hour,number(trend[j],value));
            if (k<0 || (size_t)k>=sizeof r->body-n) return -1;
            n+=k;
        }
        return n+snprintf(r->body+n,sizeof r->body-n,"]}\n");
    }
    if (!bed.count) return snprintf(r->body,sizeof r->body,
        "{\"mode\":\"DETERMINISTIC_FALLBACK\",\"ring_count\":0,\"alarm_level\":\"UNKNOWN\",\"ml_risk\":null}\n");
    /* Render current measurements and ordered history in one dispatcher turn.
     * Never join separately polled device reads across an hour boundary. */
    char fields[6][40];
    int n=snprintf(r->body,sizeof r->body,
        "{\"patient_id\":%u,\"icu_hour\":%u,\"mode\":\"%s\",\"ml_risk\":%s,"
        "\"sirs\":%d,\"sirs_known\":%d,\"qsofa\":%d,\"qsofa_known\":%d,"
        "\"shock_flag\":%s,\"alarm_level\":\"%s\",\"ring_count\":%u,\"wcet_us\":%llu,"
        "\"sample_ms_ago\":%llu,\"active\":%s,\"delivered\":%s,"
        "\"replay_interval_ms\":%u,\"hr\":%s,\"o2sat\":%s,\"map\":%s,"
        "\"resp\":%s,\"temp\":%s,\"lactate\":%s,\"history\":[",
        v->patient_id,v->icu_hour,fresh?"AI_EARLY_WARNING":"DETERMINISTIC_FALLBACK",
        number(fresh?last.score:NAN,value),rules.sirs,rules.sirs_known,rules.qsofa,rules.qsofa_known,
        rules.shock<0?"null":rules.shock?"1":"0",rules.level,bed.count,
        (unsigned long long)((max_ns+999)/1000),(unsigned long long)((t-sample_ns)/1000000),
        fresh?(event.active?"true":"false"):"null",fresh?(event.delivered?"true":"false"):"null",
        v->replay_interval_ms,number(v->hr,fields[0]),number(v->o2sat,fields[1]),
        number(v->map,fields[2]),number(v->resp,fields[3]),number(v->temp,fields[4]),
        number(v->lactate,fields[5]));
    if (n<0 || (size_t)n>=sizeof r->body) return -1;
    for (unsigned i=0;i<bed.count;i++) {
        unsigned j=(bed.write_idx+HOURS-bed.count+i)%HOURS;
        const vitals_sample_t *h=&bed.samples[j];
        double score=(i+1==bed.count && !fresh)?NAN:trend[j];
        int k=snprintf(r->body+n,sizeof r->body-n,
            "%s{\"icu_hour\":%u,\"ml_risk\":%s,\"hr\":%s,\"map\":%s}",
            i?",":"",h->icu_hour,number(score,value),number(h->hr,fields[0]),number(h->map,fields[1]));
        if (k<0 || (size_t)k>=sizeof r->body-n) return -1;
        n+=k;
    }
    return n+snprintf(r->body+n,sizeof r->body-n,"]}\n");
}

static int read_device(resmgr_context_t *ctx,io_read_t *msg,iofunc_ocb_t *o) {
    int rc=iofunc_read_verify(ctx,msg,o,NULL);
    if (rc) return rc;
    if (msg->i.xtype!=_IO_XTYPE_NONE || o->attr>=attr+INGEST) return ENOSYS;
    reader *r=(reader *)o;
    if (!r->len) r->len=render(r,(int)(o->attr-attr));
    if (r->len<0 || (size_t)r->len>=sizeof r->body) return EOVERFLOW;
    size_t n=o->offset>=r->len?0:(size_t)(r->len-o->offset);
    if (n>msg->i.nbytes) n=msg->i.nbytes;
    _IO_SET_READ_NBYTES(ctx,n);
    if (!n) return EOK;
    SETIOV(ctx->iov,r->body+o->offset,n);
    o->offset+=n;
    return _RESMGR_NPARTS(1);
}

static int write_device(resmgr_context_t *ctx,io_write_t *msg,iofunc_ocb_t *o) {
    int rc=iofunc_write_verify(ctx,msg,o,NULL);
    if (rc) return rc;
    if (msg->i.xtype!=_IO_XTYPE_NONE || o->attr<attr+INGEST) return ENOSYS;
    int input=o->attr==attr+INGEST;
    union { vitals_sample_t v; prediction p; } data;
    size_t n=input?sizeof data.v:sizeof data.p;
    if (msg->i.nbytes!=n || resmgr_msgread(ctx,&data,n,sizeof msg->i)!=(int)n) return EINVAL;
    if (!input && data.p.pid!=(uint32_t)ctx->info.pid) return EPERM;
    rc=input?ingest(&data.v):result(&data.p);
    if (rc) return rc;
    _IO_SET_WRITE_NBYTES(ctx,n);
    return EOK;
}

int main(void) {
    dispatch_t *d=dispatch_create();
    resmgr_connect_funcs_t connect;
    resmgr_io_funcs_t io;
    resmgr_attr_t cfg={.nparts_max=1,.msg_max_size=4096};
    iofunc_mount_t mount;
    iofunc_funcs_t funcs={.nfuncs=_IOFUNC_NFUNCS,.ocb_calloc=reserve,.ocb_free=release};
    if (!d || iofunc_mount_init(&mount,sizeof mount)) return 1;
    mount.funcs=&funcs;
    iofunc_func_init(_RESMGR_CONNECT_NFUNCS,&connect,_RESMGR_IO_NFUNCS,&io);
    io.read=read_device;
    io.write=write_device;
    const char *paths[]={DEVICE "risk",DEVICE "status",DEVICE "trend",DEVICE "ingest",DEVICE "result"};
    for (int i=0;i<NDEV;i++) {
        iofunc_attr_init(&attr[i],S_IFCHR|(i<INGEST?0400:0200),NULL,NULL);
        attr[i].mount=&mount;
        if (resmgr_attach(d,&cfg,paths[i],_FTYPE_ANY,0,&connect,&io,&attr[i])<0) {
            perror(paths[i]); return 1;
        }
    }
    /* Fail closed on another owner or stale data from a previous encounter. */
    int fd=shm_open(RING_NAME,O_RDWR|O_CREAT|O_EXCL,0600);
    if (fd<0 || ftruncate(fd,sizeof *ring)) { perror("ring"); return 1; }
    ring=mmap(NULL,sizeof *ring,PROT_READ|PROT_WRITE,MAP_SHARED,fd,0);
    close(fd);
    if (ring==MAP_FAILED) return 1;
    atomic_init(&ring->seq,0);
    for (size_t i=0;i<WORDS;i++) atomic_init(&ring->data[i],0);
    bed.generation=now();
    publish(ring,&bed);
    dispatch_context_t *ctx=dispatch_context_alloc(d);
    while (ctx && (ctx=dispatch_block(ctx))) dispatch_handler(ctx);
    return 1;
}
