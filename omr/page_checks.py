"""Check straight five-line raster staves against the Audiveris project."""

from dataclasses import dataclass
import math
import re
from xml.etree import ElementTree as ET
from zipfile import ZipFile


SHORT_STAFF_OPTION = "org.audiveris.omr.sheet.grid.LinesRetriever.minStaffLength=18"


@dataclass(frozen=True)
class Staff:
    left: int
    right: int
    lines: tuple


def read_sheet(book_path):
    with ZipFile(book_path) as book:
        with book.open("sheet#1/sheet#1.xml") as sheet:
            return ET.parse(sheet).getroot()


def recognized_staff(staff):
    left, right = int(staff.attrib["left"]), int(staff.attrib["right"])
    lines = tuple(
        round(float(line.attrib["y"]))
        for line in staff.findall("lines/line/point[1]")
    )
    return Staff(left, right, lines)


def raster_staffs(image, interline):
    """Find long horizontal runs in sets of five with common ends and spacing."""
    width, height = image.size
    raster = image.point([0 if x < 160 else 255 for x in range(256)]).tobytes()
    run = re.compile(rb"\x00{%d,}" % (12 * interline))
    segments = []
    for y in range(height):
        begin = y * width
        for match in run.finditer(raster, begin, begin + width):
            left, right = match.start() - begin, match.end() - begin
            if any(
                abs(prior_y - y) <= interline / 3
                and abs(prior_left - left) <= interline
                and abs(prior_right - right) <= interline
                for prior_y, prior_left, prior_right in reversed(segments[-12:])
            ):
                continue
            segments.append((y, left, right))

    unused = set(segments)
    staffs = []
    for segment in segments:
        if segment not in unused:
            continue
        y, left, right = segment
        group = [segment]
        for step in range(1, 5):
            matching = [
                item for item in unused
                if abs(item[0] - y - step * interline) <= interline / 3
                and abs(item[1] - left) <= 2 * interline
                and abs(item[2] - right) <= 2 * interline
            ]
            if not matching:
                break
            group.append(min(matching, key=lambda item: (abs(item[0] - y - step * interline), item)))
        if len(group) == 5:
            unused.difference_update(group)
            staffs.append(Staff(left, right, tuple(item[0] for item in group)))
    return staffs


def page_coverage(image, sheet, parts):
    systems = sheet.findall("page/system")
    staves = [recognized_staff(staff) for system in systems for staff in system.findall("part/staff")]
    result = {
        "status": "unconfirmed", "audiveris_systems": len(systems),
        "audiveris_staves": len(staves), "image_staves": None, "missing_staves": [],
    }
    interline = int(sheet.find("scale/interline").attrib["main"])
    skew = float(sheet.find("skew").get("slope", "0"))
    if interline < 5 or abs(skew) * image.width > interline / 3:
        return result
    candidates = raster_staffs(image, interline)
    result["image_staves"] = len(candidates)
    covered = set()
    for candidate in candidates:
        matches = [
            i for i, staff in enumerate(staves)
            if len(staff.lines) == 5
            and min(candidate.right, staff.right) - max(candidate.left, staff.left)
                >= (candidate.right - candidate.left) * 0.8
            and all(math.isclose(a, b, abs_tol=interline / 2)
                    for a, b in zip(candidate.lines, staff.lines))
        ]
        if len(matches) == 1:
            covered.add(matches[0])
        elif not matches:
            result["missing_staves"].append(
                {"left": candidate.left, "right": candidate.right, "top": candidate.lines[0]}
            )

    if result["missing_staves"]:
        result["status"] = "mismatch"
    elif len(parts) == 1 and len(covered) == len(staves) and covered:
        exported = [0]
        for measure in parts[0].findall("measure"):
            if exported[-1] and measure.find("print[@new-system='yes']") is not None:
                exported.append(0)
            exported[-1] += 1
        if len(exported) != len(systems):
            result["status"] = "mismatch"
        else:
            result["status"] = "matched"
        result["musicxml_systems"] = len(exported)
        result["musicxml_measures_per_system"] = exported
    return result
