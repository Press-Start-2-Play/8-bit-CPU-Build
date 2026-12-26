"""The whole CPU: every part wired together and driven by the clock.

  program memory -> instruction -> control unit -> steers everything below
  register file  -> ALU -> register file, flags
  register file <-> RAM, keys, random numbers, timer
  program counter, return stack -> address of the next instruction

One instruction takes one clock cycle:
  clk = 0   fetch, decode and execute: the wires settle to their new values
  clk = 1   the rising edge: registers, flags, RAM, devices, program counter
            and return stack all store their results at once

Run this file to watch the CPU count to 10, or give it a program to run:
  python3 cpu.py programs/fibonacci.asm

That prints what a program sends to the number display. For programs that use
the screen or the keys, run screen.py instead.
"""

import sys

from logic import Clock
from alu import ALU, mux2_bus, from_bits
from registers import RegisterFile, FlagsRegister, ProgramCounter, ReturnStack
from memory import RAM, ProgramMemory
from control import control_unit
from devices import NUM, Devices, RealTime


class CPU:
    """program is a list of 16-bit numbers. Everything else starts at 0, except
    the random numbers, which start at seed (see RandomSource)."""

    def __init__(self, program=(), seed=None):
        self.rom = ProgramMemory(program)
        self.ram = RAM()
        self.devices = Devices(seed)
        self.registers = RegisterFile()
        self.flags = FlagsRegister()
        self.pc = ProgramCounter()
        self.stack = ReturnStack()
        self.clock = Clock()
        self._level = None          # clock level of the last update made by run
        self._settle()

    def _settle(self):
        """Works out every wire between the parts. Nothing is stored yet."""
        # Fetch
        word = self.rom.read(self.pc.q)

        # Decode: the instruction's fields are just groups of its wires.
        # Some overlap; the control lines decide which of them matter.
        number, target = word[0:8], word[0:10]
        rb, ra, rd = word[4:6], word[6:8], word[8:10]
        op, kind = word[10:14], word[14:16]
        control = control_unit(kind, op, word[0], self.flags.flags)

        # Execute
        a = self.registers.read(mux2_bus(control.use_ra_rb, rd, ra))
        b = self.registers.read(rb)
        alu_result, alu_flags = ALU(a, mux2_bus(control.use_ra_rb, number, b), op)
        address = mux2_bus(control.pointer, number, b)
        value = mux2_bus(control.use_number, alu_result, number)
        loaded = self.devices.read(address, self.ram.read(address))
        value = mux2_bus(control.use_ram, value, loaded)

        self.control = control
        self.rd, self.value, self.alu_flags = rd, value, alu_flags
        self.address, self.store_value = address, a
        self.next_address = self.pc.next_address
        self.jump_to = mux2_bus(control.pop, target, self.stack.top)

    def update(self, clk):
        """Drives the clock line of every part with clk.

        The wires are worked out while clk = 0. They keep those values as the
        clock rises, and no part looks at its inputs while clk = 1, so there is
        nothing to work out again then.
        """
        if clk == 0:
            self._settle()
        c = self.control
        self.registers.update(self.rd, self.value, c.reg_write, clk)
        self.flags.update(self.alu_flags, c.flags_load, clk)
        self.ram.update(self.address, self.store_value, c.ram_write, clk)
        self.devices.update(self.address, self.store_value, c.ram_write, clk)
        self.stack.update(self.next_address, c.push, c.pop, clk)
        self.pc.update(self.jump_to, c.jump, c.run, clk)

    @property
    def halted(self):
        """1 once a HLT is in control: the program counter no longer moves."""
        return 1 - self.control.run

    def run(self, max_instructions=None, each=None):
        """Lets the ring oscillator drive the CPU until HLT.

        Stops early after max_instructions. each, if given, is called with the
        CPU after every instruction. Returns how many instructions ran,
        counting the HLT.

        The clock line stays at one level for several ticks. Parts change only
        when it moves, so the ticks in between are not simulated again.
        """
        done = 0
        while done != max_instructions:
            clk = self.clock.tick()
            if clk == self._level:
                continue
            self._level = clk
            self.update(clk)
            if clk == 1:
                done += 1
                if each:
                    each(self)
                if self.halted:
                    break
        return done


COUNT_TO_10 = [
    0b11_0000_00_00000000,          # 0  LDI R0, 0
    0b10_0000_00_00000001,          # 1  ADD R0, 1
    0b11_0110_00_11011111,          # 2  ST  [0xDF], R0
    0b11_0001_00_00001010,          # 3  CMP R0, 10
    0b00_1001_0000000001,           # 4  JNE 1
    0b00_0000_0000000000,           # 5  HLT
]


if __name__ == "__main__":
    real_time = RealTime()

    def show(cpu):
        if real_time.due():
            cpu.devices.pulse_timer()
        if cpu.control.ram_write and from_bits(cpu.address) == NUM:
            print(from_bits(cpu.store_value))

    program = COUNT_TO_10
    if len(sys.argv) > 1:
        from assembler import read_program
        program = [number for number, _ in read_program(sys.argv[1])]

    cpu = CPU(program)
    try:
        count = cpu.run(each=show)
        print(f"Halted at address {from_bits(cpu.pc.q)} after {count} instructions")
    except KeyboardInterrupt:
        print(f"Stopped at address {from_bits(cpu.pc.q)}")
