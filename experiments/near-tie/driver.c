#include <errno.h>
#include <inttypes.h>
#include <stdio.h>
#include <stdlib.h>

extern unsigned probe_dispatch(unsigned input);

int main(int argc, char **argv) {
  if (argc != 3)
    return 2;

  char *end;
  errno = 0;
  const uint64_t repetitions = strtoull(argv[2], &end, 10);
  if (argv[2][0] < '0' || argv[2][0] > '9' || *end || errno || !repetitions)
    return 2;

  FILE *file = fopen(argv[1], "rb");
  if (!file || fseek(file, 0, SEEK_END) != 0)
    return 3;
  const long length = ftell(file);
  if (length <= 0 || fseek(file, 0, SEEK_SET) != 0)
    return 3;
  if (repetitions > UINT64_MAX / 11 / (uint64_t)length)
    return 2;

  const size_t size = (size_t)length;
  unsigned char *data = malloc(size);
  if (!data || fread(data, 1, size, file) != size || fclose(file) != 0)
    return 3;

  uint64_t sum = 0;
  for (uint64_t round = 0; round < repetitions; ++round)
    for (size_t i = 0; i < size; ++i)
      sum += probe_dispatch(data[i]);

  printf("sum=%" PRIu64 "\n", sum);
  free(data);
  return 0;
}
