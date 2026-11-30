# -*- coding: utf-8 -*-
"""本体全链路流转一致性校验：Schema → 规则 → 时序 → 导出 四层互相印证。

每一层检查「该层的产物」是否与「上游的 Schema/图」一致：
  Schema —— 实体类型/槽都在 Schema 定义、过 Gate A
  规则   —— 规则事实主语都在图内、verdict 值在枚举内、affected⟺infeasible 一致
  时序   —— 测点绑定 binds_to 是目标类的槽、测点键命中注册表
  导出   —— JSON-LD round-trip 无损、能力视图/字典与图一致
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, List, Optional

from .graph.base import GraphStore
from .timeseries.base import TelemetryStore
from .timeseries.binding import BindingRegistry


@dataclass
class ConsistencyCheck:
    layer: str
    check: str
    passed: bool
    detail: str = ""


@dataclass
class ConsistencyReport:
    checks: List[ConsistencyCheck] = field(default_factory=list)

    @property
    def all_pass(self) -> bool:
        return all(c.passed for c in self.checks)

    @property
    def passed_count(self) -> int:
        return sum(1 for c in self.checks if c.passed)


def _add(checks: List[ConsistencyCheck], layer: str, check: str, passed: bool,
         detail: str = "") -> None:
    checks.append(ConsistencyCheck(layer, check, passed, detail))


def check_consistency(store: GraphStore,
                      telemetry: Optional[TelemetryStore] = None,
                      bindings: Optional[BindingRegistry] = None) -> ConsistencyReport:
    from .jsonld import graph_to_entities, validate_jsonld
    from .rules import DOMAIN_RULES, FAULT_RULES, REACHABILITY_RULE
    from .rules.framework import RuleEngine
    from .schema import all_classes, all_slots
    from .shacl import validate_entities
    from .views import build_capability_view

    checks: List[ConsistencyCheck] = []
    entities = graph_to_entities(store)
    VERDICTS = {"feasible", "constrained", "infeasible", "rewrite"}

    # ---------------------------------------------------------------- Schema 层
    ok, report = validate_entities(entities)
    _add(checks, "Schema", "实体过 Gate A（SHACL L0+L1）", ok,
         "通过" if ok else str(report)[:120])
    bad_type = sorted({e["type"] for e in entities} - set(all_classes()))
    _add(checks, "Schema", "实体 ObjectType 均在 Schema 定义", not bad_type,
         f"未知类型：{bad_type}" if bad_type else f"{len(set(e['type'] for e in entities))} 类")

    # ---------------------------------------------------------------- 规则层
    eng = RuleEngine(store)
    eng.add_rules(DOMAIN_RULES + FAULT_RULES + [REACHABILITY_RULE])
    eng.run()
    node_ids = {n.id for n in store.nodes()}
    dangling = [f"{f.s}" for f in eng.facts.values() if f.s not in node_ids]
    _add(checks, "规则", f"规则事实主语均在图内（{len(eng.facts)} 条事实）", not dangling,
         f"悬空：{dangling[:3]}" if dangling else "")
    bad_verdict = [f for f in eng.facts.values() if f.p == "verdict" and f.v not in VERDICTS]
    _add(checks, "规则", "verdict 事实值在 VerdictType 枚举内", not bad_verdict)

    # affected_by_fault ⇒ verdict=infeasible（单向蕴含，infeasible 允许非故障原因）
    inconsistent = []
    for f in eng.facts.values():
        if f.p == "affected_by_fault" and f.v is True:
            verdict = eng.facts.get((f.s, "verdict"))
            if verdict is None or verdict.v != "infeasible":
                inconsistent.append(f.s)
    _add(checks, "规则", "affected_by_fault ⇒ verdict=infeasible 蕴含一致", not inconsistent,
         f"不一致：{sorted(inconsistent)}" if inconsistent else "")

    # ---------------------------------------------------------------- 时序层
    if bindings is None and telemetry is not None:
        bindings = BindingRegistry(store, telemetry)
    if bindings is not None:
        errors = bindings.validate_bindings()
        _add(checks, "时序", f"测点绑定 binds_to 是目标类的槽（{len(bindings.bindings)} 个）",
             not errors, "；".join(errors) if errors else "")
        undeclared = {b.binds_to for b in bindings.bindings
                      if b.binds_to and b.binds_to not in set(all_slots())}
        _add(checks, "时序", "动态属性槽均在 Schema 声明", not undeclared,
             f"未声明：{sorted(undeclared)}" if undeclared else "")
    else:
        _add(checks, "时序", "时序数据可关联（无遥测数据时跳过）", True, "未提供 telemetry")

    # ---------------------------------------------------------------- 导出层
    rpt = validate_jsonld(store)
    _add(checks, "导出", "JSON-LD round-trip 无损", rpt.conforms,
         str(rpt.violations[0].message) if rpt.violations else "")

    view = build_capability_view(store)
    view_caps = {c["code"] for r in view["robots"] for c in r["capabilities"]}
    graph_caps = {n.get("code") for n in store.nodes() if n.type == "Capability"}
    _add(checks, "导出", "能力视图能力集 == 图能力集", view_caps == graph_caps,
         f"视图{len(view_caps)}≠图{len(graph_caps)}" if view_caps != graph_caps else f"{len(view_caps)} 个")

    return ConsistencyReport(checks)


def report_text(r: ConsistencyReport) -> str:
    lines = ["本体全链路一致性校验（Schema → 规则 → 时序 → 导出）", ""]
    cur = None
    for c in r.checks:
        if c.layer != cur:
            cur = c.layer
            lines.append(f"[{c.layer}]")
        mark = "✓" if c.passed else "✗"
        lines.append(f"  {mark} {c.check}" + (f"  —— {c.detail}" if c.detail else ""))
    lines += ["", f"结果：{r.passed_count}/{len(r.checks)} 通过"]
    return "\n".join(lines)
