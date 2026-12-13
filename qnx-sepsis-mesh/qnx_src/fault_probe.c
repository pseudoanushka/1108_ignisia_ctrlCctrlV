/* Only for the isolated replay VM. Require one process identified by the launcher. */
#include <process.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <unistd.h>
#include <fcntl.h>

static long long ms(void) {
    struct timespec ts;
    if (clock_gettime(CLOCK_MONOTONIC,&ts)) exit(1);
    return (long long)ts.tv_sec*1000+ts.tv_nsec/1000000;
}

static unsigned field(const char *s,const char *key) {
    const char *p=strstr(s,key);
    if (!p) exit(1);
    return (unsigned)strtoul(p+strlen(key),NULL,10);
}

static void get(const char *path,char *buf) {
    int fd=open(path,O_RDONLY);
    if (fd<0) exit(1);
    int n=read(fd,buf,2047);
    close(fd);
    if (n<1) exit(1);
    buf[n]=0;
}

int main(int argc,char **argv) {
    char s[2048],risk[2048];
    if (argc!=2 || !*argv[1] || strspn(argv[1],"0123456789")!=strlen(argv[1])) return 2;
    get("/dev/sepsis/status",s);
    unsigned pid=field(s,"\"ml_pid\":"), count=field(s,"\"ml_restart_count\":");
    if (pid<2 || pid!=strtoul(argv[1],NULL,10) || !field(s,"\"ml_fresh\":")) return 2;
    get("/dev/sepsis/risk",risk);
    if (!strstr(risk,"AI_EARLY_WARNING")) return 2;
    long long start=ms(), fallback=-1;
    if (spawnlp(P_WAIT,"slay","slay","-9","-m","pid",argv[1],(char *)NULL)<0) return 1;
    while (ms()-start<15000) {
        get("/dev/sepsis/risk",risk);
        get("/dev/sepsis/status",s);
        if (fallback<0 && strstr(risk,"DETERMINISTIC_FALLBACK")) fallback=ms()-start;
        unsigned next=field(s,"\"ml_pid\":");
        if (next!=pid && field(s,"\"ml_restart_count\":")>count &&
            field(s,"\"ml_fresh\":") && strstr(risk,"AI_EARLY_WARNING")) {
            printf("{\"pid_before\":%u,\"pid_after\":%u,\"recovery_ms\":%lld,"
                   "\"first_fallback_ms\":%lld,\"ring_count\":%u}\n",
                   pid,next,ms()-start,fallback,field(s,"\"ring_count\":"));
            return 0;
        }
        nanosleep(&(struct timespec){0,10000000},NULL);
    }
    fprintf(stderr,"No fresh replacement within 15 seconds\n");
    return 1;
}
