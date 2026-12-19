.data
values:     .word 3, -2, 7, 10, 5
count:      .word 5
result_msg: .asciiz "RESULT: "
newline:    .asciiz "\n"
detect_msg: .asciiz "DETECTED: REDUNDANCY\n"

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

# Signed array checksum with EDDI-inspired shadow-register duplication
calculate_checksum:
    addiu $sp, $sp, -32
    sw $ra, 28($sp)
    sw $s0, 24($sp)
    sw $s1, 20($sp)
    sw $s2, 16($sp)
    sw $s3, 12($sp)
    sw $s4, 8($sp)
    sw $s5, 4($sp)
    sw $s6, 0($sp)

    move $s0, $a0             # primary element pointer
    move $s3, $a0             # shadow element pointer
    move $s1, $a1             # primary remaining counter
    move $s4, $a1             # shadow remaining counter
    move $s2, $zero           # primary running accumulator
    move $s5, $zero           # shadow running accumulator
    move $s6, $ra             # shadow return address

checksum_loop:
    bne $s1, $s4, detected_redundancy
    beq $s1, $zero, checksum_done

    # FI-DATA: memory word at 0($s0) before load
    lw $t0, 0($s0)
    lw $t1, 0($s3)
    bne $t0, $t1, detected_redundancy

    addu $s2, $s2, $t0        # FI-ACCUM: accumulator target $s2
    addu $s5, $s5, $t1
    bne $s2, $s5, detected_redundancy

    addiu $s0, $s0, 4         # FI-PTR: pointer target $s0
    addiu $s3, $s3, 4
    bne $s0, $s3, detected_redundancy

    addiu $s1, $s1, -1        # FI-COUNTER: loop counter $s1
    addiu $s4, $s4, -1
    bne $s1, $s4, detected_redundancy

    j checksum_loop

checksum_done:
    bne $s2, $s5, detected_redundancy
    move $v0, $s2
    move $t2, $s6             # preserve shadow $ra across epilogue restore

    lw $s6, 0($sp)
    lw $s5, 4($sp)
    lw $s4, 8($sp)
    lw $s3, 12($sp)
    lw $s2, 16($sp)
    lw $s1, 20($sp)
    lw $s0, 24($sp)
    lw $ra, 28($sp)
    addiu $sp, $sp, 32

    # FI-RA: $ra target immediately before return
    bne $ra, $t2, detected_redundancy
    jr $ra

detected_redundancy:
    li $v0, 4
    la $a0, detect_msg
    syscall
    li $v0, 10
    syscall
