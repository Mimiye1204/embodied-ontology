# -*- coding: utf-8 -*-
"""Neo4j 图存储实现（官方 driver，惰性导入）。

生产环境用：节点 = (:Type {id, ...props})，边 = MERGE (a)-[:TYPE]->(b)。
本机无 Neo4j 服务器，故 demo 走 MemoryStore；有服务器后把工厂换成 Neo4jStore 即可，接口不变。
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from .base import Edge, GraphStore, Node


def _safe_label(label: str) -> str:
    """节点类型/关系类型包上反引号，防止 Cypher 关键字冲突。"""
    return "`" + label.replace("`", "") + "`"


def _resolve_type(props: Dict[str, Any], labels: List[str]) -> str:
    """从 entity_type 属性（优先）或标签解析实体类型，排除 :Entity 元标签干扰。

    add_node 会写 n.entity_type = $type；这里弹出并作为权威类型返回，
    同时避免 entity_type 泄漏进实体属性（否则 JSON-LD 导出会当作未知槽）。
    """
    t = props.pop("entity_type", None)
    if t:
        return t
    concrete = [l for l in labels if l != "Entity"]
    return concrete[0] if concrete else (labels[0] if labels else "Entity")


class Neo4jStore(GraphStore):
    def __init__(self, uri: str = "bolt://localhost:7687",
                 user: str = "neo4j", password: str = "neo4j",
                 database: str = "neo4j") -> None:
        from neo4j import GraphDatabase  # 惰性导入，避免无服务器时也要求依赖

        self._driver = GraphDatabase.driver(uri, auth=(user, password))
        self._db = database
        self.version: int = 0   # 本地写操作计数（与 MemoryStore 接口一致）

    def _write(self, query: str, **params: Any) -> None:
        with self._driver.session(database=self._db) as session:
            session.run(query, **params)

    def _read(self, query: str, **params: Any) -> List[Any]:
        with self._driver.session(database=self._db) as session:
            return [record for record in session.run(query, **params)]

    # ---- 写入 ----
    def add_node(self, id: str, type: str, properties: Optional[Dict[str, Any]] = None) -> Node:
        """docs/02 §2.1 规范模式：MERGE :Entity 保证全局唯一 id，再 SET 类标签。"""
        props = dict(properties or {})
        self._write(
            f"MERGE (n:Entity {{id: $id}}) "
            f"SET n:{_safe_label(type)}, n.entity_type = $type, n += $props",
            id=id, type=type, props=props,
        )
        self.version += 1
        return Node(id, type, props)

    def add_edge(self, src: str, dst: str, type: str,
                 properties: Optional[Dict[str, Any]] = None) -> Edge:
        """docs/02 §3.2 规范模式：边类型 = UPPER_SNAKE_CASE(槽名)。"""
        props = dict(properties or {})
        rel = _safe_label(type.upper())
        self._write(
            f"MATCH (a:Entity {{id: $src}}) MATCH (b:Entity {{id: $dst}}) "
            f"MERGE (a)-[r:{rel}]->(b) SET r += $props",
            src=src, dst=dst, props=props,
        )
        self.version += 1
        return Edge(src, dst, type, props)

    # ---- 读取 ----
    def get_node(self, id: str) -> Optional[Node]:
        rows = self._read("MATCH (n {id: $id}) RETURN n, labels(n) AS l", id=id)
        if not rows:
            return None
        n, labels = rows[0]["n"], rows[0]["l"]
        props = dict(n)
        props.pop("id", None)
        node_type = _resolve_type(props, labels)
        return Node(id, node_type, props)

    def has_node(self, id: str) -> bool:
        return bool(self._read("MATCH (n {id: $id}) RETURN n LIMIT 1", id=id))

    def nodes(self) -> List[Node]:
        out = []
        for rec in self._read("MATCH (n:Entity) RETURN n, labels(n) AS l"):
            n, labels = rec["n"], rec["l"]
            props = dict(n)
            node_id = props.pop("id", None)
            out.append(Node(node_id, _resolve_type(props, labels), props))
        return out

    def edges(self, src: Optional[str] = None, dst: Optional[str] = None,
              type: Optional[str] = None) -> List[Edge]:
        query = "MATCH (a)-[r]->(b) WHERE true"
        params: Dict[str, Any] = {}
        if src is not None:
            query += " AND a.id = $src"; params["src"] = src
        if dst is not None:
            query += " AND b.id = $dst"; params["dst"] = dst
        if type is not None:
            query += " AND type(r) = $type"; params["type"] = type.upper()
        query += " RETURN a.id AS s, b.id AS d, type(r) AS t, r"
        out = []
        for rec in self._read(query, **params):
            props = dict(rec["r"])
            # Neo4j 关系类型存的是大写（add_edge 里 UPPER），读回时归一为小写槽名，
            # 与 MemoryStore / traversal 的「小写槽名」约定一致（否则 e.type in {slot} 匹配不上）
            out.append(Edge(rec["s"], rec["d"], rec["t"].lower(), props))
        return out

    def neighbors(self, id: str, type: Optional[str] = None,
                  direction: str = "out") -> List[Node]:
        rel = "-[r]->" if direction == "out" else "<-[r]-"
        query = f"MATCH (n {{id: $id}}){rel}(m) WHERE true"
        params: Dict[str, Any] = {"id": id}
        if type is not None:
            query += " AND type(r) = $type"; params["type"] = type.upper()
        query += " RETURN m, labels(m) AS l"
        out = []
        for rec in self._read(query, **params):
            m, labels = rec["m"], rec["l"]
            props = dict(m)
            node_id = props.pop("id", None)
            out.append(Node(node_id, _resolve_type(props, labels), props))
        return out

    def clear(self) -> None:
        # 只清本体实体（:Entity），保留 SchemaMigration 等 DDL 登记节点
        self._write("MATCH (n:Entity) DETACH DELETE n")

    def ping(self) -> bool:
        """连接探活（服务就绪等待用）。"""
        try:
            self._read("RETURN 1")
            return True
        except Exception:  # noqa: BLE001
            return False
