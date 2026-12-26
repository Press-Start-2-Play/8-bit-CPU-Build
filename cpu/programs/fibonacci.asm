; Shows the Fibonacci numbers that fit in 8 bits: 0, 1, 1, 2, 3, 5 ... 233

NUM = 0xDF              ; the number display

    LDI R0, 0           ; the previous number
    LDI R1, 1           ; the current number
    ST  [NUM], R0
next:
    ST  [NUM], R1
    ADD R2, R0, R1      ; the next number is the sum of the last two
    JC  done            ; carry: it is bigger than 255
    MOV R0, R1
    MOV R1, R2
    JMP next
done:
    HLT
