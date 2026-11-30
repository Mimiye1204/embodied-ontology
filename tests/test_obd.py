# -*- coding: utf-8 -*-
"""OBD 诊断服务（预留模块）单元测试：上报/清除/多 DTC 合并推理。"""
from __future__ import annotations

import json
from pathlib import Path

from eo.obd import OBDService

ROOT = Path(__file__).resolve().parent.parent


def _svc():
    fleet = json.loads((ROOT / "examples" / "fleet.json").read_text(encoding="utf-8"))
    faults = json.loads((ROOT / "examples" / "faults.json").read_text(encoding="utf-8"))
    return OBDService(fleet + faults)


def test_report_and_clear():
    svc = _svc()
    r = svc.report("C1001")
    assert "eo:cap/force-control" in r.lost_capabilities
    assert set(r.affected_tasks) == {"eo:task/grasp-egg", "eo:task/pinch-coin"}
    assert svc.clear("C1001")
    assert svc.diagnose().affected_tasks == []


def test_accumulate_multiple_dtcs():
    svc = _svc()
    svc.report("C1001")   # force-sensor：force-control 失效
    r = svc.report("C1002")  # hand-motor：power-grasp/pinch/press 失效
    lost = set(r.lost_capabilities)
    assert {"eo:cap/force-control", "eo:cap/power-grasp"} <= lost
    # 合并影响：抓鸡蛋同时依赖两者，仍受影响；端杯子受影响
    assert "eo:task/grasp-egg" in r.affected_tasks
    assert "eo:task/carry-cup" in r.affected_tasks
    assert r.critical is True

def test_unknown_dtc():
    svc = _svc()
    assert svc.report("XXXX") is None


def test_redundancy_aware():
    svc = _svc()
    r = svc.report("C1003")   # arm-motor：push 有 base 冗余
    lost = set(r.lost_capabilities)
    assert "eo:cap/pour" in lost
    assert "eo:cap/push" not in lost
    assert "eo:task/push-box" not in r.affected_tasks


def test_clear_restores_combined():
    svc = _svc()
    svc.report("C1001")
    svc.report("C1003")
    svc.clear("C1001")       # 只剩 arm-motor
    r = svc.diagnose()
    assert r.active_dtcs == ["C1003"]
    assert "eo:cap/pour" in r.lost_capabilities
    assert "eo:cap/force-control" not in r.lost_capabilities  # force-sensor 已清除
