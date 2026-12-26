"""Tests for assembler.py. Run: python3 -m unittest test_assembler -v"""

import os
import sys
import unittest

from alu import from_bits
from assembler import AssemblyError, INSTRUCTIONS, assemble
from cpu import CPU, COUNT_TO_10, NUM
from test_registers import ISA_CHECK

PROGRAMS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "programs")

# Bits worked out by hand from the tables in the instruction set document.
BY_HAND = {
    "ADD R1, R2, R3": 0b01_0000_01_10_11_000_0,
    "SUB R1, R2, R3": 0b01_0001_01_10_11_000_0,
    "AND R1, R2, R3": 0b01_0010_01_10_11_000_0,
    "OR R1, R2, R3":  0b01_0011_01_10_11_000_0,
    "XOR R1, R2, R3": 0b01_0100_01_10_11_000_0,
    "ADD R1, R2":     0b01_0000_01_01_10_000_0,
    "ADD R3, 200":    0b10_0000_11_11001000,
    "SUB R3, 200":    0b10_0001_11_11001000,
    "AND R3, 200":    0b10_0010_11_11001000,
    "OR R3, 200":     0b10_0011_11_11001000,
    "XOR R3, 200":    0b10_0100_11_11001000,
    "NOT R2, R1":     0b01_0101_10_01_00_000_0,
    "MOV R2, R1":     0b01_0110_10_01_00_000_0,
    "SHL R2, R1":     0b01_0111_10_01_00_000_0,
    "SHR R2, R1":     0b01_1000_10_01_00_000_0,
    "ASR R2, R1":     0b01_1001_10_01_00_000_0,
    "SHL R2":         0b01_0111_10_10_00_000_0,
    "CMP R2, R3":     0b01_0001_00_10_11_000_1,
    "TST R2, R3":     0b01_0010_00_10_11_000_1,
    "LDI R2, 200":    0b11_0000_10_11001000,
    "CMP R2, 200":    0b11_0001_10_11001000,
    "TST R2, 200":    0b11_0010_10_11001000,
    "LD R2, [200]":   0b11_0100_10_11001000,
    "LD R2, [R3]":    0b11_0101_10_00_11_0000,
    "ST [200], R2":   0b11_0110_10_11001000,
    "ST [R3], R2":    0b11_0111_10_00_11_0000,
    "NOP":            0b11_1111_0000000000,
    "HLT":            0b00_0000_0000000000,
    "JMP 1000":       0b00_0001_1111101000,
    "CALL 1000":      0b00_0010_1111101000,
    "RET":            0b00_0011_0000000000,
    "JZ 1000":        0b00_1000_1111101000,
    "JEQ 1000":       0b00_1000_1111101000,
    "JNZ 1000":       0b00_1001_1111101000,
    "JNE 1000":       0b00_1001_1111101000,
    "JC 1000":        0b00_1010_1111101000,
    "JGE 1000":       0b00_1010_1111101000,
    "JNC 1000":       0b00_1011_1111101000,
    "JLT 1000":       0b00_1011_1111101000,
    "JN 1000":        0b00_1100_1111101000,
    "JNN 1000":       0b00_1101_1111101000,
    "JV 1000":        0b00_1110_1111101000,
    "JNV 1000":       0b00_1111_1111101000,
}


def read(*path):
    with open(os.path.join(*path), encoding="utf-8") as f:
        return f.read()


def shown_by(program):
    """Runs a program on the CPU. Returns every value sent to the number display."""
    shown = []

    def watch(cpu):
        if cpu.control.ram_write and from_bits(cpu.address) == NUM:
            shown.append(from_bits(cpu.store_value))

    cpu = CPU(program)
    cpu.run(max_instructions=500, each=watch)
    return shown, cpu.halted


