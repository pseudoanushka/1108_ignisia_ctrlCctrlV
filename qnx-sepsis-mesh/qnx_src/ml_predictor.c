#include "shared_ring.h"
#include <sys/mman.h>
#include <sys/stat.h>
#include <fcntl.h>
#include <errno.h>
#include <sched.h>
#include <stdio.h>
#include <time.h>
#include <unistd.h>

int main(void) {
    struct sched_param sp={.sched_priority=15};
    if (sched_setscheduler(0,SCHED_RR,&sp)<0) { perror("priority"); return 1; }
    int fd=shm_open(RING_NAME,O_RDONLY,0);
    struct stat st;
    if (fd<0 || fstat(fd,&st) || st.st_size!=sizeof(sepsis_ring_t)) return 1;
    const sepsis_ring_t *ring=mmap(NULL,sizeof *ring,PROT_READ,MAP_SHARED,fd,0);
    close(fd);
    if (ring==MAP_FAILED) return 1;
    int out=open(DEVICE "result",O_WRONLY);
    if (out<0) return 1;
    static bed_snapshot b;
    prediction p={.pid=(uint32_t)getpid()};
    int first=1;
    for (;;) {
        if (!snapshot(ring,&b)) {
            if (first) {
                fprintf(stderr,"{\"worker_pid\":%u,\"ring_count\":%u,\"icu_hour\":%u}\n",
                        p.pid,b.count,latest(&b)->icu_hour);
                first=0;
            }
            if (b.count) {
                const vitals_sample_t *v=latest(&b);
                if (p.hour!=v->icu_hour || p.generation!=b.generation) {
                    risk_result score;
                    risk_state s=b.prior;
                    if (risk_step(&s,v->fields,&score)) return 1;
                    p.generation=b.generation;
                    p.hour=v->icu_hour;
                    p.score=score.calibrated;
                }
                /* Identical replies are heartbeats. The RM owns episode state. */
                ssize_t n=write(out,&p,sizeof p);
                if (n!=sizeof p && !(n<0 && (errno==ESTALE || errno==EINTR))) return 1;
            }
        }
        nanosleep(&(struct timespec){0,250000000},NULL);
    }
}
