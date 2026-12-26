"""Tests for devices.py, and for programs that use the devices and the screen.
Run: python3 -m unittest test_devices -v"""

import random
import unittest

from alu import to_bits, from_bits
from assembler import assemble
from cpu import CPU
from devices import (
    DOWN, KEY, LEFT, NUM, OTHER_KEY, RIGHT, RND, SCREEN, TICK, UP,
    Devices, RealTime, RandomSource,
)
from screen import number, pixels
from test_assembler import PROGRAMS, read


def cycle(devices, address=0, value=0, write=0):
    for clk in (0, 1):
        devices.update(to_bits(address), to_bits(value), write, clk)


def load(devices, address, ram_value=0):
    return from_bits(devices.read(to_bits(address), to_bits(ram_value)))


class TestKeyPort(unittest.TestCase):
    def test_keeps_the_last_key(self):
        devices = Devices()
        self.assertEqual(load(devices, KEY), 0)
        for code in (UP, RIGHT, DOWN, LEFT, OTHER_KEY):
            devices.press_key(code)
            for _ in range(3):
                cycle(devices)
                self.assertEqual(load(devices, KEY), code)

    def test_a_program_can_clear_it(self):
        devices = Devices()
        devices.press_key(LEFT)
        cycle(devices)
        cycle(devices, KEY, 0, write=0)
        self.assertEqual(load(devices, KEY), LEFT)
        cycle(devices, KEY, 0, write=1)
        self.assertEqual(load(devices, KEY), 0)

    def test_a_key_pressed_while_it_is_cleared_is_not_lost(self):
        devices = Devices()
        devices.press_key(UP)
        cycle(devices, KEY, 0, write=1)
        self.assertEqual(load(devices, KEY), UP)

    def test_opposite_directions_differ_by_xor_2(self):
        self.assertEqual((UP ^ 2, LEFT ^ 2), (DOWN, RIGHT))


class TestRandomSource(unittest.TestCase):
    def test_goes_through_1_to_255_and_repeats(self):
        source, seen = RandomSource(seed=77), []
        for _ in range(255):
            seen.append(from_bits(source.q))
            for clk in (0, 1):
                source.update(clk)
        self.assertEqual(sorted(seen), list(range(1, 256)))
        self.assertEqual((seen[0], from_bits(source.q)), (77, 77))

    def test_seeds(self):
        self.assertGreater(len({from_bits(RandomSource().q) for _ in range(50)}), 5)
        for seed in (0, 256):
            with self.assertRaises(ValueError):
                RandomSource(seed)


class TestTimer(unittest.TestCase):
    def test_counts_only_pulses_and_wraps(self):
        devices, rng, expected = Devices(), random.Random(1), 0
        for _ in range(600):
            if rng.randrange(2):
                devices.pulse_timer()
                expected = (expected + 1) % 256
            cycle(devices)
            self.assertEqual(load(devices, TICK), expected)
        self.assertLess(expected, 100)                 # it did wrap

    def test_real_time_is_ten_ticks_a_second(self):
        now = [0.0]
        real_time = RealTime(now=lambda: now[0])

        def ticks(seconds, step=0.003):
            total = 0
            for _ in range(round(seconds / step)):
                now[0] += step
                total += real_time.due()
            return total

        self.assertAlmostEqual(ticks(30), 300, delta=1)
        now[0] += 3600                                 # the computer slept
        self.assertAlmostEqual(ticks(3), 30, delta=2)


class TestAddresses(unittest.TestCase):
    def test_every_address_reads_the_right_thing(self):
        devices = Devices(seed=99)
        devices.press_key(RIGHT)
        devices.pulse_timer()
        cycle(devices)
        special = {KEY: RIGHT, RND: from_bits(devices.random.q), TICK: 1}
        for address in range(256):
            self.assertEqual(load(devices, address, 200), special.get(address, 200))

    def test_stores_elsewhere_change_no_device(self):
        devices = Devices()
        devices.press_key(DOWN)
        devices.pulse_timer()
        cycle(devices)
        for address in range(256):
            if address != KEY:
                before = from_bits(devices.random.q)
                cycle(devices, address, 0xFF, write=1)
                self.assertEqual((load(devices, KEY), load(devices, TICK)), (DOWN, 1))
                self.assertNotEqual(from_bits(devices.random.q), before)


