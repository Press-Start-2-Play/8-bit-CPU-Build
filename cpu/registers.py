"""Registers, flags, program counter and return stack, wired from flip-flops.

Conventions
  - Words are lists of bits, least significant bit first, as in alu.py.
  - Anything that stores bits has an update(..., clk) method. One clock cycle is
      1. update everything with clk=0, once the inputs have settled
      2. update everything with clk=1
    New values appear at step 2, the clock's rising edge. Inputs are ignored
    while clk=1, so parts can feed each other in any order.
  - Outputs are read straight off the wires, with no clock needed.
  - Everything starts at 0, as when the CPU powers on.

Layers, each wired only from the ones below it:
  D flip-flop (logic.py), 2:1 mux (alu.py) -> register
  gates -> 2:4 decoder, 4:1 bus mux, incrementer
  register, decoder, mux               -> register file, flags register
  register, incrementer, mux           -> program counter
  register, decoder, mux               -> return stack

Every gate here is simulated on every update. The selected-path shortcut is
for RAM and program memory reads only.

As in alu.py, Python loops and indexing only lay out wires.
"""

from logic import NOT, AND, OR, XOR, DFlipFlop
from alu import WIDTH, Flags, half_adder, mux2, mux2_bus, to_bits, from_bits, fmt

PC_WIDTH = 10          # 1,024 instructions


# ---------- Register ----------

class Register:
    """A row of D flip-flops sharing one clock and one load line.

    load=1: takes d_bits on the rising edge.
    load=0: keeps its value. A 2:1 mux in front of each flip-flop feeds its
            own output back in, so the clock itself is never switched off.
    """

    def __init__(self, width=WIDTH):
        self.flip_flops = [DFlipFlop() for _ in range(width)]

    @property
    def q(self):
        return [ff.q for ff in self.flip_flops]

    def update(self, d_bits, load, clk):
        for ff, d in zip(self.flip_flops, d_bits, strict=True):
            ff.update(mux2(load, ff.q, d), clk)
        return self.q


# ---------- Selecting one of four ----------

def decoder2to4(sel_bits, enable):
    """Four lines out. The one numbered sel is 1 if enable is 1; the rest are 0."""
    s0, s1 = sel_bits
    n0, n1 = NOT(s0), NOT(s1)
    lines = [AND(n1, n0), AND(n1, s0), AND(s1, n0), AND(s1, s0)]
    return [AND(line, enable) for line in lines]


def mux4_bus(sel_bits, inputs):
    """4:1 mux for words: two 2:1 bus muxes feeding a third."""
    s0, s1 = sel_bits
    in0, in1, in2, in3 = inputs
    return mux2_bus(s1, mux2_bus(s0, in0, in1), mux2_bus(s0, in2, in3))


# ---------- Register file ----------

class RegisterFile:
    """R0 to R3: any two can be read and one written in the same cycle.

    A register can be read and written in one cycle (ADD R0, R0, R0): the
    read gives the old value until the rising edge.
    """

    def __init__(self):
        self.registers = [Register() for _ in range(4)]

    def read(self, sel_bits):
        """One read port. The CPU calls it twice a cycle, as two sets of muxes."""
        return mux4_bus(sel_bits, [r.q for r in self.registers])

    def update(self, sel_bits, d_bits, write, clk):
        """Write port: with write=1, register number sel takes d_bits."""
        loads = decoder2to4(sel_bits, write)
        for register, load in zip(self.registers, loads):
            register.update(d_bits, load, clk)


# ---------- Flags ----------

class FlagsRegister:
    """Keeps the ALU's four flags for a later conditional jump.

    load is 1 for ALU instructions, CMP and TST, and 0 for everything else.
    Bits are stored in the order Z, C, N, V, the order in which the middle two
    op bits of a conditional jump number them.
    """

    def __init__(self):
        self.register = Register(4)

    @property
    def flags(self):
        return Flags(*self.register.q)

    def update(self, flags, load, clk):
        self.register.update(list(flags), load, clk)
        return self.flags


