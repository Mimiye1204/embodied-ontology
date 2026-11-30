# -*- coding: utf-8 -*-
"""完整业务链路全流程演示（一键串联）单元测试。"""
from __future__ import annotations

from pathlib import Path

from eo.flow import flow_text, run_flow

ROOT = Path(__file__).resolve().parent.parent
DATA = str(ROOT / "examples" / "fleet.json")


def test_flow_ten_steps():
    steps = run_flow(DATA)
    titles = [s.title for s in steps]
    assert len(steps) == 10
    assert titles[1].startswith("[2] 可达性")
    assert titles[7].startswith("[8] 任务中断")
    assert titles[9].startswith("[10] 全链路一致性")


def test_flow_fault_interrupts_task_and_isolates():
    steps = run_flow(DATA)
    assert "verdict=feasible" in steps[1].lines[0]      # 故障前可达
    assert "infeasible" in steps[7].lines[0]            # 故障后中断
    assert "carry-cup" in steps[7].lines[1] and "feasible" in steps[7].lines[1]  # 依赖隔离


def test_flow_consistency_all_pass():
    steps = run_flow(DATA)
    last_lines = steps[9].lines
    assert any("通过" in l for l in last_lines)         # 结果行
    assert not any(l.startswith("  ✗") for l in last_lines)


def test_flow_text_renders():
    text = flow_text(run_flow(DATA))
    assert "完整业务链路全流程演示" in text
    assert "无阻断" in text
