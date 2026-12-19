.data
array:      .word 5, 1, 4, 2, 8
result_msg: .asciiz "RESULT: "
space:      .asciiz " "
newline:    .asciiz "\n"
detect_msg: .asciiz "DETECTED: REDUNDANCY\n"

.text
.globl main
main:
    la $s0, array
    li $s1, 5
    jal bubble_sort

    li $v0, 4
    la $a0, result_msg
    syscall

    li $t0, 0
print_loop:
    beq $t0, $s1, program_exit
    sll $t1, $t0, 2
    add $t1, $s0, $t1
    lw $a0, 0($t1)
    li $v0, 1
    syscall
    addi $t0, $t0, 1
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

# Signed ascending Bubble Sort with EDDI-inspired shadow-register duplication
bubble_sort:
    addiu $sp, $sp, -24
    sw $s2, 20($sp)
    sw $s3, 16($sp)
    sw $s4, 12($sp)
    sw $s5, 8($sp)
    sw $s6, 4($sp)
    sw $s7, 0($sp)

    move $s2, $s0             # shadow array base pointer
    move $s6, $ra             # shadow return address
    li $t0, 0                 # primary outer pass counter i
    li $s3, 0                 # shadow outer pass counter i
outer_loop:
    li $t6, 4
    li $s7, 4
    bne $t6, $s7, detected_redundancy
    bne $t0, $s3, detected_redundancy
    beq $t0, $t6, sort_return # exit when i == 4

    li $t1, 0                 # primary inner counter j
    li $s4, 0                 # shadow inner counter j
    sub $t7, $t6, $t0         # primary comparisons = 4 - i
    sub $s5, $s7, $s3         # shadow comparisons = 4 - i
    bne $t7, $s5, detected_redundancy
inner_loop:
    bne $t1, $s4, detected_redundancy
    bne $t7, $s5, detected_redundancy
    beq $t1, $t7, next_pass   # exit when j == 4 - i

    sll $t2, $t1, 2
    add $t2, $s0, $t2         # FI-PTR: pointer target $t2
    sll $a2, $s4, 2
    add $a2, $s2, $a2         # shadow pointer $a2
    bne $t2, $a2, detected_redundancy

    lw $t3, 0($t2)            # FI-DATA: data target $t3
    lw $t8, 0($a2)            # shadow load of array[j]
    bne $t3, $t8, detected_redundancy

    lw $t4, 4($t2)            # FI-DATA: data target $t4
    lw $t9, 4($a2)            # shadow load of array[j+1]
    bne $t4, $t9, detected_redundancy

    slt $t5, $t4, $t3         # primary signed compare
    slt $a3, $t9, $t8         # shadow signed compare
    bne $t5, $a3, detected_redundancy
    beq $t5, $zero, no_swap
    sw $t4, 0($t2)
    sw $t3, 4($t2)
no_swap:
    addi $t1, $t1, 1          # FI-INNER: loop counter $t1
    addi $s4, $s4, 1
    bne $t1, $s4, detected_redundancy
    j inner_loop
next_pass:
    addi $t0, $t0, 1          # FI-OUTER: loop counter $t0
    addi $s3, $s3, 1
    bne $t0, $s3, detected_redundancy
    j outer_loop
sort_return:
    move $a3, $s6             # preserve shadow $ra across epilogue restore
    lw $s7, 0($sp)
    lw $s6, 4($sp)
    lw $s5, 8($sp)
    lw $s4, 12($sp)
    lw $s3, 16($sp)
    lw $s2, 20($sp)
    addiu $sp, $sp, 24

    # FI-RA: $ra target immediately before return
    bne $ra, $a3, detected_redundancy
    jr $ra

detected_redundancy:
    li $v0, 4
    la $a0, detect_msg
    syscall
program_exit:
    li $v0, 10
    syscall
