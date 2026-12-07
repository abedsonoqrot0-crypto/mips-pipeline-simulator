"""Parser, instruction scheduler, and five-stage MIPS pipeline."""

from dataclasses import dataclass, field
import re

STAGES = ("IF", "ID", "EX", "MEM", "WB")
BRANCH_POLICIES = ("Always taken", "Always not taken")
BRANCH_HARDWARE = {"Without extra hardware (EX)": "EX", "With extra hardware (RR)": "RR"}
MODES = {
    "Stalls only": (False, False),
    "Forwarding": (True, False),
    "Reordering": (False, True),
    "Forwarding + reordering": (True, True),
}
REGISTER_NAMES = (
    "zero", "at", "v0", "v1", "a0", "a1", "a2", "a3",
    "t0", "t1", "t2", "t3", "t4", "t5", "t6", "t7",
    "s0", "s1", "s2", "s3", "s4", "s5", "s6", "s7",
    "t8", "t9", "k0", "k1", "gp", "sp", "fp", "ra",
)
ALU = {"add", "sub", "and", "or", "slt"}
MEMORY = {"lw", "sw"}
MASK = 0xFFFFFFFF


def register_name(index):
    return "$" + REGISTER_NAMES[index]


def register_number(text):
    if text.startswith("$"):
        name = text[1:].lower()
        if name.isdecimal() and 0 <= int(name) < 32:
            return int(name)
        if name == "s8":
            return 30
        if name in REGISTER_NAMES:
            return REGISTER_NAMES.index(name)
    raise ValueError(f"Unknown register {text!r}")


def number(text):
    if re.fullmatch(r"[+-]?[0-9]+", text):
        return int(text, 10)
    if re.fullmatch(r"[+-]?0[xX][0-9a-fA-F]+", text):
        return int(text, 16)
    raise ValueError(f"Expected a decimal or hexadecimal integer, got {text!r}")


def signed(value):
    value &= MASK
    return value if value < 0x80000000 else value - 0x100000000


def word(value):
    if not -0x80000000 <= value <= MASK:
        raise ValueError("A word must fit in 32 bits")
    return signed(value)


@dataclass(frozen=True)
class Instruction:
    op: str
    number: int
    text: str
    rs: int = 0
    rt: int = 0
    rd: int = 0
    offset: int = 0
    target: int = 0

    @property
    def label(self):
        return f"I{self.number}"

    @property
    def reads(self):
        if self.op in ALU or self.op in {"beq", "sw"}:
            return {self.rs, self.rt} - {0}
        return {self.rs} - {0} if self.op == "lw" else set()

    @property
    def writes(self):
        return {self.rd} if self.rd else set()

def parse_program(source):
    labels, rows = {}, []
    leaders = {0}
    for line, raw in enumerate(source.splitlines(), 1):
        body = raw.split("#", 1)[0].strip()
        while label := re.match(r"^([A-Za-z_][A-Za-z_0-9]*):\s*", body):
            name = label[1].lower()
            if name in labels:
                raise ValueError(f"Line {line}: duplicate label {name!r}")
            labels[name] = len(rows)
            leaders.add(len(rows))
            body = body[label.end():]
        if body:
            rows.append((line, body))
    if not rows:
        raise ValueError("Enter at least one instruction")

    instructions = []
    for pc, (line, body) in enumerate(rows):
        instruction_number = pc + 1
        try:
            mnemonic, *tail = body.split(maxsplit=1)
            op = mnemonic.lower()
            args = [arg.strip() for arg in tail[0].split(",")] if tail else []
            expected = 3 if op in ALU or op == "beq" else 2 if op in MEMORY else 0
            if op not in ALU | MEMORY | {"beq", "nop"}:
                raise ValueError(f"Unsupported instruction {op!r}")
            if len(args) != expected or any(not arg for arg in args):
                raise ValueError(f"{op} expects {expected} operands")
            if op in ALU:
                rd, rs, rt = map(register_number, args)
                inst = Instruction(op, instruction_number, body, rs=rs, rt=rt, rd=rd)
            elif op in MEMORY:
                reg = register_number(args[0])
                address = re.fullmatch(r"([^()]+)\(\s*(\$\w+)\s*\)", args[1])
                if not address:
                    raise ValueError("Use a word address such as 12($t0)")
                offset = number(address[1].strip())
                if not -32768 <= offset <= 32767:
                    raise ValueError("Memory offset must fit in 16 signed bits")
                inst = Instruction(op, instruction_number, body, rs=register_number(address[2]),
                                   rt=reg if op == "sw" else 0,
                                   rd=reg if op == "lw" else 0, offset=offset)
            elif op == "beq":
                rs, rt = map(register_number, args[:2])
                dest = args[2].lower()
                if dest in labels:
                    target = labels[dest]
                    displacement = target - pc - 1
                else:
                    displacement = number(dest) if re.match(r"^[+-]?\d", dest) else None
                    if displacement is None:
                        raise ValueError(f"Unknown branch label {args[2]!r}")
                    target = pc + 1 + displacement
                if not -32768 <= displacement <= 32767 or not 0 <= target <= len(rows):
                    raise ValueError("Branch target is out of range")
                inst = Instruction(op, instruction_number, body, rs=rs, rt=rt, target=target)
                leaders.update((target, pc + 1))
            else:
                inst = Instruction(op, instruction_number, body)
        except ValueError as error:
            raise ValueError(f"Line {line}: {error}") from None
        instructions.append(inst)
    return instructions, leaders


