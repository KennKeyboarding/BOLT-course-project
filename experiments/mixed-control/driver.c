#include <errno.h>
#include <inttypes.h>
#include <stdio.h>
#include <stdlib.h>

struct Record { uint32_t first, second, payload; };
extern uint32_t mixed_record(uint32_t, uint32_t, uint32_t);
int main(int argc, char **argv) {
  if (argc != 3) return 2;
  char *end;
  errno = 0;
  uint64_t reps = strtoull(argv[2], &end, 10);
  if (errno || *end || !reps || argv[2][0] < '0' || argv[2][0] > '9') return 2;
  FILE *f = fopen(argv[1], "rb");
  if (!f || fseek(f, 0, SEEK_END)) return 3;
  long length = ftell(f);
  if (length <= 0 || length % sizeof(struct Record) || fseek(f, 0, SEEK_SET)) return 3;
  struct Record *data = malloc(length);
  size_t count = (size_t)length / sizeof(*data);
  if (!data || fread(data, sizeof(*data), count, f) != count || fclose(f)) return 3;
  uint64_t sum = 0;
  for (uint64_t r = 0; r < reps; ++r)
    for (size_t i = 0; i < count; ++i)
      sum += mixed_record(data[i].first, data[i].second, data[i].payload);
  printf("sum=%" PRIu64 "\n", sum);
  free(data);
  return 0;
}
