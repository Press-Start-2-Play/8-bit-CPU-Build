# Instruction set

This is what you need to write a program for the CPU, or to read the bits the
assembler produces. For the assembler's own rules (labels, constants, number
formats), see the top of [`cpu/assembler.py`](../cpu/assembler.py).

## What a program can use

- Four 8-bit registers, `R0` to `R3`. All four work the same way.
- Four flags: Z (zero), C (carry), N (negative) and V (signed overflow).
- 256 bytes of RAM. The top 36 addresses are the screen and devices.
- 1,024 instructions of program memory, which a program can't read or change.
- A return stack four calls deep. A fifth nested `CALL` overwrites the oldest
  return address, and nothing warns you.

Registers, flags and RAM all start at 0. Every instruction takes one clock cycle.

## Instructions

`rd`, `ra` and `rb` are registers, `n` is a number from 0 to 255, and `label` is
an address from 0 to 1023.

### Arithmetic and logic

All of these set the flags.

| Write | Does |
| --- | --- |
| `ADD rd, ra, rb` | rd = ra + rb |
| `SUB rd, ra, rb` | rd = ra - rb |
| `AND rd, ra, rb` | rd = ra AND rb |
| `OR rd, ra, rb` | rd = ra OR rb |
| `XOR rd, ra, rb` | rd = ra XOR rb |
| `NOT rd, ra` | rd = ra with every bit flipped |
| `MOV rd, ra` | rd = ra |
| `SHL rd, ra` | rd = ra shifted left: times 2 |
| `SHR rd, ra` | rd = ra shifted right with a 0 on top: unsigned divide by 2 |
| `ASR rd, ra` | rd = ra shifted right with the sign bit kept: signed divide by 2, rounding down |
| `CMP ra, rb` | sets the flags for ra - rb and throws the result away |
| `TST ra, rb` | sets the flags for ra AND rb and throws the result away |

`ADD`, `SUB`, `AND`, `OR` and `XOR` also take a number, as in `ADD rd, n`, which
means rd = rd + n. So do `CMP ra, n` and `TST ra, n`. When rd is also the first
input you can leave one out: `ADD R0, R1` means `ADD R0, R0, R1`, and `SHL R0`
means `SHL R0, R0`.

### Loading and storing

None of these change the flags.

| Write | Does |
| --- | --- |
| `LDI rd, n` | rd = n |
| `LD rd, [n]` | rd = the byte at address n |
| `LD rd, [rb]` | rd = the byte at the address in rb |
| `ST [n], rd` | the byte at address n = rd |
| `ST [rb], rd` | the byte at the address in rb = rd |

### Jumps and the rest

None of these change the flags either.

| Write | Does |
| --- | --- |
| `JMP label` | always jumps |
| `JZ label`, `JNZ label` | jumps if Z is 1, or if it is 0 |
| `JC label`, `JNC label` | jumps if C is 1, or if it is 0 |
| `JN label`, `JNN label` | jumps if N is 1, or if it is 0 |
| `JV label`, `JNV label` | jumps if V is 1, or if it is 0 |
| `CALL label` | saves the address of the next instruction, then jumps |
| `RET` | goes back to the last saved address |
| `NOP` | does nothing |
| `HLT` | stops the CPU |

After a `CMP` there are four easier names: `JEQ` (same as `JZ`), `JNE` (`JNZ`),
`JGE` (`JC`) and `JLT` (`JNC`). `JGE` and `JLT` compare unsigned numbers.

## Flags

| Flag | Is 1 when |
| --- | --- |
| Z | the result is 0 |
| C | an `ADD` went past 255, a `SUB` or `CMP` did not need to borrow, or a shift pushed out a 1 |
| N | bit 7 of the result is 1 |
| V | an `ADD`, `SUB` or `CMP` overflowed as signed arithmetic |

C after a subtraction works as it does on ARM and the 6502: 1 means the first
number was at least as big as the second. For the logic instructions and `MOV`,
C and V are 0.

## Memory map

| Address | Name | What is there |
| --- | --- | --- |
| `0x00` to `0xDB` | | Free for programs |
| `0xDC` | `KEY` | The last key pressed: 4 up, 5 right, 6 down, 7 left, 8 any other key. 0 means none yet, and a program can store 0 to clear it |
| `0xDD` | `RND` | A pseudo-random number from 1 to 255, new every clock cycle. Read only |
| `0xDE` | `TICK` | Goes up by 1 ten times a second and wraps after 255. Read only |
| `0xDF` | `NUM` | The number display |
| `0xE0` to `0xFF` | `SCREEN` | 16x16 pixels, two bytes per row from the top. Bit 0 of each byte is its leftmost pixel |

The assembler doesn't know these names. Programs define the ones they use, as in
`NUM = 0xDF`.

## Encoding

Every instruction is 16 bits. Bits 15-14 pick one of four kinds, and bits 13-10
are the operation within that kind.

| Kind | 15-14 | 13-10 | 9-8 | 7-6 | 5-4 | 3-1 | 0 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| ALU, registers | `01` | op | rd | ra | rb | unused | 1 for `CMP` and `TST` |

The other three kinds use the low bits as one field:

| Kind | 15-14 | 13-10 | 9-0 |
| --- | --- | --- | --- |
| Flow | `00` | op | jump target |
| ALU, number | `10` | op | rd in 9-8, n in 7-0 |
| Data | `11` | op | rd in 9-8, then n in 7-0 or a pointer register in 5-4 |

| Kind | Operations |
| --- | --- |
| ALU, both kinds | `0000` ADD, `0001` SUB, `0010` AND, `0011` OR, `0100` XOR, `0101` NOT, `0110` MOV, `0111` SHL, `1000` SHR, `1001` ASR |
| Flow | `0000` HLT, `0001` JMP, `0010` CALL, `0011` RET, `1000` JZ, `1001` JNZ, `1010` JC, `1011` JNC, `1100` JN, `1101` JNN, `1110` JV, `1111` JNV |
| Data | `0000` LDI, `0001` CMP with n, `0010` TST with n, `0100` LD `[n]`, `0101` LD `[rb]`, `0110` ST `[n]`, `0111` ST `[rb]`, `1111` NOP |

`CMP` and `TST` on two registers are `SUB` and `AND` with bit 0 set, so the
result isn't stored. An all-zero word is `HLT`, so a program that runs off its
end stops.
