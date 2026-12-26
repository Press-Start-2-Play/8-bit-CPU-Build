"""Keys, random numbers and the timer: the parts that LD and ST reach as if they
were RAM.

  0xDC  KEY    the last key pressed. A program can store 0 to clear it
  0xDD  RND    a random number from 1 to 255, new every clock cycle. Read only
  0xDE  TICK   goes up by 1 ten times a second. Read only

NUM (0xDF) and the screen (0xE0 to 0xFF) are ordinary RAM bytes, which the
window in screen.py looks at. They need nothing here.

Each device is an ordinary register plus a little logic, simulated in full.
Storing to RND or TICK does nothing that a program can see.

Conventions are those of registers.py: words are lists of bits, least
significant bit first; one clock cycle is update(..., clk=0) then
update(..., clk=1).
"""

import random
import time

from logic import AND, OR, XOR
from alu import mux2_bus, to_bits, from_bits, fmt
from registers import Register, decoder2to4, increment, mux4_bus
from memory import decoder_line

KEY, RND, TICK, NUM, SCREEN = 0xDC, 0xDD, 0xDE, 0xDF, 0xE0

# What KEY holds. Opposite directions differ by XOR 2. 0 means no key yet.
UP, RIGHT, DOWN, LEFT, OTHER_KEY = 4, 5, 6, 7, 8

TICKS_PER_SECOND = 10


class KeyPort:
    """Remembers the last key, until another is pressed or a program stores
    to it. If both happen in the same cycle the key wins, so it isn't lost."""

    def __init__(self):
        self.register = Register()

    @property
    def q(self):
        return self.register.q

    def update(self, key_bits, pressed, store_bits, store, clk):
        d = mux2_bus(pressed, store_bits, key_bits)
        self.register.update(d, OR(pressed, store), clk)


class RandomSource:
    """A shift register with XOR feedback (an LFSR).

    Every cycle the bits move up one place, and the bit that comes in at the
    bottom is the XOR of four of the others. With these four, it goes through
    all the numbers from 1 to 255 before it repeats.

    It would be stuck at 0 for ever, so it is loaded with a seed at power-on.
    Without a seed Python picks one, so that every run is different. A seed
    makes a run repeatable, for tests.
    """

    def __init__(self, seed=None):
        if seed is None:
            seed = random.randrange(1, 256)
        if not 1 <= seed <= 255:
            raise ValueError(f"the seed must be 1 to 255, not {seed}")
        self.register = Register()
        for clk in (0, 1):
            self.register.update(to_bits(seed), 1, clk)

    @property
    def q(self):
        return self.register.q

    def update(self, clk):
        q = self.q
        feedback = XOR(XOR(q[7], q[5]), XOR(q[4], q[3]))
        self.register.update([feedback] + q[:7], 1, clk)


class Timer:
    """An 8-bit counter. It goes up in each cycle where pulse is 1, and wraps
    from 255 to 0."""

    def __init__(self):
        self.register = Register()

    @property
    def q(self):
        return self.register.q

    def update(self, pulse, clk):
        self.register.update(increment(self.q), pulse, clk)


class Devices:
    """The three devices and the logic that puts them at their addresses.

    The outside world reaches them through press_key and pulse_timer. Each sets
    input lines that stay on for the next clock cycle only. Call them between
    instructions.
    """

    def __init__(self, seed=None):
        self.key = KeyPort()
        self.random = RandomSource(seed)
        self.timer = Timer()
        self._release()

    def _release(self):
        self._key_lines, self._pressed, self._pulse = [0] * 8, 0, 0

    def press_key(self, code):
        self._key_lines, self._pressed = to_bits(code), 1

    def pulse_timer(self):
        self._pulse = 1

    @staticmethod
    def _here(address_bits):
        """1 for the addresses 0xDC to 0xDF, which share their top six bits."""
        return decoder_line(address_bits[2:], KEY >> 2, 1)

    def read(self, address_bits, ram_word):
        """What a load gets: a device's value at its address, else ram_word."""
        device = mux4_bus(address_bits[:2],
                          [self.key.q, self.random.q, self.timer.q, ram_word])
        return mux2_bus(self._here(address_bits), ram_word, device)

    def update(self, address_bits, d_bits, write, clk):
        """write, address and d are the lines that also go to the RAM."""
        key_line = decoder2to4(address_bits[:2], self._here(address_bits))[0]
        self.key.update(self._key_lines, self._pressed, d_bits, AND(write, key_line), clk)
        self.random.update(clk)
        self.timer.update(self._pulse, clk)
        if clk == 1:
            self._release()


class RealTime:
    """Says when the timer is due a pulse, from the computer's own clock.

    This is ordinary Python and not part of the CPU. It stands in for the
    quartz crystal that a real board would use to keep time.
    """

    def __init__(self, now=time.perf_counter):
        self.now = now
        self.next = now() + 1 / TICKS_PER_SECOND

    def due(self):
        """True once for every tick. After a long pause, such as the computer
        going to sleep, the missed ticks are dropped and not made up."""
        now = self.now()
        if now < self.next:
            return False
        self.next = max(self.next, now - 1 / TICKS_PER_SECOND) + 1 / TICKS_PER_SECOND
        return True


if __name__ == "__main__":
    devices, idle = Devices(seed=1), to_bits(0)

    def cycle():
        for clk in (0, 1):
            devices.update(idle, idle, 0, clk)

    def show(name, address):
        word = devices.read(to_bits(address), idle)
        print(f"{name:4} = {fmt(word)} ({from_bits(word)})")

    print("Random numbers, one per clock cycle")
    for _ in range(5):
        cycle()
        show("RND", RND)
    print("\nPress the right arrow and pulse the timer")
    devices.press_key(RIGHT)
    devices.pulse_timer()
    cycle()
    show("KEY", KEY)
    show("TICK", TICK)
