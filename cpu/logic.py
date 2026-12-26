"""Transistor-level logic and memory, built on a logic-level NPN model."""

VCC, GND = 1, 0


class NPN:
    """Logic-level NPN transistor.

    Two ways to take an output, matching the two real circuits:
      - emitter:    load on the emitter side; output follows the base (non-inverting)
      - pulled_up:  collector tied to VCC through a resistor, emitter to ground;
                    the transistor pulls the collector down when on (inverting)
    """

    def __init__(self, base=0, collector=VCC):
        self.base = base
        self.collector = collector

    @property
    def emitter(self):
        return self.collector if self.base == 1 else GND

    @property
    def pulled_up(self):
        return GND if self.base == 1 else VCC


# ---------- Gates ----------

def NOT(a):
    return NPN(base=a).pulled_up


def AND(a, b):
    t1 = NPN(base=a, collector=VCC)
    t2 = NPN(base=b, collector=t1.emitter)   # series
    return t2.emitter


def OR(a, b):
    t1 = NPN(base=a, collector=VCC)
    t2 = NPN(base=b, collector=VCC)          # parallel
    return t1.emitter | t2.emitter           # emitters joined on one wire


def NAND(a, b):
    return NOT(AND(a, b))


def NOR(a, b):
    return NOT(OR(a, b))


def XOR(a, b):
    return AND(OR(a, b), NAND(a, b))


# ---------- Memory ----------

class SRLatch:
    """Two cross-coupled NOR gates. Holds its state between calls."""

    MAX_STEPS = 10

    def __init__(self):
        self.q, self.q_bar = 0, 1

    def update(self, s, r):
        # Re-evaluate the feedback loop until the outputs stop changing.
        for _ in range(self.MAX_STEPS):
            q = NOR(r, self.q_bar)
            q_bar = NOR(s, q)
            if (q, q_bar) == (self.q, self.q_bar):
                return self.q
            self.q, self.q_bar = q, q_bar
        raise RuntimeError("SR latch did not settle (oscillating)")


class DLatch:
    """Copies D into Q while enable is 1; holds Q while enable is 0."""

    def __init__(self):
        self.sr = SRLatch()

    def update(self, d, enable):
        s = AND(d, enable)
        r = AND(NOT(d), enable)
        return self.sr.update(s, r)


class DFlipFlop:
    """Master-slave flip-flop: Q only changes on the clock's rising edge."""

    def __init__(self):
        self.master = DLatch()
        self.slave = DLatch()

    def update(self, d, clk):
        m = self.master.update(d, NOT(clk))  # master listens while clk = 0
        return self.slave.update(m, clk)     # slave copies master while clk = 1

    @property
    def q(self):
        return self.slave.sr.q


# ---------- Clock ----------

class RingOscillator:
    """An odd number of NOT gates wired in a loop.

    An odd loop has no stable state, so it never settles; it keeps flipping.
    It is simulated in ticks: each tick, every NOT gate reads the value its
    neighbour had on the previous tick. One tick = one gate delay.
    """

    def __init__(self, stages=3):
        if stages < 3 or stages % 2 == 0:
            raise ValueError("A ring oscillator needs an odd number of stages, at least 3")
        # Alternating start: the loop is consistent everywhere except one point,
        # which is the edge that travels around the ring.
        self.nodes = [i % 2 for i in range(stages)]

    def tick(self):
        previous = self.nodes[:]
        for i in range(len(self.nodes)):
            self.nodes[i] = NOT(previous[i - 1])   # stage i reads stage i-1
        return self.output

    @property
    def output(self):
        return self.nodes[-1]


class Clock:
    """Clock signal taken from a ring oscillator's last stage."""

    def __init__(self, stages=3):
        self.osc = RingOscillator(stages)
        self.value = self.osc.output
        self.rising = False
        self.ticks = 0

    @property
    def period(self):
        """Ticks per full clock cycle: the edge goes round the ring twice."""
        return 2 * len(self.osc.nodes)

    def tick(self):
        previous = self.value
        self.value = self.osc.tick()
        self.rising = previous == 0 and self.value == 1
        self.ticks += 1
        return self.value


if __name__ == "__main__":
    from itertools import product

    print("a b | AND OR NAND NOR XOR")
    for a, b in product([0, 1], repeat=2):
        print(f"{a} {b} |  {AND(a,b)}   {OR(a,b)}   {NAND(a,b)}    {NOR(a,b)}   {XOR(a,b)}")

    print("\nSR latch")
    sr = SRLatch()
    for s, r in [(1, 0), (0, 0), (0, 1), (0, 0)]:
        print(f"S={s} R={r} -> Q={sr.update(s, r)}")

    print("\nD flip-flop (Q should only change when clk goes 0 -> 1)")
    ff = DFlipFlop()
    for d, clk in [(1, 0), (1, 1), (0, 1), (0, 0), (0, 1), (1, 0), (1, 1)]:
        print(f"D={d} clk={clk} -> Q={ff.update(d, clk)}")

    print("\nClock driving a D flip-flop")
    clock = Clock(stages=3)
    ff = DFlipFlop()
    data = [1, 1, 1, 1, 0, 0, 0, 0, 0, 1, 1, 0, 1, 1, 1, 1, 1, 1]
    clk_line, d_line, q_line = "", "", ""
    for d in data:
        clk = clock.tick()
        q = ff.update(d, clk)
        clk_line += "‾" if clk else "_"
        d_line += str(d)
        q_line += str(q)
    print(f"period = {clock.period} ticks")
    print("clk", clk_line)
    print("D  ", d_line)
    print("Q  ", q_line)
