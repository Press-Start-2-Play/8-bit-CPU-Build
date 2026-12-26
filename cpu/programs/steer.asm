; Steer a dot around the screen with the arrow keys and catch the other dot.
; Each catch adds 1 to the number display. The edges wrap round.
; Run it with: python3 screen.py programs/steer.asm
;
; A position is one byte: row in the high 4 bits, column in the low 4 bits.

KEY    = 0xDC
RND    = 0xDD
TICK   = 0xDE
NUM    = 0xDF
SCREEN = 0xE0

DOT    = 0x80           ; where your dot is
OLD    = 0x81           ; where it was before this move
TARGET = 0x82           ; the dot to catch
LAST   = 0x83           ; TICK at the last move
MASKS  = 0x88           ; 8 bytes: 1, 2, 4 ... 128, one per column in a byte

    LDI R0, 1           ; build the mask table
    LDI R1, MASKS
masks:
    ST  [R1], R0
    ADD R1, 1
    SHL R0
    JNZ masks

    LDI R0, 0x88        ; start in the middle
    ST  [DOT], R0
    CALL flip
    CALL new_target

wait:                   ; move every 2 ticks: 5 times a second
    LD  R0, [TICK]
    LD  R1, [LAST]
    SUB R1, R0, R1
    CMP R1, 2
    JLT wait
    ST  [LAST], R0

    LD  R0, [DOT]
    ST  [OLD], R0
    MOV R1, R0
    AND R1, 0xF0        ; R1 = the row
    LD  R2, [KEY]
    CMP R2, 4
    JEQ up
    CMP R2, 5
    JEQ right
    CMP R2, 6
    JEQ down
    CMP R2, 7
    JNE wait            ; not an arrow key: stand still
left:
    SUB R0, 1
    JMP sideways
right:
    ADD R0, 1
sideways:
    AND R0, 0x0F        ; the new column, wrapped, in the same row
    OR  R0, R1
    JMP move
up:
    SUB R0, 16          ; rows wrap by themselves
    JMP move
down:
    ADD R0, 16

move:
    ST  [DOT], R0
    LD  R1, [TARGET]
    CMP R0, R1
    JEQ caught          ; that pixel is already lit
    CALL flip           ; light the new place before clearing the old one,
    LD  R0, [OLD]       ; so that the dot never blinks
    CALL flip
    JMP wait

caught:
    LD  R0, [OLD]
    CALL flip
    LD  R0, [NUM]
    ADD R0, 1
    ST  [NUM], R0
    CALL new_target
    JMP wait

; Put the target in a random place, but not on your dot
new_target:
    LD  R0, [RND]
    LD  R1, [DOT]
    CMP R0, R1
    JNE place
    ADD R0, 1
place:
    ST  [TARGET], R0    ; carry on into flip, which returns

; Flip the pixel at position R0. Changes R1, R2 and R3
flip:
    MOV R1, R0
    AND R1, 7
    ADD R1, MASKS
    LD  R3, [R1]        ; R3 = the pixel's bit within its byte
    SHR R1, R0
    SHR R1
    SHR R1
    OR  R1, SCREEN      ; row * 2 + column / 8 is the top 5 bits of the position
    LD  R2, [R1]
    XOR R2, R3
    ST  [R1], R2
    RET
