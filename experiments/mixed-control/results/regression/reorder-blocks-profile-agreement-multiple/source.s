## A dissenting conditional preserves the entire function, including a different
## conditional for which every profile supports a swap. Also check a loop whose
## candidate replaces the exit fallthrough with the loop header.
# REQUIRES: system-linux
# RUN: llvm-mc -triple=aarch64-unknown-linux -filetype=obj %s -o %t.o
# RUN: %clang %cflags -no-pie -Wl,-q %t.o -o %t.exe
# RUN: link_fdata %s %t.o %t.primary PRIMARY
# RUN: link_fdata %s %t.o %t.conflict CONFLICT
# RUN: link_fdata %s %t.o %t.agree AGREE
# RUN: llvm-strip --strip-unneeded %t.exe
# RUN: llvm-bolt %t.exe -o %t.off --data=%t.primary --funcs=mixed_choice,loop_choice \
# RUN:   --reorder-blocks=ext-tsp --tsp-threshold=0 --verify-cfg \
# RUN:   --reorder-blocks-agreement-profile=%t.conflict
# RUN: llvm-objdump -d --disassemble-symbols=mixed_choice %t.off | FileCheck %s --check-prefix=MIXED-FLIP
# RUN: llvm-bolt %t.exe -o %t.on --data=%t.primary --funcs=mixed_choice,loop_choice \
# RUN:   --reorder-blocks=ext-tsp --tsp-threshold=0 --verify-cfg --reorder-blocks-profile-agreement \
# RUN:   --reorder-blocks-agreement-profile=%t.conflict | FileCheck %s --check-prefix=VETO
# RUN: llvm-objdump -d --disassemble-symbols=mixed_choice %t.on | FileCheck %s --check-prefix=MIXED-KEEP
# RUN: llvm-objdump -d --disassemble-symbols=loop_choice %t.on | FileCheck %s --check-prefix=LOOP-KEEP
# RUN: llvm-bolt %t.exe -o %t.agreed --data=%t.primary --funcs=mixed_choice,loop_choice \
# RUN:   --reorder-blocks=ext-tsp --tsp-threshold=0 --verify-cfg --reorder-blocks-profile-agreement \
# RUN:   --reorder-blocks-agreement-profile=%t.agree | FileCheck %s --check-prefix=ACCEPT
# RUN: llvm-objdump -d --disassemble-symbols=mixed_choice %t.agreed | FileCheck %s --check-prefix=MIXED-FLIP
# RUN: llvm-objdump -d --disassemble-symbols=loop_choice %t.agreed | FileCheck %s --check-prefix=LOOP-FLIP

# VETO: fallthrough profile agreement (2 profiles): accepted=0, preserved-disagreement=2, preserved-missing-counts=0
# ACCEPT: fallthrough profile agreement (2 profiles): accepted=2, preserved-disagreement=0, preserved-missing-counts=0
# MIXED-FLIP-LABEL: <mixed_choice>:
# MIXED-FLIP: cbnz w0,
# MIXED-FLIP-NEXT: {{.*}}mov w2, #0xb
# MIXED-FLIP: cbnz w1,
# MIXED-FLIP-NEXT: {{.*}}add w0, w2, #0x1d
# MIXED-KEEP-LABEL: <mixed_choice>:
# MIXED-KEEP: cbz w0,
# MIXED-KEEP-NEXT: {{.*}}mov w2, #0x3
# MIXED-KEEP: cbz w1,
# MIXED-KEEP-NEXT: {{.*}}add w0, w2, #0x11
# LOOP-KEEP-LABEL: <loop_choice>:
# LOOP-KEEP: cbz w0,
# LOOP-KEEP-NEXT: {{.*}}add w3, w3, #0x3
# LOOP-KEEP: b.ne
# LOOP-KEEP-NEXT: {{.*}}mov w0, w3
# LOOP-FLIP-LABEL: <loop_choice>:
# LOOP-FLIP: b.eq
# LOOP-FLIP-NEXT: {{.*}}cbz w0,
# LOOP-FLIP-NEXT: {{.*}}add w3, w3, #0x3

.text
.globl _start
.type _start, %function
_start:
  mov w0, #0
  mov w1, #0
.call_mixed:
  bl mixed_choice
  cmp w0, #40
  b.ne .failure
  mov w0, #0
  mov w1, #4
.call_loop:
  bl loop_choice
  cmp w0, #44
  b.ne .failure
  mov w0, #1
  mov w1, #4
  bl loop_choice
  cmp w0, #12
  b.ne .failure
  mov w0, #0
  b .exit
