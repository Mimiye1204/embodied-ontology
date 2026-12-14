# -*- coding: utf-8 -*-
"""从 T170C URDF CSV 提取 22 关节完整物理参数，生成 ti5.yaml 关节片段。

数据来源（真实，非编造）：
  D:/Ti/.../ti5_description/T170C-V1.1-URDF-1.0/urdf/T170C-V1.1-URDF-1.0.csv

输出：hardware/ti5_physics.yaml（每个关节的完整物理参数，按 ti5.yaml 的关节 id 映射）
用 yaml.safe_dump 序列化，确保 float 被正确写回（避免科学计数法被误读成字符串）。
"""
import csv
import os

import yaml

CSV = r"D:\Ti\Ti5ROBOT_PACKAGE\Ti5_ROS\TI5_ROS2_v1.0.1\ros2\src\ti5_description\T170C-V1.1-URDF-1.0\urdf\T170C-V1.1-URDF-1.0.csv"
OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                   "hardware", "ti5_physics.yaml")

# 关节名 → ti5.yaml 关节 id（小写连字符）
JOINT_ID = {
    "Fold_R": "fold-r", "Fold_P1": "fold-p1", "Fold_P2": "fold-p2", "Fold_P3": "fold-p3",
    "WAIST_Y": "waist-y",
    "L_SHOULDER_P": "l-shoulder-p", "L_SHOULDER_R": "l-shoulder-r",
    "L_SHOULDER_Y": "l-shoulder-y", "L_ELBOW_Y": "l-elbow-y",
    "L_WRIST_P": "l-wrist-p", "L_WRIST_Y": "l-wrist-y", "L_WRIST_R": "l-wrist-r",
    "R_SHOULDER_P": "r-shoulder-p", "R_SHOULDER_R": "r-shoulder-r",
    "R_SHOULDER_Y": "r-shoulder-y", "R_ELBOW_Y": "r-elbow-y",
    "R_WRIST_P": "r-wrist-p", "R_WRIST_Y": "r-wrist-y", "R_WRIST_R": "r-wrist-r",
    "NECK_Y": "neck-y", "NECK_P": "neck-p", "NECK_R": "neck-r",
}


def to_float(v):
    """CSV 值 → float（空则 None）。"""
    v = (v or "").strip()
    if v == "":
        return None
    try:
        return float(v)
    except ValueError:
        return v


def main():
    with open(CSV, encoding="utf-8") as fp:
        rows = list(csv.DictReader(fp))

    joints = {}
    for r in rows:
        jn = (r.get("Joint Name") or "").strip()
        if not jn or jn not in JOINT_ID:
            continue
        joints[JOINT_ID[jn]] = {
            "weight_kg": to_float(r.get("Mass")),
            "com_x": to_float(r.get("Center of Mass X")),
            "com_y": to_float(r.get("Center of Mass Y")),
            "com_z": to_float(r.get("Center of Mass Z")),
            "inertia_ixx": to_float(r.get("Moment Ixx")),
            "inertia_ixy": to_float(r.get("Moment Ixy")),
            "inertia_ixz": to_float(r.get("Moment Ixz")),
            "inertia_iyy": to_float(r.get("Moment Iyy")),
            "inertia_iyz": to_float(r.get("Moment Iyz")),
            "inertia_izz": to_float(r.get("Moment Izz")),
            "joint_limit_lower": to_float(r.get("Limit Lower")),
            "joint_limit_upper": to_float(r.get("Limit Upper")),
            "velocity_limit": to_float(r.get("Limit Velocity")),
            "torque_limit_nm": to_float(r.get("Limit Effort")),
        }

    header = ("# ============================================================================\n"
              "# T170C 22 关节真实物理参数（自动生成，勿手改）\n"
              "# 来源：ti5_description/T170C-V1.1-URDF-1.0/urdf/T170C-V1.1-URDF-1.0.csv\n"
              "# 生成：tools/gen_ti5_physics.py\n"
              "# 字段与 Schema 对齐：weight_kg/com_*/inertia_*/joint_limit_*/velocity_limit\n"
              "# ============================================================================\n")
    with open(OUT, "w", encoding="utf-8") as fp:
        fp.write(header)
        yaml.safe_dump({"joints": joints}, fp, allow_unicode=True, sort_keys=False)
    print(f"已生成 {OUT}（{len(joints)} 个关节）")


if __name__ == "__main__":
    main()
