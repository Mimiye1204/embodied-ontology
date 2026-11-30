# -*- coding: utf-8 -*-
"""调试与检查工具（调试图查询/根源派生分类/本体时序关联）单元测试。"""
from __future__ import annotations

from eo.inspect import associate_telemetry, classify_faults, trace_dependency
from eo.timeseries import SqliteTelemetryStore


def test_trace_dependency(store):
    t = trace_dependency(store, "eo:task/grasp-egg")
    joined = "\n".join(t.steps)
    assert "REQUIRES" in joined
    assert "PROVIDES" in joined
    assert "CONSTRAINS" in joined
    assert t.result["robot"] == "eo:robot/ti5"
    assert "eo:cap/force-control" in t.result["capabilities"]


def test_classify_faults(mutable_store):
    mutable_store.get_node("eo:part/ti5/six-axis-force").properties["health"] = "fault"
    c = classify_faults(mutable_store)
    roots = [r["entity"] for r in c.root_faults]
    assert "eo:part/ti5/six-axis-force" in roots
    # 派生告警：force-control 失效 + 抓鸡蛋/捏硬币受影响
    derived_entities = [d["entity"] for d in c.derived_alarms]
    assert "eo:cap/force-control" in derived_entities
    assert "eo:task/grasp-egg" in derived_entities
    # 派生告警是能力/任务，不是部件（根源）
    assert "eo:part/ti5/six-axis-force" not in derived_entities


def test_classify_healthy_parts_no_derived(store):
    """fleet 世界有活跃事件 fault-001，但部件健康 → 根因=事件，无派生告警（规则按部件健康驱动）。"""
    c = classify_faults(store)
    roots = [r["entity"] for r in c.root_faults]
    assert "eo:event/fault-001" in roots
    assert c.derived_alarms == []


def test_associate_telemetry(store):
    ts = SqliteTelemetryStore(":memory:")
    ts.insert("eo:robot/ti5", "battery", 86.0, "2026-11-27T10:00:00")
    ts.insert("eo:part/ti5/six-axis-force", "force_reading", 4.0, "2026-11-27T10:00:01")
    assoc = associate_telemetry(store, ts)
    assert assoc["eo:robot/ti5"]["battery"]["value"] == 86.0
    assert assoc["eo:part/ti5/six-axis-force"]["force_reading"]["value"] == 4.0
    assert assoc["eo:robot/ti5"]["battery"]["binds_to"] == "current_battery"
