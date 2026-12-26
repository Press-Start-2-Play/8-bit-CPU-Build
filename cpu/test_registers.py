"""Tests for registers.py, bottom-up. Run: python3 -m unittest test_registers -v"""

import os
import random
import sys
import unittest
from itertools import product

from logic import Clock
from alu import ALU, Flags, to_bits, from_bits
from registers import (
    PC_WIDTH, Register, RegisterFile, FlagsRegister, ProgramCounter, ReturnStack,
    decoder2to4, mux4_bus, increment,
)

ISA_CHECK = os.path.join(os.path.dirname(os.path.abspath(__file__)), "isa-check")


def cycle(part, *inputs):
    """One full clock cycle: clk low, then high."""
    part.update(*inputs, 0)
    part.update(*inputs, 1)


class TestCombinational(unittest.TestCase):
    def test_decoder_truth_table(self):
        for sel, enable in product(range(4), [0, 1]):
            expected = [int(enable and i == sel) for i in range(4)]
            self.assertEqual(decoder2to4(to_bits(sel, 2), enable), expected)

    def test_mux4_selects_every_input(self):
        inputs = [to_bits(v) for v in (0x1B, 0xE4, 0x55, 0xF0)]
        for sel in range(4):
            self.assertEqual(mux4_bus(to_bits(sel, 2), inputs), inputs[sel])

    def test_increment_every_address(self):
        for n in range(1024):
            self.assertEqual(from_bits(increment(to_bits(n, PC_WIDTH))), (n + 1) % 1024)


class TestRegister(unittest.TestCase):
    def test_starts_at_zero(self):
        self.assertEqual(Register().q, [0] * 8)

    def test_stores_every_byte_and_holds_it(self):
        r = Register()
        for n in range(256):
            cycle(r, to_bits(n), 1)
            self.assertEqual(from_bits(r.q), n)
            cycle(r, to_bits(~n), 0)                 # load off: input ignored
            self.assertEqual(from_bits(r.q), n)

    def test_changes_only_on_rising_edge(self):
        r = Register()
        cycle(r, to_bits(0x11), 1)
        r.update(to_bits(0x22), 1, 1)                # still high: ignored
        self.assertEqual(from_bits(r.q), 0x11)
        r.update(to_bits(0x33), 1, 0)                # low: not visible yet
        self.assertEqual(from_bits(r.q), 0x11)
        r.update(to_bits(0x44), 1, 0)                # input settles to a new value
        self.assertEqual(from_bits(r.q), 0x11)
        r.update(to_bits(0x55), 1, 1)                # edge: takes the settled value
        self.assertEqual(from_bits(r.q), 0x44)

    def test_load_dropped_before_the_edge_keeps_old_value(self):
        r = Register()
        cycle(r, to_bits(0x11), 1)
        r.update(to_bits(0x22), 1, 0)
        r.update(to_bits(0x22), 0, 0)
        r.update(to_bits(0x22), 0, 1)
        self.assertEqual(from_bits(r.q), 0x11)

    def test_wrong_width_is_rejected(self):
        with self.assertRaises(ValueError):
            Register(10).update(to_bits(1), 1, 0)


