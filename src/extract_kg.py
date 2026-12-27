"""用 Neo4j GraphRAG + dots3-note-prev 从《祝福》原文抽取候选知识图谱。"""

from __future__ import annotations

import asyncio
import json
import os
import sys
from pathlib import Path

from dotenv import load_dotenv
from neo4j import GraphDatabase
from neo4j_graphrag.components.kg_writer import KGWriter, KGWriterModel
from neo4j_graphrag.embeddings import Embedder
from neo4j_graphrag.experimental.pipeline.kg_builder import SimpleKGPipeline
from neo4j_graphrag.llm import OpenAILLM


ROOT = Path(__file__).resolve().parent.parent
SOURCE_JSON = ROOT / "data" / "source" / "祝福_paragraphs.json"
RAW_OUTPUT = ROOT / "outputs" / "llm_extraction_raw.json"


class DummyEmbedder(Embedder):
    """本实验不做向量检索，只需要一个占位 embedder。"""

    def embed_query(self, text: str) -> list[float]:
        return [0.0]


class JsonKGWriter(KGWriter):
    """把 GraphRAG 抽出的图原样保存为 JSON，后续再校验、校对和导入 Neo4j。"""

    def __init__(self, path: Path):
        self.path = path

    async def run(self, graph, lexical_graph_config=None) -> KGWriterModel:
        data = graph.model_dump() if hasattr(graph, "model_dump") else graph
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        return KGWriterModel(
            status="SUCCESS",
            metadata={
                "statistics": {
                    "node_count": len(data.get("nodes", [])),
                    "relationship_count": len(data.get("relationships", [])),
                }
            },
        )


PROMPT_TEMPLATE = """你是严谨的中文文学知识图谱抽取助手。请从下面带段落编号的《祝福》原文中抽取人物、事件、地点、物件、身份角色和叙事阶段，以及它们之间的关系。

只能使用以下节点类型和关系类型：
{schema}

抽取要求：
1. 只抽取原文明确支持的事实，不补充原文没有的背景知识，不做主观评价。
2. 每个节点必须有 name 属性；每个关系必须有 evidence_para 和 evidence_quote 属性。evidence_para 是段落编号（如 P065），evidence_quote 是原文中支持该关系的短句（不超过 80 字，尽量原样摘录）。
3. 同一人物的不同称呼合并为一个节点：鲁四老爷=四叔；四婶=四太太=四嫂；卫老婆子=卫婆子；贺老六=贺家墺的贺老六。人物节点用最常用的称呼作 name。
4. 事件用简洁的动词短语命名，例如“祥林嫂初到鲁镇做工”“阿毛被狼吃”“祥林嫂捐门槛”。不要把同一件事拆成多个重复事件。
5. PRECEDES 只表示时间先后；CAUSES 只表示原文明确或强暗示的因果/推动关系。不要把单纯先后当成因果。
6. HAS_ROLE 表示人物具有某种身份（如寡妇、女工、母亲、乞丐）；PARTICIPATES_IN 表示人物参与事件；BELONGS_TO 表示事件属于某个叙事阶段。
7. 输出必须是合法 JSON，格式为：
{{"nodes":[{{"id":"n1","label":"Character","properties":{{"name":"祥林嫂"}}}}],"relationships":[{{"type":"PARTICIPATES_IN","start_node_id":"n1","end_node_id":"e1","properties":{{"evidence_para":"P065","evidence_quote":"..."}}}}]}}
8. 不要输出 JSON 以外的任何文字，不要用 Markdown 代码块。

原文：
{text}
"""


def build_text() -> str:
    payload = json.loads(SOURCE_JSON.read_text(encoding="utf-8"))
    return "\n\n".join(f"[{p['id']}] {p['text']}" for p in payload["paragraphs"])


async def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    load_dotenv()

    driver = GraphDatabase.driver(
        os.environ["NEO4J_URI"],
        auth=(os.environ["NEO4J_USER"], os.environ["NEO4J_PASSWORD"]),
    )
    llm = OpenAILLM(
        model_name=os.environ["DOTS_MODEL"],
        base_url=os.environ["DOTS_BASE_URL"],
        api_key=os.environ["DOTS_API_KEY"],
        default_headers={"api-key": os.environ["DOTS_API_KEY"]},
        model_params={
            "max_tokens": 16384,
            "extra_body": {"chat_template_kwargs": {"enable_thinking": False}},
        },
    )
    entities = ["Character", "Event", "Place", "Object", "Role", "Stage"]
    relations = [
        "PARENT_OF",
        "SPOUSE_OF",
        "WORKS_FOR",
        "INTRODUCED_BY",
        "HAS_ROLE",
        "PARTICIPATES_IN",
        "OCCURS_AT",
        "INVOLVES_OBJECT",
        "PRECEDES",
        "CAUSES",
        "BELONGS_TO",
    ]
    potential_schema = [
        ("Character", "PARENT_OF", "Character"),
        ("Character", "SPOUSE_OF", "Character"),
        ("Character", "WORKS_FOR", "Character"),
        ("Character", "INTRODUCED_BY", "Character"),
        ("Character", "HAS_ROLE", "Role"),
        ("Character", "PARTICIPATES_IN", "Event"),
        ("Event", "OCCURS_AT", "Place"),
        ("Event", "INVOLVES_OBJECT", "Object"),
        ("Event", "PRECEDES", "Event"),
        ("Event", "CAUSES", "Event"),
        ("Event", "BELONGS_TO", "Stage"),
    ]
    pipeline = SimpleKGPipeline(
        llm=llm,
        driver=driver,
        embedder=DummyEmbedder(),
        entities=entities,
        relations=relations,
        potential_schema=potential_schema,
        from_file=False,
        text_splitter=None,
        perform_entity_resolution=False,
        on_error="RAISE",
        prompt_template=PROMPT_TEMPLATE,
        kg_writer=JsonKGWriter(RAW_OUTPUT),
        neo4j_database=os.environ.get("NEO4J_DATABASE", "neo4j"),
    )
    text = build_text()
    print(f"输入原文：{len(text)} 字符，{text.count('[P')} 段")
    result = await pipeline.run_async(text=text)
    print("GraphRAG 运行完成：", str(result)[:500])
    data = json.loads(RAW_OUTPUT.read_text(encoding="utf-8"))
    nodes = data.get("nodes", [])
    rels = data.get("relationships", [])
    print(f"原始抽取：节点 {len(nodes)} 个，关系 {len(rels)} 条")
    from collections import Counter

    print("节点标签：", dict(Counter(n.get("label") for n in nodes)))
    print("关系类型：", dict(Counter(r.get("type") for r in rels)))
    driver.close()


if __name__ == "__main__":
    asyncio.run(main())
