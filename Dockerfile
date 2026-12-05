# syntax=docker/dockerfile:1
FROM scratch AS llvm-source
ADD --checksum=sha256:75a802fed93977538cc7634ae1a050ef190ef9ea821a7c1d98f54e334f8548b7 https://codeload.github.com/llvm/llvm-project/tar.gz/9f73ca30c16e43c7b93552bb2c31ca7ef5f3ec58 /llvm-project.tar.gz

FROM ubuntu:24.04@sha256:73b999393d07f2bf65a40373778a44dc9a6d54ad7718d29247d8ff9413c4d6a8 AS upstream
ARG JOBS=6
ENV LLVM_COMMIT=9f73ca30c16e43c7b93552bb2c31ca7ef5f3ec58
RUN apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
    binutils build-essential ca-certificates clang cmake git libzstd-dev lld \
    ninja-build python3 zlib1g-dev && rm -rf /var/lib/apt/lists/*
RUN --mount=type=bind,from=llvm-source,source=/llvm-project.tar.gz,target=/tmp/llvm-project.tar.gz \
    echo '75a802fed93977538cc7634ae1a050ef190ef9ea821a7c1d98f54e334f8548b7  /tmp/llvm-project.tar.gz' | sha256sum -c - \
    && mkdir /llvm-project \
    && tar -xzf /tmp/llvm-project.tar.gz --strip-components=1 -C /llvm-project \
       "llvm-project-${LLVM_COMMIT}/llvm" "llvm-project-${LLVM_COMMIT}/bolt" \
       "llvm-project-${LLVM_COMMIT}/cmake" "llvm-project-${LLVM_COMMIT}/third-party" \
       "llvm-project-${LLVM_COMMIT}/libc"
RUN cmake -S /llvm-project/llvm -B /build -G Ninja \
    -DCMAKE_BUILD_TYPE=Release -DCMAKE_C_COMPILER=clang -DCMAKE_CXX_COMPILER=clang++ \
    '-DCMAKE_CXX_FLAGS_RELEASE=-O1 -DNDEBUG' -DLLVM_USE_LINKER=lld \
    -DLLVM_PARALLEL_LINK_JOBS=1 -DLLVM_ENABLE_ASSERTIONS=ON \
    -DLLVM_ENABLE_PROJECTS=bolt -DLLVM_TARGETS_TO_BUILD=AArch64 \
    -DLLVM_FORCE_VC_REVISION="$LLVM_COMMIT" \
    -DLLVM_FORCE_VC_REPOSITORY=https://github.com/llvm/llvm-project.git \
    -DLLVM_INCLUDE_DOCS=OFF -DLLVM_INCLUDE_BENCHMARKS=OFF \
    -DBOLT_CLANG_EXE=/usr/bin/clang -DBOLT_LLD_EXE=/usr/bin/ld.lld \
    && cmake --build /build --target bolt-test-depends merge-fdata -j "$JOBS" \
    && /build/bin/llvm-bolt --version

FROM upstream AS patched
COPY patches/fallthrough-profile-agreement.patch /tmp/fallthrough-profile-agreement.patch
RUN cd /llvm-project && git apply --check /tmp/fallthrough-profile-agreement.patch \
    && git apply /tmp/fallthrough-profile-agreement.patch \
    && cmake --build /build --target bolt-test-depends -j "$JOBS"
RUN /build/bin/llvm-lit -sv /build/tools/bolt/test \
    --filter='AArch64/(reorder-blocks-profile-agreement.*\.s|pacret-cfi-reorder\.s|edge-weight-estimation-fixes\.s|basic-instrumentation\.test)$' \
    > /bolt-tests.log 2>&1 || { cat /bolt-tests.log; exit 1; }
RUN cat /bolt-tests.log

FROM patched AS workloads
COPY workloads/ /workloads/
COPY experiments/near-tie/dispatch.S /workloads/dispatch.S
RUN mkdir /workload-bin \
    && clang -O2 -fno-pie -no-pie -Wl,--emit-relocs -DDISPATCH_PROBE \
       /workloads/stream.c /workloads/dispatch.S -o /workload-bin/probe \
    && clang -O2 -fno-pie -no-pie -Wl,--emit-relocs \
       /workloads/stream.c /workloads/record_mix.S -o /workload-bin/record-mix \
    && clang --version > /workload-bin/compiler.txt

FROM ubuntu:24.04@sha256:73b999393d07f2bf65a40373778a44dc9a6d54ad7718d29247d8ff9413c4d6a8
RUN apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
    binutils libstdc++6 libzstd1 python3 zlib1g && rm -rf /var/lib/apt/lists/*
COPY --from=upstream /build/bin/llvm-bolt /opt/bolt/upstream/bin/llvm-bolt
COPY --from=upstream /build/bin/merge-fdata /opt/bolt/upstream/bin/merge-fdata
COPY --from=patched /build/bin/llvm-bolt /opt/bolt/modified/bin/llvm-bolt
COPY --from=patched /build/lib/libbolt_rt_instr.a /opt/bolt/modified/lib/libbolt_rt_instr.a
COPY --from=patched /llvm-project/llvm/LICENSE.TXT /opt/bolt/LICENSE.TXT
COPY --from=patched /bolt-tests.log /opt/course/bolt-tests.log
COPY --from=workloads /workload-bin/ /opt/course/bin/
COPY workloads/ /opt/course/workloads/
COPY experiments/near-tie/dispatch.S /opt/course/workloads/dispatch.S
COPY patches/fallthrough-profile-agreement.patch /opt/course/fallthrough-profile-agreement.patch
COPY scripts/experiment.py /opt/course/scripts/experiment.py
RUN /opt/bolt/modified/bin/llvm-bolt --version && /opt/bolt/upstream/bin/llvm-bolt --version
ENTRYPOINT ["python3", "/opt/course/scripts/experiment.py"]
CMD ["verify", "--out", "/tmp/bolt-results"]