class TestRegisterFile(unittest.TestCase):
    def test_random_writes_and_every_read_pair(self):
        rng, rf, expected = random.Random(1), RegisterFile(), [0] * 4
        for _ in range(300):
            sel, value, write = rng.randrange(4), rng.randrange(256), rng.randrange(2)
            cycle(rf, to_bits(sel, 2), to_bits(value), write)
            if write:
                expected[sel] = value
            for a, b in product(range(4), repeat=2):
                self.assertEqual(from_bits(rf.read(to_bits(a, 2))), expected[a])
                self.assertEqual(from_bits(rf.read(to_bits(b, 2))), expected[b])

    def test_read_and_write_same_register(self):
        rf, r2 = RegisterFile(), to_bits(2, 2)
        cycle(rf, r2, to_bits(3), 1)
        for expected in (6, 12, 24, 48):             # ADD R2, R2, R2
            total, _ = ALU(rf.read(r2), rf.read(r2), to_bits(0, 4))
            rf.update(r2, total, 1, 0)
            self.assertEqual(from_bits(rf.read(r2)), expected // 2)   # old until the edge
            rf.update(r2, total, 1, 1)
            self.assertEqual(from_bits(rf.read(r2)), expected)


class TestFlagsRegister(unittest.TestCase):
    def test_every_combination_loads_and_holds(self):
        fr = FlagsRegister()
        self.assertEqual(fr.flags, (0, 0, 0, 0))
        for bits in product([0, 1], repeat=4):
            cycle(fr, Flags(*bits), 1)
            self.assertEqual(fr.flags, bits)
            cycle(fr, Flags(*[1 - b for b in bits]), 0)
            self.assertEqual(fr.flags, bits)

    def test_order_matches_conditional_jump_codes(self):
        fr = FlagsRegister()
        cycle(fr, Flags(zero=0, carry=1, negative=0, overflow=0), 1)
        self.assertEqual(fr.register.q, [0, 1, 0, 0])   # 00 Z, 01 C, 10 N, 11 V


class TestProgramCounter(unittest.TestCase):
    def test_steps_through_every_address_and_wraps(self):
        pc = ProgramCounter()
        for n in range(1025):
            self.assertEqual(from_bits(pc.q), n % 1024)
            cycle(pc, to_bits(0, PC_WIDTH), 0, 1)

    def test_random_step_jump_halt(self):
        rng, pc, expected = random.Random(2), ProgramCounter(), 0
        for _ in range(1000):
            target, jump, run = rng.randrange(1024), rng.randrange(2), rng.randrange(4) > 0
            cycle(pc, to_bits(target, PC_WIDTH), jump, int(run))
            if run:
                expected = target if jump else (expected + 1) % 1024
            self.assertEqual(from_bits(pc.q), expected)

    def test_driven_by_the_ring_oscillator(self):
        clock, pc = Clock(), ProgramCounter()
        edges = 0
        for _ in range(20 * clock.period):
            pc.update(to_bits(0, PC_WIDTH), 0, 1, clock.tick())
            edges += clock.rising
            self.assertEqual(from_bits(pc.q), edges)
        self.assertEqual(edges, 20)


class TestReturnStack(unittest.TestCase):
    def push(self, stack, n):
        cycle(stack, to_bits(n, PC_WIDTH), 1, 0)

    def pop(self, stack):
        top = from_bits(stack.top)                   # read before the edge
        cycle(stack, to_bits(0, PC_WIDTH), 0, 1)
        return top

    def test_four_deep(self):
        stack = ReturnStack()
        for n in (5, 1023, 512, 77):
            self.push(stack, n)
        self.assertEqual([self.pop(stack) for _ in range(4)], [77, 512, 1023, 5])

    def test_fifth_push_overwrites_only_the_oldest(self):
        stack = ReturnStack()
        for n in (1, 2, 3, 4, 5):
            self.push(stack, n)
        self.assertEqual([self.pop(stack) for _ in range(4)], [5, 4, 3, 2])

    def test_random_against_python_list(self):
        rng, stack, expected = random.Random(3), ReturnStack(), []
        for _ in range(1000):
            action = rng.choice(["push", "pop", "hold"])
            if action == "push" and len(expected) < 4:
                expected.append(rng.randrange(1024))
                self.push(stack, expected[-1])
            elif action == "pop" and expected:
                self.assertEqual(self.pop(stack), expected.pop())
            else:
                cycle(stack, to_bits(rng.randrange(1024), PC_WIDTH), 0, 0)
            if expected:
                self.assertEqual(from_bits(stack.top), expected[-1])


class Datapath:
    """The parts in registers.py plus the ALU, steered by plain-Python decoding.

    Stands in for the control unit and RAM, which don't exist yet. It checks
    that the parts work together; it is not part of the CPU.
    """

    def __init__(self):
        self.rf, self.fr = RegisterFile(), FlagsRegister()
        self.pc, self.stack = ProgramCounter(), ReturnStack()

    def step(self, word, load):
        """Runs one instruction. load(address) reads memory. Returns (address,
        value) if the instruction stores something, else None."""
        kind, op = word >> 14, word >> 10 & 15
        rd, number, target = word >> 8 & 3, word & 255, word & 1023
        rd_sel, rb_sel = to_bits(rd, 2), to_bits(word >> 4 & 3, 2)
        a = self.rf.read(to_bits(word >> 6 & 3, 2) if kind == 1 else rd_sel)
        b = self.rf.read(rb_sel)

        is_alu = kind in (1, 2) or kind == 3 and op in (1, 2)
        result, flags = [0] * 8, Flags(0, 0, 0, 0)
        write = kind == 2 or kind == 1 and not word & 1
        stored = None
        if is_alu:
            result, flags = ALU(a, b if kind == 1 else to_bits(number), to_bits(op, 4))
        elif kind == 3 and op == 0:
            result, write = to_bits(number), True
        elif kind == 3 and op in (4, 5, 6, 7):
            address = from_bits(b) if op & 1 else number
            if op & 2:
                stored = address, from_bits(a)
            else:
                result, write = to_bits(load(address)), True

        flow = kind == 0
        push, pop = int(flow and op == 2), int(flow and op == 3)
        taken = flow and (self.fr.register.q[op >> 1 & 3] != op & 1 if op & 8 else op in (1, 2, 3))
        halt = flow and op == 0
        goes_to = self.stack.top if pop else to_bits(target, PC_WIDTH)
        return_to = self.pc.next_address
        for clk in (0, 1):
            self.pc.update(goes_to, int(taken), int(not halt), clk)
            self.stack.update(return_to, push, pop, clk)
            self.rf.update(rd_sel, result, int(write), clk)
            self.fr.update(flags, int(is_alu), clk)
        return stored


@unittest.skipUnless(os.path.isdir(ISA_CHECK), "needs the isa-check folder")
class TestAgainstInstructionSetModel(unittest.TestCase):
    STEPS = 2500

    def test_trial_snake_in_lockstep(self):
        """Runs the trial Snake here and on the draft's model, comparing R0-R3,
        the flags, the PC, the return address and stores after every instruction."""
        sys.path.insert(0, ISA_CHECK)
        self.addCleanup(sys.path.remove, ISA_CHECK)
        from isa_model import Model, assemble, KEY, RND, TICK
        with open(os.path.join(ISA_CHECK, "snake_trial.asm")) as f:
            rom = assemble(f.read())
        rng = random.Random(4)
        model, cpu, calls, games = Model(rom), Datapath(), 0, 1
        for i in range(self.STEPS):
            if model.halted:                         # game over: power on again
                model, cpu, games = Model(rom, rng.randrange(1, 256)), Datapath(), games + 1
            if i % 80 == 0:                          # next move, sometimes turning
                model.ram[TICK] = (model.ram[TICK] + 1) % 256
                model.ram[KEY] = rng.choice([0, 0, 4, 5, 6, 7])
            before = model.ram[:]
            word = rom[from_bits(cpu.pc.q)]
            model.step()
            stored = cpu.step(word, lambda a: model.lfsr if a == RND else before[a])
            if stored:
                before[stored[0]] = stored[1]
            self.assertEqual(before, model.ram)
            self.assertEqual([from_bits(r.q) for r in cpu.rf.registers], model.r)
            self.assertEqual(cpu.fr.flags, (model.z, model.c, model.n, model.v))
            self.assertEqual(from_bits(cpu.pc.q), model.pc)
            if model.stack:
                self.assertEqual(from_bits(cpu.stack.top), model.stack[-1])
                calls += 1
        self.assertGreater(calls, 0)                 # CALL and RET were exercised
        self.assertGreater(games, 1)                 # at least one game ran to HLT


if __name__ == "__main__":
    unittest.main()
