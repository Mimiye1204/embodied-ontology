# -*- coding: utf-8 -*-
"""服务就绪 + DDL 引导 + 世界装载（Docker 一键启动 / 生产启动）。

本地（EO_GRAPH_DRIVER=memory / EO_TS_DRIVER=sqlite）时跳过等待与 DDL；
Docker（neo4j / timescale）时：等待服务就绪 → 执行幂等 DDL → 装载/回读本体世界。
"""
from __future__ import annotations

import os
import time
from pathlib import Path
from typing import Any, Dict, List

from .graph import GraphStore
from .io import load_entities_file
from .jsonld.exchange import graph_to_entities
from .schema import concrete_classes
from .storage import graph_driver, ts_driver

DDL_DIR = Path(__file__).resolve().parent.parent.parent / "ddl"


def _split_cypher(text: str) -> List[str]:
    """去掉整行 // 注释与空行，按 ; 分句。"""
    lines = [ln for ln in text.splitlines() if ln.strip() and not ln.strip().startswith("//")]
    return [s.strip() for s in "\n".join(lines).split(";") if s.strip()]


def _split_sql(text: str) -> List[str]:
    """去掉行内/整行 -- 注释，按 ; 分句。"""
    cleaned = [ln.split("--", 1)[0] for ln in text.splitlines()]
    return [s.strip() for s in "\n".join(cleaned).split(";") if s.strip()]


def wait_neo4j(uri: str, user: str, password: str, database: str,
               timeout: int = 120, interval: int = 2) -> None:
    from neo4j import GraphDatabase
    deadline = time.time() + timeout
    last: Any = None
    while time.time() < deadline:
        try:
            driver = GraphDatabase.driver(uri, auth=(user, password))
            with driver.session(database=database) as s:
                s.run("RETURN 1").consume()
            driver.close()
            return
        except Exception as e:  # noqa: BLE001
            last = e
            time.sleep(interval)
    raise RuntimeError(f"Neo4j 未就绪（{timeout}s）：{last}")


def wait_timescale(conninfo: str, timeout: int = 120, interval: int = 2) -> None:
    import psycopg
    deadline = time.time() + timeout
    last: Any = None
    while time.time() < deadline:
        try:
            conn = psycopg.connect(conninfo, autocommit=True)
            conn.execute("SELECT 1")
            conn.close()
            return
        except Exception as e:  # noqa: BLE001
            last = e
            time.sleep(interval)
    raise RuntimeError(f"TimescaleDB 未就绪（{timeout}s）：{last}")


def apply_neo4j_ddl(uri: str, user: str, password: str, database: str) -> None:
    from neo4j import GraphDatabase
    stmts = _split_cypher((DDL_DIR / "neo4j_schema.cypher").read_text(encoding="utf-8"))
    driver = GraphDatabase.driver(uri, auth=(user, password))
    try:
        with driver.session(database=database) as s:
            for stmt in stmts:
                s.run(stmt).consume()
    finally:
        driver.close()


def apply_timescale_ddl(conninfo: str) -> None:
    import psycopg
    stmts = _split_sql((DDL_DIR / "timescale_schema.sql").read_text(encoding="utf-8"))
    conn = psycopg.connect(conninfo, autocommit=True)
    try:
        for stmt in stmts:
            conn.execute(stmt)
    finally:
        conn.close()


def ensure_services() -> None:
    """按驱动等待服务就绪并执行幂等 DDL（本地 memory/sqlite 驱动跳过）。"""
    if graph_driver() == "neo4j":
        cfg: Dict[str, str] = {
            "uri": os.environ.get("NEO4J_URI", "bolt://neo4j:7687"),
            "user": os.environ.get("NEO4J_USER", "neo4j"),
            "password": os.environ.get("NEO4J_PASSWORD", "neo4j"),
            "database": os.environ.get("NEO4J_DATABASE", "neo4j"),
        }
        wait_neo4j(**cfg)
        apply_neo4j_ddl(**cfg)
    if ts_driver() == "timescale":
        dsn = os.environ.get("TIMESCALE_DSN",
                             "postgresql://postgres:postgres@timescaledb:5432/robot")
        wait_timescale(dsn)
        apply_timescale_ddl(dsn)


def load_world(crud, store: GraphStore, seed_path: str) -> int:
    """装载本体世界：图空 → 从 seed 文件装载；图非空 → 从存储回读（持久化恢复）。

    返回实体数。
    """
    if not store.nodes():
        crud.load(load_entities_file(seed_path))
    else:
        entities = [e for e in graph_to_entities(store)
                    if e.get("type") in concrete_classes()]
        crud.hydrate(entities)
    return len(crud.entities)
