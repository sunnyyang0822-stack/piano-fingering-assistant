"""旧版印刷谱的保守重识别。所有距离用实际谱线间距或检测到的符干宽度表示。"""

import re
from fractions import Fraction
from itertools import pairwise
from xml.etree import ElementTree as ET


class UncertainScan(ValueError):
    """检测到明显断笔，但第二次识别不能证明结果完整。"""


# 粗短符梁可能被当成符头。只在首轮有可疑和弦时为第二次识别设置。
BEAM_OPTIONS = tuple(
    item
    for setting in (
        "ScaleBuilder.beamRangeRatio=0.65",
        "beam.BeamsBuilder.minBeamWidthLow=1.4",
        "beam.BeamsBuilder.minBeamWidthHigh=2.0",
        "beam.BeamsBuilder.maxJitterRatio=0.5",
    )
    for item in ("-constant", "org.audiveris.omr.sheet." + setting)
)


def _bounds(symbol):
    b = symbol.find("bounds")
    return tuple(int(b.get(key)) for key in ("x", "y", "w", "h"))


def _inside(symbol, stack):
    x, _, width, _ = _bounds(symbol)
    return int(stack.get("left")) < x + width / 2 < int(stack.get("right"))


def _ink(image, x, y):
    x, y = round(x), round(y)
    return 0 <= x < image.width and 0 <= y < image.height and image.getpixel((x, y)) < 160


def _staff_top(staff, x):
    points = staff.findall("lines/line[1]/point")
    for a, b in pairwise(points):
        x0, x1 = float(a.get("x")), float(b.get("x"))
        if x0 <= x <= x1 and x0 < x1:
            t = (x - x0) / (x1 - x0)
            return round((1 - t) * float(a.get("y")) + t * float(b.get("y")))
    return None


def _stroke(image, staff, x, space, width):
    """寻找向下的长细笔画与其正上方贴近加线的实心符头。"""
    top = _staff_top(staff, x)
    if top is None or top < 5 * space:
        return None
    # 仅跨越中间无墨的短缺口。排除谱线、没有符干的文字和空心符头。
    found = []
    for col in range(round(x - 0.8 * space), round(x - 0.25 * space)):
        start = top - 4 * space
        line = "".join("1" if _ink(image, col, y) else "0" for y in range(start, top + 3 * space))
        for match in re.finditer(r"1+0+(?=1)", line):
            low = start + match.end()
            high = start + line.index("0", match.start())
            if not (0.2 * space <= low - high <= 0.85 * space and low < top):
                continue
            if high - (start + match.start()) < 0.55 * space or not line[match.end() :].startswith(
                "1" * (2 * space)
            ):
                continue
            # 断口上方须有横跨符干的加线，符头主体在右侧，且符干两侧留白。
            if not all(_ink(image, col + dx * space, high - 0.13 * space) for dx in (-0.16, 0.4, 1.05)):
                continue
            if not all(
                _ink(image, col + dx * space, high - dy * space)
                for dx in (0.29, 0.50, 0.69)
                for dy in (0.4, 0.65, 0.88)
            ):
                continue
            if any(_ink(image, col + dx * space, high - 0.66 * space) for dx in (-0.35, 1.45)):
                continue
            if any(
                sum(_ink(image, col + dx * width, y) for y in range(low, low + 2 * space)) > space
                for dx in (-2, 2)
            ):
                continue
            found.append((col, high, low))
    if len(found) == 1:
        return found[0]
    return None


def _simple_layout(score, sheet):
    # 只在单系统、单乐器、两谱表且一一对应时使用像素定位。
    parts = score.findall("part")
    systems = sheet.findall("page/system")
    if len(parts) != 1 or len(systems) != 1:
        return False
    staves = systems[0].findall("part/staff")
    return (
        [s.get("id") for s in staves] == ["1", "2"]
        and len(systems[0].findall("stack")) == len(parts[0].findall("measure"))
        and int(sheet.find("scale/interline").get("main")) >= 12
    )


