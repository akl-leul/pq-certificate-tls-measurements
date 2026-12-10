// Diagnostic: print the size of the pre compressed Certificate message that OpenSSL builds for a chain.
// Usage: compcheck chain.pem key.pem
#include <openssl/ssl.h>
#include <openssl/err.h>
#include <stdio.h>
int main(int argc, char **argv) {
  SSL_CTX *ctx = SSL_CTX_new(TLS_server_method());
  if (SSL_CTX_use_certificate_chain_file(ctx, argv[1]) != 1 || SSL_CTX_use_PrivateKey_file(ctx, argv[2], SSL_FILETYPE_PEM) != 1) {
    ERR_print_errors_fp(stderr); return 1;
  }
  int r = SSL_CTX_compress_certs(ctx, 0);
  printf("compress_certs returned %d\n", r);
  const char *n[] = {"", "zlib", "brotli", "zstd"};
  for (int a = 1; a <= 3; a++) {
    unsigned char *d = NULL; size_t orig = 0;
    size_t len = SSL_CTX_get1_compressed_cert(ctx, a, &d, &orig);
    printf("  %-7s compressed %zu bytes, original %zu bytes\n", n[a], len, orig);
    OPENSSL_free(d);
  }
  ERR_print_errors_fp(stdout);
  return 0;
}
