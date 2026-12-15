# -*- coding: utf-8 -*-
"""能力字典视图 + 平台字段对齐校验 单元测试。"""
from __future__ import annotations

from eo.capability import (
    build_capability_dictionary,
    validate_field_alignment,
)


def test_capability_dictionary(store):
    d = build_capability_dictionary(store, robot_id="eo:robot/ti5")
    assert d["view_schema_version"] == "1.0.0"
    robot = d["robots"][0]
    assert robot["identity"]["serial"] == "TI5-T170C-001"
    assert robot["identity"]["firmware_version"] == "2.1.7.1"
    # 部件硬件规格已纳入（dof）
    arm = next(p for p in robot["parts"] if p["id"] == "eo:part/ti5/arm")
    assert arm["dof"] == 7
    # 能力 + 约束（力矩阈值在约束库，ADR：约束是唯一数值来源）
    assert any(c["code"] == "power-grasp" for c in robot["capabilities"])
    assert any(c["constraint_type"] == "torque" and c["threshold"] == 4.15
               for c in robot["constraints"])


def test_field_alignment(store):
    r = validate_field_alignment()
    # 直接对齐：serial→sn
    assert {"ontology": "serial", "platform": "sn"} in r.direct
    # 动态对齐：current_battery→battery
    assert {"ontology": "current_battery", "platform": "battery"} in r.dynamic
    # 本体独有：能力清单
    assert any("capabilities" in f for f in r.ontology_only)
    # 平台独有：业务字段 project_id
    assert "project_id" in r.platform_only
    assert "form" in r.platform_only