def parse_initial(register_text, memory_text):
    registers, memory = [0] * 32, {}
    for title, source in (("Registers", register_text), ("Memory", memory_text)):
        for line, raw in enumerate(source.splitlines(), 1):
            body = raw.split("#", 1)[0].strip()
            if not body:
                continue
            try:
                name, value = (part.strip() for part in body.split("=", 1))
                bracketed = re.fullmatch(r"\[\s*([^\[\]]+?)\s*\]", name)
                if title == "Registers" and (bracketed or re.match(r"^[+-]?\d", name)):
                    raise ValueError(f"Put memory assignment {name!r} in the Data memory tab")
                if title == "Memory" and name.startswith("$"):
                    raise ValueError(f"Put register assignment {name!r} in the Registers tab")
                value = word(number(value))
                if title == "Registers":
                    index = register_number(name)
                    if index == 0 and value:
                        raise ValueError("$zero is fixed at 0")
                    registers[index] = value
                else:
                    addr = word(number(bracketed[1].strip() if bracketed else name)) & MASK
                    if addr % 4:
                        raise ValueError("Word addresses must be a multiple of 4")
                    memory[addr] = value
            except ValueError as error:
                detail = str(error) if "=" in body else "Use name = value"
                raise ValueError(f"{title}, line {line}: {detail}") from None
    return registers, memory


@dataclass(frozen=True)
class Dependency:
    kind: str
    first: str
    second: str
    resource: str


class DependencyTracker:
    def __init__(self):
        self.writers = {}
        self.readers = {}

    def observe(self, label, reads, writes):
        results = []
        for resource in sorted(reads):
            if resource in self.writers:
                results.append(Dependency("RAW", self.writers[resource], label, resource))
        for resource in sorted(writes):
            if resource in self.writers:
                results.append(Dependency("WAW", self.writers[resource], label, resource))
            for reader in self.readers.pop(resource, []):
                results.append(Dependency("WAR", reader, label, resource))
            self.writers[resource] = label
        for resource in sorted(reads - writes):
            self.readers.setdefault(resource, []).append(label)
        return results


def register_dependencies(tracker, label, inst):
    return tracker.observe(label, set(map(register_name, inst.reads)),
                           set(map(register_name, inst.writes)))


def source_dependencies(program):
    tracker = DependencyTracker()
    return [dep for inst in program
            for dep in register_dependencies(tracker, inst.label, inst)]


def must_preserve(first, second, between):
    if (first.writes & (second.reads | second.writes)
            or first.reads & second.writes):
        return True
    if first.op not in MEMORY or second.op not in MEMORY:
        return False
    same_base = first.rs == second.rs and all(first.rs not in inst.writes for inst in between)
    return not (same_base and first.offset != second.offset)


def waits_for_operand(producer_op, age, bypass_to_ex, rr_wait):
    """Check a producer at EX (1), MEM (2), or WB (3) during the consumer's RR."""
    if age > 3:
        return False
    if not bypass_to_ex:
        return True
    if producer_op == "lw":
        return age == 1
    if age == 2:
        return True
    # A dependency first encountered just after its EX bypass window waits
    # through WB. Other operands can still use the write-first register file.
    return age == 3 and age - rr_wait == 2


def earliest_decode(inst, current_cycle, last_write, forwarding):
    first_cycle = cycle = current_cycle + 1
    producers = [last_write[reg] for reg in inst.reads & last_write.keys()]
    while producers:
        if not any(waits_for_operand(op, cycle - when, forwarding, cycle - first_cycle)
                   for when, op in producers):
            break
        cycle += 1
    return cycle


