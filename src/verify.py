"""独立复算并核对《祝福》知识图谱与推理结果。"""

from __future__ import annotations

import json
import sys
from collections import defaultdict, deque

from config import OUTPUT_DIR, RUN_ID
from load_kg import load_data, validate_data
from neo4j_utils import get_driver, get_session


def closure(edges: set[tuple[str, str]]) -> set[tuple[str, str]]:
    """独立求传递闭包：对每个起点做 BFS，包含直接边。"""
    graph: dict[str, set[str]] = defaultdict(set)
    nodes: set[str] = set()
    for a, b in edges:
        graph[a].add(b)
        nodes.add(a)
        nodes.add(b)
    result: set[tuple[str, str]] = set()
    for start in nodes:
        queue = deque(graph[start])
        seen: set[str] = set()
        while queue:
            node = queue.popleft()
            if node in seen:
                continue
            seen.add(node)
            result.add((start, node))
            queue.extend(graph[node] - seen)
    return result


def is_dag(edges: set[tuple[str, str]]) -> bool:
    nodes = {x for edge in edges for x in edge}
    graph: dict[str, set[str]] = defaultdict(set)
    indegree = {node: 0 for node in nodes}
    for a, b in edges:
        if b not in graph[a]:
            graph[a].add(b)
            indegree[b] += 1
    queue = deque(node for node, degree in indegree.items() if degree == 0)
    visited = 0
    while queue:
        node = queue.popleft()
        visited += 1
        for nxt in graph[node]:
            indegree[nxt] -= 1
            if indegree[nxt] == 0:
                queue.append(nxt)
    return visited == len(nodes)


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    data = load_data()
    base_summary = validate_data(data)
    a1 = json.loads((OUTPUT_DIR / "a1_kg_summary.json").read_text(encoding="utf-8"))
    a2 = json.loads((OUTPUT_DIR / "a2_reasoning_results.json").read_text(encoding="utf-8"))

    entities = {row["id"]: row for row in data["entities"]}
    relations = data["relations"]
    paragraphs = {p["id"]: p["text"] for p in data["paragraphs"]}

    def edges(rel_type: str) -> set[tuple[str, str]]:
        return {
            (row["source_id"], row["target_id"])
            for row in relations
            if row["relation"] == rel_type
        }

    precedes = edges("PRECEDES")
    causes = edges("CAUSES")
    parent = edges("PARENT_OF")
    spouse = edges("SPOUSE_OF")
    participates = edges("PARTICIPATES_IN")
    occurs_at = edges("OCCURS_AT")

    expected_before = closure(precedes | causes)
    expected_causes_closure = closure(causes)
    expected_involved = {
        (character, event2)
        for character, event in participates
        for event2 in {b for a, b in expected_causes_closure if a == event}
    }
    expected_mother_in_law = {
        (mother, wife)
        for mother, husband in parent
        for husband2, wife in spouse
        if husband == husband2 and entities[mother]["gender"] == "女"
    }
    expected_father_in_law = {
        (father, wife)
        for father, husband in parent
        for husband2, wife in spouse
        if husband == husband2 and entities[father]["gender"] == "男"
    }
    expected_visited = {
        (character, place)
        for character, event in participates
        for event2, place in occurs_at
        if event == event2
    }

    actual_before = {(r["earlier"], r["later"]) for r in a2["before"]}
    actual_causes_closure = {(r["cause"], r["effect"]) for r in a2["causesClosure"]}
    actual_involved = {(r["character"], r["event"]) for r in a2["involvedInChain"]}
    actual_mother_in_law = {
        (r["motherInLaw"], r["daughterInLaw"]) for r in a2["motherInLaw"]
    }
    actual_father_in_law = {
        (r["fatherInLaw"], r["daughterInLaw"]) for r in a2["fatherInLaw"]
    }
    actual_visited = {(r["character"], r["place"]) for r in a2["visited"]}

    evidence_ok = all(
        row["evidence_para"] in paragraphs
        and row["evidence_quote"] in paragraphs[row["evidence_para"]]
        for row in data["entities"] + relations
    )

    driver = get_driver()
    try:
        with get_session(driver) as session:
            def db_pairs(query: str, a: str, b: str) -> set[tuple[str, str]]:
                return {(row[a], row[b]) for row in session.run(query)}

            db_before = db_pairs(
                "MATCH (a:Event)-[:BEFORE]->(b:Event) RETURN a.id AS a, b.id AS b",
                "a",
                "b",
            )
            db_causes_closure = db_pairs(
                "MATCH (a:Event)-[:CAUSES_CLOSURE]->(b:Event) RETURN a.id AS a, b.id AS b",
                "a",
                "b",
            )
            db_involved = db_pairs(
                "MATCH (c:Character)-[:INVOLVED_IN_CHAIN]->(e:Event) RETURN c.id AS c, e.id AS e",
                "c",
                "e",
            )
            db_mother_in_law = db_pairs(
                "MATCH (m:Character)-[:MOTHER_IN_LAW]->(w:Character) RETURN m.id AS m, w.id AS w",
                "m",
                "w",
            )
            db_father_in_law = db_pairs(
                "MATCH (f:Character)-[r]->(w:Character) WHERE type(r) = 'FATHER_IN_LAW' "
                "RETURN f.id AS f, w.id AS w",
                "f",
                "w",
            )
            db_visited = db_pairs(
                "MATCH (c:Character)-[:VISITED]->(p:Place) RETURN c.id AS c, p.id AS p",
                "c",
                "p",
            )
            run_node = session.run(
                "MATCH (r:ReasoningRun {runId: $runId}) RETURN properties(r) AS props",
                runId=RUN_ID,
            ).single()
            run_props = run_node["props"] if run_node else None
            derived_rule_props = [
                row.data()
                for row in session.run(
                    """
                    MATCH ()-[r]->()
                    WHERE type(r) IN ['BEFORE', 'CAUSES_CLOSURE', 'INVOLVED_IN_CHAIN',
                                      'MOTHER_IN_LAW', 'FATHER_IN_LAW', 'VISITED']
                    RETURN type(r) AS type, count(*) AS count,
                           count(CASE WHEN r.rule IS NULL THEN 1 END) AS missingRule,
                           count(CASE WHEN r.runId <> $runId THEN 1 END) AS wrongRun
                    ORDER BY type
                    """,
                    runId=RUN_ID,
                )
            ]
    finally:
        driver.close()

    checks = {
        "base_counts_match_csv": (
            a1["nodeCounts"] == base_summary["node_counts"]
            and a1["relationshipCounts"] == base_summary["relation_counts"]
        ),
        "evidence_quotes_match_source": evidence_ok,
        "precedes_is_dag": is_dag(precedes),
        "causes_is_dag": is_dag(causes),
        "before_matches_independent_closure": actual_before == expected_before,
        "causes_closure_matches_independent_closure": actual_causes_closure
        == expected_causes_closure,
        "involved_matches_independent_rule": actual_involved == expected_involved,
        "mother_in_law_matches_independent_rule": actual_mother_in_law
        == expected_mother_in_law,
        "father_in_law_matches_independent_rule": actual_father_in_law
        == expected_father_in_law,
        "visited_matches_independent_join": actual_visited == expected_visited,
        "neo4j_before_matches_json": db_before == actual_before,
        "neo4j_causes_closure_matches_json": db_causes_closure == actual_causes_closure,
        "neo4j_involved_matches_json": db_involved == actual_involved,
        "neo4j_mother_in_law_matches_json": db_mother_in_law == actual_mother_in_law,
        "neo4j_father_in_law_matches_json": db_father_in_law == actual_father_in_law,
        "neo4j_visited_matches_json": db_visited == actual_visited,
        "run_node_counts_match": (
            run_props is not None
            and run_props.get("beforeCount") == len(actual_before)
            and run_props.get("causesClosureCount") == len(actual_causes_closure)
            and run_props.get("involvedCount") == len(actual_involved)
            and run_props.get("motherInLawCount") == len(actual_mother_in_law)
            and run_props.get("fatherInLawCount") == len(actual_father_in_law)
            and run_props.get("visitedCount") == len(actual_visited)
        ),
        "derived_relationships_have_rule_and_run": all(
            row["missingRule"] == 0 and row["wrongRun"] == 0 for row in derived_rule_props
        ),
        "no_self_before": all(a != b for a, b in actual_before),
        "no_self_causes_closure": all(a != b for a, b in actual_causes_closure),
        "no_self_involved": all(c != e for c, e in actual_involved),
    }
    if not all(checks.values()):
        raise AssertionError(f"最终校验未通过：{checks}")

    report = {
        "checks": checks,
        "expectedCounts": {
            "before": len(expected_before),
            "causes_closure": len(expected_causes_closure),
            "involved_in_chain": len(expected_involved),
            "mother_in_law": len(expected_mother_in_law),
            "father_in_law": len(expected_father_in_law),
            "visited": len(expected_visited),
        },
        "actualCounts": {
            "before": len(actual_before),
            "causes_closure": len(actual_causes_closure),
            "involved_in_chain": len(actual_involved),
            "mother_in_law": len(actual_mother_in_law),
            "father_in_law": len(actual_father_in_law),
            "visited": len(actual_visited),
        },
        "neo4jDerivedRelationshipCounts": derived_rule_props,
        "runNode": run_props,
    }
    out_path = OUTPUT_DIR / "verification_report.json"
    out_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    print("=== 最终独立校验 ===")
    for name, ok in checks.items():
        print(f"  [{'PASS' if ok else 'FAIL'}] {name}")
    print("期望计数：" + json.dumps(report["expectedCounts"], ensure_ascii=False))
    print("实际计数：" + json.dumps(report["actualCounts"], ensure_ascii=False))
    print(f"校验报告已写入：{out_path}")


if __name__ == "__main__":
    main()
