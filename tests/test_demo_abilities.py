# -*- coding: utf-8 -*-
"""Demo（demo.py / report.py）用到的本体能力补全覆盖测试。

补齐现有测试未直接覆盖的 6 项 Demo 能力：
  forward_chain（旧规则引擎兼容接口）/ save_shapes（形状落盘）
  Schema 内省（schema_view/all_classes/all_slots/enum_values/type_minimum/...）
  build_context（@context 推导）/ graph_to_entities（图→实体）
  propagate_fault_event（故障事件正向传播）
"""
from __future__ import annotations

from eo.jsonld import build_context, graph_to_entities
from eo.rules import DOMAIN_RULES, forward_chain, propagate_fault_event
from eo.schema import (
    all_classes, all_slots, concrete_classes, default_prefix_iri,
    default_prefix_name, enum_values, is_datetime_range, link_slots,
    schema_view, type_minimum,
)
from eo.shacl import save_shapes


# ---------------------------------------------------------------- forward_chain 兼容接口
def test_forward_chain_compat(store):
    facts, trace = forward_chain(store, DOMAIN_RULES)
    # 演绎 / 归纳 / 约束 三类关键事实（三元组 (s, p, v)）
    assert ("eo:object/cup", "graspable", True) in facts            # 有把手⇒可抓取
    assert ("eo:object/egg", "needs_force_control", True) in facts  # 易碎⇒需力控
    assert ("eo:object/cup-slip", "grip_factor", 1.5) in facts      # 湿滑⇒力度×1.5
    assert ("eo:task/carry-kettle", "over_torque", 0.6) in facts    # 力矩超限
    assert ("eo:task/push-box", "over_load", 30.0) in facts         # 负载超限
    assert trace and any(t.rule_name == "has_handle⇒graspable" for t in trace)


def test_forward_chain_seed_and_legacy_rule(store):
    from eo.rules.engine import Rule
    # 旧版 Rule 对象（fire 返回 tuple 集）被包装进 RuleSpec
    legacy = Rule("always-true", "旧接口包装", lambda s, f: {("eo:x", "p", 1)})
    facts, _ = forward_chain(store, [legacy], facts={("eo:x", "seed", True)})
    assert ("eo:x", "p", 1) in facts          # 旧规则产出
    assert ("eo:x", "seed", True) in facts    # seed 事实保留


# ---------------------------------------------------------------- save_shapes
def test_save_shapes(tmp_path):
    out = tmp_path / "shapes.ttl"
    save_shapes(str(out))
    text = out.read_text(encoding="utf-8")
    assert "sh:path" in text                  # SHACL 形状含槽约束路径


# ---------------------------------------------------------------- Schema 内省
def test_schema_introspection():
    sv = schema_view()
    assert sv.schema.version == "1.1.0"
    assert len(all_classes()) == 13
    assert len(all_slots()) >= 76
    assert "TelemetryPoint" in all_classes()
    assert "Entity" not in concrete_classes()          # 抽象基类不可实例化
    assert "requires_capability" in link_slots("Task")
    assert "label" not in link_slots("Task")           # 标量槽非 Link
    assert enum_values("HealthStatus") == ["degraded", "fault", "ok"]
    assert enum_values("VerdictType") == ["constrained", "feasible", "infeasible", "rewrite"]
    assert enum_values("MetricAggregation") == ["avg", "count", "last", "max", "min", "rate"]
    assert type_minimum("mass_kg") == 0
    assert type_minimum("percent") == 0
    assert is_datetime_range("timestamp") is True
    assert is_datetime_range("string") is False
    assert default_prefix_name() == "eo"
    assert default_prefix_iri().startswith("https://")


# ---------------------------------------------------------------- build_context
def test_build_context():
    ctx = build_context()
    assert "@vocab" in ctx
    assert ctx["id"] == "@id" and ctx["type"] == "@type"
    assert ctx["part_of"]["@type"] == "@id"                # Link 槽 → IRI
    assert ctx["created_at"]["@type"] == "xsd:dateTime"    # timestamp 槽 → 时间
    assert ctx["weight_kg"] == "eo:weight_kg"              # 标量槽 → 术语 IRI


# ---------------------------------------------------------------- graph_to_entities
def test_graph_to_entities(store):
    ents = graph_to_entities(store)
    assert {e["id"] for e in ents} == {n.id for n in store.nodes()}   # 节点↔实体一一对应
    task = next(e for e in ents if e["id"] == "eo:task/grasp-egg")
    assert isinstance(task["requires_capability"], list)              # 多值 Link 数组
    assert "eo:cap/power-grasp" in task["requires_capability"]
    robot = next(e for e in ents if e["id"] == "eo:robot/ti5")
    assert isinstance(robot["has_part"], list)
    cup = next(e for e in ents if e["id"] == "eo:object/cup")
    assert cup["object_code"] == "OBJ-CUP"                            # 标量槽保留
    assert isinstance(cup.get("has_handle"), bool)


# ---------------------------------------------------------------- propagate_fault_event
def test_propagate_fault_event(store):
    impact = propagate_fault_event(store, "eo:event/fault-001")
    assert impact.faulty_parts == ["eo:part/ti5/six-axis-force"]
    assert impact.lost_capabilities == ["eo:cap/force-control"]
    assert "eo:task/grasp-egg" in impact.affected_tasks      # 依赖力控 → 受影响
    assert "eo:task/carry-cup" not in impact.affected_tasks  # 走包握 → 依赖隔离
