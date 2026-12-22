"""
OrbitForge Rule-Based Inference Engine.

Provides:
- WorkingMemory: Fact store with provenance (user, deduced, kb, default), confidence, and accessors.
- InferenceEngine:
    * Forward Chaining: Match-Resolve-Act cycle until quiescence or max iterations.
    * Conflict Resolution Strategy:
        1. Salience (Priority) - higher salience fires first
        2. Specificity - rules with more condition clauses fire first
        3. Recency / Definition Order - earlier defined rules break remaining ties
    * Backward Chaining: Goal-directed recursive reasoning to verify hypotheses and detect missing facts.
    * Execution Tracer: Full audit trail of evaluation, activations, firings, deductions, and explanations.
"""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Dict, List, Optional, Set, Tuple
import ast
import copy
import math
import operator

from expert_system.knowledge import KnowledgeBase, Rule, Fact, Condition, Action


# Facts asserted automatically (source="default") when forward chaining starts,
# unless the caller already supplied them.
DEFAULT_FACTS: Dict[str, Any] = {"mission_status": "in_design"}

_BIN_OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
            ast.Div: operator.truediv, ast.Pow: operator.pow}
_FUNCS = {"asin": math.asin, "sqrt": math.sqrt, "min": min, "max": max, "round": round, "abs": abs}
_CONSTS = {"pi": math.pi}


