    .text
    .p2align 2
    .global probe_dispatch
    .type probe_dispatch, %function
probe_dispatch:
    .cfi_startproc
    cbz w0, .Lzero
    mov w0, #3
    ret
.Lzero:
    mov w0, #11
    ret
    .cfi_endproc
    .size probe_dispatch, .-probe_dispatch
    .section .note.GNU-stack,"",%progbits
