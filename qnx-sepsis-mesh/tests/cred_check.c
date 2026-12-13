/* Credential gate check. Run as root against `risk_bridge nurse 1000`.
 * Root and an unrelated account must get EACCES; uid 1000 must read one
 * complete risk line. Each attempt runs in a child that drops credentials. */
#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <sys/wait.h>
#include <unistd.h>

#define REMOTE "/net/bed_01/dev/sepsis/risk"

static int attempt(void) {
    int fd=open(REMOTE,O_RDONLY);
    if (fd<0) return errno;
    char line[4096];
    int n=read(fd,line,sizeof line);
    close(fd);
    return n>1 && line[0]=='{' && line[n-1]=='\n' ? 0 : EIO;
}

static int as(int uid) {
    pid_t child=fork();
    if (child<0) return -1;
    if (!child) {
        if (uid && (setgid(uid) || setuid(uid))) _exit(100);
        _exit(attempt());
    }
    int status;
    if (waitpid(child,&status,0)!=child || !WIFEXITED(status)) return -1;
    return WEXITSTATUS(status);
}

int main(void) {
    if (geteuid()!=0) return 2;
    int root=as(0), other=as(1001), monitor=as(1000);
    printf("GATE root=%d other=%d monitor=%d\n",root,other,monitor);
    if (root==EACCES && other==EACCES && monitor==0) {
        puts("GATE_OK");
        return 0;
    }
    return 1;
}
