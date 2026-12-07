# MIPS Pipeline Simulator

A five-stage MIPS simulator built with Python and Tkinter. It compares stalls, forwarding, instruction reordering, and forwarding with reordering on the same program. It includes word loads and stores and handles conditional branch hazards.

## Run in VS Code

1. Open this folder in VS Code and open `main.py`.
2. Select a standard Python 3 interpreter with Tkinter using **Python: Select Interpreter**. On this Windows computer, select **Python 3.13**.
3. Click **Run Python File**, or run `python main.py` in the VS Code terminal.

There are no packages to install. To check Tkinter separately, run `python -m tkinter`. Run the automated checks from this folder with `python -m unittest -v`.

## Use the simulator

1. Write one instruction per line or select a built-in example and click **Load**. Use `#` for a comment. Under **Initial values**, put register assignments such as `$t0 = 100` under **Registers**, and word assignments such as `[100] = 4` or `100 = 4` under **Data memory**. Enter one assignment per line. Uninitialized registers and memory words start at zero.
2. Choose **Always taken** or **Always not taken** for branch prediction. Choose **Without extra hardware (EX)** or **With extra hardware (RR)** for branch hardware, then click **Simulate all four modes**. The four choices above the timeline report total cycles, data stalls, and branch flushes.
3. Select a mode. Click a timeline column to inspect a cycle, use **Next** and **Previous** to step, or click **Play**. **Registers & memory** shows the state after the selected cycle. **Cycle log** shows why a stage stalled, forwarded a value, read or wrote memory, or redirected a branch. **Dependencies** shows register dependencies in the original instruction order and register and memory dependencies observed on the executed path. **Instruction order** shows the schedule using the original instruction numbers.

`I1`, `I2`, and so on identify instructions by their original order, skipping comments, blank lines, and labels. The timeline displays every instruction in the selected mode’s program order. An instruction that was never fetched has a blank row. If an instruction is fetched more than once, each attempt gets a row with the same instruction number. `RR` is the register-read and decode stage. `stall` marks a cycle in which an instruction waits for a value in RR. `IF ×` and `RR ×` mark discarded instructions and show the stage where they were flushed. Each run stops after 500 cycles if the program is still executing.

## Instruction set and course model

| Syntax | Operation |
| --- | --- |
| `add rd, rs, rt` / `sub rd, rs, rt` | Signed addition and subtraction, with overflow detection |
| `and rd, rs, rt` / `or rd, rs, rt` | Bitwise operations on 32-bit words |
| `slt rd, rs, rt` | Signed less-than, writing 0 or 1 |
| `lw rt, offset(rs)` / `sw rt, offset(rs)` | Read or write an aligned word at a byte address |
| `beq rs, rt, label` / `beq rs, rt, offset` | Branch if equal. The numeric offset is in instructions relative to the next instruction. |
| `nop` | Explicit no-operation used in timing exercises |

The eight real instructions are the subset listed in Part 1, slide 14. Registers accept names such as `$t0` and numbers such as `$8`. The zero register is fixed at 0. The simulator reports unaligned word access and signed arithmetic overflow and stops after older instructions finish.

- **Stages.** IF fetches using the PC and instruction memory. RR decodes and reads the register file. EX performs arithmetic or computes a data address. MEM accesses data memory. WB writes register results. Instruction and data memory are separate, so IF and MEM can operate in the same cycle. Stores write in MEM and still occupy a WB timing slot in the chart.
- **Timing.** The two modes without forwarding use Part 3, slides 2 and 13. The dependent instruction enters RR after the producer finishes WB, so an adjacent dependency costs three stalls. With forwarding, R-format results can go from EX to the following cycle’s EX, and load results from MEM to the following cycle’s EX. An adjacent load-use dependency needs one stall. A consumer that first encounters an R-format dependency just after its EX window waits through WB for that operand. Stores collect their address and data operands in EX and carry the data to MEM.
- **Branches.** With extra hardware, branches compare register-file operands and resolve in RR. A misprediction flushes the instruction in IF. Without extra hardware, branches compare operands in EX and use the same EX → EX and MEM → EX forwarding paths as other EX consumers. A misprediction can flush two instructions, one each from RR and IF. Always taken fetches the target using the already parsed branch address. Always not taken fetches the next instruction. When a prediction picks the wrong address, fetch resumes from the correct address in the next cycle.
- **Reordering.** The scheduler fills delay gaps with independent instructions. It keeps branch and target positions intact, preserves register dependency order, and keeps potentially aliasing memory operations in source order. Word accesses with an unchanged common base and distinct offsets can be reordered. Reordering is skipped for a faulting or cycle-limited baseline run.

## Demonstration results

The **EX-only R-format forwarding** example reproduces the six-instruction reference trace in **13 cycles** with **3 data stalls**. I3 stalls at cycle 4 for the load, and I6 stalls at cycles 8 and 9 for I4’s R-format result. I6 reads registers at cycle 10 and executes at cycle 11. The final values include `$t3 = 10` and `$t5 = 6`.

The built-in **Load and reorder (Part 3)** example initializes `b = 10`, `e = 20`, and `f = 30`. Every mode stores `a = 30` at byte address 12 and `c = 40` at byte address 16.

| Mode | Total cycles | Data stalls |
| --- | ---: | ---: |
| Stalls only | 23 | 12 |
| Forwarding | 13 | 2 |
| Reordering | 15 | 4 |
| Forwarding + reordering | 11 | 0 |

Stalls only, forwarding, and forwarding plus reordering match the cycle totals in Part 3, slides 13, 15, and 21. The reordering-only scheduler can choose a different legal order from the specific one shown on slide 19. Compare the schedules under **Instruction order**.

In **Branch with forwarding**, choose **Without extra hardware (EX)** and **Always not taken**. With forwarding, I1 sends `$t0 = 10` to I2’s EX stage in cycle 4. The branch flushes I3 in RR and I4 in IF. I5 is fetched in cycle 5 and finishes in cycle 9. The run has zero data stalls, one branch flush, and no store to data memory.

In **Taken branch (Part 4)**, choose **With extra hardware (RR)** and **Always not taken** to reproduce the early-resolution example. The fall-through load is flushed and `$v1` stays at 0. Change the initial `$v0` from 3 to 4 and simulate again. The branch falls through, `$v1` becomes 42, and no instruction is flushed.
