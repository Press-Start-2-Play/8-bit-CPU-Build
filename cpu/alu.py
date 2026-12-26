"""8-bit ALU, wired from the gates in logic.py.

Conventions
  - A word is a list of 8 bits, least significant bit first: word[0] is bit 0.
  - An opcode is a list of 4 bits, also least significant bit first.
  - Every function here is stateless combinational logic: bits in, bits out.

Layers, each wired only from the one below it:
  gates (logic.py) -> half adder -> full adder -> 8-bit ripple adder
  gates            -> 2:1 mux -> 2:1 bus mux -> 16:1 bus mux
  adder, logic units, shifters, 16:1 mux -> ALU

Python loops and list indexing below only lay out wires (bit i goes to
position j); they make no logic decisions. The only helpers that use Python
arithmetic are to_bits / from_bits at the bottom, which sit outside the
hardware and exist for tests and printing.
"""

from collections import namedtuple

from logic import NOT, AND, OR, XOR, NOR

WIDTH = 8


# ---------- Adders ----------

def half_adder(a, b):
    """Adds two bits. Returns (sum, carry)."""
    return XOR(a, b), AND(a, b)


def full_adder(a, b, carry_in):
    """Adds two bits and a carry. Two half adders and an OR. Returns (sum, carry_out)."""
    s1, c1 = half_adder(a, b)
    s, c2 = half_adder(s1, carry_in)
    return s, OR(c1, c2)


def ripple_adder(a_bits, b_bits, carry_in=0):
    """8 full adders chained carry-to-carry, LSB first.

    Returns (sum_bits, carry_out, overflow). Overflow is the signed
    (two's complement) overflow: the carry into the top bit differs from
    the carry out of it.
    """
    sum_bits = []
    carry = carry_in
    carry_into_msb = 0
    for i in range(WIDTH):
        if i == WIDTH - 1:
            carry_into_msb = carry          # tap the wire into the top adder
        s, carry = full_adder(a_bits[i], b_bits[i], carry)
        sum_bits.append(s)
    return sum_bits, carry, XOR(carry_into_msb, carry)


def add_sub(a_bits, b_bits, sub):
    """Adder/subtractor. sub=0: A + B. sub=1: A - B = A + NOT(B) + 1.

    Each B bit is XORed with the SUB line (which inverts B when sub=1), and
    the SUB line is also the adder's carry-in (the +1).
    Carry out on subtraction is NOT-borrow: 1 means A >= B (unsigned).
    """
    b_in = [XOR(b, sub) for b in b_bits]
    return ripple_adder(a_bits, b_in, carry_in=sub)


# ---------- Multiplexers ----------

def mux2(sel, a, b):
    """2:1 mux for one bit: sel=0 picks a, sel=1 picks b."""
    return OR(AND(NOT(sel), a), AND(sel, b))


def mux2_bus(sel, a_bits, b_bits):
    """2:1 mux for a whole word: one mux2 per bit, all sharing sel."""
    return [mux2(sel, a, b) for a, b in zip(a_bits, b_bits)]


def mux16_bus(sel_bits, inputs):
    """16:1 mux for words, built as a tree of 2:1 bus muxes.

    sel_bits is 4 bits, LSB first. Level 0 uses sel_bits[0] to halve 16
    inputs to 8, level 1 uses sel_bits[1] to halve 8 to 4, and so on.
    """
    level = inputs
    for sel in sel_bits:
        level = [mux2_bus(sel, level[i], level[i + 1])
                 for i in range(0, len(level), 2)]
    return level[0]


# ---------- Logic units ----------

def and_bus(a_bits, b_bits):
    return [AND(a, b) for a, b in zip(a_bits, b_bits)]


def or_bus(a_bits, b_bits):
    return [OR(a, b) for a, b in zip(a_bits, b_bits)]


def xor_bus(a_bits, b_bits):
    return [XOR(a, b) for a, b in zip(a_bits, b_bits)]


def not_bus(a_bits):
    return [NOT(a) for a in a_bits]


# ---------- Shifters (pure wiring, no gates) ----------
# Each returns (result_bits, shifted_out_bit).

def shift_left(a_bits):
    """SHL: every bit moves up one place, 0 enters at bit 0. Unsigned x2.
    The old top bit falls out."""
    return [0] + a_bits[:WIDTH - 1], a_bits[WIDTH - 1]


def shift_right_logical(a_bits):
    """SHR: every bit moves down one place, 0 enters at the top. Unsigned //2.
    The old bit 0 falls out."""
    return a_bits[1:] + [0], a_bits[0]


def shift_right_arithmetic(a_bits):
    """ASR: like SHR, but the sign bit is copied into the top. Signed //2
    (rounds toward minus infinity). The old bit 0 falls out."""
    return a_bits[1:] + [a_bits[WIDTH - 1]], a_bits[0]


# ---------- Opcodes ----------
# 4-bit patterns, written MSB..LSB in the names' comments; stored LSB first.

def _op(pattern):
    """'0111' (MSB first, as you'd read it) -> [1, 1, 1, 0] (LSB first)."""
    return [int(c) for c in reversed(pattern)]