def retry_image(image, score, sheet):
    """只修复与导出空拍、上谱表起音同时出现的断笔。永远不向 XML 猜填音高。"""
    if score.find(".//forward") is None or not _simple_layout(score, sheet):
        return None
    space = int(sheet.find("scale/interline").get("main"))
    width = (
        int(sheet.find("scale/stem").get("main-thickness", "0"))
        if sheet.find("scale/stem") is not None
        else 0
    )
    if not 1 <= width <= space / 3 or space * 5 > image.height:
        return None
    staff = sheet.find("page/system/part/staff[@id='2']")
    strokes = {}
    for i, (m, stack) in enumerate(
        zip(score.findall("part/measure"), sheet.findall("page/system/stack"))
    ):
        events = [e for e in m if e.tag in ("note", "backup", "forward")]
        gaps = [j for j, e in enumerate(events) if e.tag == "forward"]
        if len(gaps) != 1 or gaps[0] < 2 or events[gaps[0] - 1].tag != "backup":
            continue
        gap = events[gaps[0]]
        slot = stack.find("slot[@time-offset='0']")
        if (
            gap.findtext("staff") != "2"
            or slot is None
            or events[0].findtext("staff") != "1"
            or events[0].find("pitch") is None
            or len(m.findall("backup")) != 1
            or stack.get("excess")
        ):
            continue
        if not stack.get("left") or slot.get("x-offset") is None:
            continue
        x = int(stack.get("left")) + int(slot.get("x-offset"))
        stroke = _stroke(image, staff, x, space, width)
        if stroke:
            strokes[i] = stroke
    if not strokes:
        return None
    from PIL import ImageDraw

    adjusted = image.copy()
    draw = ImageDraw.Draw(adjusted)
    for col, high, low in strokes.values():
        draw.line((col, high - width, col, low + width), fill=0, width=width)
    return adjusted, strokes


def _has_broken_m(image, bounds, space):
    # 旧铅印 m 的连笔断开时，仅后两笔和 f 进入 sf 的检测框。
    x, y, w, h = bounds
    if not (2.1 * space < w < 3.4 * space and 2 * space < h < 3.1 * space):
        return False
    centers = []
    for level in (0.36, 0.48, 0.59):
        line = "".join(
            "1" if _ink(image, t, y + h * level) else "0" for t in range(x - space, round(x + w * 0.85))
        )
        runs = list(re.finditer("1+", line))
        if len(runs) != 4:
            return False
        mid = [(r.start() + r.end()) / 2 for r in runs]
        if not (
            mid[0] < space
            and mid[1] >= space
            and all(0.38 * space < b - a < 0.8 * space for a, b in pairwise(mid))
            and all(0.11 * space < len(r[0]) < 0.4 * space for r in runs[:3])
            and len(runs[3][0]) > 0.4 * space
        ):
            return False
        centers.append(mid)
    return all(0.06 * space < a - b < 0.38 * space for a, b in zip(centers[0], centers[-1]))


def restore_dynamic(image, score, sheet):
    marks = score.findall(".//dynamics/*")
    symbols = sheet.findall(".//dynamics[@shape='DYNAMICS_SF']")
    if len(marks) != 1 or marks[0].tag != "sf" or len(symbols) != 1:
        return False
    if not _has_broken_m(image, _bounds(symbols[0]), int(sheet.find("scale/interline").get("main"))):
        return False
    marks[0].tag = "mf"
    return True


def _has_hook(image, sheet, stack, space):
    """下行符干末端的第二条短符梁只覆盖靠右一段，不能仅凭超拍缩短音符。"""
    beams = [b for b in sheet.findall(".//beam[@shape='BEAM']") if _inside(b, stack)]
    if len(beams) != 1:
        return False
    b = beams[0]
    a, z = b.find("median/p1"), b.find("median/p2")
    if a is None or z is None:
        return False
    x, y = float(a.get("x")), float(a.get("y"))
    dx, dy = float(z.get("x")) - x, float(z.get("y")) - y
    h = float(b.get("height"))
    top = _staff_top(sheet.find("page/system/part/staff[@id='1']"), x)
    if not (
        top is not None
        and top < y < top + 6 * space
        and 2 * space < dx < 5 * space
        and 0.4 * space < h < space
    ):
        return False

    heads = [
        _bounds(head)
        for head in sheet.findall(".//head[@shape='NOTEHEAD_BLACK'][@staff='1']")
        if _inside(head, stack)
    ]
    for end in (x, x + dx):
        _require(
            sum(
                abs(left - end) < 0.3 * space and top_y + h_head < y - h
                for left, top_y, _, h_head in heads
            )
            == 1
        )

    def density(samples):
        return sum(
            _ink(image, x + dx * t, y + dy * t - h * r) for t in samples for r in (1, 1.15, 1.3, 1.45)
        )

    return density((0.2, 0.3, 0.4)) <= 3 and density((0.73, 0.8, 0.87)) >= 11


