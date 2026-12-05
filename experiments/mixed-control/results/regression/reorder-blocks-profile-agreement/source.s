## Keep the original fallthrough unless all independent profiles favor the
## successor chosen by the candidate layout.

# REQUIRES: system-linux
# RUN: llvm-mc -triple=aarch64-unknown-linux -filetype=obj %s -o %t.o
# RUN: %clang %cflags -no-pie -Wl,-q %t.o -o %t.exe
# RUN: link_fdata %s %t.o %t.primary PRIMARY
# RUN: link_fdata %s %t.o %t.opposite OPPOSITE
# RUN: link_fdata %s %t.o %t.agree AGREE
# RUN: link_fdata %s %t.o %t.tie TIE
# RUN: link_fdata %s %t.o %t.missing MISSING
# RUN: link_fdata %s %t.o %t.absent ABSENT
# RUN: link_fdata %s %t.o %t.zero ZERO
# RUN: link_fdata %s %t.o %t.both-zero BOTH_ZERO
# RUN: llvm-strip --strip-unneeded %t.exe

## Off: the same supplemental profile does not affect the layout.
# RUN: llvm-bolt %t.exe -o %t.off --data=%t.primary --funcs=pick_path \
# RUN:   --reorder-blocks=ext-tsp --tsp-threshold=0 \
# RUN:   --reorder-blocks-agreement-profile=%t.opposite | FileCheck %s --check-prefix=OFF
# RUN: llvm-objdump -d --disassemble-symbols=pick_path %t.off | FileCheck %s --check-prefix=FLIP

## On: even if an earlier profile agrees, a later dissenting profile vetoes.
# RUN: llvm-bolt %t.exe -o %t.conflict --data=%t.primary --funcs=pick_path \
# RUN:   --reorder-blocks=ext-tsp --tsp-threshold=0 --reorder-blocks-profile-agreement \
# RUN:   --reorder-blocks-agreement-profile=%t.agree \
# RUN:   --reorder-blocks-agreement-profile=%t.opposite | FileCheck %s --check-prefix=CONFLICT
# RUN: llvm-objdump -d --disassemble-symbols=pick_path %t.conflict | FileCheck %s --check-prefix=KEEP

## On: an agreed swap still goes through the small-function TSP path.
# RUN: llvm-bolt %t.exe -o %t.agreed --data=%t.primary --funcs=pick_path \
# RUN:   --reorder-blocks=ext-tsp --reorder-blocks-profile-agreement \
# RUN:   --reorder-blocks-agreement-profile=%t.agree | FileCheck %s --check-prefix=ACCEPT
# RUN: llvm-objdump -d --disassemble-symbols=pick_path %t.agreed | FileCheck %s --check-prefix=FLIP

# RUN: llvm-bolt %t.exe -o %t.single --data=%t.primary --funcs=pick_path \
# RUN:   --reorder-blocks=ext-tsp --reorder-blocks-profile-agreement \
# RUN:   --reorder-blocks-agreement-profile=%t.primary | FileCheck %s --check-prefix=SINGLE
# RUN: llvm-objdump -d --disassemble-symbols=pick_path %t.single | FileCheck %s --check-prefix=FLIP

# RUN: llvm-bolt %t.exe -o %t.tied --data=%t.primary --funcs=pick_path \
# RUN:   --reorder-blocks=ext-tsp --reorder-blocks-profile-agreement \
# RUN:   --reorder-blocks-agreement-profile=%t.tie | FileCheck %s --check-prefix=TIED
# RUN: llvm-objdump -d --disassemble-symbols=pick_path %t.tied | FileCheck %s --check-prefix=KEEP

# RUN: llvm-bolt %t.exe -o %t.incomplete --data=%t.primary --funcs=pick_path \
# RUN:   --reorder-blocks=ext-tsp --reorder-blocks-profile-agreement \
# RUN:   --reorder-blocks-agreement-profile=%t.missing | FileCheck %s --check-prefix=INCOMPLETE
# RUN: llvm-objdump -d --disassemble-symbols=pick_path %t.incomplete | FileCheck %s --check-prefix=KEEP

## A genuinely absent edge is not the same evidence as an explicit zero.
# RUN: llvm-bolt %t.exe -o %t.absent-edge --data=%t.primary --funcs=pick_path \
# RUN:   --reorder-blocks=ext-tsp --tsp-threshold=0 --reorder-blocks-profile-agreement \
# RUN:   --reorder-blocks-agreement-profile=%t.absent | FileCheck %s --check-prefix=INCOMPLETE
# RUN: llvm-objdump -d --disassemble-symbols=pick_path %t.absent-edge | FileCheck %s --check-prefix=KEEP

