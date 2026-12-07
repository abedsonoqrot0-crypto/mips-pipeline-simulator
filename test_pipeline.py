import unittest

from main import EXAMPLES
from pipeline import (MODES, parse_initial, parse_program, register_number, schedule,
                      simulate, source_dependencies)


class PipelineTests(unittest.TestCase):
    def run_program(self, source, registers="", memory="", forwarding=False,
                    policy="Always not taken", stage="EX", limit=500):
        program, _ = parse_program(source)
        regs, data = parse_initial(registers, memory)
        return simulate(program, regs, data, forwarding, policy, stage, limit)

    def test_part_3_waits_through_writeback_and_forwards_alu_results(self):
        source = "add $s0,$t0,$t1\nsub $t2,$s0,$t3"
        initial = "$t0=7\n$t1=5\n$t3=4"
        stalled = self.run_program(source, initial)
        bypass = self.run_program(source, initial, forwarding=True)
        self.assertEqual(stalled.timeline[2][1],
                         {2: "IF", 3: "ID*", 4: "ID*", 5: "ID*",
                          6: "ID", 7: "EX", 8: "MEM", 9: "WB"})
        self.assertEqual(bypass.timeline[2][1],
                         {2: "IF", 3: "ID", 4: "EX", 5: "MEM", 6: "WB"})
        for trace in (stalled, bypass):
            self.assertEqual(trace.cycles[-1].registers[register_number("$t2")], 8)

    def test_part_3_load_use_and_store_forwarding(self):
        trace = self.run_program("lw $t0,0($zero)\nsub $t2,$t0,$t1\nsw $t2,4($zero)",
                                 "$t1=3", "0=21", forwarding=True)
        self.assertEqual(trace.timeline[2][1][3], "ID*")
        self.assertEqual(trace.timeline[2][1][5], "EX")
        self.assertEqual(trace.cycles[-1].stalls, 1)
        self.assertEqual(trace.cycles[-1].memory[4], 18)
        direct = self.run_program("lw $t0,0($zero)\nsw $t0,4($zero)",
                                  memory="0=21", forwarding=True)
        self.assertEqual(direct.cycles[-1].stalls, 1)
        self.assertEqual(direct.cycles[-1].memory[4], 21)
        self.assertIn("I1 MEM → I2 EX forwards $t0 = 21.", direct.cycles[5].events)
        base = self.run_program("lw $t0,0($zero)\nsw $t0,0($t0)",
                                memory="0=8", forwarding=True)
        self.assertEqual(base.cycles[-1].stalls, 1)
        self.assertEqual(base.cycles[-1].memory[8], 8)

    def test_part_3_all_four_modes(self):
        source, regs, mem = EXAMPLES["Load and reorder (Part 3)"]
        program, leaders = parse_program(source)
        registers, memory = parse_initial(regs, mem)
        for (mode, (forwarding, reordering)), cycles in zip(MODES.items(), (23, 13, 15, 11)):
            with self.subTest(mode=mode):
                ordered = schedule(program, leaders, forwarding) if reordering else program
                trace = simulate(ordered, registers, memory, forwarding)
                final = trace.cycles[-1]
                self.assertEqual(trace.status, "Complete")
                self.assertEqual(len(trace.cycles) - 1, cycles)
                self.assertEqual((final.memory[12], final.memory[16]), (30, 40))
                self.assertEqual(final.completed, 7)
                if mode == "Stalls only":
                    self.assertEqual(final.stalls, 12)
                    self.assertEqual(trace.timeline[3][1],
                                     {3: "IF", 4: "ID*", 5: "ID*", 6: "ID*",
                                      7: "ID", 8: "EX", 9: "MEM", 10: "WB"})

    def test_dependency_types_and_zero(self):
        program, _ = parse_program("add $t0,$t1,$t2\nsub $t2,$t0,$t3\n"
                                   "and $t0,$t3,$t4\nor $zero,$t0,$t1")
        deps = {(d.kind, d.first, d.second, d.resource) for d in source_dependencies(program)}
        self.assertIn(("RAW", "I1", "I2", "$t0"), deps)
        self.assertIn(("WAR", "I1", "I2", "$t2"), deps)
        self.assertIn(("WAW", "I1", "I3", "$t0"), deps)
        self.assertFalse(any(d[3] == "$zero" for d in deps))
        trace = self.run_program("or $zero,$t0,$t0\nslt $t1,$t0,$zero", "$t0=-1")
        self.assertEqual(trace.cycles[-1].registers[0], 0)
        self.assertEqual(trace.cycles[-1].registers[9], 1)

    def test_both_branch_predictions_with_rr_resolution(self):
        source = "beq $at,$v0,target\nsw $t0,0($zero)\ntarget: or $a3,$t0,$t0"
        taken = self.run_program(source, "$at=3\n$v0=3\n$t0=42", stage="RR")
        self.assertEqual(taken.timeline[2][1], {2: "FL_IF"})
        self.assertEqual(taken.timeline[3][1][3], "IF")
        self.assertEqual(taken.cycles[-1].memory, {})
        self.assertEqual(taken.cycles[-1].flushes, 1)
        fallthrough = self.run_program(source, "$at=3\n$t0=42", stage="RR")
        self.assertEqual(fallthrough.cycles[-1].memory[0], 42)
        self.assertEqual(fallthrough.cycles[-1].flushes, 0)
        predicted_taken = self.run_program(source, "$at=3\n$v0=3\n$t0=42",
                                           policy="Always taken", stage="RR")
        self.assertEqual(predicted_taken.timeline[2][0].label, "I3")
        self.assertEqual(predicted_taken.timeline[2][1][2], "IF")
        self.assertEqual(predicted_taken.cycles[-1].flushes, 0)
        missed = self.run_program(source, "$at=3\n$t0=42", policy="Always taken", stage="RR")
        self.assertEqual(missed.timeline[2][0].label, "I3")
        self.assertEqual(missed.timeline[2][1], {2: "FL_IF"})
        self.assertEqual(missed.timeline[3][0].label, "I2")
        self.assertEqual(missed.cycles[-1].flushes, 1)
        self.assertEqual(missed.cycles[-1].memory[0], 42)

    def test_ex_branch_forwarding_matches_reference(self):
        src, regs, memory = EXAMPLES["Branch with forwarding"]
        trace = self.run_program(src, regs, memory, forwarding=True)
        self.assertEqual(len(trace.cycles) - 1, 9)
        self.assertEqual((trace.cycles[-1].stalls, trace.cycles[-1].flushes), (0, 1))
        self.assertEqual(trace.timeline[3][1], {3: "IF", 4: "FL_RR"})
        self.assertEqual(trace.timeline[4][1], {4: "FL_IF"})
        self.assertEqual(trace.timeline[5][1], {5: "IF", 6: "ID", 7: "EX", 8: "MEM", 9: "WB"})
        self.assertIn("I1 EX → I2 EX forwards $t0 = 10.", trace.cycles[4].events)
        self.assertEqual(trace.cycles[-1].registers[12], 15)
        self.assertFalse(trace.cycles[-1].memory)
        baseline = self.run_program(src, regs, memory)
        self.assertEqual((len(baseline.cycles) - 1, baseline.cycles[-1].stalls), (12, 3))

    def test_ex_branch_can_forward_a_load_and_redirect_to_fallthrough(self):
        source = ("lw $t0,0($zero)\nbeq $t0,$zero,target\nsw $t0,4($zero)\n"
                  "beq $zero,$zero,done\ntarget: sw $zero,4($zero)\ndone: nop")
        trace = self.run_program(source, memory="0=42", forwarding=True, policy="Always taken")
        self.assertIn("I1 MEM → I2 EX forwards $t0 = 42.", trace.cycles[5].events)
        self.assertEqual(trace.timeline[3][1], {4: "IF", 5: "FL_RR"})
        self.assertEqual(trace.timeline[4][1], {5: "FL_IF"})
        self.assertEqual(trace.cycles[-1].memory[4], 42)
        self.assertEqual((trace.cycles[-1].stalls, trace.cycles[-1].flushes), (1, 1))

    def test_rr_branch_reads_both_alu_and_load_results_after_wb(self):
        suffix = "\nbeq $t0,$zero,skip\nor $t1,$at,$at\nskip: nop"
        alu = self.run_program("sub $t0,$at,$at" + suffix, "$at=1", forwarding=True, stage="RR")
        load = self.run_program("lw $t0,0($zero)" + suffix, "$at=1", forwarding=True, stage="RR")
        self.assertEqual(alu.cycles[-1].stalls, 3)
        self.assertEqual(load.cycles[-1].stalls, 3)
        self.assertEqual(alu.cycles[-1].registers[9], 0)
        self.assertEqual(load.cycles[-1].registers[9], 0)

    def test_order_preserves_unknown_memory_alias_and_branch_targets(self):
        source = ("add $t2,$t0,$t1\nsw $t2,0($a0)\nlw $s0,0($a1)\n"
                  "beq $zero,$zero,1\nsw $s0,4($a0)\nor $s1,$s0,$zero")
        program, leaders = parse_program(source)
        ordered = schedule(program, leaders, True)
        self.assertEqual([inst.number for inst in ordered], [1, 2, 3, 4, 5, 6])
        trace = self.run_program(source, "$t0=10\n$t1=5", forwarding=True)
        self.assertEqual(trace.cycles[-1].memory, {0: 15})
        self.assertEqual(trace.cycles[-1].registers[17], 15)
        observed = [dep for cycle in trace.cycles for dep in cycle.dependencies]
        self.assertTrue(any(dep.kind == "RAW" and dep.resource == "M[0x00000000]"
                            for dep in observed))

    def test_invalid_input_and_faults(self):
        with self.assertRaisesRegex(ValueError, "Line 1: Unknown register"):
            parse_program("add $t0,$made_up,$t1")
        with self.assertRaisesRegex(ValueError, "Word addresses"):
            parse_initial("", "3=42")
        with self.assertRaisesRegex(ValueError, "fixed at 0"):
            parse_initial("$0=12", "")
        loop = self.run_program("top: beq $zero,$zero,top", limit=9)
        self.assertIn("Stopped at 9 cycles", loop.status)
        fault = self.run_program("lw $t1,2($zero)\nsw $t0,4($zero)", "$t0=12")
        self.assertIn("unaligned", fault.status)
        self.assertEqual(fault.cycles[-1].memory, {})
        overflow = self.run_program("sw $t1,0($zero)\nadd $t0,$t0,$t1\nsw $t1,4($zero)",
                                    "$t0=0x7fffffff\n$t1=1")
        self.assertIn("overflow", overflow.status)
        self.assertEqual(overflow.cycles[-1].memory, {0: 1})

    def test_bracketed_data_memory_and_mixed_register_input(self):
        regs = "$t0 = 100\n$t4 = 2"
        memory = "[100] = 4\n[104] = 50"
        with self.assertRaisesRegex(ValueError, r"Registers, line 3: .*Data memory tab"):
            parse_initial(regs + "\n" + memory, "")
        source = ("# Two initialized words\nstart: lw $t1,0($t0)\n\n"
                  "lw $t2,4($t0)\nadd $t3,$t1,$t2\nsub $t1,$t3,$t2\n"
                  "add $t5,$t1,$t4\nadd $t3,$t1,$t5")
        trace = self.run_program(source, regs, memory)
        self.assertEqual([item.label for item, _ in trace.timeline.values()],
                         ["I1", "I2", "I3", "I4", "I5", "I6"])
        self.assertEqual(trace.cycles[-1].registers[8:14], (100, 4, 50, 10, 2, 6))

    def test_forwarding_matches_reference_screenshot(self):
        source, regs, memory = EXAMPLES["EX-only R-format forwarding"]
        program, leaders = parse_program(source)
        registers, data = parse_initial(regs, memory)
        for code in (program, schedule(program, leaders, forwarding=True)):
            trace = simulate(code, registers, data, forwarding=True)
            self.assertEqual(len(trace.cycles) - 1, 13)
            self.assertEqual(trace.cycles[-1].stalls, 3)
            self.assertEqual(trace.timeline[6][1],
                             {7: "IF", 8: "ID*", 9: "ID*", 10: "ID",
                              11: "EX", 12: "MEM", 13: "WB"})
            self.assertIn("I2 MEM → I3 EX forwards $t2 = 50.", trace.cycles[6].events)
            self.assertIn("I3 EX → I4 EX forwards $t3 = 54.", trace.cycles[7].events)
            self.assertFalse(any("forwards" in event for event in trace.cycles[11].events))
            self.assertEqual(trace.cycles[-1].registers[8:14], (100, 4, 50, 10, 2, 6))


if __name__ == "__main__":
    unittest.main()
