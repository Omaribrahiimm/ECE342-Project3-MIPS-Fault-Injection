.data
values:     .word 3, -2, 7, 10, 5
count:      .word 5
result_msg: .asciiz "RESULT: "
newline:    .asciiz "\n"

.text
.globl main
main:
    la $a0, values            # base address of array
    lw $a1, count             # number of elements
    jal calculate_checksum

    move $s0, $v0             # save checksum before syscalls
    li $v0, 4
    la $a0, result_msg
    syscall

    move $a0, $s0
    li $v0, 1                 # signed integer output
    syscall

    li $v0, 4
    la $a0, newline
    syscall

    li $v0, 10
    syscall

# Signed array checksum procedure (sum of 5 words)
calculate_checksum:
    addiu $sp, $sp, -16
    sw $ra, 12($sp)
    sw $s0, 8($sp)
    sw $s1, 4($sp)
    sw $s2, 0($sp)

    move $s0, $a0             # current element pointer
    move $s1, $a1             # remaining element counter
    move $s2, $zero           # running checksum accumulator

checksum_loop:
    beq $s1, $zero, checksum_done # exit when remaining == 0

    # FI-DATA: memory word at 0($s0) before load
    lw $t0, 0($s0)
    addu $s2, $s2, $t0        # FI-ACCUM: accumulator target $s2

    addiu $s0, $s0, 4         # FI-PTR: pointer target $s0
    addiu $s1, $s1, -1        # FI-COUNTER: loop counter $s1
    j checksum_loop

checksum_done:
    move $v0, $s2

    lw $s2, 0($sp)
    lw $s1, 4($sp)
    lw $s0, 8($sp)
    lw $ra, 12($sp)
    addiu $sp, $sp, 16

    # FI-RA: $ra target immediately before return
    jr $ra