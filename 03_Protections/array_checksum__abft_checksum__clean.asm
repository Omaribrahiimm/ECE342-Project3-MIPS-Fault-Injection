.data
values:     .word 3, -2, 7, 10, 5
count:      .word 5
result_msg: .asciiz "RESULT: "
newline:    .asciiz "\n"
detect_msg: .asciiz "DETECTED: CHECKSUM\n"

.text
.globl main
main:
    # Pre-execution independent reference checksum (addu) before FI region
    la $t1, values
    lw $t2, count
    move $s3, $zero
ref_sum_loop:
    beq $t2, $zero, ref_sum_done
    lw $t3, 0($t1)
    addu $s3, $s3, $t3
    addiu $t1, $t1, 4
    addiu $t2, $t2, -1
    j ref_sum_loop
ref_sum_done:

    la $a0, values            # base address of array
    lw $a1, count             # number of elements
    jal calculate_checksum

    move $s0, $v0             # save checksum before syscalls
    # ABFT-inspired verification against pre-execution reference checksum
    bne $s0, $s3, detected_checksum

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

detected_checksum:
    li $v0, 4
    la $a0, detect_msg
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
