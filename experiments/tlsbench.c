// Measurement client for the certificate size study.
// For every connection it records TCP connect time, handshake completion time, time to first byte
// of the response (TTFB), time to last byte (TTLB), handshake bytes in both directions, and client CPU
// time spent inside the handshake (which includes certificate chain verification).
// Conditions are interleaved: in every round all conditions are visited once in a random order,
// so slow drifts in the host affect all conditions alike.
//
// Build: gcc -O2 -I/opt/ossl/include tlsbench.c -o tlsbench -L/opt/ossl/lib -lssl -lcrypto -Wl,-rpath,/opt/ossl/lib
// Usage: tlsbench <host> <rounds> <out.csv> <seed> <spec>...
//   spec = label,port,cafile,rxcomp,groups
//     rxcomp 1 advertises TLS certificate compression (RFC 8879), 0 disables it
//     groups is an OpenSSL group list such as X25519 or X25519MLKEM768
#define _GNU_SOURCE
#include <openssl/ssl.h>
#include <openssl/err.h>
#include <openssl/x509_vfy.h>
#include <sys/socket.h>
#include <netinet/in.h>
#include <netinet/tcp.h>
#include <arpa/inet.h>
#include <unistd.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <errno.h>

typedef struct { char label[64]; int port; char ca[256]; int rxcomp; char groups[64]; SSL_CTX *ctx; } spec_t;

static double now_ms(void) {
  struct timespec t; clock_gettime(CLOCK_MONOTONIC, &t);
  return t.tv_sec * 1e3 + t.tv_nsec / 1e6;
}
static double cpu_ms(void) {
  struct timespec t; clock_gettime(CLOCK_THREAD_CPUTIME_ID, &t);
  return t.tv_sec * 1e3 + t.tv_nsec / 1e6;
}

static SSL_CTX *make_ctx(const spec_t *s) {
  SSL_CTX *c = SSL_CTX_new(TLS_client_method());
  SSL_CTX_set_min_proto_version(c, TLS1_3_VERSION);
  SSL_CTX_set_max_proto_version(c, TLS1_3_VERSION);
  if (SSL_CTX_load_verify_locations(c, s->ca, NULL) != 1) { ERR_print_errors_fp(stderr); exit(1); }
  SSL_CTX_set_verify(c, SSL_VERIFY_PEER, NULL);
  // allow a directly trusted intermediate (used to emulate intermediate certificate suppression)
  X509_VERIFY_PARAM_set_flags(SSL_CTX_get0_param(c), X509_V_FLAG_PARTIAL_CHAIN);
  if (!s->rxcomp) SSL_CTX_set_options(c, SSL_OP_NO_RX_CERTIFICATE_COMPRESSION);
  if (SSL_CTX_set1_groups_list(c, s->groups) != 1) { fprintf(stderr, "bad groups %s\n", s->groups); exit(1); }
  SSL_CTX_set_session_cache_mode(c, SSL_SESS_CACHE_OFF);
  return c;
}

static void one(FILE *out, int round, const spec_t *s, const char *host) {
  double t0 = now_ms(), t_tcp = -1, t_hs = -1, t_fb = -1, t_lb = -1, cpu_hs = -1;
  long rx = -1, tx = -1; int ok = 0;
  int fd = socket(AF_INET, SOCK_STREAM, 0);
  int on = 1; setsockopt(fd, IPPROTO_TCP, TCP_NODELAY, &on, sizeof on);
  struct timeval tv = {20, 0};
  setsockopt(fd, SOL_SOCKET, SO_RCVTIMEO, &tv, sizeof tv);
  setsockopt(fd, SOL_SOCKET, SO_SNDTIMEO, &tv, sizeof tv);
  struct sockaddr_in a = {0}; a.sin_family = AF_INET; a.sin_port = htons(s->port);
  inet_pton(AF_INET, host, &a.sin_addr);
  SSL *ssl = NULL;
  if (connect(fd, (struct sockaddr *)&a, sizeof a) == 0) {
    t_tcp = now_ms() - t0;
    ssl = SSL_new(s->ctx);
    SSL_set_fd(ssl, fd);
    SSL_set_tlsext_host_name(ssl, "server.test");
    SSL_set1_host(ssl, "server.test");
    double c0 = cpu_ms();
    if (SSL_connect(ssl) == 1) {
      cpu_hs = cpu_ms() - c0;
      t_hs = now_ms() - t0;
      BIO *rb = SSL_get_rbio(ssl), *wb = SSL_get_wbio(ssl);
      rx = BIO_number_read(rb); tx = BIO_number_written(wb);
      const char *req = "GET /f HTTP/1.0\r\nHost: server.test\r\n\r\n";
      if (SSL_write(ssl, req, (int)strlen(req)) > 0) {
        char buf[16384]; int n = SSL_read(ssl, buf, sizeof buf);
        if (n > 0) {
          t_fb = now_ms() - t0;
          while ((n = SSL_read(ssl, buf, sizeof buf)) > 0) {}
          t_lb = now_ms() - t0; ok = 1;
        }
      }
    }
  }
  if (ssl) { SSL_shutdown(ssl); SSL_free(ssl); }
  close(fd);
  fprintf(out, "%d,%s,%d,%.3f,%.3f,%.3f,%.3f,%.3f,%ld,%ld\n", round, s->label, ok, t_tcp, t_hs, t_fb, t_lb, cpu_hs, rx, tx);
}

int main(int argc, char **argv) {
  if (argc < 6) { fprintf(stderr, "usage: %s host rounds out.csv seed spec...\n", argv[0]); return 2; }
  const char *host = argv[1]; int rounds = atoi(argv[2]); srand((unsigned)atoi(argv[4]));
  int n = argc - 5; spec_t *sp = calloc(n, sizeof *sp);
  for (int i = 0; i < n; i++) {
    char *p = strdup(argv[5 + i]); char *f[5]; int k = 0;
    for (char *t = strtok(p, ","); t && k < 5; t = strtok(NULL, ",")) f[k++] = t;
    if (k < 5) { fprintf(stderr, "bad spec %s\n", argv[5 + i]); return 2; }
    snprintf(sp[i].label, sizeof sp[i].label, "%s", f[0]); sp[i].port = atoi(f[1]);
    snprintf(sp[i].ca, sizeof sp[i].ca, "%s", f[2]); sp[i].rxcomp = atoi(f[3]);
    snprintf(sp[i].groups, sizeof sp[i].groups, "%s", f[4]); sp[i].ctx = make_ctx(&sp[i]);
  }
  FILE *out = fopen(argv[3], "a"); if (!out) { perror("out"); return 1; }
  int *ord = malloc(n * sizeof *ord);
  for (int r = 0; r < rounds; r++) {
    for (int i = 0; i < n; i++) ord[i] = i;
    for (int i = n - 1; i > 0; i--) { int j = rand() % (i + 1); int t = ord[i]; ord[i] = ord[j]; ord[j] = t; }
    for (int i = 0; i < n; i++) one(out, r, &sp[ord[i]], host);
    fflush(out);
  }
  fclose(out);
  return 0;
}
