/* io-sock bridge. One bounded risk line per authenticated connection. */
#include <sys/iofunc.h>
#include <sys/dispatch.h>
#include <sys/socket.h>
#include <sys/time.h>
#include <arpa/inet.h>
#include <openssl/ssl.h>
#include <openssl/err.h>
#include <fcntl.h>
#include <errno.h>
#include <poll.h>
#include <signal.h>
#include <stdio.h>
#include <string.h>
#include <time.h>
#include <unistd.h>

#define REMOTE "/net/bed_01/dev/sepsis/risk"
#define CAP 4096
static SSL_CTX *tls;
static struct sockaddr_in bed;
static const char *source="/dev/sepsis/risk";
static const char *client_name="nurse-station.mesh";

static int exchange(int fd,int server,char *line) {
    struct timeval timeout={2,0};
    if (setsockopt(fd,SOL_SOCKET,SO_RCVTIMEO,&timeout,sizeof timeout) ||
        setsockopt(fd,SOL_SOCKET,SO_SNDTIMEO,&timeout,sizeof timeout)) return -1;
    SSL *s=SSL_new(tls);
    int n=-1;
    if (!s || !SSL_set_fd(s,fd) ||
        !SSL_set1_host(s,server?client_name:"bed-01.mesh") ||
        (server?SSL_accept(s):SSL_connect(s))!=1 ||
        SSL_get_verify_result(s)!=X509_V_OK) goto done;
    if (server) {
        int dev=open(source,O_RDONLY);
        if (dev<0) goto done;
        int len=read(dev,line,CAP);
        close(dev);
        if (len>0 && line[len-1]=='\n' && SSL_write(s,line,len)==len) n=len;
    } else {
        int len=0;
        while (len<CAP) {
            int got=SSL_read(s,line+len,CAP-len);
            if (got<=0) break;
            len+=got;
            if (line[len-1]=='\n') {
                if (line[0]=='{' && !memchr(line,'\n',len-1)) n=len;
                break;
            }
        }
    }
    SSL_shutdown(s);
done:
    if (n<0) ERR_print_errors_fp(stderr);
    SSL_free(s);
    return n;
}

static int fetch(char *line) {
    int fd=socket(AF_INET,SOCK_STREAM,0);
    if (fd<0) return -1;
    int n=-1, error=0;
    socklen_t len=sizeof error;
    struct pollfd p={.fd=fd,.events=POLLOUT};
    if (fcntl(fd,F_SETFL,O_NONBLOCK)==0 &&
        (!connect(fd,(struct sockaddr *)&bed,sizeof bed) || errno==EINPROGRESS) &&
        poll(&p,1,2000)>0 && !getsockopt(fd,SOL_SOCKET,SO_ERROR,&error,&len) &&
        !error && !fcntl(fd,F_SETFL,0)) n=exchange(fd,0,line);
    close(fd);
    return n;
}

static int proxy_read(resmgr_context_t *ctx,io_read_t *msg,iofunc_ocb_t *ocb) {
    static char line[CAP]; /* single dispatcher, one complete read per open */
    int rc=iofunc_read_verify(ctx,msg,ocb,NULL);
    if (rc) return rc;
    _IO_SET_READ_NBYTES(ctx,0);
    if (ocb->offset || !msg->i.nbytes) return EOK;
    int n=fetch(line);
    if (n<1) return EIO;
    if ((size_t)n>msg->i.nbytes) return EMSGSIZE;
    SETIOV(ctx->iov,line,n);
    ocb->offset=n;
    _IO_SET_READ_NBYTES(ctx,n);
    return _RESMGR_NPARTS(1);
}

static int nurse(void) {
    dispatch_t *d=dispatch_create();
    resmgr_connect_funcs_t connect;
    resmgr_io_funcs_t io;
    iofunc_attr_t attr;
    iofunc_func_init(_RESMGR_CONNECT_NFUNCS,&connect,_RESMGR_IO_NFUNCS,&io);
    io.read=proxy_read;
    iofunc_attr_init(&attr,S_IFCHR|0400,NULL,NULL);
    if (!d || resmgr_attach(d,NULL,REMOTE,_FTYPE_ANY,0,&connect,&io,&attr)<0) return 1;
    dispatch_context_t *ctx=dispatch_context_alloc(d);
    while (ctx && (ctx=dispatch_block(ctx))) dispatch_handler(ctx);
    return 1;
}

static int serve(void) {
    int listener=socket(AF_INET,SOCK_STREAM,0), one=1;
    if (listener<0 || setsockopt(listener,SOL_SOCKET,SO_REUSEADDR,&one,sizeof one) ||
        bind(listener,(struct sockaddr *)&bed,sizeof bed) || listen(listener,4)) {
        perror("bed socket"); return 1;
    }
    for (;;) {
        int fd=accept(listener,NULL,NULL);
        if (fd<0) { if (errno==EINTR) continue; return 1; }
        char line[CAP];
        exchange(fd,1,line);
        close(fd);
    }
}

int main(int argc,char **argv) {
    if (argc==2 && !strcmp(argv[1],"pause"))
        return nanosleep(&(struct timespec){1,0},NULL)!=0;
    if (argc==2 && !strcmp(argv[1],"read")) {
        char line[CAP];
        int fd=open(REMOTE,O_RDONLY);
        if (fd<0) return 1;
        int n=read(fd,line,CAP);
        close(fd);
        return n<1 || write(STDOUT_FILENO,line,n)!=n;
    }
    if (argc!=2) return 2;
    int bedside=!strcmp(argv[1],"bed-display");
    int station=!strcmp(argv[1],"nurse-display");
    int display=bedside || station;
    if (!display && strcmp(argv[1],"bed") && strcmp(argv[1],"nurse")) return 2;
    if (display) {
        /* Independent trust directory on each guest. No caller-selected path. */
        if (chdir("display")) return 1;
        client_name=station?"nurse-view.mesh":"bed-view.mesh";
        if (station) source=REMOTE;
    }
    signal(SIGPIPE,SIG_IGN);
    bed.sin_family=AF_INET;
    bed.sin_port=htons(display?9443:8443);
    const char *ip=bedside?"192.168.56.10":station?"192.168.57.10":"10.0.0.1";
    if (inet_pton(AF_INET,ip,&bed.sin_addr)!=1) return 1;
    tls=SSL_CTX_new(TLS_method());
    if (!tls || !SSL_CTX_set_min_proto_version(tls,TLS1_3_VERSION) ||
        !SSL_CTX_load_verify_locations(tls,"ca.pem",NULL) ||
        !SSL_CTX_use_certificate_chain_file(tls,"cert.pem") ||
        !SSL_CTX_use_PrivateKey_file(tls,"key.pem",SSL_FILETYPE_PEM) ||
        !SSL_CTX_check_private_key(tls)) { ERR_print_errors_fp(stderr); return 1; }
    SSL_CTX_set_verify(tls,SSL_VERIFY_PEER|SSL_VERIFY_FAIL_IF_NO_PEER_CERT,NULL);
    return !strcmp(argv[1],"nurse")?nurse():serve();
}
