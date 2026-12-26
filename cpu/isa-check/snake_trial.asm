; Trial Snake, written only to size the instruction set.
; A position is one byte: row in the high 4 bits, column in the low 4 bits.
KEY = 0xDC
RND = 0xDD
TICK = 0xDE
NUM = 0xDF
SCREEN = 0xE0
MASKS = 0x80        ; 8 bytes: 1,2,4,...,128 (one per column within a byte)
HEAD = 0x88         ; head position
HEADI = 0x89        ; where the head is in the ring at 0x00-0x7F
TAILI = 0x8A
DIR = 0x8B          ; 0 up, 1 right, 2 down, 3 left
FOOD = 0x8C
SCORE = 0x8D
LAST = 0x8E         ; TICK value at the last move

start:
 LDI R0, 1          ; build the mask table
 LDI R1, MASKS
masks:
 ST [R1], R0
 ADD R1, 1
 SHL R0
 JNZ masks
 LDI R1, SCREEN     ; clear the screen
 LDI R0, 0
clear:
 ST [R1], R0
 ADD R1, 1
 JNZ clear
 ST [KEY], R0
 ST [TAILI], R0
 ST [SCORE], R0
 ST [NUM], R0
 LDI R0, 1
 ST [DIR], R0
 LDI R0, 2
 ST [HEADI], R0
 LDI R0, 0x84       ; three segments: row 8, columns 4 to 6
 LDI R1, 0
body:
 ST [R1], R0
 ST [HEAD], R0
 CALL locate
 OR R2, R3
 ST [R1], R2
 LD R0, [HEAD]
 AND R0, 3          ; ring slot = column - 4
 ADD R0, 1
 MOV R1, R0
 LD R0, [HEAD]
 ADD R0, 1
 CMP R1, 3
 JNE body
 CALL newfood

loop:
 LD R0, [TICK]      ; wait for the timer
 LD R1, [LAST]
 CMP R0, R1
 JEQ loop
 ST [LAST], R0
 LD R0, [KEY]       ; steer, unless it is a U-turn
 TST R0, 4
 JZ move
 AND R0, 3
 LD R1, [DIR]
 XOR R1, 2
 CMP R0, R1
 JEQ move
 ST [DIR], R0
move:
 LD R0, [HEAD]
 LD R1, [DIR]
 CMP R1, 1
 JEQ right
 JLT up
 CMP R1, 2
 JEQ down
left:
 TST R0, 15
 JZ dead
 SUB R0, 1
 JMP moved
right:
 ADD R0, 1
 TST R0, 15
 JZ dead
 JMP moved
up:
 SUB R0, 16
 JNC dead
 JMP moved
down:
 ADD R0, 16
 JC dead
moved:
 ST [HEAD], R0
 LD R1, [FOOD]
 CMP R0, R1
 JEQ eat
 LD R1, [TAILI]     ; not food: erase the tail first
 LD R0, [R1]
 ADD R1, 1
 AND R1, 127
 ST [TAILI], R1
 CALL locate
 XOR R2, R3
 ST [R1], R2
 LD R0, [HEAD]      ; a lit pixel here is the body
 CALL locate
 JNZ dead
 CALL push
 JMP loop
eat:
 CALL locate
 CALL push
 LD R0, [SCORE]
 ADD R0, 1
 ST [SCORE], R0
 ST [NUM], R0
 CMP R0, 124        ; 127 segments: the ring is nearly full
 JEQ dead
 CALL newfood
 JMP loop
dead:
 HLT

; light the head pixel (R1, R2, R3 from locate) and add it to the ring
push:
 OR R2, R3
 ST [R1], R2
 LD R1, [HEADI]
 ADD R1, 1
 AND R1, 127
 ST [HEADI], R1
 LD R0, [HEAD]
 ST [R1], R0
 RET

; pick a random cell, step on to the next dark one, then light it.
; (Re-reading RND in a loop could repeat the same few cells for ever.)
newfood:
 LD R0, [RND]
seek:
 ST [FOOD], R0
 CALL locate
 JZ found
 LD R0, [FOOD]
 ADD R0, 1
 JMP seek
found:
 OR R2, R3
 ST [R1], R2
 RET

; R0 = position. Returns R1 = screen address, R2 = that byte, R3 = pixel mask.
; Zero flag is 1 if the pixel is dark.
locate:
 MOV R1, R0
 AND R1, 7
 ADD R1, MASKS
 LD R3, [R1]
 SHR R1, R0
 SHR R1
 SHR R1
 OR R1, SCREEN      ; row*2 + column/8 is the top 5 bits of the position
 LD R2, [R1]
 TST R2, R3
 RET
