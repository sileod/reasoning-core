from collections import defaultdict
from copy import deepcopy
from dataclasses import dataclass
from itertools import product
import re

from reasoning_core.template import Entry, Task, render_payload
from reasoning_core.tasks.logic_depth import (
    MultistepNLIConfig,
    _rule_instances,
    atom_text,
    case_metadata,
    derivation_rules,
    generate_case,
)


@dataclass(frozen=True)
class GroundStep:
    atom: object
    rule_line: int
    parents: tuple


@dataclass(frozen=True)
class ProofDag:
    steps: frozenset

    @property
    def size(self):
        return len(self.steps)

    def signature(self):
        return tuple(sorted(
            (
                _atom_key(step.atom),
                step.rule_line,
                tuple(_atom_key(parent) for parent in step.parents),
            )
            for step in self.steps
        ))


@dataclass(frozen=True)
class TraceResult:
    depth: int
    size: int
    traces: tuple
    truncated: bool = False

    @property
    def unique(self):
        return not self.truncated and len(self.traces) == 1

    @property
    def answer(self):
        return self.traces[0] if self.unique else None


def _atom_key(atom):
    return atom.pred, atom.args, atom.sign


def atom_code(atom):
    """Compact, parser-independent rendering for proof traces."""
    sign = "" if atom.sign else "!"
    return f"{sign}{atom.pred}({', '.join(atom.args)})"


def _merge_dags(dags, step):
    by_atom = {}
    for dag in dags:
        for existing in dag.steps:
            previous = by_atom.get(existing.atom)
            if previous is not None and previous != existing:
                return None
            by_atom[existing.atom] = existing
    previous = by_atom.get(step.atom)
    if previous is not None and previous != step:
        return None
    by_atom[step.atom] = step
    return ProofDag(frozenset(by_atom.values()))


def _add_candidate(table, atom, depth, dag, max_candidates):
    candidates = table[atom][depth]
    signature = dag.signature()
    if any(candidate.signature() == signature for candidate in candidates):
        return False
    candidates.append(dag)
    candidates.sort(key=lambda candidate: (candidate.size, candidate.signature()))
    truncated = len(candidates) > max_candidates
    del candidates[max_candidates:]
    return truncated


def _ordered_steps(dag, target, facts):
    by_atom = {step.atom: step for step in dag.steps}
    ordered, seen = [], set()

    def visit(atom):
        if atom in facts or atom in seen:
            return
        step = by_atom[atom]
        for parent in step.parents:
            visit(parent)
        seen.add(atom)
        ordered.append(step)

    visit(target)
    return ordered


def render_trace(dag, target, theory, source):
    facts = set(theory.facts)
    steps = _ordered_steps(dag, target, facts)
    step_ids = {step.atom: i for i, step in enumerate(steps)}
    lines = []
    for step in steps:
        supports = [
            str(source[parent]) if parent in facts else f"@{step_ids[parent]}"
            for parent in step.parents
        ]
        conclusion = atom_text(step.atom, theory.domain_pack)
        lines.append(
            f"{step.rule_line}: {' '.join(supports) or '-'} => {conclusion}"
        )
    return "\n".join(lines)


def canonical_trace(theory, res, source, target, max_depth=None, max_candidates=128):
    """Return canonical minimum-depth, minimum-step proof traces for ``target``.

    Candidates are proof DAGs, so a derived fact reused by several later steps is
    emitted once. If the bounded search truncates, the result is marked ambiguous
    and generation rejects it rather than claiming a false unique answer.
    """
    if max_candidates < 2:
        raise ValueError("max_candidates must be at least 2")
    if target not in res.derivations:
        return None

    target_depth = res.derivations[target].depth
    max_depth = target_depth if max_depth is None else min(int(max_depth), target_depth)
    if max_depth < target_depth:
        return None

    facts = set(theory.facts)
    table = defaultdict(lambda: defaultdict(list))
    for fact in theory.facts:
        if fact in source:
            table[fact][0].append(ProofDag(frozenset()))

    instances = [
        (source[rule], head, parents)
        for rule in theory.rules
        if rule in source
        for head, parents in _rule_instances(rule, res.closure)
        if head not in facts
    ]

    truncated = False
    for depth in range(1, max_depth + 1):
        for rule_line, head, parents in instances:
            choices = []
            for parent in parents:
                options = [
                    (parent_depth, dag)
                    for parent_depth, dags in table[parent].items()
                    if parent_depth < depth
                    for dag in dags
                ]
                if not options:
                    break
                choices.append(options)
            else:
                combinations = product(*choices) if choices else [()]
                for combination in combinations:
                    parent_depths = [item[0] for item in combination]
                    if 1 + max(parent_depths, default=0) != depth:
                        continue
                    step = GroundStep(head, rule_line, tuple(parents))
                    dag = _merge_dags([item[1] for item in combination], step)
                    if dag is not None:
                        truncated |= _add_candidate(
                            table, head, depth, dag, max_candidates
                        )

    candidates = table[target].get(target_depth, ())
    if not candidates:
        return None
    size = min(candidate.size for candidate in candidates)
    traces = tuple(sorted({
        render_trace(candidate, target, theory, source)
        for candidate in candidates
        if candidate.size == size
    }))
    return TraceResult(target_depth, size, traces, truncated)


