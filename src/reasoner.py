"""一个小型 Datalog 推理器：半朴素前向推理 + 分层否定。

只实现本作业需要的正规则、等值连接和分层否定，不追求通用 Datalog 引擎的
全部功能。这样代码短，规则和每一轮新增事实都能直接核对。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, Iterable, Iterator, List, Optional, Set, Tuple


Fact = Tuple[str, ...]
Relation = Set[Fact]


@dataclass(frozen=True)
class Literal:
    pred: str
    args: Tuple[str, ...]
    negated: bool = False


@dataclass(frozen=True)
class Rule:
    name: str
    head: str
    head_args: Tuple[str, ...]
    body: Tuple[Literal, ...]
    description: str = ""

    def formula(self) -> str:
        def atom(lit: Literal) -> str:
            prefix = "not " if lit.negated else ""
            return f"{prefix}{lit.pred}({', '.join(lit.args)})"

        return f"{self.head}({', '.join(self.head_args)}) :- " + ", ".join(atom(lit) for lit in self.body)


class DatalogReasoner:
    def __init__(self) -> None:
        self.relations: Dict[str, Relation] = {}
        self.provenance: Dict[Tuple[str, Fact], str] = {}
        self.rule_stats: Dict[str, int] = {}
        self.iteration_log: List[dict] = []

    def add_facts(self, pred: str, facts: Iterable[Fact]) -> None:
        self.relations.setdefault(pred, set()).update(facts)

    @staticmethod
    def _unify(pattern: Tuple[str, ...], fact: Fact, binding: Dict[str, str]) -> Optional[Dict[str, str]]:
        new_binding = dict(binding)
        for var, value in zip(pattern, fact):
            if var == "_":
                continue
            if var in new_binding:
                if new_binding[var] != value:
                    return None
            else:
                new_binding[var] = value
        return new_binding

    def _match_body(
        self,
        body: Tuple[Literal, ...],
        index: int,
        relations: Dict[str, Relation],
        binding: Dict[str, str],
        override_index: Optional[int] = None,
        override_facts: Optional[Relation] = None,
    ) -> Iterator[Dict[str, str]]:
        if index == len(body):
            yield binding
            return

        literal = body[index]
        if literal.negated:
            for var in literal.args:
                if var != "_" and var not in binding:
                    raise ValueError(f"否定文字中的变量未绑定：{literal}")
            relation = relations.get(literal.pred, set())
            matched = any(
                self._unify(literal.args, fact, binding) is not None for fact in relation
            )
            if not matched:
                yield from self._match_body(
                    body, index + 1, relations, binding, override_index, override_facts
                )
            return

        relation = (
            override_facts
            if override_index == index and override_facts is not None
            else relations.get(literal.pred, set())
        )
        for fact in relation:
            new_binding = self._unify(literal.args, fact, binding)
            if new_binding is not None:
                yield from self._match_body(
                    body, index + 1, relations, new_binding, override_index, override_facts
                )

    def _eval_rule(
        self,
        rule: Rule,
        relations: Dict[str, Relation],
        override_index: Optional[int] = None,
        override_facts: Optional[Relation] = None,
    ) -> Relation:
        results: Relation = set()
        for binding in self._match_body(
            rule.body, 0, relations, {}, override_index, override_facts
        ):
            results.add(tuple(binding[var] for var in rule.head_args))
        return results

    def _commit_new_facts(
        self,
        rule: Rule,
        candidates: Relation,
        new_facts: Dict[str, Relation],
    ) -> int:
        existing = self.relations.get(rule.head, set())
        fresh = candidates - existing
        if fresh:
            new_facts.setdefault(rule.head, set()).update(fresh)
            self.rule_stats[rule.name] = self.rule_stats.get(rule.name, 0) + len(fresh)
            for fact in fresh:
                self.provenance.setdefault((rule.head, fact), rule.name)
        return len(fresh)

    def _apply_new_facts(self, new_facts: Dict[str, Relation]) -> None:
        for pred, facts in new_facts.items():
            self.relations.setdefault(pred, set()).update(facts)

    def evaluate_positive_stratum(
        self,
        rules: List[Rule],
        idb_preds: Set[str],
        stratum_name: str,
    ) -> None:
        """半朴素求值：第 1 轮用全部已知事实，之后每轮只用上一轮新增事实。"""
        if any(lit.negated for rule in rules for lit in rule.body):
            raise ValueError("正规则层不应包含否定文字")

        iteration = 0
        delta: Dict[str, Relation] = {}
        while True:
            iteration += 1
            new_facts: Dict[str, Relation] = {}
            rule_counts: Dict[str, int] = {}

            for rule in rules:
                if iteration == 1:
                    candidates = self._eval_rule(rule, self.relations)
                else:
                    candidates: Relation = set()
                    for index, literal in enumerate(rule.body):
                        if literal.negated or literal.pred not in idb_preds:
                            continue
                        delta_relation = delta.get(literal.pred, set())
                        if not delta_relation:
                            continue
                        candidates |= self._eval_rule(
                            rule,
                            self.relations,
                            override_index=index,
                            override_facts=delta_relation,
                        )
                rule_counts[rule.name] = self._commit_new_facts(rule, candidates, new_facts)

            self._apply_new_facts(new_facts)
            added = sum(len(facts) for facts in new_facts.values())
            self.iteration_log.append(
                {
                    "stratum": stratum_name,
                    "iteration": iteration,
                    "ruleNewFacts": rule_counts,
                    "newFacts": added,
                }
            )
            if added == 0:
                break
            delta = new_facts

    def evaluate_stratified_rule(self, rule: Rule, stratum_name: str) -> None:
        """非递归的含否定规则：在低层关系已经稳定后求值一次。"""
        new_facts: Dict[str, Relation] = {}
        candidates = self._eval_rule(rule, self.relations)
        added = self._commit_new_facts(rule, candidates, new_facts)
        self._apply_new_facts(new_facts)
        self.iteration_log.append(
            {
                "stratum": stratum_name,
                "iteration": 1,
                "ruleNewFacts": {rule.name: added},
                "newFacts": added,
            }
        )
