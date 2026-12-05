    .text
    .p2align 2
    .global mixed_record
    .type mixed_record, %function
mixed_record:
    .cfi_startproc
    cbz w0, .first_zero
    mov w3, #257
    mul w2, w2, w3
    eor w2, w2, w2, ror #13
    b .second
.first_zero:
    mov w3, #65521
    mul w2, w2, w3
    eor w2, w2, w2, ror #7
.second:
    cbz w1, .second_zero
    add w0, w2, w2, lsr #3
    eor w0, w0, #0x55555555
    ret
.second_zero:
    add w0, w2, w2, lsl #1
    eor w0, w0, #0xaaaaaaaa
    ret
    .cfi_endproc
    .size mixed_record, .-mixed_record
    .section .note.GNU-stack,"",%progbits