def shortest_traces(theory, res, source, target, size, budget=200_000):
    """Every proof of ``target`` with ``size`` steps, rendered; None when a shorter one exists or the
    search exceeds ``budget``.

    ``canonical_trace`` only compares proofs of minimum depth, but chaining the same facts in another
    order often gives a deeper proof with as many steps.
    """
    facts = set(theory.facts)
    ways = defaultdict(list)
    for rule in theory.rules:
        for head, parents in _rule_instances(rule, res.closure):
            if head not in facts:
                ways[head].append(GroundStep(head, source[rule], tuple(parents)))
    found, stack = [], [((target,), {})]
    while stack:
        budget -= 1
        if budget < 0:
            return None
        todo, steps = stack.pop()
        if not todo:
            found.append(steps)
        elif len(steps) + len(todo) <= size:
            head, rest = todo[0], todo[1:]
            for step in ways[head]:
                new = [p for p in dict.fromkeys(step.parents) if p not in facts and p not in steps
                       and p != head and p not in rest]
                stack.append((rest + tuple(new), {**steps, head: step}))

    def grounded(steps):
        known, left = set(facts), dict(steps)
        while ready := [head for head, step in left.items() if known.issuperset(step.parents)]:
            known.update(ready)
            for head in ready:
                del left[head]
        return not left

    proofs = [steps for steps in found if grounded(steps)]
    if any(len(steps) < size for steps in proofs):
        return None
    return sorted({
        render_trace(ProofDag(frozenset(steps.values())), target, theory, source) for steps in proofs
    })


def normalize_trace(text):
    return "\n".join(
        "".join(line.split())
        for line in str(text).strip().splitlines()
        if line.strip()
    )


def parse_trace(text):
    """[(rule, inputs, conclusion)] in the order written, or None when a line does not parse."""
    steps = []
    for line in (line for line in str(text).splitlines() if line.strip()):
        match = re.match(
            r"^\s*(?:@?\d+\s*[:.]\s*(?=\d+\s*:))?"  # a line label before the rule
            r"(?:rule\s*:?\s*)?\[?(\d+)\]?\s*:\s*"
            r"(?:inputs?\s*:?\s*)?(.*?)\s*(?:=>|->|→)\s*(.+?)\s*$",
            line,
            flags=re.IGNORECASE,
        )
        if not match:
            return None
        steps.append((int(match.group(1)), re.findall(r"@?\d+", match.group(2)), match.group(3)))
    return steps


def same_conclusion(answer, gold):
    """Same names, predicate and negation, in the same order; a few extra words are allowed ("becomes active")."""
    words = lambda text: re.findall(r"[\w-]+", text.casefold())
    got, want = words(answer), [w for w in words(gold) if w not in {"is", "a", "an"}]
    if len(got) > len(words(gold)) + 3 or got.count("not") != want.count("not"):
        return False
    rest = iter(got)
    return all(word in rest for word in want)


def same_trace(answer, gold):
    """Whether two proofs have the same steps. Independent steps, and a rule's inputs, may come in any order."""
    answer, gold = parse_trace(answer), parse_trace(gold)
    if not answer or not gold or len(answer) != len(gold):
        return False
    position = {}  # answer step -> the gold step it matches
    for i, (rule, inputs, conclusion) in enumerate(answer):
        inputs = sorted(f"@{position.get(int(x[1:]))}" if x[0] == "@" else x for x in inputs)
        for j, (gold_rule, gold_inputs, gold_conclusion) in enumerate(gold):
            if (j not in position.values() and rule == gold_rule and inputs == sorted(gold_inputs)
                    and same_conclusion(conclusion, gold_conclusion)):
                position[i] = j
                break
        else:
            return False
    return True


class LogicDerivation(Task):
    summary = "Produce a canonical forward proof trace for a logical target."
    task_version = 3  # any shortest proof is accepted

    def __init__(self, config=None):
        super().__init__(config=config or MultistepNLIConfig())
        self.balancing_key_ratio = 1 / 3
        self._case_state = {}

    def generate_entry(self):
        for _ in range(300):
            trial_state = deepcopy(self._case_state)
            case, key = generate_case(
                self.config,
                ("entailment", "contradiction"),
                trial_state,
            )
            if not case:
                continue

            trace = canonical_trace(
                case.theory,
                case.res,
                case.source,
                case.target,
                max_depth=case.derivation.depth,
            )
            if trace is None or trace.truncated:
                continue
            valid = shortest_traces(case.theory, case.res, case.source, case.target, trace.size)
            if valid is None:
                continue

            self._case_state = trial_state
            rules = derivation_rules(case.target, case.res.derivations)
            meta = case_metadata(case, key)
            meta.target = atom_text(case.target, case.theory.domain_pack) + "."
            meta.proof_depth = trace.depth
            meta.proof_steps = trace.size
            meta.valid_traces = valid
            meta.uses_binary = any(
                len(atom.args) == 2 for atom in case.support_atoms | {case.target}
            )
            meta.uses_signed = any(not rule.head.sign for rule in rules)
            meta.uses_composition = any("composition" in rule.shape for rule in rules)
            meta.payload = {
                "premise": "\n".join(
                    f"{i}: {line}" for i, line in enumerate(case.lines)
                ),
                "target": meta.target,
            }
            return Entry(meta, trace.traces[0])

        raise RuntimeError("could not generate a logic_derivation example")

    def render_prompt(self, meta):
        return (
            f"{render_payload(meta.payload)}\n\n"
            "Give a shortest derivation, one `rule: inputs => conclusion` line per step.\n"
            "rule and inputs are premise numbers; an input can also be @k, the conclusion of step k (first step: @0).\n"
            "Word conclusions like the premises."
        )

    def score_answer(self, answer, entry):
        valid = entry.metadata.get("valid_traces") or [entry.answer]  # absent from version 2 rows
        return float(any(same_trace(answer, gold) for gold in valid))

    def balancing_key(self, problem):
        meta = problem.metadata
        return (
            meta.domain_pack,
            min(meta.proof_depth, 4),
            min(meta.proof_steps, 6),
            meta.uses_binary,
            meta.uses_signed,
            meta.uses_composition,
        )
