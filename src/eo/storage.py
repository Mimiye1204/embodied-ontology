# -*- coding: utf-8 -*-
"""存储工厂：环境变量驱动的 GraphStore / TelemetryStore 选择。

本地（缺省）：MemoryStore + SqliteTelemetryStore（零外部依赖）
Docker（生产）：Neo4jStore + TimescaleTelemetryStore

环境变量：
  EO_GRAPH_DRIVER   memory | neo4j       （缺省 memory）
  NEO4J_URI         bolt://neo4j:7687
  NEO4J_USER        neo4j
  NEO4J_PASSWORD    neo4j
  NEO4J_DATABASE    neo4j
  EO_TS_DRIVER      sqlite | timescale   （缺省 sqlite）
  TIMESCALE_DSN     postgresql://postgres:postgres@timescaledb:5432/robot
  EO_SQLITE_PATH    :memory: 或文件路径（sqlite 驱动用）
"""
from __future__ import annotations

import os

from .graph import GraphStore, MemoryStore, Neo4jStore
from .timeseries import SqliteTelemetryStore, TelemetryStore, TimescaleTelemetryStore


def graph_driver() -> str:
    return os.environ.get("EO_GRAPH_DRIVER", "memory").strip().lower()


def ts_driver() -> str:
    return os.environ.get("EO_TS_DRIVER", "sqlite").strip().lower()


def make_graph_store() -> GraphStore:
    if graph_driver() == "neo4j":
        return Neo4jStore(
            uri=os.environ.get("NEO4J_URI", "bolt://neo4j:7687"),
            user=os.environ.get("NEO4J_USER", "neo4j"),
            password=os.environ.get("NEO4J_PASSWORD", "neo4j"),
            database=os.environ.get("NEO4J_DATABASE", "neo4j"),
        )
    return MemoryStore()


def make_telemetry_store() -> TelemetryStore:
    if ts_driver() == "timescale":
        return TimescaleTelemetryStore(
            conninfo=os.environ.get(
                "TIMESCALE_DSN",
                "postgresql://postgres:postgres@timescaledb:5432/robot",
            )
        )
    return SqliteTelemetryStore(os.environ.get("EO_SQLITE_PATH", ":memory:"))