def _repeat_pair(image, sheet, stack, space):
    dots = [d for d in sheet.findall(".//augmentation-dot[@staff='1']") if _inside(d, stack)]
    lower = [d for d in sheet.findall(".//repeat-dot[@staff='2']") if _inside(d, stack)]
    if len(dots) != 1 or sorted(d.get("pitch", "") for d in lower) != ["-1", "1"]:
        return False
    x, y, w, h = _bounds(dots[0])
    x, y = x + w / 2, y + h / 2
    top = _staff_top(sheet.find("page/system/part/staff[@id='1']"), x)
    if (
        top is None
        or abs(y - top - 1.5 * space) > 0.3 * space
        or int(stack.get("right")) - x > 3 * space
    ):
        return False
    for dot in lower:
        left, _, width, _ = _bounds(dot)
        if abs(left + width / 2 - x) > 0.4 * space:
            return False
    return all(_ink(image, x + dx * space, y + dy * space) for dx in (-0.11, 0, 0.11) for dy in (0, 1))


def _require(condition):
    if not condition:
        raise UncertainScan("重识别的音符、节拍或谱面证据不一致。")


def _signature(node, div):
    # 两轮的 divisions 可不同，比较实际时值，忽略排版坐标。
    text = (node.text or "").strip()
    if node.tag in ("duration", "offset"):
        text = Fraction(text) / div
    attrs = {
        k: v for k, v in node.attrib.items() if not k.startswith(("default-", "relative-", "bezier-"))
    }
    return node.tag, attrs, text, [_signature(c, div) for c in node if c.tag != "divisions"]


def _divisions(score):
    divs = score.findall("part/measure/attributes/divisions")
    _require(len(divs) == 1 and int(divs[0].text) > 0)
    return int(divs[0].text)


def _check_gap(old, new, div0, div, opening, sheet, stroke, space):
    # 复识符头的左下缘必须落在本次修补处，避免接受同拍其他位置的噪声。
    col, high, _ = stroke
    heads = [_bounds(h) for h in sheet.findall(".//head[@shape='NOTEHEAD_BLACK'][@staff='2']")]
    _require(
        sum(abs(x - col) < 0.3 * space and abs(y + h - high) < 0.5 * space for x, y, _, h in heads) == 1
    )
    _require(abs(float(new.get("default-x")) - float(opening.get("default-x"))) <= 5)
    _require(
        new.tag == "note"
        and new.find("pitch") is not None
        and new.findtext("type") == "quarter"
        and new.findtext("stem") == "down"
    )
    _require(all(c.tag in ("pitch", "duration", "voice", "type", "stem", "staff") for c in new))
    _require(int(old.findtext("duration")) == div0 and int(new.findtext("duration")) == div)
    _require(all(old.findtext(t) == new.findtext(t) for t in ("staff", "voice")))


