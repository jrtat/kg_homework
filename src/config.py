"""《祝福》知识图谱实验配置。"""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv


ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
SOURCE_DIR = DATA_DIR / "source"
OUTPUT_DIR = ROOT / "outputs"

load_dotenv(ROOT.parent / ".env")

NEO4J_URI = os.getenv("NEO4J_URI", "bolt://localhost:7687")
NEO4J_USER = os.getenv("NEO4J_USER", "neo4j")
NEO4J_PASSWORD = os.getenv("NEO4J_PASSWORD", "kg_homework_2026")
NEO4J_DATABASE = os.getenv("NEO4J_DATABASE", "neo4j")

RUN_ID = "homework2-blessing-demo"
