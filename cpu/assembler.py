"""Assembler: turns a program written as text into the 16-bit numbers the CPU runs.

It is a tool, like a compiler, and not part of the CPU. So unlike the other
files it is ordinary Python, with no gates.

How to write a program, one instruction per line:

  ; anything after a semicolon is a comment
  NUM = 0xDF            a named constant
  again:                a label: a name for the address of the next instruction
    ADD R0, 1           an instruction
    ST [NUM], R0        square brackets mean "the RAM byte at this address"
    JNE again           jumps and calls go to a label

  - Numbers can be decimal (10), hexadecimal (0x0A) or binary (0b1010), and
    can be added and subtracted: LDI R1, SCREEN + 2
  - A label can share a line with an instruction.
  - Instructions and registers work in either case. Names must match exactly.
  - If the destination is also the first input, it can be left out:
    ADD R0, R1 means ADD R0, R0, R1, and SHL R0 means SHL R0, R0.

It reads the text twice. The first pass counts the instructions, which gives
every label its address. The second pass turns each instruction into bits.
Two passes are needed because a jump can go to a label further down.

To see the bits of a program:  python3 assembler.py programs/fibonacci.asm
To run it on the CPU:          python3 cpu.py programs/fibonacci.asm
"""

import re
import sys

PROGRAM_SIZE = 1024
FLOW, ALU_REGISTERS, ALU_NUMBER, DATA = range(4)       # bits 15-14


class AssemblyError(Exception):
    """A mistake in the program text. The message says which line."""


# ---------- Bit layouts ----------

def word(kind, op, rd=0, low=0):
    """Bits 15-14 kind, 13-10 op, 9-8 rd, 7-0 whatever the kind needs."""
    return kind << 14 | op << 10 | rd << 8 | low


def registers(op, rd, ra, rb=0, keep=0):
    return word(ALU_REGISTERS, op, rd, ra << 6 | rb << 4 | keep)


# ---------- Instructions ----------

# Each function below returns the ways to write one instruction. A way is a
# string with one letter per operand:
#   R  a register       N  a number (for jumps, the address to go to)
#   P  [register]       A  [number]
# and maps to a function from the operands' values to the 16-bit word.

def two_inputs(op):
    return {"RRR": lambda d, a, b: registers(op, d, a, b),
            "RR": lambda d, b: registers(op, d, d, b),
            "RN": lambda d, n: word(ALU_NUMBER, op, d, n)}


def one_input(op):
    return {"RR": lambda d, a: registers(op, d, a),
            "R": lambda d: registers(op, d, d)}


def flags_only(op):
    return {"RR": lambda a, b: registers(op, 0, a, b, keep=1),
            "RN": lambda d, n: word(DATA, op, d, n)}


def no_operands(kind, op):
    return {"": lambda: word(kind, op)}


def jump(op):
    return {"N": lambda target: word(FLOW, op) | target}


INSTRUCTIONS = {
    "ADD": two_inputs(0), "SUB": two_inputs(1), "AND": two_inputs(2),
    "OR": two_inputs(3), "XOR": two_inputs(4),
    "NOT": one_input(5), "SHL": one_input(7), "SHR": one_input(8), "ASR": one_input(9),
    "MOV": {"RR": lambda d, a: registers(6, d, a)},
    "CMP": flags_only(1), "TST": flags_only(2),
    "LDI": {"RN": lambda d, n: word(DATA, 0, d, n)},
    "LD": {"RA": lambda d, n: word(DATA, 4, d, n),
           "RP": lambda d, p: word(DATA, 5, d, p << 4)},
    "ST": {"AR": lambda n, d: word(DATA, 6, d, n),
           "PR": lambda p, d: word(DATA, 7, d, p << 4)},
    "NOP": no_operands(DATA, 15),
    "HLT": no_operands(FLOW, 0), "RET": no_operands(FLOW, 3),
}
JUMPS = {
    "JMP": 1, "CALL": 2,
    "JZ": 8, "JNZ": 9, "JC": 10, "JNC": 11, "JN": 12, "JNN": 13, "JV": 14, "JNV": 15,
    "JEQ": 8, "JNE": 9, "JGE": 10, "JLT": 11,          # the same jumps, named for use after CMP
}
INSTRUCTIONS.update({name: jump(op) for name, op in JUMPS.items()})

REGISTERS = {"R0": 0, "R1": 1, "R2": 2, "R3": 3}
OPERAND_NAMES = {"R": "register", "N": "number", "P": "[register]", "A": "[number]"}


