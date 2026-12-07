"""Tkinter interface for the five-stage MIPS simulator."""

import tkinter as tk
from tkinter import ttk, messagebox

from pipeline import (BRANCH_HARDWARE, BRANCH_POLICIES, MODES, REGISTER_NAMES, STAGES,
                      parse_initial, parse_program, schedule, simulate, source_dependencies)

BG = "#f2ede6"
PAPER = "#fffdf9"
PURPLE = "#60305f"
INK = "#2d2031"
MUTED = "#5d5060"
LINE = "#e7dce5"
COLORS = {"IF": "#e3e9f6", "ID": "#e8ddf4", "EX": "#f5d8e9",
          "MEM": "#d8ece8", "WB": "#dcebd5", "ID*": "#f8dbac",
          "FL_IF": "#f3c8ca", "FL_RR": "#f3c8ca"}
DISPLAY_LABELS = {"ID": "RR", "ID*": "stall", "FL_IF": "IF ×", "FL_RR": "RR ×"}

EXAMPLES = {
    "EX-only R-format forwarding": (
        "lw  $t1, 0($t0)\nlw  $t2, 4($t0)\nadd $t3, $t1, $t2\n"
        "sub $t1, $t3, $t2\nadd $t5, $t1, $t4\nadd $t3, $t1, $t5",
        "$t0 = 100\n$t4 = 2", "[100] = 4\n[104] = 50"),
    "ALU dependency": (
        "add $s0, $t0, $t1\nsub $t2, $s0, $t3\nand $s1, $s0, $t2\nslt $s2, $t2, $s0",
        "$t0 = 7\n$t1 = 5\n$t3 = 4", ""),
    "Load and reorder (Part 3)": (
        "lw  $t1, 0($t0)       # b\nlw  $t2, 4($t0)       # e\n"
        "add $t3, $t1, $t2\nsw  $t3, 12($t0)      # a\n"
        "lw  $t4, 8($t0)       # f\nadd $t5, $t1, $t4\n"
        "sw  $t5, 16($t0)      # c", "", "0 = 10\n4 = 20\n8 = 30"),
    "Taken branch (Part 4)": (
        "add $a0, $a1, $a2\nbeq $at, $v0, target\n"
        "lw  $v1, 300($zero)\ntarget: or $a3, $t0, $t1",
        "$at = 3\n$v0 = 3\n$a1 = 4\n$a2 = 6\n$t0 = 1\n$t1 = 2", "300 = 42"),
    "Branch with forwarding": (
        "add $t0, $t1, $t1\nbeq $t0, $t2, done\nsw  $t0, 0($zero)\n"
        "add $t3, $t0, $t0\ndone: or $t4, $t0, $t1",
        "$t1 = 5\n$t2 = 10", ""),
}