## Explicit zero on the old edge supports a strictly hotter new successor.
# RUN: llvm-bolt %t.exe -o %t.zero-edge --data=%t.primary --funcs=pick_path \
# RUN:   --reorder-blocks=ext-tsp --tsp-threshold=0 --reorder-blocks-profile-agreement \
# RUN:   --reorder-blocks-agreement-profile=%t.zero | FileCheck %s --check-prefix=ACCEPT
# RUN: llvm-objdump -d --disassemble-symbols=pick_path %t.zero-edge | FileCheck %s --check-prefix=FLIP

## Two explicit zero counts tie: they do not establish a preference.
# RUN: llvm-bolt %t.exe -o %t.both-zero-edges --data=%t.primary --funcs=pick_path \
# RUN:   --reorder-blocks=ext-tsp --tsp-threshold=0 --reorder-blocks-profile-agreement \
# RUN:   --reorder-blocks-agreement-profile=%t.both-zero | FileCheck %s --check-prefix=TIED
# RUN: llvm-objdump -d --disassemble-symbols=pick_path %t.both-zero-edges | FileCheck %s --check-prefix=KEEP

## On: no proposed successor swap leaves the upstream candidate unchanged.
# RUN: llvm-bolt %t.exe -o %t.unchanged --data=%t.opposite --funcs=pick_path \
# RUN:   --reorder-blocks=ext-tsp --tsp-threshold=0 --reorder-blocks-profile-agreement \
# RUN:   --reorder-blocks-agreement-profile=%t.primary | FileCheck %s --check-prefix=NO-SWAP
# RUN: llvm-objdump -d --disassemble-symbols=pick_path %t.unchanged | FileCheck %s --check-prefix=KEEP

# OFF-NOT: fallthrough profile agreement
# OFF: basic block reordering modified layout of 1 functions
# CONFLICT: fallthrough profile agreement (3 profiles): accepted=0, preserved-disagreement=1, preserved-missing-counts=0
# ACCEPT: fallthrough profile agreement (2 profiles): accepted=1, preserved-disagreement=0, preserved-missing-counts=0
# SINGLE: fallthrough profile agreement inactive (requires two distinct profiles)
# TIED: fallthrough profile agreement (2 profiles): accepted=0, preserved-disagreement=1, preserved-missing-counts=0
# INCOMPLETE: fallthrough profile agreement (2 profiles): accepted=0, preserved-disagreement=0, preserved-missing-counts=1
# NO-SWAP: fallthrough profile agreement (2 profiles): accepted=0, preserved-disagreement=0, preserved-missing-counts=0, skipped-no-swap=1

# FLIP-LABEL: <pick_path>:
# FLIP:      cbnz w0,
# FLIP-NEXT: {{.*}}mov w0, #0xb
# FLIP-NEXT: {{.*}}ret
# FLIP-NEXT: {{.*}}mov w0, #0x3

# KEEP-LABEL: <pick_path>:
# KEEP:      cbz w0,
# KEEP-NEXT: {{.*}}mov w0, #0x3
# KEEP-NEXT: {{.*}}ret
# KEEP-NEXT: {{.*}}mov w0, #0xb

  .text
  .globl _start
  .type _start, %function
_start:
  mov w0, #0
.call:
  bl pick_path
  mov w8, #93
  svc #0
  .size _start, .-_start

  .globl pick_path
  .type pick_path, %function
pick_path:
.entry:
  and w0, w0, #1
.branch:
  cbz w0, .candidate
.original:
  mov w0, #3
  ret
.candidate:
  mov w0, #11
  ret
  .size pick_path, .-pick_path

  .reloc 0, R_AARCH64_NONE

# PRIMARY: 1 _start #.call# 1 pick_path #.entry# 0 10000
# PRIMARY: 1 pick_path #.branch# 1 pick_path #.original# 0 4900
# PRIMARY: 1 pick_path #.branch# 1 pick_path #.candidate# 0 5100
# OPPOSITE: 1 pick_path #.branch# 1 pick_path #.original# 0 5100
# OPPOSITE: 1 pick_path #.branch# 1 pick_path #.candidate# 0 4900
# AGREE: 1 pick_path #.branch# 1 pick_path #.original# 0 2000
# AGREE: 1 pick_path #.branch# 1 pick_path #.candidate# 0 8000
# TIE: 1 pick_path #.branch# 1 pick_path #.original# 0 5000
# TIE: 1 pick_path #.branch# 1 pick_path #.candidate# 0 5000
# MISSING: 1 pick_path #.entry# 1 pick_path #.original# 0 4900
# MISSING: 1 pick_path #.branch# 1 pick_path #.candidate# 0 5100

# ABSENT: 1 pick_path #.branch# 1 pick_path #.candidate# 0 5100
# ZERO: 1 pick_path #.branch# 1 pick_path #.original# 0 0
# ZERO: 1 pick_path #.branch# 1 pick_path #.candidate# 0 10000
# BOTH_ZERO: 1 pick_path #.branch# 1 pick_path #.original# 0 0
# BOTH_ZERO: 1 pick_path #.branch# 1 pick_path #.candidate# 0 0
