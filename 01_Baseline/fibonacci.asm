.data
result_msg: .asciiz "RESULT: "
space: .asciiz " "
newline: .asciiz "\n"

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

# Prints F0 through F9
fibonacci:
    li $t0, 0                 # previous term
    li $t1, 1                 # current term
    li $t2, 0                 # term counter
fibonacci_loop:
    beq $t2, $s0, fibonacci_return  # exit when counter == 10
    move $a0, $t0
    li $v0, 1                 # signed integer output
    syscall
    addi $t2, $t2, 1          # FI-COUNTER: loop counter $t2
    beq $t2, $s0, print_newline
    add $t3, $t0, $t1         # FI-ARITH: arithmetic result $t3
    # FI-DATA: data targets $t0 and $t1 during update
    move $t0, $t1
    move $t1, $t3
    li $v0, 4
    la $a0, space
    syscall
    j fibonacci_loop
print_newline:
    li $v0, 4
    la $a0, newline
    syscall
fibonacci_return:
    # FI-RA: $ra target immediately before return
    jr $ra
