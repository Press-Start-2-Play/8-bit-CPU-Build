"""Tests for control.py and cpu.py. Run: python3 -m unittest test_cpu -v"""

import os
import random
import sys
import unittest
from itertools import product

from alu import Flags, to_bits, from_bits
from control import Control, control_unit
from cpu import CPU, COUNT_TO_10, NUM
from devices import KEY, RND, TICK
from test_memory import contents
from test_registers import ISA_CHECK

HLT, NOP = 0, 0b11_1111_0000000000
FLOW, ALU_REGISTERS, ALU_NUMBER, DATA = range(4)


def expected_control(kind, op, keep, flags):
    """What the instruction set document asks for, in plain Python."""
    on = {"run"}
    if kind == FLOW:
        if op == 0:
            on = set()
        elif op == 1:
            on |= {"jump"}
        elif op == 2:
            on |= {"jump", "push"}
        elif op == 3:
            on |= {"jump", "pop"}
        elif op >= 8:
            wanted = 0 if op % 2 else 1
            if flags[(op - 8) // 2] == wanted:
                on |= {"jump"}
    elif kind == ALU_REGISTERS:
        on |= {"use_ra_rb", "flags_load"} | (set() if keep else {"reg_write"})
    elif kind == ALU_NUMBER:
        on |= {"flags_load", "reg_write"}
    else:
        on |= {0: {"use_number", "reg_write"}, 1: {"flags_load"}, 2: {"flags_load"},
               4: {"use_ram", "reg_write"}, 5: {"use_ram", "reg_write", "pointer"},
               6: {"ram_write"}, 7: {"ram_write", "pointer"}}.get(op, set())
    return Control(*[int(line in on) for line in Control._fields])


def state(cpu):
    """Everything stored, except the random number, which never stands still."""
    ram = contents(cpu.ram)
    ram[KEY] = from_bits(cpu.devices.key.q)            # what a program would load
    ram[RND] = 0
    ram[TICK] = from_bits(cpu.devices.timer.q)
    return ([from_bits(r.q) for r in cpu.registers.registers], tuple(cpu.flags.flags),
            from_bits(cpu.pc.q), ram,
            [from_bits(s.q) for s in cpu.stack.slots], from_bits(cpu.stack.pointer.q))


class TestControlUnit(unittest.TestCase):
    def test_every_possible_input(self):
        """All 64 kind and op codes, used or not, with keep and every flag."""
        for kind, op, keep in product(range(4), range(16), (0, 1)):
            for flags in product((0, 1), repeat=4):
                with self.subTest(kind=kind, op=op, keep=keep, flags=flags):
                    self.assertEqual(
                        control_unit(to_bits(kind, 2), to_bits(op, 4), keep, Flags(*flags)),
                        expected_control(kind, op, keep, flags))


class TestPrograms(unittest.TestCase):
    def test_counts_to_10_by_itself(self):
        shown = []

        def watch(cpu):
            value = from_bits(cpu.ram.bytes[NUM].q)
            if value != (shown[-1] if shown else 0):
                shown.append(value)

        cpu = CPU(COUNT_TO_10)
        self.assertEqual(cpu.run(each=watch), 42)      # LDI, 10 loops of 4, HLT
        self.assertEqual(shown, list(range(1, 11)))
        self.assertEqual((cpu.halted, from_bits(cpu.pc.q)), (1, 5))

    def test_halt_holds_everything(self):
        cpu = CPU(COUNT_TO_10)
        cpu.run()
        before = state(cpu)
        self.assertEqual(cpu.run(max_instructions=1), 1)
        cpu.run(max_instructions=1)
        self.assertEqual(state(cpu), before)

    def test_empty_program_halts_at_once(self):
        self.assertEqual(CPU().run(), 1)

    def test_run_can_pause_and_carry_on(self):
        cpu = CPU(COUNT_TO_10)
        self.assertEqual(cpu.run(max_instructions=0), 0)
        self.assertEqual(cpu.run(max_instructions=7), 7)
        self.assertEqual(cpu.run(), 35)
        self.assertEqual(from_bits(cpu.ram.bytes[NUM].q), 10)

    def test_nothing_is_stored_before_the_rising_edge(self):
        cpu = CPU(COUNT_TO_10)
        for _ in range(12):
            before = state(cpu)
            cpu.update(0)
            self.assertEqual(state(cpu), before)
            cpu.update(1)
            self.assertNotEqual(state(cpu), before)
            after = state(cpu)
            cpu.update(1)                              # still high: nothing more
            self.assertEqual(state(cpu), after)

    def test_unused_codes_only_step(self):
        unused = [(FLOW, op) for op in range(4, 8)] + \
                 [(DATA, op) for op in [3, *range(8, 16)]]
        program = [0b11_0000_00_00000000 | r << 8 | 17 * (r + 1) for r in range(4)] + \
                  [0b01_0001_00_00_01_000_1] + \
                  [kind << 14 | op << 10 | 0x3FF for kind, op in unused]
        cpu = CPU(program)
        cpu.run(max_instructions=5)                    # fill the registers and flags
        for n in range(len(unused)):
            before = state(cpu)
            cpu.run(max_instructions=1)
            self.assertEqual(state(cpu), (*before[:2], 6 + n, *before[3:]))


@unittest.skipUnless(os.path.isdir(ISA_CHECK), "needs the isa-check folder")
class TestAgainstInstructionSetModel(unittest.TestCase):
    """The CPU and the plain-Python model run the same instructions, and
    everything they store is compared after each one."""

    @classmethod
    def setUpClass(cls):
        sys.path.insert(0, ISA_CHECK)
        cls.addClassCleanup(sys.path.remove, ISA_CHECK)
        import isa_model
        cls.isa = isa_model

    def power_on(self, program, seed=0x5A):
        """The model steps its random source before each instruction and the CPU
        after it, so the CPU starts one step ahead."""
        first = self.isa.Model([0b11_1111_0000000000], seed)
        first.step()
        return CPU(program, first.lfsr), self.isa.Model(program, seed)

    def assertSame(self, cpu, model):
        registers, flags, pc, ram, slots, pointer = state(cpu)
        self.assertEqual(registers, model.r)
        self.assertEqual(flags, (model.z, model.c, model.n, model.v))
        self.assertEqual(pc, model.pc)
        self.assertEqual([slots[(pointer - 1 - i) % 4] for i in range(len(model.stack))],
                         model.stack[::-1])
        self.assertEqual(ram, model.ram)
        self.assertEqual(cpu.halted, model.halted)

    def test_random_instructions(self):
        """Every defined code, with random registers, numbers and targets."""
        rng, seen = random.Random(8), {}
        codes = [(FLOW, op) for op in [1, 2, 3, *range(8, 16)]] + \
                [(kind, op) for kind in (ALU_REGISTERS, ALU_NUMBER) for op in range(16)] + \
                [(DATA, op) for op in (0, 1, 2, 4, 5, 6, 7, 15)]
        rom = [NOP] * 1024
        cpu, model = self.power_on(rom)
        for _ in range(3000):
            while True:
                kind, op = rng.choice(codes)
                word = kind << 14 | op << 10 | rng.randrange(1024)
                if (kind, op) == (FLOW, 2) and len(model.stack) == 4 or \
                   (kind, op) == (FLOW, 3) and not model.stack:
                    continue                           # the model rejects these
                break
            model.rom[model.pc] = word                 # put it where the PC points
            cpu.rom.words[model.pc] = to_bits(word, 16)
            model.step()
            cpu.run(max_instructions=1)
            self.assertSame(cpu, model)
            seen[kind, op] = seen.get((kind, op), 0) + 1
        self.assertEqual(set(seen), set(codes))
        self.assertGreater(min(seen.values()), 10)

    def test_trial_snake(self):
        """The trial Snake, with the test pressing the keys and pulsing the
        timer."""
        with open(os.path.join(ISA_CHECK, "snake_trial.asm")) as f:
            program = self.isa.assemble(f.read())
        rng, games = random.Random(9), 1
        cpu, model = self.power_on(program)
        for i in range(2500):
            if model.halted:                           # game over: power on again
                cpu, model = self.power_on(program, rng.randrange(1, 256))
                games += 1
            key = pulse = 0
            if i % 80 == 0:                            # next move, sometimes turning
                pulse, key = 1, rng.choice([0, 0, 4, 5, 6, 7])
                cpu.devices.pulse_timer()
                if key:
                    cpu.devices.press_key(key)
            model.step()
            cpu.run(max_instructions=1)
            model.ram[TICK] = (model.ram[TICK] + pulse) % 256
            model.ram[KEY] = key or model.ram[KEY]
            self.assertSame(cpu, model)
        self.assertGreater(games, 1)                   # at least one game ran to HLT


if __name__ == "__main__":
    unittest.main()
