# Python CPU

An 8-bit CPU simulated from the transistor up in Python. Gates are built from a
logic-level NPN transistor, memory from gates, and everything above is wired from
the layer below. The goal is to play Snake on it.

It needs Python 3 and nothing else.

## Run it

    cd cpu
    python3 cpu.py            # the CPU counts from 1 to 10 and halts
    python3 -m unittest       # all tests, about a minute

## What is here

| File | What it holds |
| --- | --- |
| `cpu/logic.py` | Transistor, gates, latches, flip-flop, clock |
| `cpu/alu.py` | 8-bit ALU: 10 operations, 4 flags |
| `cpu/registers.py` | Registers, flags, program counter, return stack |
| `cpu/memory.py` | 256 bytes of RAM, 1,024 instructions of program memory |
| `cpu/control.py` | Control unit |
| `cpu/cpu.py` | The whole CPU, wired together |
| `cpu/test_*.py` | Tests |
| `cpu/isa-check/` | Plain-Python model of the instruction set and a trial Snake, used by the tests |
| `docs/` | The first architecture brief (14 December 2026), written before the ALU and later parts |

## Still to build

Assembler, screen, keys, timer, random numbers, and Snake itself.
