    .text
    .p2align 2
    .global record_mix
    .type record_mix, %function
record_mix:
    .cfi_startproc
    cbz w0, .Lzero
    // Record class 1 mixes the payload with a right-shifted term.
    mov w2, #257
    mul w2, w1, w2
    eor w2, w2, w1, ror #13
    add w0, w2, w1, lsr #3
    ret
.Lzero:
    // Record class 0 mixes the payload with a left-shifted term.
    mov w2, #65521
    mul w2, w1, w2
    eor w2, w2, w1, ror #7
    add w0, w2, w1, lsl #1
    ret
    .cfi_endproc
    .size record_mix, .-record_mix
    .section .note.GNU-stack,"",%progbits
