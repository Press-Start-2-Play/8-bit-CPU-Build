# Python CPU

An 8-bit CPU simulated in Python from the transistor up. It runs fast enough to
play Snake.

![The start screen, and a game with a score of 6](docs/snake.png)

It starts with one class, a transistor that is either on or off. The gates are
made of transistors, the latches and adders are made of gates, and so on up to a
CPU that fetches and runs its own instructions. Running one instruction means
working out about 13,000 transistors, and on the cloud machine used to measure it
the CPU got through about 250 instructions a second. Snake is written in the
CPU's own assembly language and is 198 instructions long.

## Run it

You need Python 3.10 or newer. There is nothing to install with pip.

    git clone https://github.com/Press-Start-2-Play/8-bit-CPU-Build.git
    cd 8-bit-CPU-Build/cpu
    python3 screen.py

Any key starts the game and the arrow keys steer. The window uses tkinter, which
most copies of Python include. If yours doesn't, `screen.py` tells you how to get
it. Everything below works without a window:

    python3 cpu.py                                # counts from 1 to 10 and halts
    python3 cpu.py programs/fibonacci.asm         # runs a program from a file
    python3 assembler.py programs/fibonacci.asm   # shows the bits it turns into

`python3 screen.py programs/steer.asm` runs a second, simpler game.

## The CPU

| | |
| --- | --- |
| Registers | Four, 8 bits each |
| ALU | Add, subtract, AND, OR, XOR, NOT, pass-through and three shifts, with zero, carry, negative and overflow flags |
| RAM | 256 bytes, including the screen |
| Program memory | 1,024 instructions of 16 bits, separate from RAM |
| Return stack | Four calls deep |
| Devices | 16x16 screen, number display, keyboard, timer and random numbers, all at RAM addresses |
| Timing | One instruction per clock cycle |

[docs/instruction-set.md](docs/instruction-set.md) lists every instruction, the
memory map and the bit layouts.

## How it works

Each clock cycle has two halves. While the clock is 0, the wires settle:

1. The program counter picks an instruction from program memory.
2. The control unit turns its bits into 11 control lines.
3. Those lines choose what goes into the ALU and where the result should go.

When the clock rises to 1, the registers, flags, RAM, devices and program counter
all store their new values at once. `CPU._settle` in [`cpu/cpu.py`](cpu/cpu.py)
is the first half, and `CPU.update` drives both.

To read the code, go from the bottom up. Each file uses only the ones above it
in this list:

| File | What it holds |
| --- | --- |
| [`logic.py`](cpu/logic.py) | Transistor, gates, latches, flip-flop, clock |
| [`alu.py`](cpu/alu.py) | Adders, multiplexers and the ALU |
| [`registers.py`](cpu/registers.py) | Registers, flags, program counter, return stack |
| [`memory.py`](cpu/memory.py) | RAM and program memory |
| [`control.py`](cpu/control.py) | Control unit |
| [`devices.py`](cpu/devices.py) | Keyboard, random numbers and timer |
| [`cpu.py`](cpu/cpu.py) | Everything above, wired together |

Words are lists of bits with the least significant bit first, so `word[0]` is
bit 0. Python loops in these files lay out wires; the gates do the logic.

Two more files are ordinary Python tools and not part of the CPU:
[`assembler.py`](cpu/assembler.py) turns program text into bits, and
[`screen.py`](cpu/screen.py) is the window.

### Where it takes shortcuts

- Transistors are perfect switches. There are no voltages, and signals cross
  the CPU instantly, so the circuit would need changes before anyone could build
  it.
- Where two transistor outputs join on one wire, Python's `|` stands in for the
  joint.
- Memory simulates only the byte being used. Working out all 256 bytes every
  cycle would be far too slow. [`memory.py`](cpu/memory.py) explains why the
  answer is the same, and the tests compare it with the complete circuit.
- Python supplies the random seed and the real-time clock behind the timer.

## Write a program

Save this as `cpu/programs/countdown.asm`:

    NUM = 0xDF              ; the number display

        LDI R0, 5
    again:
        ST  [NUM], R0
        SUB R0, 1
        JNZ again           ; until R0 reaches 0
        HLT

Then, from the `cpu` folder:

    python3 cpu.py programs/countdown.asm

It prints 5, 4, 3, 2, 1. If you make a mistake, the assembler names the line and
says what it expected. [`cpu/programs/`](cpu/programs) has four programs to read,
from counting to 10 up to Snake.

## Tests

    cd cpu
    python3 -m unittest             # everything, about two minutes
    python3 -m unittest test_cpu    # one file

The adder and subtractor are tested on every pair of 8-bit inputs. The whole CPU
runs 3,000 random instructions next to a separate model of the instruction set
written in plain Python, and the tests compare registers, flags and RAM after
each one. That model is in [`cpu/isa-check/`](cpu/isa-check), along with an early
trial version of Snake that the tests also run.

To add or change an instruction, start with `control.py`, then update
`assembler.py`, `isa-check/isa_model.py` and the expected results in
`test_cpu.py` and `test_assembler.py`.

## Background

[The architecture brief](docs/architecture-brief-2026-12-14.pdf) from 14 December
2026 explains the choice of transistor and how the latches settle. It was written
before the ALU, so its list of what is built is out of date.

## License

[MIT](LICENSE)
