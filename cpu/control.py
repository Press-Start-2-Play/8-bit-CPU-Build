"""Control unit: turns one instruction into the lines that steer the CPU.

It is stateless combinational logic, like the ALU. Every instruction finishes
in one clock cycle, so there is no step counter: the same instruction bits and
flags always give the same control lines.

It looks at 7 of the 16 instruction bits, plus the flags:

  bits 15-14   kind   00 flow, 01 ALU with registers, 10 ALU with a number, 11 data
  bits 13-10   op     which instruction of that kind
  bit 0        keep   kind 01 only: 1 throws the result away (CMP, TST)

The other bits are register numbers, a number or a jump target. They go
straight to the parts that use them (see cpu.py). So does op, to the ALU.

Bit lists are least significant bit first, as everywhere else.
"""

from collections import namedtuple

from logic import NOT, AND, OR, XOR
from alu import Flags, to_bits
from registers import decoder2to4, mux4_bus


Control = namedtuple("Control", [
    "use_ra_rb",     # ALU inputs: 1 = registers ra and rb, 0 = rd and the number n
    "use_number",    # value for rd: 1 = the number n (LDI)
    "use_ram",       # value for rd: 1 = the byte read from RAM (LD)
                     #               both 0 = the ALU's result
    "reg_write",     # rd takes that value on the rising edge
    "flags_load",    # the flags register takes the ALU's flags
    "pointer",       # RAM address: 1 = from register rb, 0 = the number n
    "ram_write",     # the addressed byte takes the value of rd (ST)
    "run",           # 0 = the program counter stays put (HLT)
    "jump",          # the program counter takes a new address instead of PC + 1
    "push",          # save PC + 1 on the return stack (CALL)
    "pop",           # jump to the top of the return stack and drop it (RET)
])


def control_unit(kind_bits, op_bits, keep, flags):
    """Decodes one instruction. Returns a Control, every line 0 or 1.

    Unused codes of the flow and data kinds do nothing, like NOP: every line
    is 0 except run.
    """
    op0, op1, op2, op3 = op_bits

    # Which kind: exactly one of these is 1.
    flow, alu_registers, alu_number, data = decoder2to4(kind_bits, 1)

    # The op, decoded as two halves: lowN is 1 if its last two bits are N,
    # highN if its first two are.
    low0, low1, low2, low3 = decoder2to4([op0, op1], 1)
    high0, high1, _, _ = decoder2to4([op2, op3], 1)

    # Flow, op 00xx.
    flow_plain = AND(flow, high0)
    hlt = AND(flow_plain, low0)
    jmp = AND(flow_plain, low1)
    call = AND(flow_plain, low2)
    ret = AND(flow_plain, low3)

    # Flow, op 1ffi: jump if flag number ff is 1, or if it is 0 when i is 1.
    flag = mux4_bus([op1, op2], [[f] for f in flags])[0]
    taken = AND(AND(flow, op3), XOR(flag, op0))

    # Data, op 00xx: LDI is 0000, CMP is 0001, TST is 0010.
    data_plain = AND(data, high0)
    ldi = AND(data_plain, low0)
    compare = AND(data_plain, OR(low1, low2))

    # Data, op 01sp: s = 1 stores, s = 0 loads; p = 1 uses a pointer register.
    memory = AND(data, high1)
    load = AND(memory, NOT(op1))
    store = AND(memory, op1)

    return Control(
        use_ra_rb=alu_registers,
        use_number=ldi,
        use_ram=load,
        reg_write=OR(OR(AND(alu_registers, NOT(keep)), alu_number), OR(ldi, load)),
        flags_load=OR(OR(alu_registers, alu_number), compare),
        pointer=AND(memory, op0),
        ram_write=store,
        run=NOT(hlt),
        jump=OR(OR(jmp, taken), OR(call, ret)),
        push=call,
        pop=ret,
    )


if __name__ == "__main__":
    names = [
        ("HLT", "00", "0000"), ("JMP", "00", "0001"), ("CALL", "00", "0010"),
        ("RET", "00", "0011"), ("JZ", "00", "1000"), ("JNZ", "00", "1001"),
        ("ADD rd, ra, rb", "01", "0000"), ("ADD rd, n", "10", "0000"),
        ("LDI rd, n", "11", "0000"), ("CMP rd, n", "11", "0001"),
        ("LD rd, [n]", "11", "0100"), ("LD rd, [rp]", "11", "0101"),
        ("ST [n], rd", "11", "0110"), ("ST [rp], rd", "11", "0111"),
        ("NOP", "11", "1111"),
    ]
    print("Lines that are 1 for each instruction, with every flag at 0\n")
    for name, kind, op in names:
        lines = control_unit(to_bits(int(kind, 2), 2), to_bits(int(op, 2), 4), 0,
                             Flags(0, 0, 0, 0))
        on = [line for line, value in lines._asdict().items() if value]
        print(f"{name:15} {kind} {op}  {' '.join(on) or '-'}")
