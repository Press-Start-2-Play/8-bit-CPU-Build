"""Tests for alu.py, bottom-up. Run: python3 -m unittest test_alu -v"""

import random
import unittest
from itertools import product

from alu import (
    half_adder, full_adder, ripple_adder, add_sub,
    mux2, mux2_bus, mux16_bus,
    shift_left, shift_right_logical, shift_right_arithmetic,
    ALU, OPCODES, to_bits, from_bits,
)

MASK = 0xFF


def signed(n):
    n &= MASK
    return n - 256 if n & 0x80 else n


class TestAdders(unittest.TestCase):
    def test_half_adder_truth_table(self):
        for a, b in product([0, 1], repeat=2):
            self.assertEqual(half_adder(a, b), ((a + b) & 1, (a + b) >> 1))

    def test_full_adder_truth_table(self):
        for a, b, c in product([0, 1], repeat=3):
            self.assertEqual(full_adder(a, b, c), ((a + b + c) & 1, (a + b + c) >> 1))

    def test_ripple_adder_exhaustive(self):
        for a in range(256):
            for b in range(256):
                s, c, v = ripple_adder(to_bits(a), to_bits(b))
                self.assertEqual(from_bits(s), (a + b) & MASK)
                self.assertEqual(c, (a + b) >> 8)
                true_sum = signed(a) + signed(b)
                self.assertEqual(v, int(not -128 <= true_sum <= 127), (a, b))

    def test_subtract_exhaustive(self):
        for a in range(256):
            for b in range(256):
                s, c, v = add_sub(to_bits(a), to_bits(b), 1)
                self.assertEqual(from_bits(s), (a - b) & MASK)
                self.assertEqual(c, int(a >= b))          # carry = NOT borrow
                true_diff = signed(a) - signed(b)
                self.assertEqual(v, int(not -128 <= true_diff <= 127), (a, b))


class TestMuxes(unittest.TestCase):
    def test_mux2_truth_table(self):
        for sel, a, b in product([0, 1], repeat=3):
            self.assertEqual(mux2(sel, a, b), b if sel else a)

    def test_mux2_bus(self):
        a, b = to_bits(0b10110001), to_bits(0b01001110)
        self.assertEqual(mux2_bus(0, a, b), a)
        self.assertEqual(mux2_bus(1, a, b), b)

    def test_mux16_selects_every_input(self):
        inputs = [to_bits(i * 17) for i in range(16)]   # 16 distinct words
        for sel in range(16):
            self.assertEqual(mux16_bus(to_bits(sel, 4), inputs), inputs[sel])


class TestShifters(unittest.TestCase):
    def test_all_bytes(self):
        for a in range(256):
            bits = to_bits(a)
            r, out = shift_left(bits)
            self.assertEqual((from_bits(r), out), ((a << 1) & MASK, a >> 7))
            r, out = shift_right_logical(bits)
            self.assertEqual((from_bits(r), out), (a >> 1, a & 1))
            r, out = shift_right_arithmetic(bits)
            self.assertEqual((from_bits(r, signed=True), out), (signed(a) >> 1, a & 1))


def reference(op, a, b):
    """What each opcode should do, in plain Python. Returns (result, carry, overflow)."""
    if op == "ADD":
        return (a + b) & MASK, (a + b) >> 8, int(not -128 <= signed(a) + signed(b) <= 127)
    if op == "SUB":
        return (a - b) & MASK, int(a >= b), int(not -128 <= signed(a) - signed(b) <= 127)
    if op == "AND":
        return a & b, 0, 0
    if op == "OR":
        return a | b, 0, 0
    if op == "XOR":
        return a ^ b, 0, 0
    if op == "NOT":
        return ~a & MASK, 0, 0
    if op == "PASS":
        return a, 0, 0
    if op == "SHL":
        return (a << 1) & MASK, a >> 7, 0
    if op == "SHR":
        return a >> 1, a & 1, 0
    if op == "ASR":
        return (signed(a) >> 1) & MASK, a & 1, 0
    raise ValueError(op)


class TestALU(unittest.TestCase):
    EDGES = [0, 1, 2, 0x7F, 0x80, 0x81, 0xFE, 0xFF, 0x55, 0xAA]

    def check(self, op, a, b):
        result, flags = ALU(to_bits(a), to_bits(b), OPCODES[op])
        r, c, v = reference(op, a, b)
        got = from_bits(result)
        self.assertEqual(got, r, f"{op} {a} {b}")
        self.assertEqual(flags.carry, c, f"{op} {a} {b} carry")
        self.assertEqual(flags.overflow, v, f"{op} {a} {b} overflow")
        self.assertEqual(flags.zero, int(r == 0), f"{op} {a} {b} zero")
        self.assertEqual(flags.negative, r >> 7, f"{op} {a} {b} negative")

    def test_opcodes_are_distinct_4_bit_patterns(self):
        patterns = [tuple(p) for p in OPCODES.values()]
        self.assertEqual(len(set(patterns)), len(patterns))
        self.assertTrue(all(len(p) == 4 for p in patterns))

    def test_edge_cases_every_op(self):
        for op in OPCODES:
            for a, b in product(self.EDGES, repeat=2):
                self.check(op, a, b)

    def test_random_every_op(self):
        rng = random.Random(1234)
        for op in OPCODES:
            for _ in range(300):
                self.check(op, rng.randrange(256), rng.randrange(256))

    def test_single_operand_ops_exhaustive(self):
        for op in ["NOT", "PASS", "SHL", "SHR", "ASR"]:
            for a in range(256):
                self.check(op, a, 0)

    def test_multiply_and_divide_by_two(self):
        for a in range(128):                       # no overflow out of 8 bits
            r, _ = ALU(to_bits(a), to_bits(0), OPCODES["SHL"])
            self.assertEqual(from_bits(r), a * 2)
        for a in range(256):
            r, _ = ALU(to_bits(a), to_bits(0), OPCODES["SHR"])
            self.assertEqual(from_bits(r), a // 2)
        for a in range(-128, 128):
            r, _ = ALU(to_bits(a), to_bits(0), OPCODES["ASR"])
            self.assertEqual(from_bits(r, signed=True), a // 2)

    def test_unused_opcodes_give_zero(self):
        for code in range(10, 16):
            result, flags = ALU(to_bits(0xFF), to_bits(0xFF), to_bits(code, 4))
            self.assertEqual(from_bits(result), 0)
            self.assertEqual(flags, (1, 0, 0, 0))


if __name__ == "__main__":
    unittest.main()
