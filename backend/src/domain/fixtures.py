"""演示数据：试跑输入样本与初始合同。"""

ROLL_COUNT = 2400

SAMPLE = {
    "roll_count": ROLL_COUNT,
    "lookups": [
        {"code": "F-A", "machine": 1, "grade": 1, "tick_from": 12, "tick_through": 48, "take": 5},
        {"code": "F-B", "machine": 4, "grade": 3, "tick_from": 30, "tick_through": 90, "take": 4},
    ],
}

# 演示合同：编号 F-A 有意制造序位并列，用来核对并列时的卷号排序。
CONTRACT_SAMPLE = [
    {"code": "F-A", "machine": 1, "grade": 1, "tick_from": 12, "tick_through": 48, "take": 5},
    {"code": "F-B", "machine": 4, "grade": 3, "tick_from": 30, "tick_through": 90, "take": 4},
]
