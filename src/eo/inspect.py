# -*- coding: utf-8 -*-
"""调试与检查工具：调试图查询 / 根源故障 vs 派生告警 / 本体↔时序数据关联。"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List

from .graph.base import GraphStore
from .rules import FAULT_RULES
from .rules.framework import RuleEngine
from .timeseries.base import TelemetryStore


# ---------------------------------------------------------------- 调试图查询
@dataclass
class QueryTrace:
    query: str
    steps: List[str] = field(default_factory=list)
    result: Dict[str, Any] = field(default_factory=dict)


def trace_dependency(store: GraphStore, task_id: str) -> QueryTrace:
    """依赖闭包的逐步遍历 trace（调试图查询：每一步走了哪条边、到了哪些节点）。"""
    steps: List[str] = []
    caps = store.out_neighbors(task_id, "requires_capability")
    steps.append(f"{task_id} ─REQUIRES→ {[c.id for c in caps] or '（无）'}")

    parts = set()
    for cap in caps:
        providers = store.in_neighbors(cap.id, "provides_capability")
        steps.append(f"  {cap.id} ←PROVIDES─ {[p.id for p in providers] or '（无提供者！）'}")
        parts.update(p.id for p in providers)

    constraints = []
    for con in store.nodes():
        if con.type != "Constraint":
            continue
        if any(t.id in parts for t in store.out_neighbors(con.id, "constrains")):
            constraints.append(con.id)
    steps.append(f"约束 ─CONSTRAINS→ {constraints or '（无）'}")

    assigned = store.out_neighbors(task_id, "assigned_to")
    robot = assigned[0].id if assigned else None
    steps.append(f"指派机器人 ─ASSIGNED_TO→ {robot or '（未指派）'}")

    return QueryTrace(
        query=f"依赖闭包 {task_id}",
        steps=steps,
        result={
            "capabilities": [c.id for c in caps],
            "parts": sorted(parts),
            "constraints": constraints,
            "robot": robot,
        },
    )


# ---------------------------------------------------------------- 根源 vs 派生
@dataclass
class FaultClassification:
    root_faults: List[Dict[str, str]] = field(default_factory=list)    # 根源故障
    derived_alarms: List[Dict[str, str]] = field(default_factory=list)  # 派生告警


def classify_faults(store: GraphStore) -> FaultClassification:
    """区分根源故障（物理故障：部件/活跃事件）与派生告警（级联：失效能力/受影响任务）。"""
    c = FaultClassification()

    # 根源故障：health=fault 的部件 + 活跃故障事件（含模式）
    for n in store.nodes():
        if n.type == "BodyPart" and n.get("health") == "fault":
            c.root_faults.append({"entity": n.id, "type": "BodyPart",
                                  "label": n.get("label", "")})
        elif n.type == "FaultEvent" and n.get("status") == "active":
            modes = store.out_neighbors(n.id, "of_mode")
            c.root_faults.append({"entity": n.id, "type": "FaultEvent",
                                  "label": n.get("label", ""),
                                  "mode": modes[0].id if modes else ""})

    # 派生告警：故障规则推出的失效能力 + 受影响任务
    eng = RuleEngine(store)
    eng.add_rules(FAULT_RULES)
    eng.run()
    for f in eng.facts.values():
        if f.p == "lost":
            cap = store.get_node(f.s)
            c.derived_alarms.append({"entity": f.s, "type": "Capability",
                                     "label": cap.get("label", "") if cap else ""})
        elif f.p == "affected_by_fault":
            task = store.get_node(f.s)
            c.derived_alarms.append({"entity": f.s, "type": "Task",
                                     "label": task.get("label", "") if task else ""})

    return c


# ---------------------------------------------------------------- 本体↔时序关联
def associate_telemetry(store: GraphStore, telemetry: TelemetryStore) -> Dict[str, Dict[str, Any]]:
    """本体实体 ↔ 时序测点的关联视图：entity → {metric_code: 最新值}（外键 join）。

    遍历测点注册表（TelemetryMetric.measures 外键指向本体实体），
    从时序库取每个 (entity, metric) 的最新值。
    """
    out: Dict[str, Dict[str, Any]] = {}
    for m in store.nodes():
        if m.type != "TelemetryMetric":
            continue
        targets = store.out_neighbors(m.id, "measures")
        if not targets:
            continue
        entity = targets[0].id
        metric = m.get("metric_code", "")
        row = telemetry.last(entity, metric)
        entry = out.setdefault(entity, {})
        entry[metric] = {
            "value": row.value if row else None,
            "time": row.time if row else None,
            "binds_to": m.get("binds_to"),
        }
    return out
