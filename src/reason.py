"""作业二：在《祝福》知识图谱上运行半朴素前向推理，并把派生关系写回 Neo4j。"""

from __future__ import annotations

import json
import sys
from collections import defaultdict

from config import NEO4J_DATABASE, OUTPUT_DIR, RUN_ID
from neo4j_utils import get_driver, get_session
from reasoner import DatalogReasoner, Literal, Rule


def build_rules() -> list[Rule]:
    return [
        Rule(
            "R1a",
            "before",
            ("X", "Y"),
            (Literal("precedes", ("X", "Y")),),
            "直接时间先后进入 before",
        ),
        Rule(
            "R1b",
            "before",
            ("X", "Y"),
            (Literal("causes", ("X", "Y")),),
            "因果蕴含时间先后",
        ),
        Rule(
            "R1c",
            "before",
            ("X", "Z"),
            (
                Literal("before", ("X", "Y")),
                Literal("precedes", ("Y", "Z")),
            ),
            "在已知先后链后再接一条直接先后边",
        ),
        Rule(
            "R1d",
            "before",
            ("X", "Z"),
            (
                Literal("before", ("X", "Y")),
                Literal("causes", ("Y", "Z")),
            ),
            "在已知先后链后再接一条因果边",
        ),
        Rule(
            "R2a",
            "causes_closure",
            ("X", "Y"),
            (Literal("causes", ("X", "Y")),),
            "直接因果进入因果闭包",
        ),
        Rule(
            "R2b",
            "causes_closure",
            ("X", "Z"),
            (
                Literal("causes_closure", ("X", "Y")),
                Literal("causes", ("Y", "Z")),
            ),
            "因果链传递",
        ),
        Rule(
            "R3a",
            "involved_in_chain",
            ("X", "E2"),
            (
                Literal("participates", ("X", "E1")),
                Literal("causes", ("E1", "E2")),
            ),
            "人物参与上游事件，上游事件导致下游事件",
        ),
        Rule(
            "R3b",
            "involved_in_chain",
            ("X", "E3"),
            (
                Literal("involved_in_chain", ("X", "E2")),
                Literal("causes", ("E2", "E3")),
            ),
            "沿因果链继续传播人物关联",
        ),
        Rule(
            "R4a",
            "mother_in_law",
            ("M", "W"),
            (
                Literal("parent", ("M", "H")),
                Literal("spouse", ("H", "W")),
                Literal("female", ("M",)),
            ),
            "丈夫的母亲是妻子的婆婆",
        ),
        Rule(
            "R4b",
            "father_in_law",
            ("F", "W"),
            (
                Literal("parent", ("F", "H")),
                Literal("spouse", ("H", "W")),
                Literal("male", ("F",)),
            ),
            "丈夫的父亲是妻子的公公",
        ),
        Rule(
            "R5",
            "visited",
            ("X", "P"),
            (
                Literal("participates", ("X", "E")),
                Literal("occurs_at", ("E", "P")),
            ),
            "人物参与的事件发生地，推断人物到访过该地",
        ),
    ]


