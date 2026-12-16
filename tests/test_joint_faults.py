# -*- coding: utf-8 -*-
"""关节故障模式（C1 报警码）单元测试。"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from eo.actions import build_registry
from eo.crud import OntologyCRUD
from eo.io import load_entities_file
from eo.rules import check_reachability

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture
def crud():
    c = OntologyCRUD()
    c.load(load_entities_file(str(ROOT / "examples" / "fleet.json"))
           + load_entities_file(str(ROOT / "examples" / "joint_faults.json")))
    return c


def test_joint_faults_load(crud):
    """12 个关节故障模式能通过 Gate A 加载。"""
    modes = [e for e in crud.entities.values() if e["type"] == "FaultMode"]
    codes = {m["mode_code"] for m in modes}
    assert "encoder-error" in codes
    assert "motor-overload" in codes
    assert "motor-temperature" in codes
    # dtc_code 是 EtherCAT 错误码
    enc = crud.get("eo:faultmode/encoder-error")
    assert enc["dtc_code"] == "0x7300"


def test_joint_fault_propagates_to_capability(crud):
    """关节故障（指定 bodypart_id）→ 沿 part_of 上溯 → 能力失效 → 任务不可达。"""
    reg = build_registry(crud)
    assert check_reachability(crud.store, "eo:task/sit-down").verdict == "feasible"

    r = reg.execute("fault.report", actor="test",
                    mode_id="eo:faultmode/encoder-error",
                    bodypart_id="eo:part/ti5/leg/fold-r")
    assert r.ok
    # 关节 health 置 fault
    assert crud.get("eo:part/ti5/leg/fold-r")["health"] == "fault"
    # 影响面消息完整
    assert any("sitting" in m for m in r.messages)
    # 可达性：fold-r 故障 → fold-leg（提供 sitting）有效健康 fault → 坐下不可达
    assert check_reachability(crud.store, "eo:task/sit-down").verdict == "infeasible"


def test_joint_fault_requires_bodypart(crud):
    """关节故障模式无静态 affects_bodypart，不传 bodypart_id 应报错。"""
    reg = build_registry(crud)
    r = reg.execute("fault.report", actor="test",
                    mode_id="eo:faultmode/encoder-error")
    assert not r.ok


def test_joint_fault_severity_split(crud):
    """严重度：过载/短路/编码器 critical；过压/欠压/温度 warning。"""
    assert crud.get("eo:faultmode/motor-overload")["default_severity"] == "critical"
    assert crud.get("eo:faultmode/over-voltage")["default_severity"] == "warning"
    assert crud.get("eo:faultmode/motor-temperature")["default_severity"] == "warning"
