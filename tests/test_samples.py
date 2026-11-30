# -*- coding: utf-8 -*-
"""扩充 Demo 样例（故障链路 / 时序 / Action 用例）单元测试。"""
from __future__ import annotations

import json
from pathlib import Path

from eo.crud import OntologyCRUD
from eo.obd import OBDService
from eo.rules import intercept_report
from eo.samples import run_samples, samples_text

ROOT = Path(__file__).resolve().parent.parent
EXAMPLES = ROOT / "examples"


def _load(name):
    return json.loads((EXAMPLES / name).read_text(encoding="utf-8"))


def test_samples_three_sections_and_gate_a():
    sections = run_samples(str(EXAMPLES))
    assert len(sections) == 3
    # 故障链路 + Action 用例的合并样例都过 Gate A（引用完整）
    OntologyCRUD().load(_load("fleet.json") + _load("fault_chain.json"))
    OntologyCRUD().load(_load("fleet.json") + _load("action_cases.json"))


def test_fault_chain_redundancy_cascade():
    fleet, chain = _load("fleet.json"), _load("fault_chain.json")
    svc = OBDService(fleet + chain)
    r1 = svc.report("C1021")          # 仅手臂失效
    assert "eo:cap/pour" in r1.lost_capabilities
    assert "eo:cap/push" not in r1.lost_capabilities      # push 由 base 兜底，不失效
    r2 = svc.report("C1022")          # 底盘也失效（双提供者全故障）
    assert "eo:cap/push" in r2.lost_capabilities          # push 此刻才失效
    assert "eo:task/push-box" in r2.affected_tasks        # 级联到 push-box


def test_fault_chain_degraded_constrained():
    from eo.rules import check_reachability
    crud = OntologyCRUD()
    crud.load(_load("fleet.json") + _load("fault_chain.json"))
    crud.store.get_node("eo:part/ti5/six-axis-force").properties["health"] = "degraded"
    r = check_reachability(crud.store, "eo:task/grasp-egg")
    assert r.verdict == "constrained"      # 降级但可用，非 infeasible


def test_telemetry_samples_aggregation():
    samples = _load("telemetry_samples.json")
    force = [s["value"] for s in samples if s["metric"] == "force_reading"]
    assert force[-1] == 0.5 and min(force) == 0.5 and max(force) == 12.28
    joint = [s for s in samples if s["metric"] == "joint_angle"]
    assert joint[0]["value"] == 0.0 and joint[-1]["value"] == 50.0


def test_action_cases_gripper_dimension():
    crud = OntologyCRUD()
    crud.load(_load("fleet.json") + _load("action_cases.json"))
    r = intercept_report(crud.store, "eo:task/lift-dumbbell")
    kinds = {h.kind for h in r.interceptions}
    assert {"torque", "load", "gripper"} <= kinds      # 补齐 gripper 维度


def test_samples_text_renders():
    text = samples_text(run_samples(str(EXAMPLES)))
    assert "故障链路" in text and "时序" in text and "Action 用例" in text
