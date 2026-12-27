; Snake. Steer with the arrow keys, eat the dots and grow by one each time.
; Hitting a wall or yourself ends the game: the place where you crashed blinks,
; and any key starts again. The number display shows the score.
; Run it with: python3 screen.py programs/snake.asm
;
; A position is one byte: row in the high 4 bits, column in the low 4 bits.
;
; The snake's positions are kept from tail to head in a ring: RAM 0x08 to 0x7F,
; where the place after 0x7F is 0x08. A move writes the new head at one end and
; forgets the tail at the other, so nothing has to be shifted along.
;
; A move takes about 56 instructions, and at 5 moves a second that is nearly all
; the CPU has time for. So the main loop repeats a few lines instead of calling
; subroutines.

KEY    = 0xDC
RND    = 0xDD
TICK   = 0xDE
NUM    = 0xDF
SCREEN = 0xE0

MASKS  = 0x00           ; 8 bytes: 1, 2, 4 ... 128, one per column in a byte. At 0,
                        ; so that column AND 7 is already the address
RING   = 0x08
HEAD   = 0x88           ; where the head is on the screen
HEADI  = 0x89           ; where the head is in the ring
TAILI  = 0x8A           ; where the tail is in the ring
DIR    = 0x8B           ; the way it is going, as in KEY: 4 up, 5 right, 6 down, 7 left
BLINKS = 0x8B           ; after a crash: blinks to go before a key counts
FOOD   = 0x8C           ; where the food is on the screen
SCORE  = 0x8D
LAST   = 0x8E           ; TICK at the last move or blink

PACE   = 2              ; ticks per move: 2 is 5 moves a second
FULL   = 117            ; the score at which the ring has no more room


; ---------- Start screen ----------

    LDI R0, 1           ; build the mask table
    LDI R1, MASKS
masks:
    ST  [R1], R0
    ADD R1, 1
    SHL R0
    JNZ masks

    LDI R0, 0x7C        ; ..#####.........
    ST  [SCREEN + 2], R0
    LDI R0, 0x44        ; ..#...#.........
    ST  [SCREEN + 4], R0
    ST  [SCREEN + 6], R0
    LDI R1, 0x5C        ; ..#...#...###.#.
    ST  [SCREEN + 7], R1
    ST  [SCREEN + 8], R0
    LDI R1, 0x04        ; ..#...#...#.....
    ST  [SCREEN + 9], R1
    LDI R0, 0xC7        ; ###...#####.....
    ST  [SCREEN + 10], R0
    LDI R0, 0x07
    ST  [SCREEN + 11], R0

    LDI R0, 0x17        ; ###.#...###.#.#.
    ST  [SCREEN + 18], R0
    LDI R1, 0x57
    ST  [SCREEN + 19], R1
    ST  [SCREEN + 22], R0
    LDI R0, 0x15        ; #.#.#...#.#.#.#.
    ST  [SCREEN + 20], R0
    LDI R0, 0x55
    ST  [SCREEN + 21], R0
    LDI R0, 0x77        ; ###.#...###.###.
    ST  [SCREEN + 23], R0
    LDI R0, 0x11        ; #...#...#.#..#..
    ST  [SCREEN + 24], R0
    LDI R0, 0x25
    ST  [SCREEN + 25], R0
    ST  [SCREEN + 27], R0
    LDI R0, 0x71        ; #...###.#.#..#..
    ST  [SCREEN + 26], R0

press_a_key:
    LD  R0, [KEY]
    TST R0, 15
    JZ  press_a_key


; ---------- New game ----------
; KEY is left alone, so an arrow that starts the game also steers the snake.

new_game:
    LDI R0, 0
    ST  [NUM], R0
    ST  [SCORE], R0
    LDI R1, SCREEN
clear:
    ST  [R1], R0
    ADD R1, 1
    JNZ clear           ; the screen ends at 0xFF, so R1 wraps to 0

    LDI R0, 0x84        ; three segments: row 8, columns 4 to 6
    ST  [RING], R0
    ADD R0, 1
    ST  [RING + 1], R0
    ADD R0, 1
    ST  [RING + 2], R0
    ST  [HEAD], R0
    LDI R0, RING
    ST  [TAILI], R0
    LDI R0, RING + 2
    ST  [HEADI], R0
    LDI R0, 0b01110000
    ST  [SCREEN + 16], R0
    LDI R0, 5
    ST  [DIR], R0
    CALL new_food


; ---------- One move ----------