class TestScreen(unittest.TestCase):
    def test_which_bit_is_which_pixel(self):
        cpu = CPU(assemble(f"""
            LDI R0, 0b00000001
            ST [{SCREEN}], R0          ; top left
            LDI R0, 0b10000000
            ST [{SCREEN} + 1], R0      ; top right
            LDI R0, 0b00000100
            ST [{SCREEN} + 30], R0     ; bottom row, column 2
            ST [{NUM}], R0
            HLT"""))
        cpu.run()
        self.assertEqual([n for n, bit in enumerate(pixels(cpu)) if bit],
                         [0, 15, 15 * 16 + 2])
        self.assertEqual(number(cpu), 4)


class TestSteer(unittest.TestCase):
    """programs/steer.asm, with the test pressing the keys and pulsing the timer."""

    def setUp(self):
        self.cpu = CPU(assemble(read(PROGRAMS, "steer.asm")), seed=5)
        self.cpu.run(max_instructions=100)             # start-up

    def move(self, key=None):
        """One move: two ticks, then long enough for the program to use them."""
        if key is not None:
            self.cpu.devices.press_key(key)
        for _ in range(2):
            self.cpu.devices.pulse_timer()
            self.cpu.run(max_instructions=1)
        self.cpu.run(max_instructions=100)

    def lit(self):
        return {n for n, bit in enumerate(pixels(self.cpu)) if bit}

    def ram(self, address):
        return from_bits(self.cpu.ram.bytes[address].q)

    def test_steering_wrapping_and_catching(self):
        rng, dot, caught = random.Random(2), 0x88, 0
        target = self.ram(0x82)
        self.assertEqual(self.lit(), {dot, target})
        self.move()                                    # no key yet: stands still
        self.move(OTHER_KEY)
        self.assertEqual(self.lit(), {dot, target})

        def step(key):
            nonlocal dot, target, caught
            y, x = divmod(dot, 16)
            dy, dx = {UP: (-1, 0), RIGHT: (0, 1), DOWN: (1, 0), LEFT: (0, -1)}[key]
            dot = (y + dy) % 16 * 16 + (x + dx) % 16
            if dot == target:
                caught += 1
                self.move(key)
                target = self.ram(0x82)
            else:
                self.move(key)
            self.assertEqual(self.lit(), {dot, target})
            self.assertEqual(number(self.cpu), caught)

        for key in (UP, RIGHT, DOWN, LEFT):            # right across every edge
            for _ in range(17):
                step(key)
        for _ in range(3):                             # chase the target
            start = caught
            while caught == start:
                if dot % 16 != target % 16:
                    step(RIGHT)
                else:
                    step(DOWN)
        self.assertGreaterEqual(caught, 3)

    def test_keeps_going_the_same_way_until_another_key(self):
        self.move(RIGHT)
        self.move()
        self.assertEqual(self.ram(0x80), 0x8A)

    def test_a_new_target_is_never_put_on_the_dot(self):
        """Runs that part of the program with the random number equal to the
        dot's place."""
        rom = assemble(read(PROGRAMS, "steer.asm"))
        rnd_load = rom.index(assemble(f"LD R0, [{RND}]")[0])
        for seed in (1, 2, 128, 255):
            cpu = CPU([0b11_0000_00_00000000 | seed,   # LDI R0, seed
                       0b11_0110_00_10000000] +        # ST [DOT], R0
                      rom[rnd_load:rnd_load + 6], seed=1)
            cpu.run(max_instructions=2)
            for clk in (0, 1):
                cpu.devices.random.register.update(to_bits(seed), 1, clk)
            cpu.run(max_instructions=1)
            self.assertEqual(from_bits(cpu.registers.registers[0].q), seed)
            cpu.run(max_instructions=5)
            self.assertEqual(from_bits(cpu.ram.bytes[0x82].q), (seed + 1) % 256)


if __name__ == "__main__":
    unittest.main()
