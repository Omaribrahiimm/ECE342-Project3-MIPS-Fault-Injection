.data
result_msg: .asciiz "RESULT: "
space:      .asciiz " "
newline:    .asciiz "\n"
detect_msg: .asciiz "\nDETECTED: REDUNDANCY\n"

.text
.globl main
main:
    li $s0, 10
    li $v0, 4
    la $a0, result_msg
    syscall
    jal fibonacci
    li $v0, 10
    syscall

# Prints F0 through F9 with EDDI-inspired shadow-register duplication
fibonacci:
    addiu $sp, $sp, -24
    sw $s1, 20($sp)
    sw $s2, 16($sp)
    sw $s3, 12($sp)
    sw $s4, 8($sp)
    sw $s5, 4($sp)
    sw $s6, 0($sp)

    move $s1, $s0             # shadow term limit (10)
    li $t0, 0                 # primary previous term
    li $s2, 0                 # shadow previous term
    li $t1, 1                 # primary current term
    li $s3, 1                 # shadow current term
    li $t2, 0                 # primary term counter
    li $s4, 0                 # shadow term counter
    move $s6, $ra             # shadow return address

fibonacci_loop:
    bne $t2, $s4, detected_redundancy
    bne $s0, $s1, detected_redundancy
    beq $t2, $s0, fibonacci_return  # exit when counter == 10

    bne $t0, $s2, detected_redundancy
    move $a0, $t0
    li $v0, 1                 # signed integer output
    syscall

    addi $t2, $t2, 1          # FI-COUNTER: loop counter $t2
    addi $s4, $s4, 1
    bne $t2, $s4, detected_redundancy
    beq $t2, $s0, print_newline

    add $t3, $t0, $t1         # FI-ARITH: arithmetic result $t3
    add $s5, $s2, $s3
    bne $t3, $s5, detected_redundancy

    # FI-DATA: data targets $t0 and $t1 during update
    move $t0, $t1
    move $t1, $t3
    move $s2, $s3
    move $s3, $s5
    bne $t0, $s2, detected_redundancy
    bne $t1, $s3, detected_redundancy

    li $v0, 4
    la $a0, space
    syscall
    j fibonacci_loop

print_newline:
    li $v0, 4
    la $a0, newline
    syscall

fibonacci_return:
    move $t4, $s6             # preserve shadow $ra across epilogue restore
    lw $s6, 0($sp)
    lw $s5, 4($sp)
    lw $s4, 8($sp)
    lw $s3, 12($sp)
    lw $s2, 16($sp)
    lw $s1, 20($sp)
    addiu $sp, $sp, 24

    # FI-RA: $ra target immediately before return
    bne $ra, $t4, detected_redundancy
    jr $ra

detected_redundancy:
    li $v0, 4
    la $a0, detect_msg
    syscall
    li $v0, 10
    syscall
