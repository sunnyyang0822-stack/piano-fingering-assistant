"""Recover explicit L.H./R.H. above unambiguous opening notes in piano scores."""

import os
import re
from pathlib import Path
from xml.etree import ElementTree as ET

if __package__:
    from .page_checks import recognized_staff
else:
    from page_checks import recognized_staff


ABBREVIATION = re.compile(r"([LR])\s*\.\s*H\s*\.?", re.IGNORECASE)
LOOSE_ABBREVIATION = re.compile(r"[LR]\s*\.?\s*H\s*\.?[,;:]?", re.IGNORECASE)


def ocr_words(api, image, box, ril):
    crop = image.crop(box)
    api.SetImage(crop.resize((crop.width * 3, crop.height * 3)))
    api.Recognize()
    iterator = api.GetIterator()
    while iterator is not None:
        if not iterator.Empty(ril):
            value = (iterator.GetUTF8Text(ril) or "").strip()
            bounds = iterator.BoundingBox(ril)
            if value and bounds:
                yield value, iterator.Confidence(ril), box[0] + bounds[0] / 3
        if not iterator.Next(ril):
            break


def opening_x(system, staff_id):
    stack = system.find("stack[1]")
    slot = stack.find("slot[1]") if stack is not None else None
    if slot is None or slot.get("time-offset") != "0":
        return None
    chord_ids = {
        value.attrib["chord"]
        for voice in system.findall("part/measure[1]/voice")
        for entry in voice.findall("slots/entry")
        if entry.findtext("key") == slot.attrib["id"]
        for value in entry.findall("value[@status='BEGIN']")
    }
    hits = [
        chord.find("bounds")
        for chord in system.findall(".//head-chord")
        if chord.get("id") in chord_ids and chord.get("staff") == staff_id
    ]
    if len(hits) == 1 and hits[0] is not None:
        return int(hits[0].attrib["x"])
    return None


def recover_hand_text(image, sheet, score):
    """Return evidence and add only staff-wide directions anchored to the initial beat."""
    parts = score.findall("part")
    systems = sheet.findall("page/system")
    result = {"status": "unconfirmed", "markers": [], "reason": None}
    if len(parts) != 1 or not systems or any(len(s.findall("part/staff")) != 2 for s in systems):
        result["reason"] = "unsupported_layout"
        return result
    model_dir = os.environ.get("TESSDATA_PREFIX")
    if not model_dir:
        appdata = os.environ.get("APPDATA")
        model_dir = Path(appdata) / "AudiverisLtd/audiveris/config/tessdata" if appdata else None
    if not model_dir or not (Path(model_dir) / "eng.traineddata").is_file():
        result["reason"] = "ocr_model_missing"
        return result
    try:
        from tesserocr import PSM, RIL, PyTessBaseAPI
    except ImportError:
        result["reason"] = "ocr_dependency_missing"
        return result

    spacing = int(sheet.find("scale/interline").attrib["main"])
    native = any(
        LOOSE_ABBREVIATION.fullmatch((item.text or "").strip())
        for item in score.findall(".//direction-type/words")
    )
    if native:
        result["reason"] = "native_abbreviation_requires_review"
        return result
    found = {}
    prior_bottom = 0
    try:
        with PyTessBaseAPI(path=str(model_dir), lang="eng", psm=PSM.SPARSE_TEXT) as api:
            for index, system in enumerate(systems):
                for number, node in enumerate(system.findall("part/staff"), 1):
                    staff = recognized_staff(node)
                    if len(staff.lines) != 5:
                        result["reason"] = "unsupported_staff_geometry"
                        return result
                    top = staff.lines[0]
                    box = (staff.left, max(prior_bottom + 1, top - int(3.5 * spacing)),
                           min(image.width, staff.right), top - max(1, spacing // 8))
                    prior_bottom = staff.lines[-1]
                    if box[2] <= box[0] or box[3] <= box[1]:
                        result["reason"] = "unsupported_staff_geometry"
                        return result
                    for word, confidence, x in ocr_words(api, image, box, RIL.WORD):
                        if not LOOSE_ABBREVIATION.fullmatch(word):
                            continue
                        match = ABBREVIATION.fullmatch(word)
                        anchor = opening_x(system, node.attrib["id"])
                        if (index != 0 or not match or confidence < 75 or anchor is None
                                or abs(x - anchor) > spacing or number in found):
                            result.update(
                                status="review_required", reason="hand_marker_unanchored",
                                candidate={"system_index": index + 1, "staff": number, "x": round(x)},
                            )
                            return result
                        found[number] = match[1].upper() + ".H."
    except RuntimeError:
        result["reason"] = "ocr_engine_unavailable"
        return result

    if not found:
        result["reason"] = "no_opening_markers_detected"
        return result
    measure = parts[0].find("measure[1]")
    for staff, word in sorted(found.items()):
        direction = ET.Element("direction", placement="above")
        ET.SubElement(ET.SubElement(direction, "direction-type"), "words").text = word
        ET.SubElement(direction, "staff").text = str(staff)
        position = next(
            i for i, child in enumerate(measure) if child.tag in {"note", "backup", "forward"}
        )
        measure.insert(position, direction)
        result["markers"].append({
            "text": word, "part_id": parts[0].get("id"), "staff": staff, "voice": None,
            "measure_index": 1, "measure_number": measure.get("number"),
            "beat": 1, "quarter_offset": 0, "source": "staff_band_ocr",
        })
    result["status"] = "recovered"
    return result
