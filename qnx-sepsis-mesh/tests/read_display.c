/* Only used in the single-guest io-sock check. */
#include <sys/socket.h>
#include <arpa/inet.h>
#include <openssl/ssl.h>
#include <stdio.h>
#include <string.h>
#include <unistd.h>

int main(int argc, char **argv) {
    if (argc!=2) return 2;
    int nurse=!strcmp(argv[1],"nurse");
    struct sockaddr_in addr={.sin_family=AF_INET,.sin_port=htons(9443)};
    int fd=socket(AF_INET,SOCK_STREAM,0);
    SSL_CTX *ctx=SSL_CTX_new(TLS_client_method());
    if (!ctx || !SSL_CTX_set_min_proto_version(ctx,TLS1_3_VERSION) ||
        !SSL_CTX_load_verify_locations(ctx,"ca.pem",NULL) ||
        !SSL_CTX_use_certificate_chain_file(ctx,"cert.pem") ||
        !SSL_CTX_use_PrivateKey_file(ctx,"key.pem",SSL_FILETYPE_PEM)) return 1;
    SSL_CTX_set_verify(ctx,SSL_VERIFY_PEER,NULL);
    SSL *tls=SSL_new(ctx);
    if (fd<0 || !tls || !SSL_set_fd(tls,fd) ||
        !SSL_set1_host(tls,nurse?"nurse-display.mesh":"bed-display.mesh") ||
        inet_pton(AF_INET,nurse?"192.168.57.10":"192.168.56.10",&addr.sin_addr)!=1 ||
        connect(fd,(struct sockaddr *)&addr,sizeof addr) || SSL_connect(tls)!=1) return 1;
    char buf[4096];
    int total=0;
    while (total<(int)sizeof buf) {
        int n=SSL_read(tls,buf+total,sizeof buf-total);
        if (n<1) return 1;
        total+=n;
        if (buf[total-1]=='\n') break;
    }
    SSL_shutdown(tls);
    SSL_free(tls);
    SSL_CTX_free(ctx);
    close(fd);
    return fwrite(buf,1,total,stdout)!=(size_t)total;
}
