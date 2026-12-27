"""校验《祝福》的实体、关系和证据，并导入 Neo4j。"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from collections import Counter, defaultdict, deque
from pathlib import Path

from config import DATA_DIR, NEO4J_DATABASE, SOURCE_DIR
from neo4j_utils import get_driver, get_session


def read_csv(filename: str) -> list[dict[str, str]]:
    with (DATA_DIR / filename).open("r", encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def load_data() -> dict:
    return {
        "entities": read_csv("entities.csv"),
        "relations": read_csv("relations.csv"),
        "schema": json.loads((DATA_DIR / "schema.json").read_text(encoding="utf-8")),
        "paragraphs": json.loads(
            (SOURCE_DIR / "祝福_paragraphs.json").read_text(encoding="utf-8")
        )["paragraphs"],
    }


def _ensure_dag(edges: set[tuple[str, str]], label: str) -> None:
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
    if visited != len(nodes):
        raise ValueError(f"{label} 存在环")


def validate_data(data: dict) -> dict:
    entities = data["entities"]
    relations = data["relations"]
    schema = data["schema"]
    paragraphs = {p["id"]: p["text"] for p in data["paragraphs"]}

    allowed_nodes = {item["label"] for item in schema["node_types"]}
    allowed_rels = {
        item["type"]: {tuple(pattern) for pattern in item["patterns"]}
        for item in schema["relationship_types"]
    }

    ids: dict[str, dict[str, str]] = {}
    for row in entities:
        if row["id"] in ids:
            raise ValueError(f"实体 ID 重复：{row['id']}")
        if row["label"] not in allowed_nodes:
            raise ValueError(f"未知节点标签：{row['label']}")
        if not row["name"].strip():
            raise ValueError(f"实体缺少名称：{row['id']}")
        if row["evidence_para"] not in paragraphs:
            raise ValueError(f"实体证据段落不存在：{row['id']} {row['evidence_para']}")
        if row["evidence_quote"] not in paragraphs[row["evidence_para"]]:
            raise ValueError(
                f"实体证据句不在段落中：{row['id']} {row['evidence_para']} {row['evidence_quote']}"
            )
        ids[row["id"]] = row

    seen_rels: set[tuple[str, str, str]] = set()
    for row in relations:
        key = (row["source_id"], row["relation"], row["target_id"])
        if key in seen_rels:
            raise ValueError(f"关系重复：{key}")
        seen_rels.add(key)
        if row["source_id"] not in ids or row["target_id"] not in ids:
            raise ValueError(f"关系引用了不存在的实体：{key}")
        if row["relation"] not in allowed_rels:
            raise ValueError(f"未知关系类型：{row['relation']}")
        pair = (ids[row["source_id"]]["label"], ids[row["target_id"]]["label"])
        if pair not in allowed_rels[row["relation"]]:
            raise ValueError(f"关系方向/标签不符合 schema：{key} {pair}")
        if row["evidence_para"] not in paragraphs:
            raise ValueError(f"关系证据段落不存在：{key} {row['evidence_para']}")
        if row["evidence_quote"] not in paragraphs[row["evidence_para"]]:
            raise ValueError(
                f"关系证据句不在段落中：{key} {row['evidence_para']} {row['evidence_quote']}"
            )

    for rel_type in ("PRECEDES", "CAUSES"):
        edges = {
            (row["source_id"], row["target_id"])
            for row in relations
            if row["relation"] == rel_type
        }
        _ensure_dag(edges, rel_type)

    # 结构完整性：每个事件至少属于一个阶段、至少有一个参与者；每个实体至少参与一条关系
    event_ids = {row["id"] for row in entities if row["label"] == "Event"}
    for event_id in event_ids:
        if not any(
            row["source_id"] == event_id and row["relation"] == "BELONGS_TO"
            for row in relations
        ):
            raise ValueError(f"事件没有所属阶段：{event_id}")
        if not any(
            row["target_id"] == event_id and row["relation"] == "PARTICIPATES_IN"
            for row in relations
        ):
            raise ValueError(f"事件没有参与者：{event_id}")
    connected = {row["source_id"] for row in relations} | {
        row["target_id"] for row in relations
    }
    missing = set(ids) - connected
    if missing:
        raise ValueError(f"存在孤立实体：{sorted(missing)}")

    return {
        "nodes": len(entities),
        "relations": len(relations),
        "node_counts": dict(Counter(row["label"] for row in entities)),
        "relation_counts": dict(Counter(row["relation"] for row in relations)),
    }


def load_into_neo4j(data: dict, reset: bool) -> None:
    driver = get_driver()
    try:
        with get_session(driver) as session:
            if reset:
                session.run("MATCH (n) DETACH DELETE n").consume()
                for row in session.run("SHOW CONSTRAINTS YIELD name RETURN name"):
                    session.run(f"DROP CONSTRAINT `{row['name']}` IF EXISTS").consume()
                for row in session.run(
                    "SHOW INDEXES YIELD name, type WHERE type <> 'LOOKUP' RETURN name"
                ):
                    session.run(f"DROP INDEX `{row['name']}` IF EXISTS").consume()
                print("已清空当前演示数据库中的旧数据。")

            for label in ("Character", "Event", "Place", "Object", "Role", "Stage"):
                session.run(
                    f"CREATE CONSTRAINT {label.lower()}_id IF NOT EXISTS "
                    f"FOR (n:{label}) REQUIRE n.id IS UNIQUE"
                ).consume()

            for label in ("Character", "Event", "Place", "Object", "Role", "Stage"):
                rows = []
                for row in data["entities"]:
                    if row["label"] != label:
                        continue
                    item = {
                        "id": row["id"],
                        "name": row["name"],
                        "aliases": [x for x in row["aliases"].split("|") if x],
                        "gender": row["gender"],
                        "description": row["description"],
                        "evidence_para": row["evidence_para"],
                        "evidence_quote": row["evidence_quote"],
                    }
                    if label == "Stage":
                        item["order"] = int(row["id"][1:])
                    rows.append(item)
                session.run(
                    f"""
                    UNWIND $rows AS row
                    MERGE (n:{label} {{id: row.id}})
                    SET n.name = row.name,
                        n.aliases = row.aliases,
                        n.gender = row.gender,
                        n.description = row.description,
                        n.evidence_para = row.evidence_para,
                        n.evidence_quote = row.evidence_quote
                    {"SET n.order = row.order" if label == "Stage" else ""}
                    """,
                    rows=rows,
                ).consume()

            by_type: dict[str, list[dict[str, str]]] = defaultdict(list)
            for row in data["relations"]:
                by_type[row["relation"]].append(row)
            for rel_type, rows in by_type.items():
                session.run(
                    f"""
                    UNWIND $rows AS row
                    MATCH (a {{id: row.source_id}}), (b {{id: row.target_id}})
                    MERGE (a)-[r:{rel_type}]->(b)
                    SET r.evidence_para = row.evidence_para,
                        r.evidence_quote = row.evidence_quote,
                        r.note = row.note
                    {"SET r.role = row.note" if rel_type == "PARTICIPATES_IN" else ""}
                    """,
                    rows=rows,
                ).consume()

            node_count = session.run("MATCH (n) RETURN count(n) AS c").single()["c"]
            rel_count = session.run("MATCH ()-[r]->() RETURN count(r) AS c").single()["c"]
            print(f"导入完成：节点 {node_count} 个，关系 {rel_count} 条。")
    finally:
        driver.close()


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="把《祝福》知识图谱导入本地 Neo4j")
    parser.add_argument("--reset", action="store_true", help="导入前清空演示数据库")
    args = parser.parse_args()

    data = load_data()
    summary = validate_data(data)
    print(
        "[数据校验通过] "
        f"节点 {summary['nodes']} 个，关系 {summary['relations']} 条；"
        f"节点分布 {summary['node_counts']}；关系分布 {summary['relation_counts']}；"
        "全部证据句可在对应段落中找到，PRECEDES/CAUSES 无环。"
    )
    load_into_neo4j(data, reset=args.reset)


if __name__ == "__main__":
    main()
