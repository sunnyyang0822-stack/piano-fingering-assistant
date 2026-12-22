"""产品支持的 PianoPlayer 手型，档位名称与上游一致。"""

HAND_SIZES = ("S", "M", "L")


def validate_hand_size(hand_size: str) -> str:
    """在上游将未知档位回退到 M 之前拒绝非法输入。"""
    if not isinstance(hand_size, str) or hand_size not in HAND_SIZES:
        raise ValueError("手型仅支持 S、M、L")
    return hand_size
