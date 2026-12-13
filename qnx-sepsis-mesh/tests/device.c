#include "shared_ring.h"
#include <assert.h>
#include <fcntl.h>
#include <stdio.h>
#include <unistd.h>
#include <sys/mman.h>
#include <time.h>

static void check(const char *path,const char *key) {
    int fd=open(path,O_RDONLY);
    assert(fd>=0);
    char buf[2048]={0};
    ssize_t n,total=0;
    while ((n=read(fd,buf+total,17))>0) {
        total+=n;
        assert(total<2000);
    }
    assert(!n && strstr(buf,key));
    close(fd);
}
int main(void) {
    int fd=-1;
    for (int i=0;i<100 && fd<0;i++) {
        nanosleep(&(struct timespec){0,20000000},NULL);
        fd=open(DEVICE "ingest",O_WRONLY);
    }
    int out=open(DEVICE "result",O_WRONLY);
    assert(fd>=0 && out>=0);
    vitals_sample_t v={.patient_id=1,.icu_hour=1,.iculos=1,.gcs=NAN,.map=70,.resp=22,.sbp=99};
    assert(write(fd,&v,sizeof v)==sizeof v);
    assert(write(fd,&v,sizeof v)<0);
    check(DEVICE "risk","CRITICAL");
    check(DEVICE "status","\"ml_fresh\":0");
    int mem=shm_open(RING_NAME,O_RDONLY,0);
    assert(mem>=0);
    const sepsis_ring_t *ring=mmap(NULL,sizeof *ring,PROT_READ,MAP_SHARED,mem,0);
    bed_snapshot b;
    assert(ring!=MAP_FAILED && !snapshot(ring,&b) && b.count==1);
    prediction p={b.generation,1,(uint32_t)getpid(),0.125};
    assert(write(out,&p,sizeof p)==sizeof p);
    assert(write(out,&p,sizeof p)==sizeof p);
    check(DEVICE "risk","\"delivered\":false");
    v.icu_hour=v.iculos=2;
    assert(write(fd,&v,sizeof v)==sizeof v);
    assert(write(out,&p,sizeof p)<0);
    p.hour=2;
    assert(write(out,&p,sizeof p)==sizeof p);
    check(DEVICE "risk","\"delivered\":true");
    check(DEVICE "trend","0.125");
    nanosleep(&(struct timespec){2,100000000},NULL);
    check(DEVICE "risk","DETERMINISTIC_FALLBACK");
    assert(write(out,&p,sizeof p)==sizeof p);
    check(DEVICE "risk","AI_EARLY_WARNING");
    puts("DEVICE_OK");
    return 0;
}
