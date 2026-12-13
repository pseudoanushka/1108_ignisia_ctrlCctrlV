/* Guest-only integration check. Output stays in the ignored local build. */
#include <unistd.h>
#include <fcntl.h>
#include <stdio.h>
#include <string.h>
#include <time.h>

int main(int argc, char **argv) {
    int ready = argc == 2 && !strcmp(argv[1],"ready");
    for (int i=0;i<400;i++) {
        nanosleep(&(struct timespec){0,50000000},NULL);
        int fd=open("/dev/sepsis/risk",O_RDONLY);
        if (fd<0) continue;
        char line[4096];
        int n=read(fd,line,sizeof line-1);
        close(fd);
        if (n<1) continue;
        if (ready) return 0;
        line[n]=0;
        if (strstr(line,"\"ring_count\":12,") && strstr(line,"AI_EARLY_WARNING")) {
            printf("SNAPSHOT %s",line);
            return 0;
        }
    }
    return 1;
}
