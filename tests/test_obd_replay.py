# -*- coding: utf-8 -*-
"""OBD DTC 回流仿真复现 单元测试。"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "sim"))

from eosim.engine import SimulationEngine  # noqa: E402
from eosim.scenarios.base import Scenario  # noqa: E402


def _engine(tmp_path):
    return SimulationEngine(
        scenario=Scenario(),                         # 空场景（只测注入）
        data_path=str(ROOT / "examples" / "fleet.json"),
        outputs=str(tmp_path / "out"),
    )


def test_inject_dtc(tmp_path):
    eng = _engine(tmp_path)
    result = eng.inject_dtc("C1001", 1)             # 六维力传感器失效
    assert result is not None and result["ok"]
    assert eng.crud.get("eo:part/ti5/six-axis-force")["health"] == "fault"
    # 遥测异常已复现（force_reading 衰减剖面）
    assert "force_reading" in eng.runtime.anomalies


def test_inject_unknown_dtc(tmp_path):
    eng = _engine(tmp_path)
    assert eng.inject_dtc("XXXX", 1) is None


def test_inject_no_telemetry_signature(tmp_path):
    eng = _engine(tmp_path)
    result = eng.inject_dtc("C1002", 1)             # 灵巧手电机失效（无遥测签名）
    assert result is not None and result["ok"]
    assert eng.crud.get("eo:part/ti5/dexterous-hand")["health"] == "fault"
    assert "force_reading" not in eng.runtime.anomalies  # 无对应遥测异常
