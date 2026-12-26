"""Runs small programs and an auto-played Snake on the model. python3 check.py"""
import os, random, statistics
from collections import deque
from multiprocessing import Pool
from isa_model import Model, assemble, KEY, TICK, NUM, SCREEN

HERE = os.path.dirname(os.path.abspath(__file__))


def run(src, limit=5000):
    m = Model(assemble(src)); shown = []
    while not m.halted:
        before = m.ram[NUM]; m.step()
        if m.ram[NUM] != before: shown.append(m.ram[NUM])
        assert m.count < limit
    return shown, m


assert run("LDI R0, 0\nl:\nADD R0, 1\nST [0xDF], R0\nCMP R0, 10\nJNE l\nHLT")[0] == list(range(1, 11))
assert run("LDI R0,0\nLDI R1,1\nl:\nADD R2,R0,R1\nJC e\nST [0xDF],R2\nMOV R0,R1\nMOV R1,R2\nJMP l\ne:\nHLT")[0] \
    == [1, 2, 3, 5, 8, 13, 21, 34, 55, 89, 144, 233]
print("count to 10 and Fibonacci: correct")

rom = assemble(open(os.path.join(HERE, "snake_trial.asm")).read())
print("Snake size:", len(rom), "of 1024 instructions")
LOOP = 0
STEP = [(-1, 0), (0, 1), (1, 0), (0, -1)]


def play(seed, max_moves=1500):
    """Plays one game, checking each move against a plain-Python Snake."""
    m = Model(rom, seed); rng = random.Random(seed)
    while m.ram[0x8C] == 0 or m.stack or m.pc != LOOP_PC:   # run start-up
        m.step()
    setup = m.count
    snake, d, score, costs, eats = deque([0x84, 0x85, 0x86]), 1, 0, [], []
    for _ in range(max_moves):
        food = m.ram[0x8C]; y, x = divmod(snake[-1], 16)
        def safe(k):
            a, b = y + STEP[k][0], x + STEP[k][1]
            return 0 <= a < 16 and 0 <= b < 16 and (a * 16 + b) not in list(snake)[1:]
        opts = [k for k in range(4) if k != d ^ 2 and safe(k)] or [rng.randrange(4)]
        fy, fx = divmod(food, 16)
        want = min(opts, key=lambda k: abs(y + STEP[k][0] - fy) + abs(x + STEP[k][1] - fx))
        m.ram[KEY] = 4 | want; m.ram[TICK] = m.ram[TICK] + 1 & 255
        if want != d ^ 2: d = want
        start = m.count
        while True:                                          # one move
            m.step()
            assert m.count - start < 5000, 'a move never finished'
            if m.halted or m.pc == LOOP_PC: break
        a, b = y + STEP[d][0], x + STEP[d][1]; new = a * 16 + b
        ate = new == food and 0 <= a < 16 and 0 <= b < 16
        if not ate: snake.popleft()
        lost = not (0 <= a < 16 and 0 <= b < 16) or new in snake
        assert lost == m.halted or score + ate == 124, "death mismatch"
        if m.halted: break
        snake.append(new); score += ate
        (eats if ate else costs).append(m.count - start)
        lit = {yy * 16 + xx for yy in range(16) for xx in range(16) if m.pixel(xx, yy)}
        assert lit == set(snake) | {m.ram[0x8C]} and m.ram[NUM] == score, "screen mismatch"
    return m, score, costs, eats, setup


# loop: is the first address after the start-up code
src = [l.split(";")[0].strip() for l in open(os.path.join(HERE, "snake_trial.asm"))]
src = [l for l in src if l and "=" not in l]
LOOP_PC = sum(not l.endswith(":") for l in src[:src.index("loop:")])


if __name__ == "__main__":
    allc, alle, scores, alus, total, depth = [], [], [], 0, 0, 0
    with Pool() as pool:
        games = pool.map(play, range(1, 31))
    for m, score, costs, eats, setup in games:
        allc += costs; alle += eats; scores.append(score); depth = max(depth, m.max_depth)
        alus += m.alu_calls; total += m.count
    print(f"30 games matched plain-Python Snake; moves {len(allc)+len(alle)}, best score {max(scores)}")
    print(f"start-up {setup}; normal move median {statistics.median(allc)} max {max(allc)}; "
          f"eating median {statistics.median(alle)} max {max(alle)} instructions")
    print(f"call depth {depth}; ALU used by {100*alus/total:.0f}% of instructions")
    print(m.picture())
