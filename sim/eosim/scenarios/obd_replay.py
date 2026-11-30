# -*- coding: utf-8 -*-
"""场景 · obd_replay：OBD DTC 回流仿真复现。

OBD 上报 DTC → 注入健康故障 + 复现遥测异常 → 任务下发失败（可达性）
→ 读取复现出的异常遥测序列。
"""
from __future__ import annotations

from .base import Scenario


class OBDReplayScenario(Scenario):
    name = "obd_replay"
    description = "OBD DTC 回流仿真复现：C1001 → 六维力故障 → 遥测衰减 + 任务失败"
    duration = 12

    REPLAY = [("C1001", 2)]   # (dtc, tick)

    def tick(self, env, t: int) -> None:
        for dtc, when in self.REPLAY:
            if t == when:
                env.inject_dtc(dtc, t)

        if t == 5:
            env.timeline.event(t, "dispatch", "── 下发「抓鸡蛋」（六维力已故障 → 不可达）──")
            env.dispatcher.dispatch("eo:task/grasp-egg", t)

        if t == 9:
            env.timeline.event(t, "telemetry", "── 读取复现出的六维力异常遥测序列 ──")
            rows = env.telemetry.query(entity_ref="eo:part/ti5/six-axis-force",
                                       metric="force_reading")
            values = [r.value for r in rows]
            env.timeline.event(t, "telemetry", f"  force_reading = {values}")
            if values and values[-1] < 2.0:
                env.timeline.event(t, "telemetry", "  ⚠ 传感器信号已衰减到近零（复现成功）")