.failure:
  mov w0, #1
.exit:
  mov w8, #93
  svc #0
.size _start, .-_start

.globl mixed_choice
.type mixed_choice, %function
mixed_choice:
.mixed_branch:
  cbz w0, .first_new
.first_old:
  mov w2, #3
.first_old_jump:
  b .second_branch
.first_new:
  mov w2, #11
.second_branch:
  cbz w1, .second_new
.second_old:
  add w0, w2, #17
  ret
.second_new:
  add w0, w2, #29
  ret
.size mixed_choice, .-mixed_choice

.globl loop_choice
.type loop_choice, %function
loop_choice:
  mov w2, w1
.loop_entry_end:
  mov w3, #0
.loop_branch:
  cbz w0, .loop_new
.loop_old:
  add w3, w3, #3
.loop_old_jump:
  b .loop_end
.loop_new:
  add w3, w3, #11
.loop_end:
  subs w2, w2, #1
.loop_back:
  b.ne .loop_branch
.loop_exit:
  mov w0, w3
  ret
.size loop_choice, .-loop_choice
.reloc 0, R_AARCH64_NONE

# PRIMARY: 1 _start #.call_mixed# 1 mixed_choice 0 0 10000
# PRIMARY: 1 mixed_choice #.mixed_branch# 1 mixed_choice #.first_old# 0 4000
# PRIMARY: 1 mixed_choice #.mixed_branch# 1 mixed_choice #.first_new# 0 6000
# PRIMARY: 1 mixed_choice #.first_old_jump# 1 mixed_choice #.second_branch# 0 4000
# PRIMARY: 1 mixed_choice #.first_new# 1 mixed_choice #.second_branch# 0 6000
# PRIMARY: 1 mixed_choice #.second_branch# 1 mixed_choice #.second_old# 0 500
# PRIMARY: 1 mixed_choice #.second_branch# 1 mixed_choice #.second_new# 0 9500
# PRIMARY: 1 _start #.call_loop# 1 loop_choice 0 0 10000
# PRIMARY: 1 loop_choice #.loop_entry_end# 1 loop_choice #.loop_branch# 0 10000
# PRIMARY: 1 loop_choice #.loop_branch# 1 loop_choice #.loop_old# 0 16000
# PRIMARY: 1 loop_choice #.loop_branch# 1 loop_choice #.loop_new# 0 24000
# PRIMARY: 1 loop_choice #.loop_old_jump# 1 loop_choice #.loop_end# 0 16000
# PRIMARY: 1 loop_choice #.loop_new# 1 loop_choice #.loop_end# 0 24000
# PRIMARY: 1 loop_choice #.loop_back# 1 loop_choice #.loop_branch# 0 30000
# PRIMARY: 1 loop_choice #.loop_back# 1 loop_choice #.loop_exit# 0 10000
# CONFLICT: 1 mixed_choice #.mixed_branch# 1 mixed_choice #.first_old# 0 6000
# CONFLICT: 1 mixed_choice #.mixed_branch# 1 mixed_choice #.first_new# 0 4000
# CONFLICT: 1 mixed_choice #.second_branch# 1 mixed_choice #.second_old# 0 1000
# CONFLICT: 1 mixed_choice #.second_branch# 1 mixed_choice #.second_new# 0 9000
# CONFLICT: 1 loop_choice #.loop_branch# 1 loop_choice #.loop_old# 0 24000
# CONFLICT: 1 loop_choice #.loop_branch# 1 loop_choice #.loop_new# 0 16000
# CONFLICT: 1 loop_choice #.loop_back# 1 loop_choice #.loop_branch# 0 10000
# CONFLICT: 1 loop_choice #.loop_back# 1 loop_choice #.loop_exit# 0 30000
# AGREE: 1 mixed_choice #.mixed_branch# 1 mixed_choice #.first_old# 0 2000
# AGREE: 1 mixed_choice #.mixed_branch# 1 mixed_choice #.first_new# 0 8000
# AGREE: 1 mixed_choice #.second_branch# 1 mixed_choice #.second_old# 0 1000
# AGREE: 1 mixed_choice #.second_branch# 1 mixed_choice #.second_new# 0 9000
# AGREE: 1 loop_choice #.loop_branch# 1 loop_choice #.loop_old# 0 12000
# AGREE: 1 loop_choice #.loop_branch# 1 loop_choice #.loop_new# 0 28000
# AGREE: 1 loop_choice #.loop_back# 1 loop_choice #.loop_branch# 0 30000
# AGREE: 1 loop_choice #.loop_back# 1 loop_choice #.loop_exit# 0 10000