def schedule(program, leaders, forwarding):
    """Fill data-hazard gaps with ready instructions inside a basic block."""
    ordered = []
    starts = sorted(leaders | {len(program)})
    for start, end in zip(starts, starts[1:]):
        block = program[start:end]
        if block and block[-1].op == "beq":
            branch = block[-1:]
            block = block[:-1]
        else:
            branch = []
        pending = list(range(len(block)))
        predecessors = [
            {older for older in range(index)
             if must_preserve(block[older], inst, block[older + 1:index])}
            for index, inst in enumerate(block)
        ]
        last_write = {}
        issued = set()
        decode_cycle = 0
        while pending:
            candidates = []
            for index in pending:
                inst = block[index]
                if not predecessors[index] <= issued:
                    continue
                earliest = earliest_decode(inst, decode_cycle, last_write, forwarding)
                candidates.append((earliest, index))
            decode_cycle, index = min(candidates)
            pending.remove(index)
            issued.add(index)
            inst = block[index]
            ordered.append(inst)
            if inst.rd:
                last_write[inst.rd] = (decode_cycle, inst.op)
        ordered.extend(branch)
    return ordered


@dataclass
class InFlight:
    serial: int
    inst: Instruction
    pc: int
    predicted_next: int
    values: dict = field(default_factory=dict)
    rr_start: int = 0
    result: int = 0
    address: int = 0
    store_value: int = 0

    @property
    def label(self):
        return self.inst.label


@dataclass
class Cycle:
    stages: dict
    registers: tuple
    memory: dict
    events: list
    dependencies: list
    stalls: int
    flushes: int
    completed: int


@dataclass
class Trace:
    program: list
    timeline: dict = field(default_factory=dict)
    cycles: list = field(default_factory=list)
    status: str = "Complete"


def execute_ex(item, values):
    inst = item.inst
    if inst.op in {"beq", "nop"}:
        return
    a, b = values(inst.rs), values(inst.rt)
    if inst.op in MEMORY:
        item.address = (a + inst.offset) & MASK
        item.store_value = b
    elif inst.op in ALU:
        if inst.op == "add" or inst.op == "sub":
            result = a + b if inst.op == "add" else a - b
            if not -0x80000000 <= result <= 0x7FFFFFFF:
                raise ValueError("signed arithmetic overflow")
        elif inst.op == "and":
            result = signed(a & b)
        elif inst.op == "or":
            result = signed(a | b)
        else:
            result = int(a < b)
        item.result = result


