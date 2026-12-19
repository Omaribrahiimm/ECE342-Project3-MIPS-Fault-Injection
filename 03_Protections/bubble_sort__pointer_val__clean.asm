.data
array:      .word 5, 1, 4, 2, 8
result_msg: .asciiz "RESULT: "
space:      .asciiz " "
newline:    .asciiz "\n"
detect_msg: .asciiz "DETECTED: POINTER\n"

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
    li $s2, 20                # valid byte span for print_loop [0, 20)
print_loop:
    beq $t0, $s1, program_exit
    sll $t1, $t0, 2
    add $t1, $s0, $t1

    # Pointer validation for print_loop read: 4-byte alignment + bounds [0, 20)
    andi $t8, $t1, 3
    bne $t8, $zero, detected_pointer
    subu $t8, $t1, $s0
    sltu $t9, $t8, $s2
    beq $t9, $zero, detected_pointer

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

# Signed ascending Bubble Sort with SoftBound-inspired alignment (andi) + bounds (sltu)
bubble_sort:
    addiu $sp, $sp, -4
    sw $s2, 0($sp)

    li $s2, 16                # valid pair byte span: 0($t2) & 4($t2) => offsets [0, 16)
    li $t0, 0                 # outer pass counter
outer_loop:
    li $t6, 4
    beq $t0, $t6, sort_return # exit when i == 4
    li $t1, 0                 # inner counter
    sub $t7, $t6, $t0         # comparisons = 4 - i
inner_loop:
    beq $t1, $t7, next_pass   # exit when j == 4 - i
    sll $t2, $t1, 2
    add $t2, $s0, $t2         # FI-PTR: pointer target $t2

    # Pointer validation: 4-byte alignment + unsigned pair bounds [base, base+16)
    andi $t8, $t2, 3
    bne $t8, $zero, detected_pointer
    subu $t8, $t2, $s0
    sltu $t9, $t8, $s2
    beq $t9, $zero, detected_pointer

    lw $t3, 0($t2)            # FI-DATA: data target $t3
    lw $t4, 4($t2)            # FI-DATA: data target $t4
    slt $t5, $t4, $t3         # signed compare
    beq $t5, $zero, no_swap
    sw $t4, 0($t2)
    sw $t3, 4($t2)
no_swap:
    addi $t1, $t1, 1          # FI-INNER: loop counter $t1
    j inner_loop
next_pass:
    addi $t0, $t0, 1          # FI-OUTER: loop counter $t0
    j outer_loop
sort_return:
    lw $s2, 0($sp)
    addiu $sp, $sp, 4
    # FI-RA: $ra target immediately before return
    jr $ra

detected_pointer:
    li $v0, 4
    la $a0, detect_msg
    syscall
program_exit:
    li $v0, 10
    syscall
