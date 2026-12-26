"""Tests for programs/snake.asm: every move is compared with a Snake written in
plain Python. Run: python3 -m unittest test_snake -v

Most games run on the instruction-level model in isa-check, which is much
faster. One short game runs on the transistor-level CPU."""

import os
import random
import sys
import unittest
from collections import deque

from alu import from_bits
from assembler import assemble
from cpu import CPU
from devices import DOWN, KEY, LEFT, NUM, OTHER_KEY, RIGHT, SCREEN, TICK, UP
from test_assembler import ISA_CHECK, PROGRAMS, read

sys.path.insert(0, ISA_CHECK)
from isa_model import Model  # noqa: E402
sys.path.remove(ISA_CHECK)

HEAD, FOOD, SCORE, LAST = 0x88, 0x8C, 0x8D, 0x8E
START, FULL = [0x84, 0x85, 0x86], 117
STEPS = {UP: (-1, 0), RIGHT: (0, 1), DOWN: (1, 0), LEFT: (0, -1)}

ROM = assemble(read(PROGRAMS, "snake.asm"))
# The two loops that wait for the timer, during a game and after it, are the
# places where LAST is loaded. Each starts one instruction before that.
PLAYING, OVER = [n - 1 for n, word in enumerate(ROM)
                 if word == assemble(f"LD R1, [{LAST}]")[0]]


def position(y, x):
    """The one-byte position, or None if it is off the screen."""
    return y * 16 + x if 0 <= y < 16 and 0 <= x < 16 else None


class OnModel:
    def __init__(self, seed):
        self.machine = Model(ROM, seed)
        self.step = self.machine.step

    pc = property(lambda self: self.machine.pc)

    def ram(self, address):
        return self.machine.ram[address]

    def poke(self, address, value):
        self.machine.ram[address] = value

    def press(self, key):
        self.poke(KEY, key)

    def tick(self):
        self.poke(TICK, self.ram(TICK) + 1 & 255)


class OnCPU:
    def __init__(self, seed):
        self.machine = CPU(ROM, seed)

    pc = property(lambda self: from_bits(self.machine.pc.q))

    def step(self):
        self.machine.run(max_instructions=1)

    def ram(self, address):
        return from_bits(self.machine.ram.bytes[address].q)

    def press(self, key):
        self.machine.devices.press_key(key)
        self.step()

    def tick(self):
        self.machine.devices.pulse_timer()
        self.step()