wait:
    LD  R0, [TICK]
    LD  R1, [LAST]
    SUB R1, R0, R1      ; ticks since the last move. Right even after a wrap
    CMP R1, PACE
    JLT wait
    ST  [LAST], R0

    LD  R0, [KEY]       ; steer, unless it is a U-turn or not an arrow
    LD  R1, [DIR]
    CMP R0, R1
    JEQ move            ; no change, as in most moves
    TST R0, 4
    JZ  move
    XOR R0, 2
    CMP R0, R1
    JEQ move
    XOR R0, 2
    ST  [DIR], R0
    MOV R1, R0

move:                   ; R0 = the new head, or crash into a wall. R1 = DIR
    LD  R0, [HEAD]
    CMP R1, 5
    JLT up
    JEQ right
    CMP R1, 6
    JEQ down
left:
    TST R0, 15
    JZ  crash
    SUB R0, 1
    JMP moved
right:
    ADD R0, 1
    TST R0, 15
    JZ  crash
    JMP moved
up:
    SUB R0, 16
    JNC crash
    JMP moved
down:
    ADD R0, 16
    JC  crash

moved:
    ST  [HEAD], R0
    LD  R1, [FOOD]
    CMP R0, R1
    JEQ eat

    LD  R1, [TAILI]     ; not food: take the tail away, so the length stays the same
    LD  R0, [R1]
    ADD R1, 1
    JNN tail_ready
    LDI R1, RING        ; past 0x7F: back to the start of the ring
tail_ready:
    ST  [TAILI], R1
    MOV R1, R0          ; the same as CALL flip
    AND R1, 7
    LD  R3, [R1]
    SHR R1, R0
    SHR R1
    SHR R1
    OR  R1, SCREEN
    LD  R2, [R1]
    XOR R2, R3
    ST  [R1], R2

    LD  R0, [HEAD]
    MOV R1, R0          ; the same as CALL locate
    AND R1, 7
    LD  R3, [R1]
    SHR R1, R0
    SHR R1
    SHR R1
    OR  R1, SCREEN
    LD  R2, [R1]
    TST R2, R3
    JNZ crash           ; that pixel is already dark: it is the snake itself
    XOR R2, R3
    ST  [R1], R2

    LD  R1, [HEADI]     ; add the head to the ring
    ADD R1, 1
    JNN head_ready
    LDI R1, RING
head_ready:
    ST  [HEADI], R1
    ST  [R1], R0
    JMP wait

eat:                    ; the tail stays, so the snake is one longer. The food's
    LD  R1, [HEADI]     ; pixel is already dark and becomes the head
    ADD R1, 1
    JNN eat_ready
    LDI R1, RING
eat_ready:
    ST  [HEADI], R1
    ST  [R1], R0
    LD  R0, [SCORE]
    ADD R0, 1
    ST  [SCORE], R0
    ST  [NUM], R0
    CMP R0, FULL
    JEQ crash           ; as long as it can get: the game ends here too
    CALL new_food
    JMP wait


; ---------- Game over ----------
; Blinks the head. For the first 8 blinks, just over a second, keys are thrown
; away, so that steering at the last moment doesn't start a new game.

crash:
    LDI R0, 8
    ST  [BLINKS], R0
blink:
    LD  R0, [HEAD]
    CALL flip
blink_wait:
    LD  R0, [TICK]
    LD  R1, [LAST]
    SUB R1, R0, R1
    CMP R1, 2
    JLT blink_wait
    ST  [LAST], R0
    LD  R0, [BLINKS]
    TST R0, 15
    JZ  look_for_key
    SUB R0, 1
    ST  [BLINKS], R0
    LDI R0, 0
    ST  [KEY], R0
    JMP blink
look_for_key:
    LD  R0, [KEY]
    TST R0, 15
    JZ  blink
    JMP new_game


; ---------- Subroutines ----------

; Put food in a random place. If the snake is there, step on to the next free one
new_food:
    LD  R0, [RND]
seek:
    ST  [FOOD], R0
    CALL locate
    JZ  flip            ; free: light it. flip returns
    LD  R0, [FOOD]
    ADD R0, 1
    JMP seek

; Flip the pixel at position R0. Changes R1, R2 and R3
flip:
    CALL locate
    XOR R2, R3
    ST  [R1], R2
    RET

; Find the pixel at position R0: R1 = its screen address, R2 = the byte there,
; R3 = its bit within that byte. The zero flag is 1 if the pixel is off
locate:
    MOV R1, R0
    AND R1, 7
    LD  R3, [R1]
    SHR R1, R0
    SHR R1
    SHR R1
    OR  R1, SCREEN      ; row * 2 + column / 8 is the top 5 bits of the position
    LD  R2, [R1]
    TST R2, R3
    RET
