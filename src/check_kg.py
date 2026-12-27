"""检查《祝福》知识图谱的节点、关系、约束和证据覆盖，并保存摘要。"""

from __future__ import annotations

import json
import sys

from config import NEO4J_DATABASE, OUTPUT_DIR
from load_kg import load_data, validate_data
from neo4j_utils import get_driver, get_session


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    data = load_data()
    expected = validate_data(data)
    driver = get_driver()
    try:
        with get_session(driver) as session:
            version = session.run(
                "CALL dbms.components() YIELD name, versions, edition RETURN name, versions, edition"
            ).single()
            label_counts = {
                row["label"]: row["count"]
                for row in session.run(
                    "MATCH (n) RETURN labels(n)[0] AS label, count(*) AS count ORDER BY label"
                )
            }
            rel_counts = {
                row["type"]: row["count"]
                for row in session.run(
                    "MATCH ()-[r]->() RETURN type(r) AS type, count(*) AS count ORDER BY type"
                )
            }
            constraints = [
                row.data()
                for row in session.run(
                    "SHOW CONSTRAINTS YIELD name, type, labelsOrTypes, properties "
                    "RETURN name, type, labelsOrTypes, properties ORDER BY name"
                )
            ]
            isolated = session.run(
                "MATCH (n) WHERE NOT (n)--() RETURN count(n) AS c"
            ).single()["c"]
            missing_rel_evidence = session.run(
                "MATCH ()-[r]->() WHERE r.evidence_para IS NULL OR r.evidence_quote IS NULL "
                "RETURN count(r) AS c"
            ).single()["c"]
            missing_node_evidence = session.run(
                "MATCH (n) WHERE n.evidence_para IS NULL OR n.evidence_quote IS NULL "
                "RETURN count(n) AS c"
            ).single()["c"]
            events_without_stage = session.run(
                "MATCH (e:Event) WHERE NOT (e)-[:BELONGS_TO]->(:Stage) RETURN count(e) AS c"
            ).single()["c"]
            events_without_participant = session.run(
                "MATCH (e:Event) WHERE NOT (:Character)-[:PARTICIPATES_IN]->(e) RETURN count(e) AS c"
            ).single()["c"]
            sample_roles = [
                row.data()
                for row in session.run(
                    """
                    MATCH (c:Character)-[:HAS_ROLE]->(r:Role)
                    RETURN c.name AS character, r.name AS role
                    ORDER BY c.id, r.id LIMIT 10
                    """
                )
            ]
            sample_causes = [
                row.data()
                for row in session.run(
                    """
                    MATCH (a:Event)-[:CAUSES]->(b:Event)
                    RETURN a.name AS cause, b.name AS effect
                    ORDER BY a.id, b.id
                    """
                )
            ]
            sample_stages = [
                row.data()
                for row in session.run(
                    """
                    MATCH (e:Event)-[:BELONGS_TO]->(s:Stage)
                    RETURN s.name AS stage, s.order AS stageOrder, count(e) AS eventCount
                    ORDER BY stageOrder
                    """
                )
            ]
    finally:
        driver.close()

    checks = {
        "node_counts_match_csv": label_counts == expected["node_counts"],
        "relationship_counts_match_csv": rel_counts == expected["relation_counts"],
        "six_unique_constraints": len(constraints) == 6,
        "no_isolated_nodes": isolated == 0,
        "every_relationship_has_evidence": missing_rel_evidence == 0,
        "every_node_has_evidence": missing_node_evidence == 0,
        "every_event_has_stage": events_without_stage == 0,
        "every_event_has_participant": events_without_participant == 0,
    }
    if not all(checks.values()):
        raise AssertionError(f"作业一检查未通过：{checks}")

    summary = {
        "neo4j": {
            "name": version["name"],
            "versions": version["versions"],
            "edition": version["edition"],
            "database": NEO4J_DATABASE,
        },
        "nodeCounts": label_counts,
        "relationshipCounts": rel_counts,
        "totalNodes": sum(label_counts.values()),
        "totalRelationships": sum(rel_counts.values()),
        "constraints": constraints,
        "checks": checks,
        "samples": {
            "roles": sample_roles,
            "causes": sample_causes,
            "stageEventCounts": sample_stages,
        },
    }
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    out_path = OUTPUT_DIR / "a1_kg_summary.json"
    out_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")

    print("=== 作业一：《祝福》知识图谱构建检查 ===")
    print(f"Neo4j：{version['name']} {', '.join(version['versions'])}（{version['edition']}）")
    print("节点：" + "，".join(f"{k}={v}" for k, v in label_counts.items()) + f"，合计 {sum(label_counts.values())}")
    print("关系：" + "，".join(f"{k}={v}" for k, v in rel_counts.items()) + f"，合计 {sum(rel_counts.values())}")
    print(f"唯一性约束：{len(constraints)} 个；孤立节点：{isolated} 个")
    print(f"缺少证据的关系：{missing_rel_evidence} 条；缺少证据的节点：{missing_node_evidence} 个")
    print(f"无阶段事件：{events_without_stage} 个；无参与者事件：{events_without_participant} 个")
    print("人物身份样例：" + "；".join(f"{r['character']}→{r['role']}" for r in sample_roles[:6]))
    print("因果关系：")
    for row in sample_causes:
        print(f"  {row['cause']} → {row['effect']}")
    print("阶段事件数：" + "；".join(f"{r['stage']}={r['eventCount']}" for r in sample_stages))
    print(f"检查结果：{checks}")
    print(f"摘要已写入：{out_path}")


if __name__ == "__main__":
    main()
