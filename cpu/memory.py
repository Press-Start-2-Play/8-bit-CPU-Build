"""RAM and program memory, wired from registers and gates.

Conventions are those of registers.py: words are lists of bits, least
significant bit first; one clock cycle is update(..., clk=0) then
update(..., clk=1); reads come straight off the wires, with no clock.

Layers, each wired only from the ones below it:
  gates                   -> address decoder
  2:1 bus mux (alu.py)    -> read tree (256:1 for RAM, 1,024:1 for programs)
  register, decoder, tree -> RAM
  fixed wires, tree       -> program memory

THE SHORTCUT. In a real chip every gate here works all the time. Simulating
that takes many milliseconds per cycle, so this file is the one place where
Python looks at an address and simulates only the part that matters:
  - Reads simulate the muxes on the path from the selected word to the output.
    The muxes off that path end at an AND gate whose other input is 0, so they
    cannot change the answer.
  - Writes simulate the addressed byte. Every other byte has load=0, so it
    would only store its own value again.
Everything that is simulated still goes through the transistor-level gates.
read_tree and decoder are the complete circuits, kept so that the tests can
check the shortcut against them.
"""

from logic import NOT, AND
from alu import WIDTH, mux2_bus, to_bits, from_bits, fmt
from registers import PC_WIDTH, Register

ADDRESS_WIDTH = 8      # 256 bytes of RAM
WORD_WIDTH = 16        # one instruction


# ---------- Address decoder ----------

def decoder_line(address_bits, n, enable):
    """Output line n of the decoder: 1 if the address is n and enable is 1.

    A chain of ANDs. Each address bit goes in directly where n has a 1 and
    through a NOT where n has a 0, so only address n makes every input 1.
    """
    line = enable
    for bit, wanted in zip(address_bits, to_bits(n, len(address_bits))):
        line = AND(line, bit if wanted else NOT(bit))    # fixed wiring, set by n
    return line


def decoder(address_bits, enable):
    """The complete decoder: every line, exactly one of them 1 if enable is 1."""
    return [decoder_line(address_bits, n, enable) for n in range(2 ** len(address_bits))]


# ---------- Reading one word of many ----------

def read_tree(address_bits, words):
    """The complete read circuit: a tree of 2:1 bus muxes, as in mux16_bus.
    Address bit 0 halves the words, bit 1 halves what is left, and so on."""
    level = words
    for sel in address_bits:
        level = [mux2_bus(sel, level[i], level[i + 1]) for i in range(0, len(level), 2)]
    return level[0]


def read_path(address_bits, words, idle=0):
    """The same tree, simulating only the one mux per level that the selected
    word passes through. The other input of each mux is not worked out; idle
    stands in for it. Its AND gate blocks it, so 0 and 1 give the same answer.
    """
    word = words[from_bits(address_bits)]                # the shortcut
    unused = [idle] * len(word)
    for sel in address_bits:
        a, b = (unused, word) if sel else (word, unused)
        word = mux2_bus(sel, a, b)
    return word


# ---------- RAM ----------

class RAM:
    """256 bytes. One address is read or written per cycle.

    Reading and writing the same byte in one cycle gives the old value until
    the rising edge.

    The number display and screen (0xDF to 0xFF) are ordinary bytes here. At
    0xDC to 0xDE a load gets a device instead of the byte (see devices.py).
    """

    def __init__(self):
        self.bytes = [Register() for _ in range(2 ** ADDRESS_WIDTH)]
        self._last = 0              # the byte simulated on the previous update

    def read(self, address_bits):
        return read_path(address_bits, _Outputs(self.bytes))

    def update(self, address_bits, d_bits, write, clk):
        """Write port: with write=1, the addressed byte takes d_bits.

        The byte from the previous update is simulated too. If the address
        moves while clk=0, that byte has to drop the value it was about to
        take; if it moves as clk rises, that byte still needs its edge.
        """
        n = from_bits(address_bits)                      # the shortcut
        for i in {n, self._last}:
            load = decoder_line(address_bits, i, write)
            self.bytes[i].update(d_bits, load, clk)
        self._last = n


class _Outputs:
    """The registers' output wires as a list of words, looked at only on demand."""

    def __init__(self, registers):
        self.registers = registers

    def __getitem__(self, n):
        return self.registers[n].q


# ---------- Program memory ----------

class ProgramMemory:
    """1,024 instructions of 16 bits, fixed before power-on and read only.

    Each stored bit is a wire tied to VCC (1) or GND (0), so there is nothing
    to clock. Unused addresses are all zeros, which is HLT.

    program is a list of 16-bit numbers, as an assembler produces.
    """

    def __init__(self, program=()):
        size = 2 ** PC_WIDTH
        if len(program) > size:
            raise ValueError(f"{len(program)} instructions do not fit in {size}")
        for n, word in enumerate(program):
            if not 0 <= word < 2 ** WORD_WIDTH:
                raise ValueError(f"instruction {n} ({word}) is not a 16-bit number")
        self.words = [to_bits(word, WORD_WIDTH) for word in program]
        self.words += [[0] * WORD_WIDTH for _ in range(size - len(program))]

    def read(self, address_bits):
        return read_path(address_bits, self.words)


if __name__ == "__main__":
    print("RAM: write three bytes, then read them and an untouched one")
    ram = RAM()
    for address, value in [(0x00, 0x84), (0xDF, 42), (0xFF, 255)]:
        for clk in (0, 1):
            ram.update(to_bits(address), to_bits(value), 1, clk)
    for address in (0x00, 0xDF, 0xFF, 0x80):
        word = ram.read(to_bits(address))
        print(f"[0x{address:02X}] = {fmt(word)} ({from_bits(word)})")

    print("\nProgram memory: LDI R0, 0 / ADD R0, 1 / JMP 1, then empty")
    rom = ProgramMemory([0b1100000000000000, 0b1000000000000001, 0b0000010000000001])
    for address in range(4):
        print(f"{address}: {fmt(rom.read(to_bits(address, PC_WIDTH)))}")
