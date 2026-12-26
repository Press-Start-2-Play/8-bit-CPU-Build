"""The window: shows the CPU's 16x16 screen and number display, and sends it keys.

  python3 screen.py                       plays Snake
  python3 screen.py programs/steer.asm    runs another program

The window is ordinary Python, like a monitor and keyboard plugged into the CPU.
It looks at the stored screen bytes directly, as a real display does through a
second set of wires, so drawing takes no instructions.

A screen row is two bytes, from the top row down. Bit 0 of each byte is its
leftmost pixel, and 1 is on. Like an old handheld's screen, pixels that are on
are dark and the background is green.

It uses tkinter, which comes with most copies of Python.
"""

import os
import sys
import time

from alu import from_bits
from assembler import read_program
from cpu import CPU
from devices import DOWN, LEFT, NUM, OTHER_KEY, RIGHT, SCREEN, UP, RealTime

SIZE = 16                    # pixels across and down
SCALE = 26                   # how big one of them is in the window
BORDER = 4                   # the frame round the screen, in window pixels
BATCH = 0.015                # seconds the CPU runs between two looks at the keyboard

KEYS = {"Up": UP, "Right": RIGHT, "Down": DOWN, "Left": LEFT}

BACKGROUND, OFF, ON = "#8fc31f", "#98cc2b", "#10200c"

SNAKE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "programs", "snake.asm")


def pixels(cpu):
    """The screen as 256 bits, row by row from the top left."""
    return [bit for byte in cpu.ram.bytes[SCREEN:SCREEN + 32] for bit in byte.q]


def number(cpu):
    """What the number display shows."""
    return from_bits(cpu.ram.bytes[NUM].q)


class Window:
    def __init__(self, tk, root, cpu):
        self.root, self.cpu, self.real_time = root, cpu, RealTime()
        root.title("Python CPU")
        root.configure(bg=BACKGROUND, padx=16, pady=16)
        root.resizable(False, False)

        self.canvas = tk.Canvas(root, width=SIZE * SCALE, height=SIZE * SCALE,
                                bg=BACKGROUND, highlightthickness=BORDER,
                                highlightbackground=ON, highlightcolor=ON)
        self.canvas.pack(side="left")
        self.shown = [0] * SIZE ** 2
        self.squares = []
        for n in range(SIZE ** 2):
            y, x = divmod(n, SIZE)
            self.squares.append(self.canvas.create_rectangle(
                x * SCALE + BORDER + 1, y * SCALE + BORDER + 1,
                (x + 1) * SCALE + BORDER - 1, (y + 1) * SCALE + BORDER - 1,
                fill=OFF, width=0))

        side = tk.Frame(root, bg=BACKGROUND, padx=16)
        side.pack(side="left", fill="y")
        self.number = tk.Label(side, text="0", width=3, bg=BACKGROUND, fg=ON,
                               font=("Courier", 40, "bold"))
        self.number.pack()
        self.status = tk.Label(side, text="Running", bg=BACKGROUND, fg=ON,
                               font=("Helvetica", 13))
        self.status.pack(side="bottom")

        root.bind("<KeyPress>", self.on_key)
        root.focus_force()
        self.step()

    def on_key(self, event):
        self.cpu.devices.press_key(KEYS.get(event.keysym, OTHER_KEY))

    def step(self):
        """Runs the CPU for a moment, draws, then lets the window handle keys."""
        end = time.perf_counter() + BATCH
        while not self.cpu.halted and time.perf_counter() < end:
            if self.real_time.due():
                self.cpu.devices.pulse_timer()
            self.cpu.run(max_instructions=1)
        self.draw()
        if self.cpu.halted:
            self.status.config(text="Halted")
        else:
            self.root.after(1, self.step)

    def draw(self):
        now = pixels(self.cpu)
        for square, old, new in zip(self.squares, self.shown, now):
            if old != new:
                self.canvas.itemconfig(square, fill=ON if new else OFF)
        self.shown = now
        self.number.config(text=str(number(self.cpu)))


def main():
    if len(sys.argv) > 2:
        sys.exit("Usage: python3 screen.py programs/steer.asm")
    path = sys.argv[1] if len(sys.argv) == 2 else SNAKE
    program = [word for word, _ in read_program(path)]
    try:
        import tkinter as tk
    except ImportError:
        sys.exit("The window needs tkinter, which this copy of Python doesn't have.\n"
                 "  Linux:          sudo apt install python3-tk\n"
                 "  Mac, Homebrew:  brew install python-tk\n"
                 "  Otherwise:      install Python from python.org, which includes it")
    root = tk.Tk()
    Window(tk, root, CPU(program))
    root.mainloop()


if __name__ == "__main__":
    main()
