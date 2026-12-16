# -*- coding: utf-8 -*-
"""生成关节 → CRA 型号 → 额定转矩 映射（校准扭矩）。

数据来源（真实，非编造）：
  - 峰值转矩：URDF T170C 的 Limit Effort（已提取到 hardware/ti5_physics.yaml 的 torque_limit_nm）
  - 型号规格：examples/motor_specs.json（PRO-2 表 2-1，基于 48V）

校准逻辑：
  1. 用 URDF 峰值转矩（Limit Effort）匹配 CRA 型号（峰值列精确匹配）；
  2. 额定转矩按 101 减速比查表（T170C 的 gear_ratio=101）。

输出：hardware/joint_motor_map.yaml（关节 → 型号 → 峰值/额定转矩）
"""
import json
import os
import sys

import yaml

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

SPECS = json.load(open(os.path.join(ROOT, "examples", "motor_specs.json"), encoding="utf-8"))
PHYSICS = yaml.safe_load(open(os.path.join(ROOT, "hardware", "ti5_physics.yaml"), encoding="utf-8"))


def find_model_by_peak(peak: float):
    """峰值转矩 → (型号, 峰值对应的减速比)。"""
    for s in SPECS:
        for i, p in enumerate(s["peak_torque"]):
            if abs(p - peak) < 0.01:
                return s["model"], s["gear_ratios"][i]
    return None, None


def rated_at_ratio(model: str, ratio: int = 101):
    """型号在指定减速比下的额定转矩。"""
    for s in SPECS:
        if s["model"] == model:
            for i, r in enumerate(s["gear_ratios"]):
                if r == ratio:
                    return s["rated_torque"][i]
    return None


def main():
    joints = PHYSICS.get("joints", {})
    mapping = {}
    for jid, params in joints.items():
        peak = params.get("torque_limit_nm")
        if peak is None:
            continue
        model, peak_ratio = find_model_by_peak(peak)
        rated_101 = rated_at_ratio(model, 101) if model else None
        mapping[jid] = {
            "peak_torque_nm": peak,
            "motor_model": model,
            "peak_ratio": peak_ratio,      # 峰值对应的减速比（URDF Limit Effort 标注口径）
            "rated_torque_nm": rated_101,  # 额定转矩（101 减速比，T170C gear_ratio）
        }

    out = os.path.join(ROOT, "hardware", "joint_motor_map.yaml")
    with open(out, "w", encoding="utf-8") as f:
        f.write("# ============================================================================\n")
        f.write("# 关节 → CRA 型号 → 额定转矩 映射（自动生成，勿手改）\n")
        f.write("# 峰值转矩：URDF T170C Limit Effort；型号：examples/motor_specs.json（PRO-2 表 2-1）\n")
        f.write("# 额定转矩按 101 减速比查表（T170C gear_ratio=101）\n")
        f.write("# 生成：tools/gen_joint_motor_map.py\n")
        f.write("# ============================================================================\n")
        yaml.safe_dump({"joints": mapping}, f, allow_unicode=True, sort_keys=False)

    # 打印对照
    print(f"已生成 {out}（{len(mapping)} 个关节）")
    print(f"{'关节':16s} {'峰值':>6s} {'型号':22s} {'额定(101)':>8s}")
    for jid, m in mapping.items():
        print(f"{jid:16s} {m['peak_torque_nm']:>6} {str(m['motor_model']):22s} {str(m['rated_torque_nm']):>8}")


if __name__ == "__main__":
    main()
