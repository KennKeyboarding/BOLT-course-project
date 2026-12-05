#!/usr/bin/env bash
set -euo pipefail
ROOT=/var/tmp/bolt-revision-build
SHA=9f73ca30c16e43c7b93552bb2c31ca7ef5f3ec58
mkdir -p "$ROOT/src" "$ROOT/upstream-bin"
echo '75a802fed93977538cc7634ae1a050ef190ef9ea821a7c1d98f54e334f8548b7  /mnt/project/llvm-9f73ca30.tar.gz' | sha256sum -c -
tar -xzf /mnt/project/llvm-9f73ca30.tar.gz --strip-components=1 -C "$ROOT/src" \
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
cmake --build "$ROOT/build" --target bolt-test-depends merge-fdata -j 6
cp "$ROOT/build/bin/llvm-bolt" "$ROOT/build/bin/merge-fdata" "$ROOT/upstream-bin/"
"$ROOT/upstream-bin/llvm-bolt" --version
cd "$ROOT/src"
git apply --check /mnt/project/bolt-layout-course-project/patches/fallthrough-profile-agreement.patch
git apply /mnt/project/bolt-layout-course-project/patches/fallthrough-profile-agreement.patch
cmake --build "$ROOT/build" --target bolt-test-depends merge-fdata -j 6
"$ROOT/build/bin/llvm-lit" -sv "$ROOT/build/tools/bolt/test" \
  --filter='AArch64/(reorder-blocks-profile-agreement.*\.s|pacret-cfi-reorder\.s|edge-weight-estimation-fixes\.s|basic-instrumentation\.test)$'