# ---------- Reading the text ----------

NAME = r"[A-Za-z_]\w*"


def check_new_name(name, names):
    if name.upper() in REGISTERS or name.upper() in INSTRUCTIONS:
        raise AssemblyError(f"'{name}' is a register or instruction, so it can't be a name")
    if name in names:
        raise AssemblyError(f"the name '{name}' is already used")


def value_of(text, names):
    """The value of numbers and names joined by + and -."""
    total, sign = 0, 1
    for i, part in enumerate(re.split(r"([+-])", text)):
        part = part.strip()
        if i % 2:
            sign = 1 if part == "+" else -1
        elif re.fullmatch(NAME, part):
            if part.upper() in REGISTERS:
                raise AssemblyError(f"expected a number, not the register {part}")
            if part not in names:
                raise AssemblyError(f"unknown name '{part}'")
            total += sign * names[part]
        elif part or i or text.strip() in ("", "+", "-"):   # a leading sign is fine
            try:
                total += sign * int(part, 0)
            except ValueError:
                raise AssemblyError(f"'{text.strip()}' is not a number") from None
    return total


def read_operand(text, names):
    """Returns the operand's letter (see INSTRUCTIONS) and its value."""
    in_brackets = re.fullmatch(r"\[(.*)\]", text)
    inside = in_brackets[1].strip() if in_brackets else text
    if inside.upper() in REGISTERS:
        return "P" if in_brackets else "R", REGISTERS[inside.upper()]
    return "A" if in_brackets else "N", value_of(inside, names)


def encode(line, names):
    """Turns one instruction into its 16-bit number."""
    name, *rest = line.split(None, 1)
    name = name.upper()
    if name not in INSTRUCTIONS:
        raise AssemblyError(f"unknown instruction '{name}'")
    operands = [read_operand(text.strip(), names) for text in rest[0].split(",")] if rest else []

    ways = INSTRUCTIONS[name]
    way = "".join(letter for letter, _ in operands)
    if way not in ways:
        wanted = "  or  ".join(
            f"{name} {', '.join(OPERAND_NAMES[letter] for letter in w)}".strip() for w in ways)
        raise AssemblyError(f"write it as  {wanted}")

    biggest = PROGRAM_SIZE - 1 if name in JUMPS else 255
    for letter, value in operands:
        if letter in "NA" and not 0 <= value <= biggest:
            raise AssemblyError(f"{value} is out of range: {name} takes 0 to {biggest}")
    return ways[way](*[value for _, value in operands])


def assemble_lines(text):
    """Returns a list of (16-bit number, instruction text), one per address."""
    names, instructions = {}, []
    number = raw = None
    try:
        # Pass 1: give every constant its value and every label its address.
        for number, raw in enumerate(text.splitlines(), 1):
            line = raw.split(";")[0].strip()
            while label := re.match(rf"({NAME})\s*:", line):
                check_new_name(label[1], names)
                names[label[1]] = len(instructions)
                line = line[label.end():].strip()
            if constant := re.fullmatch(rf"({NAME})\s*=(.*)", line):
                check_new_name(constant[1], names)
                names[constant[1]] = value_of(constant[2], names)
            elif line:
                if len(instructions) == PROGRAM_SIZE:
                    raise AssemblyError(f"the program is longer than {PROGRAM_SIZE} instructions")
                instructions.append((number, raw, line))

        # Pass 2: every name is known now, so turn the instructions into bits.
        result = []
        for number, raw, line in instructions:
            result.append((encode(line, names), line))
        return result
    except AssemblyError as error:
        raise AssemblyError(f"line {number}: {error}\n    {raw.strip()}") from None


def assemble(text):
    """Turns program text into the list of 16-bit numbers that CPU takes."""
    return [number for number, _ in assemble_lines(text)]


def read_program(path):
    """Reads a program file. Stops Python with a short message if it can't."""
    try:
        with open(path, encoding="utf-8-sig") as f:
            return assemble_lines(f.read())
    except (OSError, UnicodeDecodeError) as error:
        sys.exit(f"Can't read {path}: {error}")
    except AssemblyError as error:
        sys.exit(f"{path}, {error}")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("Usage: python3 assembler.py programs/fibonacci.asm")
    program = read_program(sys.argv[1])
    for address, (number, line) in enumerate(program):
        bits = f"{number:016b}"
        print(f"{address:4}  {bits[:2]} {bits[2:6]} {bits[6:8]} {bits[8:]}  {line}")
    print(f"{len(program)} of {PROGRAM_SIZE} instructions")