def evaluate_formula(expr: str, wm: "WorkingMemory") -> Any:
    """
    Safely evaluates an arithmetic formula whose names refer to working-memory facts.
    Only numbers, + - * / **, unary minus, and the whitelisted functions are allowed.
    """
    def _eval(node):
        if isinstance(node, ast.Expression):
            return _eval(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
            return node.value
        if isinstance(node, ast.BinOp) and type(node.op) in _BIN_OPS:
            return _BIN_OPS[type(node.op)](_eval(node.left), _eval(node.right))
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
            return -_eval(node.operand)
        if isinstance(node, ast.Name):
            if node.id in _CONSTS:
                return _CONSTS[node.id]
            val = wm.get_value(node.id)
            if val is None or isinstance(val, bool) or not isinstance(val, (int, float)):
                raise ValueError(f"fact '{node.id}' is missing or non-numeric")
            return val
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in _FUNCS:
            return _FUNCS[node.func.id](*[_eval(a) for a in node.args])
        raise ValueError(f"unsupported expression element: {ast.dump(node)[:60]}")

    return _eval(ast.parse(expr, mode="eval"))


@dataclass
class TraceStep:
    """Represents a discrete step in the inference reasoning trace."""
    step_number: int
    rule_id: str
    rule_name: str
    category: str
    salience: int
    matched_conditions: List[Dict[str, Any]]
    deduced_actions: List[Dict[str, Any]]
    rationale: str
    timestamp: str = field(default_factory=lambda: datetime.now().strftime("%H:%M:%S.%f")[:-3])
    suppressed_actions: List[Dict[str, Any]] = field(default_factory=list)


@dataclass
class WorkingMemory:
    """Fact base holding active assertions with provenance and audit metadata."""
    facts: Dict[str, Fact] = field(default_factory=dict)

    def set(self, name: str, value: Any, category: str = "general", unit: Optional[str] = None,
            description: str = "", source: str = "user") -> Fact:
        fact_id = f"wm_{name}"
        fact = Fact(
            id=fact_id,
            category=category,
            name=name,
            value=value,
            unit=unit,
            description=description,
            source=source
        )
        self.facts[name] = fact
        return fact

    def get_value(self, name: str, default: Any = None) -> Any:
        fact = self.facts.get(name)
        return fact.value if fact is not None else default

    def get_fact(self, name: str) -> Optional[Fact]:
        return self.facts.get(name)

    def has(self, name: str) -> bool:
        return name in self.facts

    def to_dict(self) -> Dict[str, Any]:
        return {name: f.value for name, f in self.facts.items()}

    def clear(self) -> None:
        self.facts.clear()

    def clone(self) -> "WorkingMemory":
        new_wm = WorkingMemory()
        for k, v in self.facts.items():
            new_wm.facts[k] = Fact.from_dict(v.to_dict())
        return new_wm


class InferenceEngine:
    """Genuine Rule-Based Expert System Inference Engine supporting Forward and Backward Chaining."""

    def __init__(self, knowledge_base: KnowledgeBase):
        self.kb = knowledge_base
        self.working_memory = WorkingMemory()
        self.trace: List[TraceStep] = []
        self.fired_rules: List[str] = []

    def reset(self) -> None:
        """Resets working memory and execution trace."""
        self.working_memory.clear()
        self.trace.clear()
        self.fired_rules.clear()

    # =========================================================================
    # CONFLICT RESOLUTION
    # =========================================================================
    def resolve_conflicts(self, conflict_set: List[Rule]) -> List[Rule]:
        """
        Sorts the conflict set according to the documented multi-tier strategy:
        1. Salience (Priority) - Descending (higher first)
        2. Specificity (Condition Count) - Descending (more specific first)
        3. Rule ID / Stable Definition Order - Ascending
        """
        return sorted(
            conflict_set,
            key=lambda r: (-r.salience, -r.specificity, r.id)
        )

    # =========================================================================
    # FORWARD CHAINING
    # =========================================================================
    def evaluate_rule(self, rule: Rule, wm: WorkingMemory) -> Tuple[bool, List[Dict[str, Any]]]:
        """Evaluates whether all conditions of a rule are satisfied in working memory."""
        matched_details = []
        for cond in rule.conditions:
            current_val = wm.get_value(cond.fact_name)
            is_satisfied = cond.evaluate(current_val)
            matched_details.append({
                "fact_name": cond.fact_name,
                "required_op": cond.operator,
                "required_val": cond.value,
                "current_val": current_val,
                "satisfied": is_satisfied
            })
            if not is_satisfied:
                return False, matched_details
        return True, matched_details

    def apply_defaults(self) -> None:
        """Asserts DEFAULT_FACTS that the caller has not supplied (source='default')."""
        for name, value in DEFAULT_FACTS.items():
            if not self.working_memory.has(name):
                self.working_memory.set(name, value, category="general", source="default",
                                        description="Default assumption")

    def _resolve_action_value(self, action: Action) -> Any:
        """Returns the literal action value, or evaluates {'formula': ...} against working memory."""
        if isinstance(action.value, dict) and "formula" in action.value:
            return evaluate_formula(action.value["formula"], self.working_memory)
        return action.value

    def _is_suppressed(self, rule: Rule, fact_name: str, new_value: Any) -> bool:
        """
        Overwrite protection: a rule may not silently downgrade a conclusion that a
        strictly higher-salience rule already asserted with a different value.
        """
        existing = self.working_memory.get_fact(fact_name)
        if existing is None or not existing.source.startswith("rule:") or existing.value == new_value:
            return False
        prior = self.kb.get_rule(existing.source.split("rule:")[1])
        return prior is not None and prior.salience > rule.salience

    def forward_chain(self, max_iterations: int = 100, apply_defaults: bool = True) -> Dict[str, Any]:
        """
        Executes Forward Chaining Match-Resolve-Act cycle until quiescence.
        Returns a summary report of the reasoning process.
        """
        if apply_defaults:
            self.apply_defaults()

        iteration = 0
        conflict_set: List[Rule] = [None]  # sentinel: quiescence is unproven until a cycle finds nothing
        rules_fired_this_run: Set[str] = set()
        skipped: List[Dict[str, Any]] = []

        while iteration < max_iterations:
            iteration += 1
            conflict_set = []

            # 1. Match Phase: Find all eligible rules whose conditions match WM and have not fired
            for rule in self.kb.rules.values():
                if rule.id in rules_fired_this_run:
                    continue
                satisfied, _ = self.evaluate_rule(rule, self.working_memory)
                if satisfied:
                    conflict_set.append(rule)

            # Quiescence check
            if not conflict_set:
                break

            # 2. Resolve Phase: Apply conflict resolution strategy
            resolved_set = self.resolve_conflicts(conflict_set)
            rule_to_fire = resolved_set[0]  # Take top priority rule

            # 3. Act Phase: Execute actions of the selected rule
            satisfied, matched_details = self.evaluate_rule(rule_to_fire, self.working_memory)
            deduced_details = []
            suppressed_details = []

            for action in rule_to_fire.actions:
                try:
                    value = self._resolve_action_value(action)
                except (ValueError, ZeroDivisionError, OverflowError, TypeError) as exc:
                    skipped.append({"rule_id": rule_to_fire.id, "fact_name": action.fact_name, "error": str(exc)})
                    suppressed_details.append({**action.to_dict(), "reason": f"formula error: {exc}"})
                    continue
                if not action.overwrite and self.working_memory.has(action.fact_name):
                    suppressed_details.append({**action.to_dict(), "value": value,
                                               "reason": "default estimate not applied: fact already known"})
                    continue
                if self._is_suppressed(rule_to_fire, action.fact_name, value):
                    suppressed_details.append({**action.to_dict(), "value": value,
                                               "reason": "higher-salience rule already asserted a different value"})
                    continue
                self.working_memory.set(
                    name=action.fact_name,
                    value=value,
                    category=action.category,
                    unit=action.unit,
                    description=action.description,
                    source=f"rule:{rule_to_fire.id}"
                )
                deduced_details.append({**action.to_dict(), "value": value})

            rules_fired_this_run.add(rule_to_fire.id)
            self.fired_rules.append(rule_to_fire.id)

            # Record Trace Step
            step = TraceStep(
                step_number=len(self.trace) + 1,
                rule_id=rule_to_fire.id,
                rule_name=rule_to_fire.name,
                category=rule_to_fire.category,
                salience=rule_to_fire.salience,
                matched_conditions=matched_details,
                deduced_actions=deduced_details,
                rationale=rule_to_fire.rationale,
                suppressed_actions=suppressed_details,
            )
            self.trace.append(step)

        return {
            "iterations": iteration,
            "fired_count": len(rules_fired_this_run),
            "fired_rules": [t.rule_id for t in self.trace if t.rule_id in rules_fired_this_run],
            "trace_length": len(self.trace),
            "quiescence_reached": len(conflict_set) == 0,
            "suppressed_count": sum(len(t.suppressed_actions) for t in self.trace),
            "errors": skipped,
        }

    # =========================================================================
    # BACKWARD CHAINING
    # =========================================================================
    def backward_chain(self, target_fact: str, target_value: Any = None,
                       visited_goals: Optional[Set[str]] = None,
                       depth: int = 0, max_depth: int = 15,
                       condition: Optional[Condition] = None) -> Dict[str, Any]:
        """
        Goal-directed Backward Chaining.
        Evaluates whether a target hypothesis is true or can be proven from the rules.
        Identifies missing facts needed to prove the goal.

        The goal is "target_fact == target_value" (or "target_fact exists" when target_value is None).
        Internally a full Condition (any operator) can be passed so that rule antecedents such as
        ">=", "<=", "in" or "!=" are verified against the actual value, not merely its presence.
        """
        if visited_goals is None:
            visited_goals = set()
        if condition is None:
            condition = Condition(target_fact, "==", target_value) if target_value is not None else None

        def matches(value: Any) -> bool:
            if condition is None:
                return value is not None
            return condition.evaluate(value)

        if condition is not None and condition.operator != "==":
            goal_key = f"{target_fact} {condition.operator} {condition.value}"
        else:
            goal_key = f"{target_fact}=={target_value}" if target_value is not None else target_fact
        if goal_key in visited_goals or depth > max_depth:
            return {
                "success": False,
                "reason": "Circular dependency or maximum search depth exceeded",
                "target_fact": target_fact,
                "target_value": target_value,
                "subproofs": [],
                "missing_facts": []
            }
        visited_goals.add(goal_key)

        # 1. Check if goal is already asserted in working memory
        if self.working_memory.has(target_fact):
            curr_val = self.working_memory.get_value(target_fact)
            if matches(curr_val):
                return {
                    "success": True,
                    "target_fact": target_fact,
                    "target_value": target_value,
                    "source": "working_memory",
                    "proven_value": curr_val,
                    "subproofs": [],
                    "missing_facts": []
                }
            return {
                "success": False,
                "target_fact": target_fact,
                "target_value": target_value,
                "source": "working_memory_contradiction",
                "proven_value": curr_val,
                "reason": (f"Working memory has value '{curr_val}', contradictory to target "
                           f"'{condition.operator if condition else '=='} "
                           f"{condition.value if condition else target_value}'"),
                "subproofs": [],
                "missing_facts": []
            }

        # 2. Search for rules that conclude this target fact (with a matching literal value)
        candidate_rules = []
        for rule in self.kb.rules.values():
            for action in rule.actions:
                if action.fact_name != target_fact:
                    continue
                if isinstance(action.value, dict) and "formula" in action.value:
                    candidate_rules.append(rule)  # computed value: cannot pre-check, accept as candidate
                    break
                if matches(action.value):
                    candidate_rules.append(rule)
                    break

        if not candidate_rules:
            # Target is an atomic fact or unsupported deduction
            return {
                "success": False,
                "target_fact": target_fact,
                "target_value": target_value,
                "source": "unsupported_hypothesis",
                "reason": "No rule derives this fact; must be provided by user",
                "missing_facts": [target_fact],
                "subproofs": []
            }

        # Resolve candidates by salience and specificity
        candidate_rules = self.resolve_conflicts(candidate_rules)
        missing_facts_accumulator = set()
        subproofs = []

        for rule in candidate_rules:
            all_subgoals_proven = True
            rule_subproofs = []

            for cond in rule.conditions:
                # Recursively evaluate the full condition (operator included) as a subgoal
                cond_result = self.backward_chain(
                    target_fact=cond.fact_name,
                    target_value=cond.value if cond.operator == "==" else None,
                    visited_goals=visited_goals.copy(),
                    depth=depth + 1,
                    max_depth=max_depth,
                    condition=cond
                )
                rule_subproofs.append({"condition": cond.to_dict(), "proof": cond_result})

                if not cond_result["success"]:
                    all_subgoals_proven = False
                    if cond_result.get("source") != "working_memory_contradiction":
                        missing_facts_accumulator.add(cond.fact_name)
                    for mf in cond_result.get("missing_facts", []):
                        missing_facts_accumulator.add(mf)
                    break

            if all_subgoals_proven:
                proven_value = next((a.value for a in rule.actions if a.fact_name == target_fact), None)
                # Successfully proved goal via this rule!
                return {
                    "success": True,
                    "target_fact": target_fact,
                    "target_value": target_value,
                    "source": f"rule:{rule.id}",
                    "rule_id": rule.id,
                    "rule_name": rule.name,
                    "rationale": rule.rationale,
                    "proven_value": proven_value,
                    "subproofs": rule_subproofs,
                    "missing_facts": []
                }

            subproofs.append({
                "rule_id": rule.id,
                "rule_name": rule.name,
                "subgoals": rule_subproofs
            })

        return {
            "success": False,
            "target_fact": target_fact,
            "target_value": target_value,
            "reason": "Could not satisfy antecedent conditions for any candidate rule",
            "candidate_rules_evaluated": [r.id for r in candidate_rules],
            "missing_facts": sorted(list(missing_facts_accumulator)),
            "subproofs": subproofs
        }

    # =========================================================================
    # EXPLANATION FACILITY
    # =========================================================================
    def explain_fact(self, fact_name: str) -> Dict[str, Any]:
        """Provides 'Why / How' explanation for a given fact in working memory."""
        fact = self.working_memory.get_fact(fact_name)
        if not fact:
            return {"exists": False, "message": f"Fact '{fact_name}' is not currently asserted in working memory."}

        if fact.source.startswith("rule:"):
            rule_id = fact.source.split("rule:")[1]
            rule = self.kb.get_rule(rule_id)
            trace_entry = next((t for t in self.trace if t.rule_id == rule_id), None)

            return {
                "exists": True,
                "name": fact.name,
                "value": fact.value,
                "unit": fact.unit,
                "source_type": "deduced_by_rule",
                "rule_id": rule_id,
                "rule_name": rule.name if rule else "Unknown",
                "salience": rule.salience if rule else None,
                "rationale": rule.rationale if rule else "",
                "matched_conditions": trace_entry.matched_conditions if trace_entry else [],
                "explanation_text": f"Deduction was made because Rule '{rule.name if rule else rule_id}' fired based on antecedent parameters: {rule.rationale if rule else ''}"
            }
        else:
            return {
                "exists": True,
                "name": fact.name,
                "value": fact.value,
                "unit": fact.unit,
                "source_type": fact.source,
                "explanation_text": f"This parameter was provided directly by the user or default configuration specification."
            }
