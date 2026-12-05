#include <errno.h>
#include <inttypes.h>
#include <stdio.h>
#include <stdlib.h>

struct Record {
  uint32_t kind;
  uint32_t payload;
};

#ifdef DISPATCH_PROBE
extern unsigned probe_dispatch(unsigned kind);
#else
extern uint32_t record_mix(uint32_t kind, uint32_t payload);
#endif

int main(int argc, char **argv) {
  if (argc != 3)
    return 2;
  errno = 0;
  char *end = NULL;
  const uint64_t repetitions = strtoull(argv[2], &end, 10);
  if (errno || argv[2][0] < '0' || argv[2][0] > '9' || *end || !repetitions)
    return 2;

  FILE *input = fopen(argv[1], "rb");
  if (!input || fseek(input, 0, SEEK_END))
    return 3;
  const long length = ftell(input);
  if (length <= 0 || length % sizeof(struct Record) || fseek(input, 0, SEEK_SET))
    return 3;
  struct Record *records = malloc((size_t)length);
  const size_t count = (size_t)length / sizeof(*records);
  if (!records || fread(records, sizeof(*records), count, input) != count ||
      fclose(input))
    return 3;

  uint64_t sum = 0;
  for (uint64_t round = 0; round < repetitions; ++round) {
    for (size_t i = 0; i < count; ++i) {
#ifdef DISPATCH_PROBE
      sum += probe_dispatch(records[i].kind);
#else
      sum += record_mix(records[i].kind, records[i].payload);
#endif
    }
  }

  printf("sum=%" PRIu64 "\n", sum);
  free(records);
  return 0;
}