def load_edb(session) -> dict:
    def pairs(query: str, a: str, b: str) -> set[tuple[str, str]]:
        return {(row[a], row[b]) for row in session.run(query)}

    characters = {
        row["id"] for row in session.run("MATCH (n:Character) RETURN n.id AS id")
    }
    events = {row["id"] for row in session.run("MATCH (n:Event) RETURN n.id AS id")}
    places = {row["id"] for row in session.run("MATCH (n:Place) RETURN n.id AS id")}
    objects = {row["id"] for row in session.run("MATCH (n:Object) RETURN n.id AS id")}
    roles = {row["id"] for row in session.run("MATCH (n:Role) RETURN n.id AS id")}
    stages = {row["id"] for row in session.run("MATCH (n:Stage) RETURN n.id AS id")}
    genders = {
        row["id"]: row["gender"]
        for row in session.run("MATCH (n:Character) RETURN n.id AS id, n.gender AS gender")
    }
    return {
        "characters": characters,
        "events": events,
        "places": places,
        "objects": objects,
        "roles": roles,
        "stages": stages,
        "female": {(cid,) for cid, gender in genders.items() if gender == "女"},
        "male": {(cid,) for cid, gender in genders.items() if gender == "男"},
        "parent": pairs(
            "MATCH (a:Character)-[:PARENT_OF]->(b:Character) RETURN a.id AS a, b.id AS b",
            "a",
            "b",
        ),
        "spouse": pairs(
            "MATCH (a:Character)-[:SPOUSE_OF]->(b:Character) RETURN a.id AS a, b.id AS b",
            "a",
            "b",
        ),
        "works_for": pairs(
            "MATCH (a:Character)-[:WORKS_FOR]->(b:Character) RETURN a.id AS a, b.id AS b",
            "a",
            "b",
        ),
        "introduced_by": pairs(
            "MATCH (a:Character)-[:INTRODUCED_BY]->(b:Character) RETURN a.id AS a, b.id AS b",
            "a",
            "b",
        ),
        "has_role": pairs(
            "MATCH (a:Character)-[:HAS_ROLE]->(b:Role) RETURN a.id AS a, b.id AS b",
            "a",
            "b",
        ),
        "participates": pairs(
            "MATCH (a:Character)-[:PARTICIPATES_IN]->(b:Event) RETURN a.id AS a, b.id AS b",
            "a",
            "b",
        ),
        "occurs_at": pairs(
            "MATCH (a:Event)-[:OCCURS_AT]->(b:Place) RETURN a.id AS a, b.id AS b",
            "a",
            "b",
        ),
        "involves": pairs(
            "MATCH (a:Event)-[:INVOLVES_OBJECT]->(b:Object) RETURN a.id AS a, b.id AS b",
            "a",
            "b",
        ),
        "precedes": pairs(
            "MATCH (a:Event)-[:PRECEDES]->(b:Event) RETURN a.id AS a, b.id AS b",
            "a",
            "b",
        ),
        "causes": pairs(
            "MATCH (a:Event)-[:CAUSES]->(b:Event) RETURN a.id AS a, b.id AS b",
            "a",
            "b",
        ),
        "belongs_to": pairs(
            "MATCH (a:Event)-[:BELONGS_TO]->(b:Stage) RETURN a.id AS a, b.id AS b",
            "a",
            "b",
        ),
    }


