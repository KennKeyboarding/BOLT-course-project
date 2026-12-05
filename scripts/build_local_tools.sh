#!/usr/bin/env bash
# Parameterized form of results/revision/build-executed.sh (Linux AArch64).
set -euo pipefail
if [[ $# -lt 2 || $# -gt 3 ]]; then
  echo "Usage: bash $0 LLVM_SOURCE_ARCHIVE EMPTY_BUILD_ROOT [JOBS]" >&2
  exit 2
fi
ARCHIVE=$(realpath "$1")
ROOT=$(realpath -m "$2")
JOBS=${3:-6}
PROJECT=$(cd "$(dirname "$0")/.." && pwd)
SHA=9f73ca30c16e43c7b93552bb2c31ca7ef5f3ec58
if [[ -d "$ROOT" && -n "$(ls -A "$ROOT")" ]]; then
  echo "Build root must be empty: $ROOT" >&2
  exit 2
fi
printf '%s  %s\n' 75a802fed93977538cc7634ae1a050ef190ef9ea821a7c1d98f54e334f8548b7 "$ARCHIVE" | sha256sum -c -
mkdir -p "$ROOT/src" "$ROOT/upstream-bin"
tar -xzf "$ARCHIVE" --strip-components=1 -C "$ROOT/src" \
  "llvm-project-$SHA/llvm" "llvm-project-$SHA/bolt" \
  "llvm-project-$SHA/cmake" "llvm-project-$SHA/third-party" "llvm-project-$SHA/libc"
cmake -S "$ROOT/src/llvm" -B "$ROOT/build" -G Ninja \
  -DCMAKE_BUILD_TYPE=Release -DCMAKE_C_COMPILER=clang -DCMAKE_CXX_COMPILER=clang++ \
  '-DCMAKE_CXX_FLAGS_RELEASE=-O1 -DNDEBUG' -DLLVM_USE_LINKER=lld \
  -DLLVM_PARALLEL_LINK_JOBS=1 -DLLVM_ENABLE_ASSERTIONS=ON \
  -DLLVM_ENABLE_PROJECTS=bolt -DLLVM_TARGETS_TO_BUILD=AArch64 \
  -DLLVM_FORCE_VC_REVISION="$SHA" \
  -DLLVM_FORCE_VC_REPOSITORY=https://github.com/llvm/llvm-project.git \
  -DLLVM_INCLUDE_DOCS=OFF -DLLVM_INCLUDE_BENCHMARKS=OFF \
  -DBOLT_CLANG_EXE=/usr/bin/clang -DBOLT_LLD_EXE=/usr/bin/ld.lld
cmake --build "$ROOT/build" --target bolt-test-depends merge-fdata -j "$JOBS"
cp "$ROOT/build/bin/llvm-bolt" "$ROOT/build/bin/merge-fdata" "$ROOT/upstream-bin/"
cd "$ROOT/src"
git apply --check "$PROJECT/patches/fallthrough-profile-agreement.patch"
git apply "$PROJECT/patches/fallthrough-profile-agreement.patch"
cmake --build "$ROOT/build" --target bolt-test-depends merge-fdata -j "$JOBS"
"$ROOT/build/bin/llvm-lit" -sv "$ROOT/build/tools/bolt/test" \
  --filter='AArch64/(reorder-blocks-profile-agreement.*\.s|pacret-cfi-reorder\.s|edge-weight-estimation-fixes\.s|basic-instrumentation\.test)$'
