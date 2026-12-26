"""Tests for memory.py, bottom-up. Run: python3 -m unittest test_memory -v"""

import os
import random
import sys
import unittest

from alu import to_bits, from_bits
from registers import PC_WIDTH, Register
from memory import RAM, ProgramMemory, decoder, decoder_line, read_path, read_tree
from test_registers import ISA_CHECK, Datapath, cycle


class FullRAM:
    """RAM without the shortcut: every byte and decoder line, every update."""

    def __init__(self):
        self.bytes = [Register() for _ in range(256)]

    def read(self, address_bits):
        return read_tree(address_bits, [b.q for b in self.bytes])

    def update(self, address_bits, d_bits, write, clk):
        for byte, load in zip(self.bytes, decoder(address_bits, write)):
            byte.update(d_bits, load, clk)


def contents(ram):
    """Every stored byte, taken from the flip-flops and not the read port."""
    return [from_bits(b.q) for b in ram.bytes]


class TestDecoder(unittest.TestCase):
    def test_every_address_and_line(self):
        for address in range(256):
            bits = to_bits(address)
            self.assertEqual(decoder(bits, 1), [int(n == address) for n in range(256)])
            self.assertEqual(decoder_line(bits, address, 0), 0)
        self.assertEqual(decoder(to_bits(77), 0), [0] * 256)


class TestReadPath(unittest.TestCase):
    def test_matches_the_complete_tree(self):
        rng = random.Random(1)
        for address_width, word_width, addresses in [
                (8, 8, range(256)),
                (10, 16, [0, 1, 511, 512, 1023] + rng.sample(range(1024), 35))]:
            words = [to_bits(rng.randrange(1 << word_width), word_width)
                     for _ in range(1 << address_width)]
            for address in addresses:
                bits = to_bits(address, address_width)
                self.assertEqual(read_path(bits, words), read_tree(bits, words))

    def test_branches_not_simulated_cannot_change_the_answer(self):
        rng = random.Random(2)
        words = [to_bits(rng.randrange(256)) for _ in range(256)]
        for address in range(256):
            for idle in (0, 1):
                self.assertEqual(read_path(to_bits(address), words, idle), words[address])


class TestRAM(unittest.TestCase):
    def test_starts_at_zero(self):
        self.assertEqual(contents(RAM()), [0] * 256)

    def test_every_address_holds_its_own_byte(self):
        rng, ram, expected = random.Random(3), RAM(), [0] * 256
        for address in rng.sample(range(256), 256) * 2:
            expected[address] = rng.randrange(256)
            cycle(ram, to_bits(address), to_bits(expected[address]), 1)
            self.assertEqual(contents(ram), expected)      # and no other byte moved
        for address in range(256):
            self.assertEqual(from_bits(ram.read(to_bits(address))), expected[address])

    def test_every_value(self):
        ram, address = RAM(), to_bits(0x5A)
        for value in range(256):
            cycle(ram, address, to_bits(value), 1)
            self.assertEqual(from_bits(ram.read(address)), value)

    def test_write_off_changes_nothing(self):
        ram = RAM()
        cycle(ram, to_bits(9), to_bits(0x11), 1)
        for address in range(256):
            cycle(ram, to_bits(address), to_bits(0xFF), 0)
        self.assertEqual(contents(ram), [0] * 9 + [0x11] + [0] * 246)

    def test_old_value_until_the_rising_edge(self):
        ram, address = RAM(), to_bits(200)
        cycle(ram, address, to_bits(0x11), 1)
        ram.update(address, to_bits(0x22), 1, 0)
        self.assertEqual(from_bits(ram.read(address)), 0x11)
        ram.update(address, to_bits(0x22), 1, 1)
        self.assertEqual(from_bits(ram.read(address)), 0x22)
        ram.update(address, to_bits(0x33), 1, 1)           # still high: ignored
        self.assertEqual(from_bits(ram.read(address)), 0x22)

    def test_address_moving_mid_cycle(self):
        ram = RAM()
        ram.update(to_bits(1), to_bits(0x11), 1, 0)
        ram.update(to_bits(2), to_bits(0x22), 1, 0)        # settles on 2 before the edge
        ram.update(to_bits(3), to_bits(0x33), 1, 1)        # moves on as the clock rises
        self.assertEqual(contents(ram)[:4], [0, 0, 0x22, 0])

    def test_matches_ram_with_every_gate_simulated(self):
        """Random inputs that also change in the middle of a clock phase."""
        rng, ram, full = random.Random(4), RAM(), FullRAM()
        few = [0, 1, 2, 127, 128, 255]                     # few, so that they collide
        for _ in range(250):
            address, value = to_bits(rng.choice(few)), to_bits(rng.randrange(256))
            write, clk = rng.randrange(2), rng.randrange(2)
            for part in (ram, full):
                part.update(address, value, write, clk)
            self.assertEqual(contents(ram), contents(full))
            self.assertEqual(ram.read(address), full.read(address))
        self.assertGreater(sum(map(bool, contents(ram))), 3)


