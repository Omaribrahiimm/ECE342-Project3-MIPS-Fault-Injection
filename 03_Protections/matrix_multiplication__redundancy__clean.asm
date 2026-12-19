.data
matrix_a:   .word 1, 2, 3, 4
            .word 5, 6, 7, 8
            .word 9, 10, 11, 12
            .word 13, 14, 15, 16
matrix_b:   .word 1, 2, 3, 4
            .word 5, 6, 7, 8
            .word 1, 0, 1, 0
            .word 0, 1, 0, 1
matrix_c:   .space 64
result_msg: .asciiz "RESULT: "
space:      .asciiz " "
newline:    .asciiz "\n"
detect_msg: .asciiz "DETECTED: REDUNDANCY\n"

.text
.globl main
main:
    jal matrix_multiply

    li $v0, 4
    la $a0, result_msg
    syscall

    la $s0, matrix_c
    li $s1, 16                # total elements in 4x4 matrix
    li $t0, 0                 # print index

print_loop:
    beq $t0, $s1, program_exit
    sll $t1, $t0, 2
    addu $t1, $s0, $t1
    lw $a0, 0($t1)
    li $v0, 1                 # signed integer output
    syscall
    addiu $t0, $t0, 1
    beq $t0, $s1, print_newline
    li $v0, 4
    la $a0, space
    syscall
    j print_loop

print_newline:
    li $v0, 4
    la $a0, newline
    syscall
    j program_exit

# Signed 4x4 matrix multiplication with EDDI-inspired shadow-register duplication
# Shadow register allocation (zero extra memory traffic):
#   $a0 = shadow i ($s3)     $a1 = shadow j ($s4)    $a2 = shadow k ($s5)
#   $a3 = shadow accum ($s6) $v0 = shadow N ($s7)    $v1 = shadow $ra
#   $t0, $t8, $t9 = shadow pointer/data/product temporaries
matrix_multiply:
    addiu $sp, $sp, -40
    sw $ra, 36($sp)
    sw $s0, 32($sp)
    sw $s1, 28($sp)
    sw $s2, 24($sp)
    sw $s3, 20($sp)
    sw $s4, 16($sp)
    sw $s5, 12($sp)
    sw $s6, 8($sp)
    sw $s7, 4($sp)

    la $s0, matrix_a          # base pointer A
    la $s1, matrix_b          # base pointer B
    la $s2, matrix_c          # base pointer C
    li $s3, 0                 # primary outer row counter i
    li $a0, 0                 # shadow i
    li $s7, 4                 # primary matrix dimension N = 4
    li $v0, 4                 # shadow N = 4
    move $v1, $ra             # shadow return address

outer_loop:
    bne $s3, $a0, detected_redundancy
    bne $s7, $v0, detected_redundancy
    beq $s3, $s7, matrix_done # exit when i == 4
    li $s4, 0                 # primary column counter j
    li $a1, 0                 # shadow j

middle_loop:
    bne $s4, $a1, detected_redundancy
    beq $s4, $s7, next_row    # exit when j == 4
    li $s5, 0                 # primary inner counter k
    li $a2, 0                 # shadow k
    move $s6, $zero           # primary accumulator for C[i][j]
    move $a3, $zero           # shadow accumulator

inner_loop:
    bne $s5, $a2, detected_redundancy
    beq $s5, $s7, store_cell  # exit when k == 4

    sll $t1, $s3, 4           # i * 16 bytes
    sll $t2, $s5, 2           # k * 4 bytes
    addu $t1, $t1, $t2
    addu $t2, $s0, $t1        # FI-PTR: pointer target $t2 (&A[i][k])

    sll $t0, $a0, 4           # shadow &A[i][k]
    sll $t9, $a2, 2
    addu $t0, $t0, $t9
    addu $t0, $s0, $t0
    bne $t2, $t0, detected_redundancy

    sll $t3, $s5, 4           # k * 16 bytes
    sll $t4, $s4, 2           # j * 4 bytes
    addu $t3, $t3, $t4
    addu $t3, $s1, $t3        # FI-PTR: pointer target $t3 (&B[k][j])

    sll $t8, $a2, 4           # shadow &B[k][j]
    sll $t9, $a1, 2
    addu $t8, $t8, $t9
    addu $t8, $s1, $t8
    bne $t3, $t8, detected_redundancy

    # FI-DATA: memory word at 0($t2) or 0($t3) before load
    lw $t5, 0($t2)            # A[i][k]
    lw $t6, 0($t3)            # B[k][j]
    lw $t0, 0($t0)            # shadow A[i][k]
    lw $t8, 0($t8)            # shadow B[k][j]
    bne $t5, $t0, detected_redundancy
    bne $t6, $t8, detected_redundancy

    mult $t5, $t6
    mflo $t7
    mult $t0, $t8
    mflo $t9
    bne $t7, $t9, detected_redundancy

    addu $s6, $s6, $t7        # FI-ACCUM: accumulator target $s6
    addu $a3, $a3, $t9
    bne $s6, $a3, detected_redundancy

    addiu $s5, $s5, 1         # FI-INNER: loop counter $s5 (k)
    addiu $a2, $a2, 1
    bne $s5, $a2, detected_redundancy
    j inner_loop

store_cell:
    bne $s6, $a3, detected_redundancy
    sll $t1, $s3, 4
    sll $t2, $s4, 2
    addu $t1, $t1, $t2
    addu $t1, $s2, $t1        # &C[i][j]
    sw $s6, 0($t1)

    addiu $s4, $s4, 1         # FI-COL: loop counter $s4 (j)
    addiu $a1, $a1, 1
    bne $s4, $a1, detected_redundancy
    j middle_loop

next_row:
    addiu $s3, $s3, 1         # FI-OUTER: loop counter $s3 (i)
    addiu $a0, $a0, 1
    bne $s3, $a0, detected_redundancy
    j outer_loop

matrix_done:
    lw $s7, 4($sp)
    lw $s6, 8($sp)
    lw $s5, 12($sp)
    lw $s4, 16($sp)
    lw $s3, 20($sp)
    lw $s2, 24($sp)
    lw $s1, 28($sp)
    lw $s0, 32($sp)
    lw $ra, 36($sp)
    addiu $sp, $sp, 40

    # FI-RA: $ra target immediately before return
    bne $ra, $v1, detected_redundancy
    jr $ra

detected_redundancy:
    li $v0, 4
    la $a0, detect_msg
    syscall
program_exit:
    li $v0, 10
    syscall