def simulate(program, registers, memory, forwarding=False,
             branch_policy="Always not taken", branch_stage="EX", limit=500):
    predict_taken = branch_policy == "Always taken"
    registers, memory = list(registers), dict(memory)
    registers[0] = 0
    trace = Trace(program)
    trace.cycles.append(Cycle({}, tuple(registers), dict(memory), [], [], 0, 0, 0))
    pc = serial = stalls = flushes = completed = 0
    decode = execute = access = writeback = None
    reg_tracker, mem_tracker = DependencyTracker(), DependencyTracker()
    data_bubble = False

    while (pc < len(program) or any((decode, execute, access, writeback))):
        cycle = len(trace.cycles)
        if cycle > limit:
            trace.status = f"Stopped at {limit} cycles (possible loop)"
            break
        stages, events, dependencies = {}, [], []
        fault = False
        redirect = None

        def mark(stage, item, token=None):
            text = token or stage
            detail = " · flushed" if text.startswith("FL_") else " · stall" if text == "ID*" else ""
            stages[stage] = f"{item.label}  {item.inst.text}{detail}"
            trace.timeline[item.serial][1][cycle] = text

        def resolve_branch(item, values):
            taken = values(item.inst.rs) == values(item.inst.rt)
            next_pc = item.inst.target if taken else item.pc + 1
            outcome = "taken" if taken else "not taken"
            events.append(f"{item.label} BEQ resolves in {branch_stage}: {outcome}. "
                          f"Next PC = 0x{4 * next_pc:08X}.")
            if item.predicted_next != next_pc:
                events.append(f"{item.label} mispredicted. Younger instructions flushed.")
                return next_pc
            return None

        if data_bubble:
            stages["EX"] = "Bubble · data stall"
        data_bubble = False

        if writeback:
            mark("WB", writeback)
            completed += 1
            if writeback.inst.rd:
                reg = writeback.inst.rd
                registers[reg] = writeback.result
                events.append(f"{writeback.label} WB writes {register_name(reg)} = {writeback.result}.")

        if access:
            mark("MEM", access)
            op, address = access.inst.op, access.address
            if op in MEMORY:
                if address % 4:
                    fault = True
                    trace.status = f"{access.label}: unaligned word address 0x{address:08X}"
                    access = execute = None
                else:
                    resource = f"M[0x{address:08X}]"
                    if op == "lw":
                        access.result = memory.get(address, 0)
                        events.append(f"{access.label} MEM reads {resource} = {access.result}.")
                        dependencies += mem_tracker.observe(access.label, {resource}, set())
                    else:
                        memory[address] = access.store_value
                        events.append(f"{access.label} MEM writes {resource} = {access.store_value}.")
                        dependencies += mem_tracker.observe(access.label, set(), {resource})

        if execute and not fault:
            mark("EX", execute)

            def ex_value(reg):
                if forwarding and reg:
                    if access and access.inst.rd == reg:
                        producer, stage = (access, "EX") if access.inst.op in ALU else (None, "")
                    elif writeback and writeback.inst.rd == reg and writeback.inst.op == "lw":
                        producer, stage = writeback, "MEM"
                    else:
                        producer, stage = None, ""
                    if producer:
                        message = (f"{producer.label} {stage} → {execute.label} EX "
                                   f"forwards {register_name(reg)} = {producer.result}.")
                        if message not in events:
                            events.append(message)
                        return producer.result
                return execute.values.get(reg, 0)

            try:
                inst = execute.inst
                if inst.op == "beq" and branch_stage == "EX":
                    redirect = resolve_branch(execute, ex_value)
                else:
                    execute_ex(execute, ex_value)
                if inst.op in MEMORY:
                    events.append(f"{execute.label} ALU computes address 0x{execute.address:08X}.")
                elif inst.op in ALU:
                    events.append(f"{execute.label} ALU produces {execute.result}.")
            except ValueError as error:
                trace.status = f"{execute.label}: {error}"
                fault = True
                execute = None

        fetched = next_execute = None
        if fault:
            if decode:
                mark("ID", decode, "FL_RR")
            events.append(trace.status + ". Younger instructions discarded.")
            pc = len(program)
        else:
            blocked = []
            if redirect is not None and decode:
                mark("ID", decode, "FL_RR")
                events.append(f"{decode.label} flushed from RR (wrong branch path).")
            elif decode:
                inst = decode.inst
                if not decode.rr_start:
                    decode.rr_start = cycle
                producers = (execute, access, writeback)
                bypass_to_ex = forwarding and (inst.op != "beq" or branch_stage == "EX")
                for reg in sorted(inst.reads):
                    for age, producer in enumerate(producers, 1):
                        if producer and producer.inst.rd == reg:
                            if waits_for_operand(producer.inst.op, age, bypass_to_ex,
                                                 cycle - decode.rr_start):
                                blocked.append((reg, producer))
                            break
                mark("ID", decode, "ID*" if blocked else None)
                if blocked:
                    stalls += 1
                    data_bubble = True
                    stages["IF"] = "Held · PC unchanged"
                    detail = ", ".join(f"{register_name(reg)} from {item.label}" for reg, item in blocked)
                    events.append(f"{decode.label} RAW stall on {detail}. IF and RR held, bubble sent to EX.")
                    fetched = decode
                else:
                    next_execute = decode
                    decode.values = {reg: registers[reg] for reg in inst.reads}
                    dependencies += register_dependencies(reg_tracker, decode.label, inst)
                    if inst.op == "beq" and branch_stage == "RR":
                        redirect = resolve_branch(decode, lambda reg: decode.values.get(reg, 0))
            if not blocked and pc < len(program):
                serial += 1
                inst = program[pc]
                predicted_next = inst.target if predict_taken and inst.op == "beq" else pc + 1
                fetched = InFlight(serial, inst, pc, predicted_next)
                trace.timeline[serial] = (fetched, {})
                mark("IF", fetched, "FL_IF" if redirect is not None else None)
                pc = predicted_next
                if redirect is not None:
                    events.append(f"{fetched.label} flushed from IF (wrong branch path).")
                    fetched = None
            if redirect is not None:
                flushes += 1
                pc = redirect
        writeback, access, execute, decode = access, execute, next_execute, fetched
        trace.cycles.append(Cycle(stages, tuple(registers), dict(memory), events,
                                  dependencies, stalls, flushes, completed))
    return trace
