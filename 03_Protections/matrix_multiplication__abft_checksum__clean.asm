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
detect_msg: .asciiz "DETECTED: CHECKSUM\n"
.align 2
b_row_sum:  .space 16         # ABFT row-sum vector of B: R_B[k] = sum_j B[k][j]
exp_c_row:  .space 16         # ABFT expected row sums of C: E_C_row[i]
a_col_sum:  .space 16         # ABFT col-sum vector of A: K_A[k] = sum_i A[i][k]
exp_c_col:  .space 16         # ABFT expected col sums of C: E_C_col[j]

.text
.globl main
main:
    # Step 1 (2D ABFT encoding, O(N^2)): precompute row & column checksums
    # of C = A x B prior to entering the fault-injection region.
    jal abft_encode

    # Step 2: execute 4x4 matrix multiplication C = A x B
    jal matrix_multiply

    # Step 3 (2D ABFT verification, O(N^2)): verify both row sums and
    # column sums of C using addu; eliminates mod-2^32 parity cancellation.
    jal abft_verify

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

# 2D ABFT encoding: compute R_B, E_C_row, K_A, and E_C_col using addu
abft_encode:
    li $t3, 4

    # 1) R_B[k] = sum_j B[k][j]
    la $t0, matrix_b
    la $t1, b_row_sum
    li $t2, 0
enc_b_row:
    beq $t2, $t3, enc_c_row_init
    move $t4, $zero
    li $t5, 0
enc_b_col:
    beq $t5, $t3, enc_b_store
    lw $t6, 0($t0)
    addu $t4, $t4, $t6
    addiu $t0, $t0, 4
    addiu $t5, $t5, 1
    j enc_b_col
enc_b_store:
    sw $t4, 0($t1)
    addiu $t1, $t1, 4
    addiu $t2, $t2, 1
    j enc_b_row

    # 2) E_C_row[i] = sum_k A[i][k] * R_B[k]
enc_c_row_init:
    la $t0, matrix_a
    la $t1, exp_c_row
    li $t2, 0
enc_c_row:
    beq $t2, $t3, enc_a_col_init
    la $t7, b_row_sum
    move $t4, $zero
    li $t5, 0
enc_c_k:
    beq $t5, $t3, enc_c_store
    lw $t6, 0($t0)            # load A element for ABFT encoding
    lw $t8, 0($t7)            # R_B[k]
    mult $t6, $t8
    mflo $t9
    addu $t4, $t4, $t9
    addiu $t0, $t0, 4
    addiu $t7, $t7, 4
    addiu $t5, $t5, 1
    j enc_c_k
enc_c_store:
    sw $t4, 0($t1)
    addiu $t1, $t1, 4
    addiu $t2, $t2, 1
    j enc_c_row

    # 3) K_A[k] = sum_i A[i][k] (stride 16 bytes)
enc_a_col_init:
    la $t1, a_col_sum
    li $t2, 0                 # col k = 0..3
enc_a_col:
    beq $t2, $t3, enc_c_col_init
    la $t0, matrix_a
    sll $t7, $t2, 2
    addu $t0, $t0, $t7
    move $t4, $zero
    li $t5, 0                 # row i = 0..3
enc_a_row:
    beq $t5, $t3, enc_a_store
    lw $t6, 0($t0)
    addu $t4, $t4, $t6
    addiu $t0, $t0, 16
    addiu $t5, $t5, 1
    j enc_a_row
enc_a_store:
    sw $t4, 0($t1)
    addiu $t1, $t1, 4
    addiu $t2, $t2, 1
    j enc_a_col

    # 4) E_C_col[j] = sum_k K_A[k] * B[k][j]
enc_c_col_init:
    la $t1, exp_c_col
    li $t2, 0                 # col j = 0..3
enc_c_col:
    beq $t2, $t3, enc_done
    la $t0, matrix_b
    sll $t7, $t2, 2
    addu $t0, $t0, $t7
    la $t7, a_col_sum
    move $t4, $zero
    li $t5, 0                 # row k = 0..3
enc_cc_k:
    beq $t5, $t3, enc_cc_store
    lw $t6, 0($t0)            # load B[k][j] for ABFT encoding
    lw $t8, 0($t7)            # K_A[k]
    mult $t6, $t8
    mflo $t9
    addu $t4, $t4, $t9
    addiu $t0, $t0, 16
    addiu $t7, $t7, 4
    addiu $t5, $t5, 1
    j enc_cc_k
enc_cc_store:
    sw $t4, 0($t1)
    addiu $t1, $t1, 4
    addiu $t2, $t2, 1
    j enc_c_col
enc_done:
    jr $ra

# 2D ABFT verification: verify both row sums and column sums of C
abft_verify:
    li $t3, 4

    # Check row sums: sum_j C[i][j] == E_C_row[i]
    la $t0, matrix_c
    la $t1, exp_c_row
    li $t2, 0
ver_row:
    beq $t2, $t3, ver_col_init
    move $t4, $zero
    li $t5, 0
ver_r_col:
    beq $t5, $t3, ver_r_cmp
    lw $t6, 0($t0)
    addu $t4, $t4, $t6
    addiu $t0, $t0, 4
    addiu $t5, $t5, 1
    j ver_r_col
ver_r_cmp:
    lw $t7, 0($t1)
    bne $t4, $t7, detected_checksum
    addiu $t1, $t1, 4
    addiu $t2, $t2, 1
    j ver_row

    # Check column sums: sum_i C[i][j] == E_C_col[j]
ver_col_init:
    la $t1, exp_c_col
    li $t2, 0                 # col j = 0..3
ver_col:
    beq $t2, $t3, ver_done
    la $t0, matrix_c
    sll $t7, $t2, 2
    addu $t0, $t0, $t7
    move $t4, $zero
    li $t5, 0                 # row i = 0..3
ver_c_row:
    beq $t5, $t3, ver_c_cmp
    lw $t6, 0($t0)
    addu $t4, $t4, $t6
    addiu $t0, $t0, 16
    addiu $t5, $t5, 1
    j ver_c_row
ver_c_cmp:
    lw $t7, 0($t1)
    bne $t4, $t7, detected_checksum
    addiu $t1, $t1, 4
    addiu $t2, $t2, 1
    j ver_col
ver_done:
    jr $ra

detected_checksum:
    li $v0, 4
    la $a0, detect_msg
    syscall
    li $v0, 10
    syscall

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
