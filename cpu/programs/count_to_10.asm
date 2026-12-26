; Shows the numbers 1 to 10

NUM = 0xDF              ; the number display

    LDI R0, 0
again:
    ADD R0, 1
    ST  [NUM], R0
    CMP R0, 10
    JNE again
    HLT
