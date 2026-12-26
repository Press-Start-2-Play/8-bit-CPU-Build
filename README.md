# Python CPU

An 8-bit CPU simulated from the transistor up in Python. Gates are built from a
logic-level NPN transistor, memory from gates, and everything above is wired from
the layer below. It plays Snake.

It needs Python 3 and nothing else. The screen window uses tkinter, which most
copies of Python include; if yours doesn't, `screen.py` says how to get it.

## Run it

    cd cpu
    python3 screen.py         # plays Snake: any key starts, the arrow keys steer
    python3 cpu.py            # the CPU counts from 1 to 10 and halts
    python3 cpu.py programs/fibonacci.asm         # runs a program written as text
    python3 screen.py programs/steer.asm          # another program: steer a single dot and catch the other
    python3 assembler.py programs/fibonacci.asm   # shows the bits it turns into
    python3 -m unittest       # all tests, about two minutes

## What is here

| File | What it holds |
| --- | --- |
| `cpu/logic.py` | Transistor, gates, latches, flip-flop, clock |
| `cpu/alu.py` | 8-bit ALU: 10 operations, 4 flags |
| `cpu/registers.py` | Registers, flags, program counter, return stack |
| `cpu/memory.py` | 256 bytes of RAM, 1,024 instructions of program memory |
| `cpu/control.py` | Control unit |
| `cpu/devices.py` | Keys, random numbers and the timer |
| `cpu/cpu.py` | The whole CPU, wired together |
| `cpu/screen.py` | The window: 16x16 screen, number display and keyboard |
| `cpu/assembler.py` | Assembler: turns program text into 16-bit instructions. How to write a program is explained at the top |
| `cpu/programs/` | Programs to run: Snake, steering a dot, Fibonacci and counting to 10 |
| `cpu/test_*.py` | Tests |
| `cpu/isa-check/` | Plain-Python model of the instruction set and a trial Snake, used by the tests |
| `docs/` | The first architecture brief (14 December 2026), written before the ALU and later parts |