# ---------- Program counter ----------

def increment(bits):
    """bits + 1: a chain of half adders with a 1 fed in at the bottom.
    The last carry is dropped, so the highest value wraps to 0."""
    out, carry = [], 1
    for bit in bits:
        s, carry = half_adder(bit, carry)
        out.append(s)
    return out


class ProgramCounter:
    """10-bit address of the current instruction.

    On each rising edge:
      run=1, jump=0   steps to the next address
      run=1, jump=1   goes to target (JMP, CALL, RET, or a jump that is taken)
      run=0           stays where it is (HLT)
    """

    def __init__(self):
        self.register = Register(PC_WIDTH)

    @property
    def q(self):
        return self.register.q

    @property
    def next_address(self):
        """PC + 1, which is also what CALL saves on the return stack."""
        return increment(self.q)

    def update(self, target_bits, jump, run, clk):
        d = mux2_bus(jump, self.next_address, target_bits)
        return self.register.update(d, run, clk)


# ---------- Return stack ----------

class ReturnStack:
    """Four 10-bit return addresses and a 2-bit pointer to the next free slot.

    push=1 (CALL): stores address_bits in the free slot, pointer goes up 1.
    pop=1 (RET):   pointer goes down 1. Read top in the same cycle, before
                   the rising edge, to get the address to go back to.
    push and pop must never both be 1.

    The pointer wraps round, so a fifth nested CALL overwrites the oldest
    address. Nothing warns of that, or of a RET without a CALL.
    """

    def __init__(self):
        self.slots = [Register(PC_WIDTH) for _ in range(4)]
        self.pointer = Register(2)

    def _pointer_up_down(self):
        """(pointer + 1, pointer - 1). Bit 0 flips either way. Bit 1 flips
        going up from an odd number, or going down from an even one."""
        p0, p1 = self.pointer.q
        n0 = NOT(p0)
        return [n0, XOR(p1, p0)], [n0, XOR(p1, n0)]

    @property
    def top(self):
        """The last address pushed, in the slot just below the pointer."""
        _, down = self._pointer_up_down()
        return mux4_bus(down, [slot.q for slot in self.slots])

    def update(self, address_bits, push, pop, clk):
        up, down = self._pointer_up_down()
        loads = decoder2to4(self.pointer.q, push)
        for slot, load in zip(self.slots, loads):
            slot.update(address_bits, load, clk)
        self.pointer.update(mux2_bus(pop, up, down), OR(push, pop), clk)


if __name__ == "__main__":
    print("Register file: write R0..R3, then read two at once")
    rf = RegisterFile()
    for n, value in enumerate([10, 20, 30, 40]):
        for clk in (0, 1):
            rf.update(to_bits(n, 2), to_bits(value), 1, clk)
    for a, b in [(0, 1), (2, 3), (1, 1)]:
        ra, rb = rf.read(to_bits(a, 2)), rf.read(to_bits(b, 2))
        print(f"R{a} = {fmt(ra)} ({from_bits(ra)})   R{b} = {fmt(rb)} ({from_bits(rb)})")

    print("\nProgram counter and return stack")
    pc, stack = ProgramCounter(), ReturnStack()
    program = [("step", 0), ("step", 0), ("CALL", 100), ("step", 0),
               ("RET", 0), ("JMP", 1023), ("step", 0), ("HLT", 0)]
    for name, target in program:
        before = from_bits(pc.q)
        push, pop = int(name == "CALL"), int(name == "RET")
        goes_to = mux2_bus(pop, to_bits(target, PC_WIDTH), stack.top)
        jump, run = int(name in ("JMP", "CALL", "RET")), int(name != "HLT")
        for clk in (0, 1):
            stack.update(pc.next_address, push, pop, clk)
            pc.update(goes_to, jump, run, clk)
        print(f"{name:5}{target or '':<5} PC {before:4} -> {from_bits(pc.q):4}")
