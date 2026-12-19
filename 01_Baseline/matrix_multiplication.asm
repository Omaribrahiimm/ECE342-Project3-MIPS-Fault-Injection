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

# Signed 4x4 matrix multiplication procedure: C = A x B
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
    li $s3, 0                 # outer row counter i
    li $s7, 4                 # matrix dimension N = 4

outer_loop:
    beq $s3, $s7, matrix_done # exit when i == 4
    li $s4, 0                 # column counter j

middle_loop:
    beq $s4, $s7, next_row    # exit when j == 4
    li $s5, 0                 # inner counter k
    move $s6, $zero           # accumulator for C[i][j]

inner_loop:
    beq $s5, $s7, store_cell  # exit when k == 4

    sll $t1, $s3, 4           # i * 16 bytes
    sll $t2, $s5, 2           # k * 4 bytes
    addu $t1, $t1, $t2
    addu $t2, $s0, $t1        # FI-PTR: pointer target $t2 (&A[i][k])

    sll $t3, $s5, 4           # k * 16 bytes
    sll $t4, $s4, 2           # j * 4 bytes
    addu $t3, $t3, $t4
    addu $t3, $s1, $t3        # FI-PTR: pointer target $t3 (&B[k][j])

    # FI-DATA: memory word at 0($t2) or 0($t3) before load
    lw $t5, 0($t2)            # A[i][k]
    lw $t6, 0($t3)            # B[k][j]

    mult $t5, $t6
    mflo $t7
    addu $s6, $s6, $t7        # FI-ACCUM: accumulator target $s6

    addiu $s5, $s5, 1         # FI-INNER: loop counter $s5 (k)
    j inner_loop

store_cell:
    sll $t1, $s3, 4
    sll $t2, $s4, 2
    addu $t1, $t1, $t2
    addu $t1, $s2, $t1        # &C[i][j]
    sw $s6, 0($t1)

    addiu $s4, $s4, 1         # FI-COL: loop counter $s4 (j)
    j middle_loop

next_row:
    addiu $s3, $s3, 1         # FI-OUTER: loop counter $s3 (i)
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
    jr $ra

program_exit:
    li $v0, 10
    syscall