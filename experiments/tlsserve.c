// Minimal TLS 1.3 test server used in the certificate size study.
// It serves a fixed body over HTTP/1.0 on every accepted connection.
// Design choices (see the paper, Section on method):
//   * TCP_NODELAY on accepted sockets, as production servers do
//   * session tickets disabled, so every measured handshake is a full handshake
//   * a few pre forked workers share the listening socket, so no fork cost lies on the handshake path
// Build: gcc -O2 -I/opt/ossl/include tlsserve.c -o tlsserve -L/opt/ossl/lib -lssl -lcrypto -Wl,-rpath,/opt/ossl/lib
// Usage: tlsserve <port> <chain.pem> <key.pem> <body_bytes> [workers]
#define _GNU_SOURCE
#include <openssl/ssl.h>
#include <openssl/err.h>
#include <sys/socket.h>
#include <sys/wait.h>
#include <netinet/in.h>
#include <netinet/tcp.h>
#include <arpa/inet.h>
#include <unistd.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <signal.h>

static void serve(int lfd, SSL_CTX *ctx, const char *resp, size_t rlen, int coalesce) {
  for (;;) {
    int fd = accept(lfd, NULL, NULL);
    if (fd < 0) continue;
    int one = 1;
    setsockopt(fd, IPPROTO_TCP, TCP_NODELAY, &one, sizeof one);
    struct timeval tv = {20, 0};
    setsockopt(fd, SOL_SOCKET, SO_RCVTIMEO, &tv, sizeof tv);
    setsockopt(fd, SOL_SOCKET, SO_SNDTIMEO, &tv, sizeof tv);
    SSL *ssl = SSL_new(ctx);
    BIO *chain = NULL;
    if (coalesce) {
      // Coalesce each handshake flight into full size TCP segments, as production stacks do.
      // Without this, every TLS record is its own write() and small segments use up congestion window.
      BIO *sb = BIO_new_socket(fd, BIO_NOCLOSE), *bb = BIO_new(BIO_f_buffer());
      BIO_set_buffer_size(bb, 65536);
      chain = BIO_push(bb, sb);
      SSL_set_bio(ssl, chain, chain);
    } else {
      SSL_set_fd(ssl, fd);
    }
    if (SSL_accept(ssl) == 1) {
      char buf[1024];
      int n = SSL_read(ssl, buf, sizeof buf);
      if (n > 0) { SSL_write(ssl, resp, (int)rlen); if (chain) BIO_flush(chain); }
      SSL_shutdown(ssl);
      if (chain) BIO_flush(chain);
    }
    SSL_free(ssl);
    close(fd);
  }
}

int main(int argc, char **argv) {
  if (argc < 5) { fprintf(stderr, "usage: %s port chain key body_bytes [workers]\n", argv[0]); return 2; }
  int port = atoi(argv[1]);
  size_t body = (size_t)atol(argv[4]);
  int workers = argc > 5 ? atoi(argv[5]) : 4;
  int coalesce = argc > 6 ? atoi(argv[6]) : 1;
  signal(SIGPIPE, SIG_IGN);
  SSL_CTX *ctx = SSL_CTX_new(TLS_server_method());
  SSL_CTX_set_min_proto_version(ctx, TLS1_3_VERSION);
  SSL_CTX_set_max_proto_version(ctx, TLS1_3_VERSION);
  SSL_CTX_set_num_tickets(ctx, 0);
  SSL_CTX_set_options(ctx, SSL_OP_NO_TICKET);
  if (SSL_CTX_use_certificate_chain_file(ctx, argv[2]) != 1 ||
      SSL_CTX_use_PrivateKey_file(ctx, argv[3], SSL_FILETYPE_PEM) != 1) {
    ERR_print_errors_fp(stderr); return 1;
  }
  // Prepare compressed forms of the certificate message (RFC 8879). OpenSSL sends them only to clients that
  // offer certificate compression, so clients that do not offer it receive the plain message.
  // Without this call the server never compresses (found when the first E4 run showed no change in bytes).
  // In OpenSSL 3.5.10 SSL_CTX_compress_certs(ctx, 0) returns 0 for ML-DSA keys and installs nothing, while the
  // per algorithm functions work, so each compressed form is built and installed explicitly.
  int installed = 0;
  for (int alg = 1; alg <= 3; alg++) {  // 1 zlib, 2 brotli, 3 zstd
    unsigned char *cd = NULL; size_t orig = 0;
    size_t len = SSL_CTX_get1_compressed_cert(ctx, alg, &cd, &orig);
    if (len > 0 && len < orig && SSL_CTX_set1_compressed_cert(ctx, alg, cd, len, orig) == 1) installed++;
    OPENSSL_free(cd);
  }
  if (!installed) fprintf(stderr, "certificate compression not available\n");
  const char *hdr = "HTTP/1.0 200 OK\r\nContent-Type: application/octet-stream\r\n\r\n";
  size_t hl = strlen(hdr), rlen = hl + body;
  char *resp = malloc(rlen); memcpy(resp, hdr, hl); memset(resp + hl, 'x', body);

  int lfd = socket(AF_INET, SOCK_STREAM, 0);
  int one = 1; setsockopt(lfd, SOL_SOCKET, SO_REUSEADDR, &one, sizeof one);
  struct sockaddr_in a = {0}; a.sin_family = AF_INET; a.sin_addr.s_addr = INADDR_ANY; a.sin_port = htons(port);
  if (bind(lfd, (struct sockaddr *)&a, sizeof a) < 0 || listen(lfd, 256) < 0) { perror("bind/listen"); return 1; }
  for (int i = 1; i < workers; i++) if (fork() == 0) serve(lfd, ctx, resp, rlen, coalesce);
  serve(lfd, ctx, resp, rlen, coalesce);
  return 0;
}