OPCODES = {
    "ADD":  _op("0000"),
    "SUB":  _op("0001"),
    "AND":  _op("0010"),
    "OR":   _op("0011"),
    "XOR":  _op("0100"),
    "NOT":  _op("0101"),   # NOT A, B ignored
    "PASS": _op("0110"),   # result = A, B ignored
    "SHL":  _op("0111"),   # A << 1, multiply by 2
    "SHR":  _op("1000"),   # A >> 1 logical, unsigned divide by 2
    "ASR":  _op("1001"),   # A >> 1 arithmetic, signed divide by 2
}
# 1010..1111 are unused and give a result of 0 with all flags 0 except Zero.


Flags = namedtuple("Flags", ["zero", "carry", "negative", "overflow"])


# ---------- ALU ----------

def ALU(a_bits, b_bits, opcode_bits):
    """Runs one ALU operation. Returns (result_bits, Flags).

    Like real hardware, every unit computes its answer on every call, and
    the opcode only selects which answer reaches the output.

    Flags:
      zero      1 if every result bit is 0
      carry     ADD/SUB: carry out of bit 7 (on SUB, 1 = no borrow)
                SHL/SHR/ASR: the bit shifted out
                everything else: 0
      negative  bit 7 of the result
      overflow  ADD/SUB: signed overflow; everything else: 0
    """
    op0, op1, op2, op3 = opcode_bits

    # SUB line: 1 only for opcode 0001.
    sub = AND(op0, NOR(op1, OR(op2, op3)))

    sum_bits, add_carry, add_overflow = add_sub(a_bits, b_bits, sub)
    shl_bits, shl_out = shift_left(a_bits)
    shr_bits, shr_out = shift_right_logical(a_bits)
    asr_bits, asr_out = shift_right_arithmetic(a_bits)
    zero_word = [0] * WIDTH

    # Inputs to the result mux, indexed by opcode value.
    results = [
        sum_bits,               # 0000 ADD
        sum_bits,               # 0001 SUB
        and_bus(a_bits, b_bits),  # 0010 AND
        or_bus(a_bits, b_bits),   # 0011 OR
        xor_bus(a_bits, b_bits),  # 0100 XOR
        not_bus(a_bits),          # 0101 NOT
        a_bits,                   # 0110 PASS
        shl_bits,                 # 0111 SHL
        shr_bits,                 # 1000 SHR
        asr_bits,                 # 1001 ASR
    ] + [zero_word] * 6           # 1010..1111 unused
    result = mux16_bus(opcode_bits, results)

    # Carry and overflow go through their own 16:1 muxes, using 1-bit "words".
    carries = [[add_carry], [add_carry]] + [[0]] * 5 + \
              [[shl_out], [shr_out], [asr_out]] + [[0]] * 6
    carry = mux16_bus(opcode_bits, carries)[0]

    overflows = [[add_overflow], [add_overflow]] + [[0]] * 14
    overflow = mux16_bus(opcode_bits, overflows)[0]

    # Zero: OR every result bit together, then invert.
    any_one = result[0]
    for bit in result[1:]:
        any_one = OR(any_one, bit)
    zero = NOT(any_one)

    return result, Flags(zero=zero, carry=carry,
                         negative=result[WIDTH - 1], overflow=overflow)


# ---------- Helpers (outside the hardware: for tests and printing) ----------

def to_bits(n, width=WIDTH):
    """Python int -> list of bits, LSB first. Negative ints use two's complement."""
    n &= (1 << width) - 1
    return [(n >> i) & 1 for i in range(width)]


def from_bits(bits, signed=False):
    """List of bits, LSB first -> Python int."""
    n = sum(bit << i for i, bit in enumerate(bits))
    if signed and bits[-1]:
        n -= 1 << len(bits)
    return n


def fmt(bits):
    """Bits as a string, MSB first, the way they are usually written."""
    return "".join(str(b) for b in reversed(bits))


if __name__ == "__main__":
    demos = [
        ("ADD", 100, 27), ("ADD", 200, 100), ("ADD", 127, 1),
        ("SUB", 50, 20), ("SUB", 20, 50), ("SUB", 5, 5),
        ("AND", 0b11001100, 0b10101010), ("OR", 0b11001100, 0b10101010),
        ("XOR", 0b11001100, 0b10101010), ("NOT", 0b11001100, 0),
        ("PASS", 42, 0),
        ("SHL", 21, 0), ("SHL", 200, 0),
        ("SHR", 43, 0), ("ASR", -44, 0),
    ]
    print(f"{'op':5}{'A':>10} {'B':>10}   {'result':>10}  dec  Z C N V")
    for name, a, b in demos:
        r, f = ALU(to_bits(a), to_bits(b), OPCODES[name])
        print(f"{name:5}{fmt(to_bits(a)):>10} {fmt(to_bits(b)):>10} = "
              f"{fmt(r):>10} {from_bits(r):4}  "
              f"{f.zero} {f.carry} {f.negative} {f.overflow}")
