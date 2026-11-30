# -*- coding: utf-8 -*-
"""图查询缓存（知识库优化）单元测试。"""
from __future__ import annotations

from eo.query_cache import (
    QUERY_CACHE,
    cached_reachability,
    cached_trace_root_cause,
)


def test_cache_hit(store):
    r1 = cached_reachability(store, "eo:task/grasp-egg")
    r2 = cached_reachability(store, "eo:task/grasp-egg")
    assert r1.verdict == r2.verdict == "feasible"
    assert QUERY_CACHE.size >= 1


def test_cache_invalidation_on_mutation(mutable_store):
    r1 = cached_reachability(mutable_store, "eo:task/grasp-egg")
    assert r1.verdict == "feasible"
    # 图变更：注入故障 → 版本号变化 → 缓存失效，重新计算
    mutable_store.get_node("eo:part/ti5/six-axis-force").properties["health"] = "fault"
    mutable_store.version += 1  # 直接改属性不 bump version，显式触发（模拟写路径）
    r2 = cached_reachability(mutable_store, "eo:task/grasp-egg")
    assert r2.verdict == "infeasible"


def test_cache_clear(store):
    cached_reachability(store, "eo:task/carry-cup")
    QUERY_CACHE.clear()
    assert QUERY_CACHE.size == 0


def test_cached_root_cause(store):
    report = cached_trace_root_cause(store, "eo:task/carry-cup")
    assert report is not None