class TestProgramMemory(unittest.TestCase):
    def test_every_address(self):
        rng = random.Random(5)
        program = [rng.randrange(1 << 16) for _ in range(1024)]
        rom = ProgramMemory(program)
        for n, word in enumerate(program):
            self.assertEqual(from_bits(rom.read(to_bits(n, PC_WIDTH))), word)

    def test_unused_addresses_are_hlt(self):
        rom = ProgramMemory([0xFFFF] * 3)
        for n in (3, 4, 512, 1023):
            self.assertEqual(rom.read(to_bits(n, PC_WIDTH)), [0] * 16)

    def test_bad_programs_are_rejected(self):
        for program in ([0] * 1025, [1 << 16], [-1]):
            with self.assertRaises(ValueError):
                ProgramMemory(program)


@unittest.skipUnless(os.path.isdir(ISA_CHECK), "needs the isa-check folder")
class TestAgainstInstructionSetModel(unittest.TestCase):
    STEPS = 2500

    def test_trial_snake_in_lockstep(self):
        """Runs the trial Snake from this program memory and RAM, on the real
        registers and ALU, comparing everything with the draft's model after
        every instruction. Datapath stands in for the control unit; the test
        plays the keyboard, timer and random source."""
        sys.path.insert(0, ISA_CHECK)
        self.addCleanup(sys.path.remove, ISA_CHECK)
        from isa_model import Model, assemble, KEY, RND, TICK
        with open(os.path.join(ISA_CHECK, "snake_trial.asm")) as f:
            program = assemble(f.read())
        rom, rng = ProgramMemory(program), random.Random(7)
        model, cpu, ram, games, stores = Model(program), Datapath(), RAM(), 1, 0
        for i in range(self.STEPS):
            if model.halted:                         # game over: power on again
                model = Model(program, rng.randrange(1, 256))
                cpu, ram, games = Datapath(), RAM(), games + 1
            if i % 80 == 0:                          # next move, sometimes turning
                model.ram[TICK] = (model.ram[TICK] + 1) % 256
                model.ram[KEY] = rng.choice([0, 0, 4, 5, 6, 7])
                for address in (TICK, KEY):
                    cycle(ram, to_bits(address), to_bits(model.ram[address]), 1)
            word = from_bits(rom.read(cpu.pc.q))
            model.step()                             # also steps the random source
            stored = cpu.step(word, lambda a: model.lfsr if a == RND
                              else from_bits(ram.read(to_bits(a))))
            address, value = stored or (0, 0)
            cycle(ram, to_bits(address), to_bits(value), int(stored is not None))
            stores += stored is not None
            self.assertEqual(contents(ram), model.ram)
            self.assertEqual([from_bits(r.q) for r in cpu.rf.registers], model.r)
            self.assertEqual(cpu.fr.flags, (model.z, model.c, model.n, model.v))
            self.assertEqual(from_bits(cpu.pc.q), model.pc)
        self.assertGreater(stores, 100)
        self.assertGreater(games, 1)                 # at least one game ran to HLT


if __name__ == "__main__":
    unittest.main()