def materialize(
    session,
    before: set[tuple[str, str]],
    causes_closure: set[tuple[str, str]],
    involved: set[tuple[str, str]],
    mother_in_law: set[tuple[str, str]],
    father_in_law: set[tuple[str, str]],
    visited: set[tuple[str, str]],
    iterations: int,
) -> dict[str, int]:
    derived_types = [
        "BEFORE",
        "CAUSES_CLOSURE",
        "INVOLVED_IN_CHAIN",
        "MOTHER_IN_LAW",
        "FATHER_IN_LAW",
        "VISITED",
    ]
    session.run(
        "MATCH ()-[r]->() WHERE type(r) IN $types DELETE r",
        types=derived_types,
    ).consume()
    session.run("MATCH (n:ReasoningRun) DETACH DELETE n").consume()

    session.run(
        """
        MERGE (r:ReasoningRun {runId: $runId})
        SET r.algorithm = 'semi-naive forward chaining',
            r.iterations = $iterations,
            r.beforeCount = $beforeCount,
            r.causesClosureCount = $causesClosureCount,
            r.involvedCount = $involvedCount,
            r.motherInLawCount = $motherInLawCount,
            r.fatherInLawCount = $fatherInLawCount,
            r.visitedCount = $visitedCount
        """,
        runId=RUN_ID,
        iterations=iterations,
        beforeCount=len(before),
        causesClosureCount=len(causes_closure),
        involvedCount=len(involved),
        motherInLawCount=len(mother_in_law),
        fatherInLawCount=len(father_in_law),
        visitedCount=len(visited),
    ).consume()

    session.run(
        """
        UNWIND $rows AS row
        MATCH (a:Event {id: row.a}), (b:Event {id: row.b})
        MERGE (a)-[r:BEFORE]->(b)
        SET r.rule = 'R1', r.runId = $runId
        """,
        rows=[{"a": a, "b": b} for a, b in sorted(before)],
        runId=RUN_ID,
    ).consume()
    session.run(
        """
        UNWIND $rows AS row
        MATCH (a:Event {id: row.a}), (b:Event {id: row.b})
        MERGE (a)-[r:CAUSES_CLOSURE]->(b)
        SET r.rule = 'R2', r.runId = $runId
        """,
        rows=[{"a": a, "b": b} for a, b in sorted(causes_closure)],
        runId=RUN_ID,
    ).consume()
    session.run(
        """
        UNWIND $rows AS row
        MATCH (c:Character {id: row.c}), (e:Event {id: row.e})
        MERGE (c)-[r:INVOLVED_IN_CHAIN]->(e)
        SET r.rule = 'R3', r.runId = $runId
        """,
        rows=[{"c": c, "e": e} for c, e in sorted(involved)],
        runId=RUN_ID,
    ).consume()
    session.run(
        """
        UNWIND $rows AS row
        MATCH (m:Character {id: row.m}), (w:Character {id: row.w})
        MERGE (m)-[r:MOTHER_IN_LAW]->(w)
        SET r.rule = 'R4a', r.runId = $runId
        """,
        rows=[{"m": m, "w": w} for m, w in sorted(mother_in_law)],
        runId=RUN_ID,
    ).consume()
    session.run(
        """
        UNWIND $rows AS row
        MATCH (f:Character {id: row.f}), (w:Character {id: row.w})
        MERGE (f)-[r:FATHER_IN_LAW]->(w)
        SET r.rule = 'R4b', r.runId = $runId
        """,
        rows=[{"f": f, "w": w} for f, w in sorted(father_in_law)],
        runId=RUN_ID,
    ).consume()
    session.run(
        """
        UNWIND $rows AS row
        MATCH (c:Character {id: row.c}), (p:Place {id: row.p})
        MERGE (c)-[r:VISITED]->(p)
        SET r.rule = 'R5', r.runId = $runId
        """,
        rows=[{"c": c, "p": p} for c, p in sorted(visited)],
        runId=RUN_ID,
    ).consume()

    return {
        "BEFORE": session.run(
            "MATCH ()-[r:BEFORE]->() RETURN count(r) AS c"
        ).single()["c"],
        "CAUSES_CLOSURE": session.run(
            "MATCH ()-[r:CAUSES_CLOSURE]->() RETURN count(r) AS c"
        ).single()["c"],
        "INVOLVED_IN_CHAIN": session.run(
            "MATCH ()-[r:INVOLVED_IN_CHAIN]->() RETURN count(r) AS c"
        ).single()["c"],
        "MOTHER_IN_LAW": session.run(
            "MATCH ()-[r:MOTHER_IN_LAW]->() RETURN count(r) AS c"
        ).single()["c"],
        "FATHER_IN_LAW": session.run(
            "MATCH ()-[r]->() WHERE type(r) = 'FATHER_IN_LAW' RETURN count(r) AS c"
        ).single()["c"],
        "VISITED": session.run(
            "MATCH ()-[r:VISITED]->() RETURN count(r) AS c"
        ).single()["c"],
    }


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    rules = build_rules()
    driver = get_driver()
    try:
        with get_session(driver) as session:
            edb = load_edb(session)
            reasoner = DatalogReasoner()
            for pred in ("characters", "events", "places", "objects", "roles", "stages"):
                singular = pred[:-1] if pred.endswith("s") else pred
                reasoner.add_facts(singular, {(x,) for x in edb[pred]})
            for pred in (
                "female",
                "male",
                "parent",
                "spouse",
                "works_for",
                "introduced_by",
                "has_role",
                "participates",
                "occurs_at",
                "involves",
                "precedes",
                "causes",
                "belongs_to",
            ):
                reasoner.add_facts(pred, edb[pred])

            idb_preds = {
                "before",
                "causes_closure",
                "involved_in_chain",
                "mother_in_law",
                "father_in_law",
                "visited",
            }
            reasoner.evaluate_positive_stratum(rules, idb_preds, "S0 正规则闭包")

            before = sorted(reasoner.relations.get("before", set()))
            causes_closure = sorted(reasoner.relations.get("causes_closure", set()))
            involved = sorted(reasoner.relations.get("involved_in_chain", set()))
            mother_in_law = sorted(reasoner.relations.get("mother_in_law", set()))
            father_in_law = sorted(reasoner.relations.get("father_in_law", set()))
            visited = sorted(reasoner.relations.get("visited", set()))

            iterations = len(reasoner.iteration_log)
            db_counts = materialize(
                session,
                set(before),
                set(causes_closure),
                set(involved),
                set(mother_in_law),
                set(father_in_law),
                set(visited),
                iterations,
            )

            event_names = {
                row["id"]: row["name"]
                for row in session.run("MATCH (e:Event) RETURN e.id AS id, e.name AS name")
            }
            character_names = {
                row["id"]: row["name"]
                for row in session.run(
                    "MATCH (c:Character) RETURN c.id AS id, c.name AS name"
                )
            }
            place_names = {
                row["id"]: row["name"]
                for row in session.run("MATCH (p:Place) RETURN p.id AS id, p.name AS name")
            }
    finally:
        driver.close()

    result = {
        "algorithm": "半朴素前向推理（semi-naive forward chaining）",
        "runId": RUN_ID,
        "baseFactCounts": {
            "character": len(edb["characters"]),
            "event": len(edb["events"]),
            "place": len(edb["places"]),
            "object": len(edb["objects"]),
            "role": len(edb["roles"]),
            "stage": len(edb["stages"]),
            "parent": len(edb["parent"]),
            "spouse": len(edb["spouse"]),
            "works_for": len(edb["works_for"]),
            "introduced_by": len(edb["introduced_by"]),
            "has_role": len(edb["has_role"]),
            "participates": len(edb["participates"]),
            "occurs_at": len(edb["occurs_at"]),
            "involves": len(edb["involves"]),
            "precedes": len(edb["precedes"]),
            "causes": len(edb["causes"]),
            "belongs_to": len(edb["belongs_to"]),
        },
        "rules": [
            {
                "name": rule.name,
                "formula": rule.formula(),
                "description": rule.description,
            }
            for rule in rules
        ],
        "iterationLog": reasoner.iteration_log,
        "ruleStats": reasoner.rule_stats,
        "derivedCounts": {
            "before": len(before),
            "causes_closure": len(causes_closure),
            "involved_in_chain": len(involved),
            "mother_in_law": len(mother_in_law),
            "father_in_law": len(father_in_law),
            "visited": len(visited),
        },
        "neo4jCounts": db_counts,
        "before": [
            {
                "earlier": a,
                "earlierName": event_names[a],
                "later": b,
                "laterName": event_names[b],
            }
            for a, b in before
        ],
        "causesClosure": [
            {
                "cause": a,
                "causeName": event_names[a],
                "effect": b,
                "effectName": event_names[b],
            }
            for a, b in causes_closure
        ],
        "involvedInChain": [
            {
                "character": c,
                "characterName": character_names[c],
                "event": e,
                "eventName": event_names[e],
            }
            for c, e in involved
        ],
        "motherInLaw": [
            {
                "motherInLaw": m,
                "motherInLawName": character_names[m],
                "daughterInLaw": w,
                "daughterInLawName": character_names[w],
            }
            for m, w in mother_in_law
        ],
        "fatherInLaw": [
            {
                "fatherInLaw": f,
                "fatherInLawName": character_names[f],
                "daughterInLaw": w,
                "daughterInLawName": character_names[w],
            }
            for f, w in father_in_law
        ],
        "visited": [
            {
                "character": c,
                "characterName": character_names[c],
                "place": p,
                "placeName": place_names[p],
            }
            for c, p in visited
        ],
    }
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    out_path = OUTPUT_DIR / "a2_reasoning_results.json"
    out_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")

    print("=== 作业二：《祝福》知识图谱推理实验 ===")
    print(
        "基础事实："
        f"人物 {len(edb['characters'])}，事件 {len(edb['events'])}，地点 {len(edb['places'])}，"
        f"物件 {len(edb['objects'])}，身份 {len(edb['roles'])}，阶段 {len(edb['stages'])}；"
        f"直接先后 {len(edb['precedes'])}，直接因果 {len(edb['causes'])}"
    )
    print("规则：")
    for rule in rules:
        print(f"  {rule.name}: {rule.formula()}")
    print("迭代过程：")
    for entry in reasoner.iteration_log:
        detail = "，".join(
            f"{name}+{count}" for name, count in entry["ruleNewFacts"].items() if count
        )
        if not detail:
            detail = "无新增"
        print(
            f"  [{entry['stratum']}] 第 {entry['iteration']} 轮：{detail}；"
            f"本轮新增 {entry['newFacts']} 条"
        )
    print(
        "派生关系："
        f"BEFORE {len(before)} 条，CAUSES_CLOSURE {len(causes_closure)} 条，"
        f"INVOLVED_IN_CHAIN {len(involved)} 条，MOTHER_IN_LAW {len(mother_in_law)} 条，"
        f"FATHER_IN_LAW {len(father_in_law)} 条，VISITED {len(visited)} 条"
    )
    print(f"Neo4j 写回计数：{db_counts}")
    print("样例：时间闭包")
    for a, b in before:
        if (a, b) in {("E11", "E04"), ("E06", "E04"), ("E01", "E05")}:
            print(f"  {a} {event_names[a]} → {b} {event_names[b]}")
    print("样例：因果闭包")
    for a, b in causes_closure:
        if (a, b) in {("E07", "E09"), ("E16", "E04"), ("E11", "E13")}:
            print(f"  {a} {event_names[a]} → {b} {event_names[b]}")
    print("样例：人物卷入因果链")
    for c, e in involved:
        if c == "C01" and e in {"E08", "E09", "E15", "E17", "E18", "E04"}:
            print(f"  {character_names[c]} → {e} {event_names[e]}")
    print("样例：婆媳关系")
    for m, w in mother_in_law:
        print(f"  {character_names[m]} → {character_names[w]}")
    print("样例：祥林嫂到访地点")
    for c, p in visited:
        if c == "C01":
            print(f"  {character_names[c]} → {place_names[p]}")
    print(f"结果已写入：{out_path}")


if __name__ == "__main__":
    main()
