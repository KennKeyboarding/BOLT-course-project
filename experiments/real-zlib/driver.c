#include <errno.h>
#include <inttypes.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "zlib.h"

static uint64_t hash(const unsigned char *p, size_t n) {
  uint64_t h = UINT64_C(14695981039346656037);
  for (size_t i = 0; i < n; ++i) h = (h ^ p[i]) * UINT64_C(1099511628211);
  return h;
}
int main(int argc, char **argv) {
  if (argc != 3) return 2;
  char *end; errno = 0;
  unsigned long repeats = strtoul(argv[2], &end, 10);
  if (errno || *end || !repeats || argv[2][0] < '0' || argv[2][0] > '9') return 2;
  FILE *f = fopen(argv[1], "rb");
  if (!f || fseek(f, 0, SEEK_END)) return 3;
  long size = ftell(f);
  if (size <= 0 || fseek(f, 0, SEEK_SET)) return 3;
  unsigned char *input = malloc(size), *back = malloc(size);
  uLong cap = compressBound(size), out_size = 0;
  unsigned char *out = malloc(cap);
  if (!input || !back || !out || fread(input, 1, size, f) != (size_t)size || fclose(f)) return 3;
  uint64_t checksum = 0;
  for (unsigned long r = 0; r < repeats; ++r) {
    out_size = cap;
    if (compress2(out, &out_size, input, size, 6) != Z_OK) return 4;
    uLong back_size = size;
    if (uncompress(back, &back_size, out, out_size) != Z_OK || back_size != (uLong)size || memcmp(input, back, size)) return 5;
    checksum += hash(out, out_size);
  }
  printf("input=%ld compressed=%lu rounds=%lu hash_sum=%" PRIu64 "\n", size, out_size, repeats, checksum);
  free(out); free(back); free(input);
  return 0;
}
