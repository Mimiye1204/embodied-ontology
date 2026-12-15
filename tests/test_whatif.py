# -*- coding: utf-8 -*-
"""What-if 反事实推演 单元测试。"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from eo.crud import OntologyCRUD
from eo.io import load_entities_file
from eo.whatif import WhatIfEngine

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture
def crud():
    c = OntologyCRUD()
    c.load(load_entities_file(str(ROOT / "examples" / "fleet.json")))
    return c


@pytest.fixture
def wi(crud):
    return WhatIfEngine(crud)


def _verdict_map(r):
    return {c["task_id"]: c["to"] for c in r.task_verdict_changes}


def test_part_fault_affects_reachability(wi):
    r = wi.counterfactual([{"id": "eo:part/ti5/arm", "health": "fault"}])
    v = _verdict_map(r)
    assert v.get("eo:task/pour-water") == "infeasible"
    assert "eo:cap/pour" in r.lost_capabilities


def test_force_sensor_fault_cascades(wi):
    r = wi.counterfactual([{"id": "eo:part/ti5/six-axis-force", "health": "fault"}])
    v = _verdict_map(r)
    assert v.get("eo:task/grasp-egg") == "infeasible"
    assert v.get("eo:task/pinch-coin") == "infeasible"
    assert "eo:task/carry-cup" not in v  # 依赖隔离，不受影响
    assert "eo:cap/force-control" in r.lost_capabilities


def test_joint_fault_propagates_to_functional_part(wi):
    """关节故障 → 沿 part_of 上溯到功能部件 → 能力失效。"""
    r = wi.counterfactual([{"id": "eo:part/ti5/arm/l-shoulder-p", "health": "fault"}])
    v = _verdict_map(r)
    assert v.get("eo:task/pour-water") == "infeasible"
    assert "eo:cap/pour" in r.lost_capabilities


def test_root_cause_located(wi):
    r = wi.counterfactual([{"id": "eo:part/ti5/six-axis-force", "health": "fault"}])
    rc = r.root_causes.get("eo:task/grasp-egg", [])
    assert "eo:part/ti5/six-axis-force" in rc


def test_original_world_not_mutated(wi, crud):
    before = json.dumps(list(crud.entities.values()), ensure_ascii=False, sort_keys=True)
    wi.counterfactual([{"id": "eo:part/ti5/arm", "health": "fault"}])
    after = json.dumps(list(crud.entities.values()), ensure_ascii=False, sort_keys=True)
    assert before == after
    # 原世界 arm 仍 health=ok
    assert crud.get("eo:part/ti5/arm")["health"] == "ok"


def test_multiple_changes(wi):
    r = wi.counterfactual([
        {"id": "eo:part/ti5/six-axis-force", "health": "fault"},
        {"id": "eo:part/ti5/dexterous-hand", "health": "fault"},
    ])
    v = _verdict_map(r)
    assert v.get("eo:task/grasp-egg") == "infeasible"
    assert v.get("eo:task/carry-cup") == "infeasible"  # 双手故障 → 端杯子不可达


def test_hypothetical_violation_allowed(wi):
    """反事实允许假设违反约束（负重量），不被 Gate A 拦截。"""
    r = wi.counterfactual([{"id": "eo:object/cup", "weight_kg": -5.0}])
    assert r is not None  # 能正常推演，不抛异常
    assert isinstance(r.summary, list)


def test_no_change_when_noop(wi):
    r = wi.counterfactual([{"id": "eo:part/ti5/arm", "health": "ok"}])
    assert r.task_verdict_changes == []
    assert r.lost_capabilities == []
