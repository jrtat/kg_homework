"""Neo4j 连接辅助函数。"""

from __future__ import annotations

from neo4j import GraphDatabase

from config import NEO4J_DATABASE, NEO4J_PASSWORD, NEO4J_URI, NEO4J_USER


def get_driver():
    return GraphDatabase.driver(NEO4J_URI, auth=(NEO4J_USER, NEO4J_PASSWORD))


def get_session(driver):
    return driver.session(database=NEO4J_DATABASE)
