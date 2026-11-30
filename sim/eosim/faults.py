# -*- coding: utf-8 -*-
"""故障注入器：经 fault.report 动作上报（建事件 + 部件置 fault + 模式库传播 + 审计）。

OBD DTC 回流：inject_dtc 把诊断码映射到故障模式，注入健康故障 + 复现遥测异常信号。
"""
from __future__ import annotations

from typing import Optional

# 故障模式 → 遥测异常签名（复现故障的物理信号：测点 + 异常剖面）
FAULT_TELEMETRY = {
    "eo:faultmode/force-sensor-failure": {
        "metric": "force_reading",
        "profile": {"type": "decay", "from": 1, "to": 4, "start": 12.0, "end": 0.5, "hold": True},
    },
}


class FaultInjector:
    def __init__(self, engine) -> None:
        self.engine = engine

    def inject(self, mode_id: str, t: int) -> Optional[dict]:
        env = self.engine
        result = env.actions.execute("fault.report", actor="simulation", mode_id=mode_id)
        if result is None:
            env.timeline.event(t, "fault", "✗ 未知动作 fault.report")
            return None
        for m in result.messages:
            env.timeline.event(t, "fault", m)
        return {"ok": result.ok, "target": result.target, "audit": result.audit_log_id}

    def _mode_by_dtc(self, dtc_code: str):
        for n in self.engine.store.nodes():
            if n.type == "FaultMode" and n.get("dtc_code") == dtc_code:
                return n
        return None

    def inject_dtc(self, dtc_code: str, t: int) -> Optional[dict]:
        """OBD DTC 回流仿真：DTC → 故障模式 → 注入健康故障 + 复现遥测异常信号。"""
        env = self.engine
        mode = self._mode_by_dtc(dtc_code)
        if mode is None:
            env.timeline.event(t, "obd", f"✗ 未知 DTC {dtc_code}")
            return None

        env.timeline.event(t, "obd", f"── OBD 上报 DTC {dtc_code} → 模式 {mode.id} ──")
        result = self.inject(mode.id, t)

        anomaly = FAULT_TELEMETRY.get(mode.id)
        if anomaly:
            env.runtime.set_anomaly(anomaly["metric"], anomaly["profile"])
            env.timeline.event(t, "obd",
                               f"  复现遥测异常：{anomaly['metric']} 衰减信号")
        return result
