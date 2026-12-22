#!/usr/bin/env python3
"""
OrbitForge knowledge-base verifier.

Checks: counts, unique IDs, schema validity, operator validity, salience range,
static reachability of every rule (can its antecedents ever be satisfied from
user inputs + rule outputs?), and README/doc count consistency.

Usage:  python verify_kb.py          (exit code 0 = OK, 1 = problems found)
"""
import json
import re
import sys
from collections import Counter
from pathlib import Path

from expert_system.knowledge import INPUT_FACTS, KnowledgeBase

ROOT = Path(__file__).parent
MIN_RULES, MIN_FACTS = 100, 300


def reachable_rules(kb: KnowledgeBase):
    """Fixed-point: a fact is obtainable if it is an input or some reachable rule concludes it."""
    obtainable = set(INPUT_FACTS)
    live = set()
    changed = True
    while changed:
        changed = False
        for rule in kb.rules.values():
            if rule.id in live:
                continue
            if all(c.fact_name in obtainable for c in rule.conditions):
                live.add(rule.id)
                for a in rule.actions:
                    if a.fact_name not in obtainable:
                        obtainable.add(a.fact_name)
                changed = True
    return live, obtainable


def main() -> int:
    problems = []
    try:
        kb = KnowledgeBase(str(ROOT / "knowledge_base/facts.json"), str(ROOT / "knowledge_base/rules.json"))
    except ValueError as exc:  # duplicate ids
        print(f"FAIL  {exc}")
        return 1

    print(f"Rules: {kb.rule_count}   Facts: {kb.fact_count}")
    if kb.rule_count < MIN_RULES:
        problems.append(f"only {kb.rule_count} rules (< {MIN_RULES})")
    if kb.fact_count < MIN_FACTS:
        problems.append(f"only {kb.fact_count} facts (< {MIN_FACTS})")

    problems += kb.validate()

    print("\nRules per category:")
    for cat, n in sorted(Counter(r.category for r in kb.rules.values()).items()):
        print(f"  {cat:<18}{n}")

    live, obtainable = reachable_rules(kb)
    dead = [r for r in kb.rules.values() if r.id not in live]
    for r in dead:
        missing = [c.fact_name for c in r.conditions if c.fact_name not in obtainable]
        problems.append(f"{r.id} is unreachable: nothing supplies {missing}")

    # Facts consumed in conditions but never produced and not declared inputs are caught above.
    # Informational: derived facts nothing consumes (outputs for the engineer).
    consumed = {c.fact_name for r in kb.rules.values() for c in r.conditions}
    produced = {a.fact_name for r in kb.rules.values() for a in r.actions}
    print(f"\nDerived facts: {len(produced)}  (consumed by other rules: {len(produced & consumed)})")

    # Documentation consistency
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    for label, actual in (("Production Rules", kb.rule_count), ("Domain Facts", kb.fact_count)):
        pattern = label.replace(" ", "(?:%20| )") + r"-(\d+)-"
        m = re.search(pattern, readme)
        if m and int(m.group(1)) != actual:
            problems.append(f"README badge '{label}' says {m.group(1)} but KB has {actual}")

    if problems:
        print(f"\nFAILED with {len(problems)} problem(s):")
        for p in problems:
            print(f"  - {p}")
        return 1
    print("\nOK: schema valid, IDs unique, every rule reachable, docs in sync.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
