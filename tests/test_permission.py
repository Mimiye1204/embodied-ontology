# -*- coding: utf-8 -*-
"""任务执行权限（Link 可达性 + Action 拦截/下发）单元测试。"""
from __future__ import annotations

from eo.actions import build_registry
from eo.permission import check_execution_permission
from eo.rules import REACHABILITY_RULE
from eo.rules.framework import RuleEngine


def test_permission_allowed(store):
    p = check_execution_permission(store, "eo:task/carry-cup")
    assert p.allowed is True
    assert p.reachable and not p.interceptions and p.dispatchable


def test_permission_infeasible(mutable_store):
    mutable_store.get_node("eo:part/ti5/six-axis-force").properties["health"] = "fault"
    p = check_execution_permission(mutable_store, "eo:task/grasp-egg")
    assert p.allowed is False and p.reachable is False
    assert p.verdict == "infeasible"


def test_permission_intercepted(store):
    p = check_execution_permission(store, "eo:task/push-box")
    assert p.allowed is False
    assert {"torque", "load", "gripper"} <= set(p.interceptions)


def test_permission_terminal(crud):
    crud.set_property("eo:task/carry-cup", "status", "succeeded")
    reg = build_registry(crud)
    p = check_execution_permission(crud.store, "eo:task/carry-cup", registry=reg)
    assert p.dispatchable is False and p.allowed is False


def test_dispatch_terminal_blocked(crud):
    """终态任务下发：状态不变，返回「不可下发」（Gate B 的下发权限门生效）。"""
    crud.set_property("eo:task/carry-cup", "status", "succeeded")
    result = build_registry(crud).execute("task.dispatch", actor="test",
                                          task_id="eo:task/carry-cup")
    assert result.ok
    assert crud.get("eo:task/carry-cup")["status"] == "succeeded"  # 未被改成 executing
    assert any("不可下发" in m for m in result.messages)


def test_reachability_rule(store):
    eng = RuleEngine(store)
    eng.add_rules([REACHABILITY_RULE])
    eng.run()
    assert eng.facts[("eo:task/grasp-egg", "verdict")].v == "feasible"
    assert eng.facts[("eo:task/carry-cup", "verdict")].v == "feasible"