def _check_beam(old, new, div0, div):
    # 首轮的末拍必须恰为二音和弦。第二轮须保留高音及其连线。
    low, high = old
    first, last = new
    _require(low.find("chord") is None and high.find("chord") is not None)
    allowed = {
        "chord",
        "pitch",
        "duration",
        "voice",
        "type",
        "stem",
        "staff",
        "beam",
        "dot",
        "notations",
    }
    for note in (low, high, first, last):
        _require(all(c.tag in allowed for c in note))
        _require(
            note.tag == "note"
            and note.find("pitch") is not None
            and note.findtext("staff") == "1"
            and note.findtext("voice") == high.findtext("voice")
            and note.findtext("stem") == "down"
        )
        if note in old:
            _require(
                note.findtext("type") == "quarter"
                and int(note.findtext("duration")) == div0
                and note.find("dot") is None
                and note.find("beam") is None
            )
    _require(low.find("notations") is None and last.find("notations") is None)
    for tag in ("pitch", "notations"):
        _require(
            [_signature(c, div0) for c in high.findall(tag)]
            == [_signature(c, div) for c in first.findall(tag)]
        )
    for note, beam, dots, duration in ((first, "begin", 1, 3), (last, "end", 0, 2)):
        _require(
            note.findtext("type") == "eighth"
            and note.find("chord") is None
            and len(note.findall("dot")) == dots
            and len(note.findall("beam")) == 1
            and note.findtext("beam[@number='1']") == beam
            and int(note.findtext("duration")) * 4 == duration * div
        )
    _require(div % 4 == 0)
    last.find("duration").text = str(div // 4)
    last.find("type").text = "16th"
    hook = ET.Element("beam", number="2")
    hook.text = "backward hook"
    last.insert(list(last).index(last.find("beam")) + 1, hook)


def _fix_excess(image, sheet, stack, old, m, div0, div, space):
    """仅接受单声部对齐、下谱表满拍、上谱表超出的时值恰好得到解释的情形。"""
    notes = m.findall("note")
    upper = [n for n in notes if n.findtext("staff") == "1"]
    lower = [n for n in notes if n.findtext("staff") == "2"]
    total = Fraction(stack.get("expected")) * 4 * div
    extra = Fraction(stack.get("excess")) * 4 * div
    _require(total.denominator == 1 and len(m.findall("backup")) == 1 and m.find("forward") is None)
    _require([e for e in m if e.tag in ("backup", "note")] == upper + [m.find("backup")] + lower)
    _require(
        all(
            m.find(path) is None
            for path in ("note/chord", "note/grace", "note/time-modification", "note/tie")
        )
    )
    for group, length in ((upper, total + extra), (lower, total)):
        _require(
            len({n.findtext("voice") for n in group}) == 1
            and sum(int(n.findtext("duration")) for n in group) == length
        )
    backup = m.find("backup/duration")
    _require(int(backup.text) == total + extra)
    if extra == Fraction(div, 4) and len(upper) >= 2 and _has_hook(image, sheet, stack, space):
        i = list(m).index(upper[-2])
        _require(old[i + 1].find("chord") is not None and m[i + 1] is upper[-1])
        _check_beam(old[i : i + 2], upper[-2:], div0, div)
        backup.text = str(total)
        return {i, i + 1}
    _require(
        len(upper) == 1
        and extra * 2 == total
        and upper[0].findtext("type") == "half"
        and total == 2 * div
        and len(upper[0].findall("dot")) == 1
        and stack.get("repeat") == "RIGHT"
        and _repeat_pair(image, sheet, stack, space)
    )
    _require(_signature(old, div0) == _signature(m, div))
    # 右端回反复线须与 backward 同向，否则排版会把两侧均画成起始反复线。
    bar = m.find("barline[@location='right']")
    _require(bar is not None and bar.find("repeat[@direction='backward']") is not None)
    if bar.findtext("bar-style") == "heavy-light":
        bar.find("bar-style").text = "light-heavy"
    upper[0].remove(upper[0].find("dot"))
    upper[0].find("duration").text = backup.text = str(total)
    return set(range(len(m)))


def validate_retry(image, original, score, sheet, gaps):
    """第二轮仅允许补齐已定位的空拍和有原图佐证的节奏差异。其余变化一律拦截。"""
    try:
        _require(_simple_layout(score, sheet))
        before, after = original.findall("part/measure"), score.findall("part/measure")
        _require(len(before) == len(after))
        div0, div = _divisions(original), _divisions(score)
        space = int(sheet.find("scale/interline").get("main"))
        recovered = set()
        for i, (old, m, stack) in enumerate(zip(before, after, sheet.findall("page/system/stack"))):
            _require(old.attrib == m.attrib and len(old) == len(m))
            checked = set()
            if stack.get("excess"):
                checked = _fix_excess(image, sheet, stack, old, m, div0, div, space)
            for j, (a, b) in enumerate(zip(old, m)):
                if j in checked:
                    continue
                if i in gaps and a.tag == "forward":
                    recovered.add(i)
                    _check_gap(a, b, div0, div, m.find("note"), sheet, gaps[i], space)
                else:
                    _require(_signature(a, div0) == _signature(b, div))
        _require(recovered == set(gaps))
        restore_dynamic(image, score, sheet)
    except (ValueError, AttributeError, TypeError, ZeroDivisionError, IndexError) as exc:
        raise UncertainScan("断笔重识别未通过完整性检查。") from exc
    for node in score.findall("identification/source") + score.findall(
        ".//miscellaneous-field[@name='source-file']"
    ):
        node.text = "score.png"