class TestSnake(unittest.TestCase):
    def lit(self, m):
        return {n for n in range(256) if m.ram(SCREEN + n // 8) >> n % 8 & 1}

    def until(self, m, *places):
        """Runs until the program is at one of these addresses."""
        for _ in range(5000):
            if m.pc in places:
                return m.pc
            m.step()
        self.fail("the program got stuck")

    def two_ticks(self, m):
        """Enough for one move or one blink. Returns PLAYING or OVER."""
        last = m.ram(LAST)
        m.tick()
        m.tick()
        while m.ram(LAST) == last:
            m.step()
        return self.until(m, PLAYING, OVER)

    def start(self, m, key=OTHER_KEY):
        """Checks the start screen, then presses a key."""
        for _ in range(300):
            m.step()
        title = self.lit(m)
        self.assertGreater(len(title), 40)
        for _ in range(30):
            m.step()
        self.assertEqual(self.lit(m), title)            # it waits for a key
        m.press(key)
        self.until(m, PLAYING)

    def play(self, m, choose, direction=RIGHT, moves=3000):
        """Plays one game and checks it move by move. choose(snake, direction,
        food) gives the key to press. Returns the snake and how it ended."""
        snake, score = deque(START), 0
        for _ in range(moves):
            food = m.ram(FOOD)
            self.assertNotIn(food, snake)
            self.assertEqual(self.lit(m), {*snake, food})
            self.assertEqual((m.ram(NUM), len(snake)), (score, 3 + score))

            key = choose(snake, direction, food)
            if key is not None:
                m.press(key)
                if key in STEPS and key != direction ^ 2:
                    direction = key
            dy, dx = STEPS[direction]
            y, x = divmod(snake[-1], 16)
            head = position(y + dy, x + dx)
            state = self.two_ticks(m)

            if head is None:
                self.assertEqual(state, OVER)
                return snake, "wall"
            if head == food:
                score += 1
            else:
                snake.popleft()
                if head in snake:
                    self.assertEqual(state, OVER)
                    return snake, "itself"
            snake.append(head)
            self.assertEqual(state, PLAYING)
        self.fail("the game never ended")

    @staticmethod
    def hungry(rng):
        """Goes for the food, avoids crashing if it can, and now and then
        presses a key that must be ignored."""
        def choose(snake, direction, food):
            if rng.random() < 0.1:
                return rng.choice([OTHER_KEY, direction ^ 2])
            y, x = divmod(snake[-1], 16)
            fy, fx = divmod(food, 16)
            options = []
            for key, (dy, dx) in STEPS.items():
                head = position(y + dy, x + dx)
                if key != direction ^ 2 and head is not None and head not in list(snake)[1:]:
                    options.append((abs(y + dy - fy) + abs(x + dx - fx), key))
            return min(options)[1] if options else None
        return choose

    def restart(self, m, key):
        """Checks the end of a game, then starts another with key."""
        crashed, score = m.ram(HEAD), m.ram(NUM)
        shown = self.lit(m) ^ {crashed}
        for n in range(8):                              # only the head blinks
            m.press(OTHER_KEY)                          # too early: ignored
            self.assertEqual(self.lit(m), shown ^ {crashed})
            self.assertEqual(self.two_ticks(m), OVER)
            shown = self.lit(m) ^ {crashed}
        self.assertEqual(self.two_ticks(m), OVER)       # still waiting for a key
        self.assertEqual(m.ram(NUM), score)             # the score stays up
        m.press(key)
        self.assertEqual(self.two_ticks(m), PLAYING)

    def test_many_games(self):
        m, rng, ends, best = OnModel(seed=3), random.Random(3), set(), 0
        self.start(m)
        for _ in range(12):
            snake, end = self.play(m, self.hungry(rng))
            ends.add(end)
            best = max(best, len(snake))
            self.restart(m, OTHER_KEY)
        self.assertEqual(ends, {"wall", "itself"})
        self.assertGreater(best, 25)

    def test_every_wall(self):
        for keys in ([RIGHT], [UP], [DOWN], [UP, LEFT], [DOWN, LEFT]):
            m = OnModel(seed=8)
            self.start(m)
            presses = iter(keys)
            _, end = self.play(m, lambda *_: next(presses, None))
            self.assertEqual(end, "wall")

    def test_an_arrow_starts_the_game_and_steers(self):
        m = OnModel(seed=4)
        self.start(m, UP)
        self.play(m, lambda *_: None, direction=UP)
        self.restart(m, DOWN)
        self.play(m, lambda *_: None, direction=DOWN)

    def test_ends_when_the_ring_is_full(self):
        m = OnModel(seed=6)
        self.start(m)
        m.poke(SCORE, FULL - 1)
        choose, snake, direction = self.hungry(random.Random(1)), deque(START), RIGHT
        for _ in range(60):
            food = m.ram(FOOD)
            key = choose(snake, direction, food)
            m.press(key or 0)
            if key in STEPS and key != direction ^ 2:
                direction = key
            state = self.two_ticks(m)
            snake.append(m.ram(HEAD))
            if snake[-1] == food:
                break
            snake.popleft()
        self.assertEqual((snake[-1], state, m.ram(NUM)), (food, OVER, FULL))
        self.restart(m, OTHER_KEY)
        self.assertEqual(m.ram(NUM), 0)

    def test_on_the_real_cpu(self):
        """Eats three times, runs into a wall and starts again."""
        m, hungry = OnCPU(seed=5), self.hungry(random.Random(2))
        self.start(m)
        snake, end = self.play(
            m, lambda snake, *rest: hungry(snake, *rest) if len(snake) < 6 else None)
        self.assertEqual((len(snake), end), (6, "wall"))
        self.restart(m, OTHER_KEY)
        self.assertEqual(m.ram(NUM), 0)


if __name__ == "__main__":
    unittest.main()
