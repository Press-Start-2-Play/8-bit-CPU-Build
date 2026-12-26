"""Reference model of the draft instruction set. NOT part of the CPU.

This is ordinary Python, used to check the design on paper: does Snake fit,
and how many instructions does each move take? The one piece of real hardware
it uses is the transistor-level ALU, for every ALU instruction and compare.

It holds a tiny assembler (assemble) and an instruction-level model (Model).
Syntax: one instruction per line, 'label:' lines, 'NAME = value', ';' comments.
"""
import os
import re
import sys
from functools import lru_cache

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from alu import ALU, to_bits, from_bits  # noqa: E402

ALU_OPS = dict(ADD=0, SUB=1, AND=2, OR=3, XOR=4, NOT=5, MOV=6, SHL=7, SHR=8, ASR=9)
UNARY = {"NOT", "MOV", "SHL", "SHR", "ASR"}
FLOW = dict(HLT=0, JMP=1, CALL=2, RET=3,
            JZ=8, JNZ=9, JC=10, JNC=11, JN=12, JNN=13, JV=14, JNV=15,
            JEQ=8, JNE=9, JGE=10, JLT=11)      # aliases, read after a CMP
KEY, RND, TICK, NUM, SCREEN = 0xDC, 0xDD, 0xDE, 0xDF, 0xE0


def assemble(text):
    names, lines = {}, []
    for raw in text.splitlines():
        line = raw.split(";")[0].strip()
        if not line:
            continue
        if line.endswith(":"):
            names[line[:-1]] = len(lines)
        elif re.match(r"\w+\s*=", line):
            k, v = line.split("=")
            names[k.strip()] = eval(v, {}, names)
        else:
            lines.append(line)
    if len(lines) > 1024:
        raise ValueError("program does not fit in 1024 instructions")
    return [encode(line, names) for line in lines]


def encode(line, names):
    op, _, rest = line.partition(" ")
    args = [a.strip() for a in rest.split(",")] if rest.strip() else []

    def reg(a):
        return int(a[1]) if re.fullmatch(r"R[0-3]", a) else None

    def val(a, bits):
        v = eval(a, {}, names)
        if not 0 <= v < 1 << bits:
            raise ValueError(f"{line}: {v} does not fit in {bits} bits")
        return v

    def data(sub, rd, low):
        return 3 << 14 | sub << 10 | rd << 8 | low

    if op in FLOW:
        return FLOW[op] << 10 | (val(args[0], 10) if args else 0)
    if op == "NOP":
        return data(15, 0, 0)
    if op == "LDI":
        return data(0, reg(args[0]), val(args[1], 8))
    if op in ("LD", "ST"):
        mem, r = (args[1], args[0]) if op == "LD" else (args[0], args[1])
        inner, st = mem[1:-1], 2 * (op == "ST")
        if reg(inner) is not None:
            return data(5 + st, reg(r), reg(inner) << 4)
        return data(4 + st, reg(r), val(inner, 8))
    if op in ("CMP", "TST"):
        sub = 1 if op == "CMP" else 2
        if reg(args[1]) is None:
            return data(sub, reg(args[0]), val(args[1], 8))
        return 1 << 14 | sub << 10 | reg(args[0]) << 6 | reg(args[1]) << 4 | 1
    sub, rd = ALU_OPS[op], reg(args[0])
    if op in UNARY:
        return 1 << 14 | sub << 10 | rd << 8 | reg(args[-1]) << 6
    if len(args) == 3:
        return 1 << 14 | sub << 10 | rd << 8 | reg(args[1]) << 6 | reg(args[2]) << 4
    if reg(args[1]) is not None:
        return 1 << 14 | sub << 10 | rd << 8 | rd << 6 | reg(args[1]) << 4
    return 2 << 14 | sub << 10 | rd << 8 | val(args[1], 8)


@lru_cache(maxsize=None)          # same inputs, same outputs: skip repeat work
def run_alu(a, b, op):
    out, flags = ALU(to_bits(a), to_bits(b), to_bits(op, 4))
    return from_bits(out), flags


class Model:
    def __init__(self, rom, seed=0x5A):
        self.rom = rom
        self.r, self.ram = [0] * 4, [0] * 256
        self.z = self.c = self.n = self.v = 0
        self.pc, self.stack, self.max_depth = 0, [], 0
        self.lfsr, self.halted, self.count, self.alu_calls = seed, False, 0, 0

    def alu(self, a, b, op):
        self.alu_calls += 1
        out, f = run_alu(a, b, op)
        self.z, self.c, self.n, self.v = f.zero, f.carry, f.negative, f.overflow
        return out

    def step(self):
        w = self.rom[self.pc] if self.pc < len(self.rom) else 0
        kind, op, rd = w >> 14, w >> 10 & 15, w >> 8 & 3
        low, ra, rb = w & 255, w >> 6 & 3, w >> 4 & 3
        nxt = self.pc + 1 & 1023
        self.count += 1
        # 8-bit LFSR random source, stepping once per instruction (never 0)
        l = self.lfsr
        self.lfsr = (l << 1 | (l >> 7 ^ l >> 5 ^ l >> 4 ^ l >> 3) & 1) & 255
        if kind == 0:
            target = w & 1023
            if op & 8:
                flag = (self.z, self.c, self.n, self.v)[op >> 1 & 3]
                if flag ^ (op & 1):
                    nxt = target
            elif op == 0:
                self.halted, nxt = True, self.pc
            elif op == 1:
                nxt = target
            elif op == 2:
                self.stack.append(nxt)
                self.max_depth = max(self.max_depth, len(self.stack))
                if len(self.stack) > 4:
                    raise RuntimeError("return stack overflow")
                nxt = target
            elif op == 3:
                nxt = self.stack.pop()
            else:
                raise RuntimeError("unused flow opcode")
        elif kind == 1:
            out = self.alu(self.r[ra], self.r[rb], op)
            if not w & 1:
                self.r[rd] = out
        elif kind == 2:
            self.r[rd] = self.alu(self.r[rd], low, op)
        elif op == 0:
            self.r[rd] = low
        elif op in (1, 2):
            self.alu(self.r[rd], low, op)
        elif op in (4, 5, 6, 7):
            addr = self.r[rb] if op & 1 else low
            if op & 2:
                if addr not in (RND, TICK):
                    self.ram[addr] = self.r[rd]
            else:
                self.r[rd] = self.lfsr if addr == RND else self.ram[addr]
        elif op != 15:
            raise RuntimeError("unused data opcode")
        self.pc = nxt

    def pixel(self, x, y):
        return self.ram[SCREEN + 2 * y + (x >> 3)] >> (x & 7) & 1

    def picture(self):
        return "\n".join("".join("#" if self.pixel(x, y) else "." for x in range(16))
                         for y in range(16))