class TestInstructions(unittest.TestCase):
    def test_every_instruction_against_bits_worked_out_by_hand(self):
        self.assertEqual({line.split()[0] for line in BY_HAND}, set(INSTRUCTIONS))
        for line, bits in BY_HAND.items():
            with self.subTest(line=line):
                self.assertEqual(f"{assemble(line)[0]:016b}", f"{bits:016b}")


class TestText(unittest.TestCase):
    def test_labels_before_and_after_their_use(self):
        self.assertEqual(assemble("a: JMP b\nNOP\nb:\nJMP a\nc: d: JMP d"),
                         assemble("JMP 2\nNOP\nJMP 0\nJMP 3"))

    def test_numbers_and_constants(self):
        for text in ("LDI R0, 26", "LDI R0, 0x1A", "ldi r0, 0b11010", "LDI R0,26 ; note",
                     "A = 0x18\nLDI R0, A + 2", "A = 30\nB = A - 5 + 1\nLDI R0, B",
                     "LDI R0, A\nA = 26"):
            with self.subTest(text=text):
                self.assertEqual(assemble(text), [0b11_0000_00_00011010])

    def test_empty_text(self):
        self.assertEqual(assemble("\n ; nothing here\n"), [])

    def test_full_program_memory(self):
        self.assertEqual(len(assemble("NOP\n" * 1024)), 1024)
        with self.assertRaisesRegex(AssemblyError, "line 1025: .*longer than 1024"):
            assemble("NOP\n" * 1025)

    def test_mistakes_name_the_line_and_the_problem(self):
        for line, message in {
            "ADDD R0, 1": "unknown instruction 'ADDD'",
            "ADD R4, 1": "unknown name 'R4'",
            "JMP nowhere": "unknown name 'nowhere'",
            "LDI R0, 256": "256 is out of range: LDI takes 0 to 255",
            "LDI R0, -1": "-1 is out of range",
            "LD R0, [256]": "256 is out of range",
            "JMP 1024": "1024 is out of range: JMP takes 0 to 1023",
            "LDI R0, R1": "write it as  LDI register, number",
            "ST R0, [5]": r"write it as  ST \[number\], register",
            "ADD R0": "write it as  ADD register, register, register  or",
            "RET 5": "write it as  RET$",
            "LDI R0,": "'' is not a number",
            "LDI R0, 5 5": "'5 5' is not a number",
            "LDI R0, 5 +": r"'5 \+' is not a number",
            "LDI R0, 1 + R1": "expected a number, not the register R1",
            "LD R0, [5": r"'\[5' is not a number",
            "r1 = 5": "can't be a name",
            "add:": "can't be a name",
            "here:": "'here' is already used",
            "X =": "'' is not a number",
        }.items():
            with self.subTest(line=line):
                with self.assertRaisesRegex(AssemblyError, "(?m)^line 3: .*" + message):
                    assemble(f"here:\n NOP\n {line}\n NOP")


class TestPrograms(unittest.TestCase):
    def test_fibonacci_runs_on_the_cpu(self):
        shown, halted = shown_by(assemble(read(PROGRAMS, "fibonacci.asm")))
        self.assertEqual(shown, [0, 1, 1, 2, 3, 5, 8, 13, 21, 34, 55, 89, 144, 233])
        self.assertEqual(halted, 1)

    def test_count_to_10_matches_the_hand_written_bits(self):
        self.assertEqual(assemble(read(PROGRAMS, "count_to_10.asm")), COUNT_TO_10)

    @unittest.skipUnless(os.path.isdir(ISA_CHECK), "needs the isa-check folder")
    def test_trial_snake_matches_the_other_assembler(self):
        """The plain-Python model has its own small assembler, written separately."""
        sys.path.insert(0, ISA_CHECK)
        self.addCleanup(sys.path.remove, ISA_CHECK)
        import isa_model
        text = read(ISA_CHECK, "snake_trial.asm")
        self.assertEqual(assemble(text), isa_model.assemble(text))


if __name__ == "__main__":
    unittest.main()