class Timeline(ttk.Frame):
    LABEL_WIDTH = 275
    CELL_WIDTH = 55
    ROW_HEIGHT = 30

    def __init__(self, parent, on_cycle):
        super().__init__(parent)
        self.columnconfigure(1, weight=1)
        self.rowconfigure(0, weight=1)
        self.labels = tk.Canvas(self, width=self.LABEL_WIDTH, height=240,
                                background=PAPER, highlightthickness=0)
        self.chart = tk.Canvas(self, height=240, background=PAPER, highlightthickness=0)
        vertical = ttk.Scrollbar(self, orient="vertical", command=self.scroll_vertical)
        horizontal = ttk.Scrollbar(self, orient="horizontal", command=self.chart.xview)
        self.chart.configure(xscrollcommand=horizontal.set, yscrollcommand=vertical.set)
        self.labels.grid(row=0, column=0, sticky="nsew")
        self.chart.grid(row=0, column=1, sticky="nsew")
        vertical.grid(row=0, column=2, sticky="ns")
        horizontal.grid(row=1, column=1, sticky="ew")
        for canvas in (self.labels, self.chart):
            canvas.bind("<MouseWheel>", self.on_wheel)
        self.chart.bind("<Button-1>", lambda event: self.click_cycle(event, on_cycle))
        self.trace = None

    def click_cycle(self, event, on_cycle):
        if self.trace:
            cycle = int(self.chart.canvasx(event.x) // self.CELL_WIDTH) + 1
            if cycle < len(self.trace.cycles):
                on_cycle(cycle)

    def on_wheel(self, event):
        amount = -1 if event.delta > 0 else 1
        self.scroll_vertical("scroll", amount * 2, "units")
        return "break"

    def scroll_vertical(self, *args):
        self.chart.yview(*args)
        self.labels.yview_moveto(self.chart.yview()[0])

    def draw(self, trace):
        self.trace = trace
        self.labels.delete("all")
        self.chart.delete("all")
        h, w = self.ROW_HEIGHT, self.CELL_WIDTH
        width = max(12, len(trace.cycles) - 1) * w
        attempts = {}
        for serial, (item, cells) in trace.timeline.items():
            attempts.setdefault(item.inst.number, []).append((serial, cells))
        rows = [(inst, serial, cells) for inst in trace.program
                for serial, cells in attempts.get(inst.number, [(None, {})])]
        self.row_by_serial = {}
        self.content_height = height = (len(rows) + 1) * h
        self.labels.create_rectangle(0, 0, self.LABEL_WIDTH, h, fill=PURPLE, outline="")
        self.labels.create_text(10, h / 2, text="Instruction", anchor="w", fill="white")
        self.chart.create_rectangle(0, 0, width, h, fill=PURPLE, outline="")
        for cycle in range(1, len(trace.cycles)):
            x = (cycle - 1) * w
            self.chart.create_text(x + w / 2, h / 2, text=str(cycle), fill="white")
            self.chart.create_line(x, h, x, height, fill=LINE)
        for row, (inst, serial, cells) in enumerate(rows, 1):
            if serial is not None:
                self.row_by_serial[serial] = row
            y = row * h
            color = PAPER if row % 2 else "#f7f1f6"
            self.labels.create_rectangle(0, y, self.LABEL_WIDTH, y + h, fill=color, outline=LINE)
            caption = f"{inst.label}   {inst.text}"
            self.labels.create_text(10, y + h / 2, anchor="w", text=caption,
                                    fill=INK, font=("Consolas", 9))
            self.chart.create_line(0, y + h, width, y + h, fill=LINE)
            for cycle, token in cells.items():
                x = (cycle - 1) * w
                shown = DISPLAY_LABELS.get(token, token)
                self.chart.create_rectangle(x + 2, y + 3, x + w - 2, y + h - 3,
                                            fill=COLORS[token], outline="")
                self.chart.create_text(x + w / 2, y + h / 2, text=shown, fill=INK)
        self.labels.configure(scrollregion=(0, 0, self.LABEL_WIDTH, height))
        self.chart.configure(scrollregion=(0, 0, width, height))
        self.chart.xview_moveto(0)
        self.scroll_vertical("moveto", 0)

    def select(self, cycle):
        self.chart.delete("cursor")
        if not cycle:
            return
        width = self.CELL_WIDTH
        x = (cycle - 1) * width
        height = self.content_height
        self.chart.create_rectangle(x + 1, 2, x + width - 1, height - 2,
                                    width=2, outline=PURPLE, tags="cursor")
        total = max(12, len(self.trace.cycles) - 1) * width
        left = self.chart.canvasx(0)
        visible = self.chart.winfo_width()
        if x < left or x + width > left + visible:
            self.chart.xview_moveto(max(0, x - visible / 3) / total)
        occupied = [self.row_by_serial[serial] for serial, (_, cells) in self.trace.timeline.items()
                    if cells.get(cycle) in {"IF", "ID*", "FL_IF", "FL_RR", "WB"}]
        if occupied:
            y = min(occupied) * self.ROW_HEIGHT
            top = self.chart.canvasy(0)
            visible_height = self.chart.winfo_height()
            if y < top or y + self.ROW_HEIGHT > top + visible_height:
                self.scroll_vertical("moveto", max(0, y - self.ROW_HEIGHT) / height)


def text_area(parent, height, width=32, wrap="none"):
    frame = ttk.Frame(parent)
    frame.columnconfigure(0, weight=1)
    frame.rowconfigure(0, weight=1)
    text = tk.Text(frame, height=height, width=width, wrap=wrap, undo=True,
                   padx=9, pady=7, background=PAPER, foreground=INK,
                   insertbackground=PURPLE, selectbackground="#dcc2dc",
                   selectforeground=INK, font=("Consolas", 10), relief="flat")
    scrollbar = ttk.Scrollbar(frame, command=text.yview)
    text.configure(yscrollcommand=scrollbar.set)
    text.grid(row=0, column=0, sticky="nsew")
    scrollbar.grid(row=0, column=1, sticky="ns")
    return frame, text


class SimulatorApp:
    def __init__(self, root):
        self.root = root
        self.traces = {}
        self.cursors = {}
        self.timer = None
        self.mode = tk.StringVar(value="Stalls only")
        self.example = tk.StringVar(value="Load and reorder (Part 3)")
        self.branch_policy = tk.StringVar(value="Always not taken")
        self.branch_hardware = tk.StringVar(value="Without extra hardware (EX)")
        self.delay = tk.DoubleVar(value=450)
        self.status = tk.StringVar()
        self.cycle_label = tk.StringVar(value="Cycle 0")
        self.dirty = False
        self.style()
        self.build()
        self.load_example()
        self.simulate_all()

    def style(self):
        self.root.title("MIPS Pipeline Simulator")
        self.root.configure(background=BG)
        width = min(1420, self.root.winfo_screenwidth() - 80)
        height = min(895, self.root.winfo_screenheight() - 105)
        self.root.geometry(f"{width}x{height}")
        self.root.minsize(1030, 600)
        style = ttk.Style(self.root)
        style.theme_use("clam")
        style.configure(".", background=BG, foreground=INK, font=("Segoe UI", 10))
        style.configure("Title.TLabel", font=("Segoe UI Semibold", 23), foreground=PURPLE)
        style.configure("Heading.TLabel", font=("Segoe UI Semibold", 11), foreground=PURPLE)
        style.configure("Hint.TLabel", foreground=MUTED)
        style.configure("Primary.TButton", background=PURPLE, foreground="white", padding=(12, 7))
        style.map("Primary.TButton", background=[("active", "#744275")])
        style.configure("TButton", padding=(8, 5))
        style.configure("TNotebook.Tab", padding=(8, 5))
        style.configure("Treeview", background=PAPER, fieldbackground=PAPER, foreground=INK,
                        rowheight=24)
        style.configure("Treeview.Heading", background="#ece1ec", foreground=PURPLE,
                        font=("Segoe UI Semibold", 10))

    def build(self):
        layout = ttk.Frame(self.root, padding=(16, 11))
        layout.pack(fill="both", expand=True)
        layout.rowconfigure(1, weight=1)
        layout.columnconfigure(1, weight=1)
        ttk.Label(layout, text="MIPS Pipeline Simulator", style="Title.TLabel").grid(
            row=0, column=0, columnspan=2, sticky="w", pady=(0, 9))
        left = ttk.Frame(layout, padding=(0, 0, 12, 0))
        left.grid(row=1, column=0, sticky="nsew")
        left.columnconfigure(0, weight=1)
        left.rowconfigure(3, weight=1)
        ttk.Label(left, text="Program", style="Heading.TLabel").grid(row=0, sticky="w")
        chooser = ttk.Frame(left)
        chooser.grid(row=1, sticky="ew", pady=(4, 5))
        examples = ttk.Combobox(chooser, state="readonly", width=24,
                                textvariable=self.example, values=tuple(EXAMPLES))
        examples.pack(side="left", fill="x", expand=True)
        ttk.Button(chooser, text="Load", command=self.load_example).pack(side="left", padx=(5, 0))
        ttk.Label(left, text="add  sub  and  or  slt  lw  sw  beq  nop",
                  style="Hint.TLabel").grid(row=2, sticky="w", pady=(0, 4))
        editor_frame, self.editor = text_area(left, 10, 35)
        editor_frame.grid(row=3, sticky="nsew")
        ttk.Label(left, text="Initial values", style="Heading.TLabel").grid(
            row=4, sticky="w", pady=(10, 3))
        inputs = ttk.Notebook(left)
        inputs.grid(row=5, sticky="ew")
        reg_frame, self.reg_input = text_area(inputs, 4, 28)
        mem_frame, self.mem_input = text_area(inputs, 4, 28)
        inputs.add(reg_frame, text="Registers")
        inputs.add(mem_frame, text="Data memory")
        ttk.Label(left, text="Registers: $t0 = 100\nData memory: [100] = 4",
                  style="Hint.TLabel", wraplength=285).grid(row=6, sticky="w", pady=(3, 7))
        ttk.Label(left, text="Branch prediction", style="Heading.TLabel").grid(row=7, sticky="w")
        policy = ttk.Combobox(left, state="readonly", textvariable=self.branch_policy,
                              values=BRANCH_POLICIES)
        policy.grid(row=8, sticky="ew", pady=(3, 8))
        policy.bind("<<ComboboxSelected>>", self.mark_dirty)
        ttk.Label(left, text="Branch hardware", style="Heading.TLabel").grid(row=9, sticky="w")
        hardware = ttk.Combobox(left, state="readonly", textvariable=self.branch_hardware,
                                values=tuple(BRANCH_HARDWARE))
        hardware.grid(row=10, sticky="ew", pady=(3, 8))
        hardware.bind("<<ComboboxSelected>>", self.mark_dirty)
        ttk.Button(left, text="Simulate all four modes", style="Primary.TButton",
                   command=self.simulate_all).grid(row=11, sticky="ew")
        for editor in (self.editor, self.reg_input, self.mem_input):
            editor.bind("<<Modified>>", self.on_edit)
            editor.bind("<Control-Return>", self.simulate_shortcut)

        right = ttk.Frame(layout)
        right.grid(row=1, column=1, sticky="nsew")
        right.columnconfigure(0, weight=1)
        right.rowconfigure(4, weight=3)
        right.rowconfigure(6, weight=2)
        comparison = ttk.Frame(right)
        comparison.grid(row=0, sticky="ew")
        self.mode_details = {}
        for column, mode in enumerate(MODES):
            comparison.columnconfigure(column, weight=1, uniform="modes")
            card = ttk.Frame(comparison, padding=(0, 0, 4, 0))
            card.grid(row=0, column=column, sticky="ew")
            ttk.Radiobutton(card, text=mode, variable=self.mode, value=mode,
                            command=self.switch_mode).pack(anchor="w")
            self.mode_details[mode] = ttk.Label(card, foreground=MUTED, font=("Segoe UI", 9))
            self.mode_details[mode].pack(anchor="w", padx=(3, 0))

        controls = ttk.Frame(right)
        controls.grid(row=1, sticky="ew", pady=(8, 5))
        self.play_button = ttk.Button(controls, text="Play", width=7, command=self.toggle_play)
        self.play_button.pack(side="left")
        for label, action in (("Previous", lambda: self.move(-1)), ("Next", lambda: self.move(1)),
                              ("Reset", lambda: self.jump(0)), ("End", self.end)):
            ttk.Button(controls, text=label, command=action).pack(side="left", padx=(4, 0))
        ttk.Label(controls, textvariable=self.cycle_label, style="Heading.TLabel").pack(
            side="left", padx=(12, 8))
        ttk.Label(controls, text="Speed").pack(side="right")
        ttk.Scale(controls, from_=950, to=125, variable=self.delay, length=92).pack(
            side="right", padx=(7, 6))

        stages = ttk.Frame(right)
        stages.grid(row=2, sticky="ew", pady=(0, 5))
        self.stage_text = {}
        for column, stage in enumerate(STAGES):
            stages.columnconfigure(column, weight=1, uniform="stages")
            card = tk.Frame(stages, background=COLORS[stage], height=57)
            card.grid(row=0, column=column, sticky="ew", padx=(0, 4))
            card.pack_propagate(False)
            tk.Label(card, text=DISPLAY_LABELS.get(stage, stage),
                     background=COLORS[stage], foreground=INK,
                     font=("Segoe UI Semibold", 10)).pack(anchor="w", padx=6)
            label = tk.Label(card, text="—", background=COLORS[stage], foreground=INK,
                             font=("Segoe UI", 9), anchor="w", justify="left")
            label.pack(anchor="w", padx=6, fill="x")
            label.bind("<Configure>", lambda event: event.widget.configure(
                wraplength=max(30, event.width - 3)))
            self.stage_text[stage] = label

        legend = ttk.Frame(right)
        legend.grid(row=3, sticky="w", pady=(0, 4))
        for token, description in (("ID*", DISPLAY_LABELS["ID*"]), ("FL_IF", "Flushed")):
            tk.Label(legend, text=description, padx=5, background=COLORS[token],
                     foreground=INK, font=("Segoe UI", 9)).pack(side="left", padx=(0, 5))
        self.timeline = Timeline(right, self.jump)
        self.timeline.grid(row=4, sticky="nsew")
        ttk.Label(right, textvariable=self.status, style="Hint.TLabel").grid(
            row=5, sticky="ew", pady=(4, 4))
        self.details = ttk.Notebook(right)
        self.details.grid(row=6, sticky="nsew")
        self.events = self.add_text_tab("Cycle log")
        state = ttk.Frame(self.details, padding=5)
        self.details.add(state, text="Registers & memory")
        state.rowconfigure(0, weight=1)
        state.columnconfigure(0, weight=2)
        state.columnconfigure(1, weight=1)
        self.reg_table = self.state_table(state, 0, ("Register", "Value", "Hex"))
        self.mem_table = self.state_table(state, 1, ("Address", "Word"))
        self.dependencies = self.add_text_tab("Dependencies")
        self.order = self.add_text_tab("Instruction order")
        self.root.protocol("WM_DELETE_WINDOW", self.close)

    def state_table(self, parent, col, columns):
        frame = ttk.Frame(parent)
        frame.grid(row=0, column=col, sticky="nsew", padx=3)
        frame.rowconfigure(0, weight=1)
        frame.columnconfigure(0, weight=1)
        tree = ttk.Treeview(frame, columns=columns, show="headings", height=4)
        bar = ttk.Scrollbar(frame, command=tree.yview)
        tree.configure(yscrollcommand=bar.set)
        for name in columns:
            tree.heading(name, text=name)
            tree.column(name, width=86, anchor="center")
        tree.tag_configure("changed", background="#e0eedb")
        tree.grid(row=0, column=0, sticky="nsew")
        bar.grid(row=0, column=1, sticky="ns")
        return tree

    def add_text_tab(self, title):
        frame, widget = text_area(self.details, 5, wrap="word")
        self.details.add(frame, text=title)
        widget.configure(state="disabled")
        return widget

    @staticmethod
    def show_text(widget, text):
        if widget.get("1.0", "end-1c") == text:
            return
        widget.configure(state="normal")
        widget.delete("1.0", "end")
        widget.insert("1.0", text)
        widget.configure(state="disabled")

    def load_example(self):
        for widget, value in zip((self.editor, self.reg_input, self.mem_input),
                                 EXAMPLES[self.example.get()]):
            widget.delete("1.0", "end")
            widget.insert("1.0", value)
            widget.edit_modified(False)
        self.mark_dirty()

    def mark_dirty(self, _=None):
        self.dirty = True
        self.pause()
        self.status.set("Input changed. Simulate again to apply the new program or settings.")

    def on_edit(self, event):
        if event.widget.edit_modified():
            self.mark_dirty()
            event.widget.edit_modified(False)

    def simulate_shortcut(self, _):
        self.simulate_all()
        return "break"

    def simulate_all(self):
        self.pause()
        try:
            program, leaders = parse_program(self.editor.get("1.0", "end-1c"))
            registers, memory = parse_initial(self.reg_input.get("1.0", "end-1c"),
                                              self.mem_input.get("1.0", "end-1c"))
        except ValueError as error:
            messagebox.showerror("Check the input", str(error), parent=self.root)
            return
        self.static_dependencies = source_dependencies(program)
        self.traces = {}
        self.cursors = {mode: 0 for mode in MODES}
        self.skipped_reordering = False
        for mode, (forwarding, reordering) in MODES.items():
            ordered = program
            if reordering:
                baseline = self.traces["Stalls only"]
                if baseline.status == "Complete":
                    ordered = schedule(program, leaders, forwarding)
                else:
                    self.skipped_reordering = True
            trace = simulate(ordered, registers, memory, forwarding, self.branch_policy.get(),
                             BRANCH_HARDWARE[self.branch_hardware.get()])
            self.traces[mode] = trace
            end = trace.cycles[-1]
            self.mode_details[mode].configure(
                text=f"{len(trace.cycles) - 1} cycles · {end.stalls} data · {end.flushes} flush")
        self.dirty = False
        self.switch_mode()

    def switch_mode(self):
        self.pause()
        mode = self.mode.get()
        if mode not in self.traces:
            return
        trace = self.traces[mode]
        self.timeline.draw(trace)
        self.show_text(self.order, "Executable order\n\n" +
                       "\n".join(f"{inst.label:<5} {inst.text}" for inst in trace.program))
        self.render_cycle()

    def render_cycle(self):
        mode = self.mode.get()
        trace = self.traces[mode]
        cycle = self.cursors[mode]
        current = trace.cycles[cycle]
        previous = trace.cycles[max(0, cycle - 1)]
        total = len(trace.cycles) - 1
        self.cycle_label.set(f"Cycle {cycle} / {total}")
        for stage, label in self.stage_text.items():
            label.configure(text=current.stages.get(stage, "—"))
        self.timeline.select(cycle)
        if not cycle:
            event_text = "Initial machine state. Use Next or Play to execute."
        else:
            event_text = "\n".join(current.events) or "Instructions advanced without a hazard or state update."
        self.show_text(self.events, event_text)
        self.update_state(current, previous)
        live = [(n, dep) for n, state in enumerate(trace.cycles[:cycle + 1])
                for dep in state.dependencies]
        live_text = "\n".join(f"C{n:<3} {self.format_dep(dep)}" for n, dep in reversed(live))
        static_text = "\n".join(map(self.format_dep, self.static_dependencies))
        self.show_text(self.dependencies, "Observed through this cycle (latest first)\n" +
                       (live_text or "No dependencies observed yet.") +
                       "\n\nRegister dependencies in original instruction order\n" +
                       (static_text or "No register dependencies in the input."))
        if self.dirty:
            self.status.set("Input changed. Simulate again to apply the new program or settings.")
        elif trace.status != "Complete":
            text = trace.status
            if self.skipped_reordering:
                text += " · Reordering skipped for this run."
            self.status.set(text)
        else:
            self.status.set(f"{current.completed} completed · "
                            f"{current.stalls} data stalls · {current.flushes} branch flushes")

    @staticmethod
    def format_dep(dep):
        return f"{dep.kind}  {dep.first} → {dep.second}  {dep.resource}"

    def update_state(self, current, previous):
        register_scroll = self.reg_table.yview()
        self.reg_table.delete(*self.reg_table.get_children())
        for reg, value in enumerate(current.registers):
            tag = ("changed",) if value != previous.registers[reg] else ()
            self.reg_table.insert("", "end", values=(f"${REGISTER_NAMES[reg]} ({reg})", value,
                                                       f"0x{value & 0xFFFFFFFF:08X}"), tags=tag)
        if register_scroll:
            self.reg_table.yview_moveto(register_scroll[0])
        memory_scroll = self.mem_table.yview()
        self.mem_table.delete(*self.mem_table.get_children())
        for address, value in sorted(current.memory.items()):
            tag = ("changed",) if value != previous.memory.get(address) else ()
            self.mem_table.insert("", "end", values=(f"0x{address:08X}", value), tags=tag)
        if memory_scroll:
            self.mem_table.yview_moveto(memory_scroll[0])

    def jump(self, cycle, pause=True):
        if pause:
            self.pause()
        mode = self.mode.get()
        if mode in self.traces:
            last = len(self.traces[mode].cycles) - 1
            self.cursors[mode] = max(0, min(cycle, last))
            self.render_cycle()

    def move(self, delta):
        self.jump(self.cursors.get(self.mode.get(), 0) + delta)

    def end(self):
        trace = self.traces.get(self.mode.get())
        if trace:
            self.jump(len(trace.cycles) - 1)

    def toggle_play(self):
        if self.timer is not None:
            self.pause()
            return
        mode = self.mode.get()
        if mode not in self.traces or self.dirty:
            return
        if self.cursors[mode] == len(self.traces[mode].cycles) - 1:
            self.jump(0)
        self.play_button.configure(text="Pause")
        self.tick()

    def tick(self):
        self.timer = None
        mode = self.mode.get()
        self.jump(self.cursors[mode] + 1, pause=False)
        if self.cursors[mode] < len(self.traces[mode].cycles) - 1:
            self.timer = self.root.after(int(self.delay.get()), self.tick)
        else:
            self.play_button.configure(text="Play")

    def pause(self):
        if self.timer is not None:
            self.root.after_cancel(self.timer)
            self.timer = None
        self.play_button.configure(text="Play")

    def close(self):
        self.pause()
        self.root.destroy()


if __name__ == "__main__":
    root = tk.Tk()
    SimulatorApp(root)
    root.mainloop()
