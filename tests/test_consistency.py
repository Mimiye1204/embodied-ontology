# -*- coding: utf-8 -*-
"""本体全链路一致性校验（Schema→规则→时序→导出）单元测试。"""
from __future__ import annotations

from eo.consistency import check_consistency, report_text
from eo.timeseries import SqliteTelemetryStore
from eo.timeseries.binding import BindingRegistry


def _demo_bindings(store):
    ts = SqliteTelemetryStore(":memory:")
    ts.insert("eo:robot/ti5", "battery", 86.0, "2026-11-25T10:00:00")
    ts.insert("eo:part/ti5/six-axis-force", "force_reading", 4.0, "2026-11-25T10:00:01")
    return BindingRegistry(store, ts)


def test_consistency_all_pass(store):
    ts = SqliteTelemetryStore(":memory:")
    ts.insert("eo:robot/ti5", "battery", 86.0, "2026-11-25T10:00:00")
    bindings = BindingRegistry(store, ts)
    report = check_consistency(store, telemetry=ts, bindings=bindings)
    assert report.all_pass, report_text(report)


def test_consistency_report_layers(store):
    report = check_consistency(store)
    layers = {c.layer for c in report.checks}
    assert {"Schema", "规则", "时序", "导出"} <= layers
    assert report.passed_count == len(report.checks)
    text = report_text(report)
    assert "Schema" in text and "规则" in text and "时序" in text and "导出" in text


def test_consistency_without_telemetry_skips_ts_layer(store):
    report = check_consistency(store)   # 无 telemetry → 时序层降级为「跳过」且通过
    assert report.all_pass
    ts_checks = [c for c in report.checks if c.layer == "时序"]
    assert ts_checks and all(c.passed for c in ts_checks)


def test_consistency_holds_under_fault(mutable_store):
    # 注入故障（six-axis-force 故障 → grasp-egg 依赖能力失效 → affected ⇒ infeasible 蕴含成立）
    mutable_store.get_node("eo:part/ti5/six-axis-force").properties["health"] = "fault"
    mutable_store.version += 1
    report = check_consistency(mutable_store)
    assert report.all_pass, report_text(report)
