"""Recover explicit L.H./R.H. above unambiguous opening notes in piano scores."""

import math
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
TEXT_ARTICULATIONS = {"MARCATO": "strong-accent", "STACCATO": "staccato"}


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
                x1, y1, x2, y2 = bounds
                left, top = box[:2]
                yield value, iterator.Confidence(ril), (
                    left + x1 / 3, top + y1 / 3, left + x2 / 3, top + y2 / 3,
                )
        if not iterator.Next(ril):
            break


def opening_chord(system, staff_id):
    stack = system.find("stack[1]")
    slot = stack.find("slot[1]") if stack is not None else None
    if slot is None or slot.get("time-offset") != "0":
        return None
    voices = {
        value.attrib["chord"]: voice.attrib["id"]
        for voice in system.findall("part/measure[1]/voice")
        for entry in voice.findall("slots/entry")
        if entry.findtext("key") == slot.attrib["id"]
        for value in entry.findall("value[@status='BEGIN']")
    }
    hits = [
        chord for chord in system.findall("sig/inters/head-chord")
        if chord.get("id") in voices and chord.get("staff") == staff_id
        and chord.find("bounds") is not None
    ]
    if len(hits) == 1:
        return hits[0], voices[hits[0].attrib["id"]]
    return None


def opening_note(measure, staff, voice):
    cursor = 0
    notes = []
    for item in measure:
        if item.tag == "note":
            if item.find("chord") is not None:
                continue
            if (cursor == 0 and item.find("pitch") is not None and item.find("grace") is None
                    and item.findtext("staff", "1") == str(staff)
                    and item.findtext("voice", "1") == voice):
                notes.append(item)
            cursor += int(item.findtext("duration", "0"))
        elif item.tag == "backup":
            cursor -= int(item.findtext("duration"))
        elif item.tag == "forward":
            cursor += int(item.findtext("duration"))
    return notes[0] if len(notes) == 1 else None


def remove_text_articulations(system, chord, word_box, note, spacing):
    """Remove only a uniquely linked above-note glyph contained in the OCR word."""
    if note is None:
        return
    targets = {
        relation.get("target")
        for relation in system.findall("sig/relations/relation")
        if relation.get("source") == chord.get("id")
        and relation.find("chord-articulation") is not None
    }
    above = {}
    chord_y = int(chord.find("bounds").attrib["y"])
    for inter in system.findall("sig/inters/articulation"):
        shape = inter.get("shape")
        bounds = inter.find("bounds")
        if inter.get("id") not in targets or shape not in TEXT_ARTICULATIONS or bounds is None:
            continue
        x, y, width, height = (int(bounds.attrib[key]) for key in ("x", "y", "w", "h"))
        if y + height / 2 < chord_y:
            above.setdefault(shape, []).append((x, y, x + width, y + height))

    # The OCR crop was enlarged and mapped back to page pixels. Allow only a
    # two-pixel rounding/antialias margin, with no search outside that box.
    margin = min(2, spacing / 8)
    left, top, right, bottom = word_box
    for shape, boxes in above.items():
        if len(boxes) != 1:
            continue
        x1, y1, x2, y2 = boxes[0]
        if (x1 < math.floor(left - margin) or y1 < math.floor(top - margin)
                or x2 > math.ceil(right + margin) or y2 > math.ceil(bottom + margin)):
            continue
        candidates = [
            (notations, articulations, mark)
            for notations in note.findall("notations")
            for articulations in notations.findall("articulations")
            for mark in articulations.findall(f"{TEXT_ARTICULATIONS[shape]}[@placement='above']")
        ]
        if len(candidates) == 1:
            notations, articulations, mark = candidates[0]
            articulations.remove(mark)
            if not len(articulations):
                notations.remove(articulations)
            if not len(notations) and not notations.attrib:
                note.remove(notations)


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
                    for word, confidence, word_box in ocr_words(api, image, box, RIL.WORD):
                        if not LOOSE_ABBREVIATION.fullmatch(word):
                            continue
                        match = ABBREVIATION.fullmatch(word)
                        anchor = opening_chord(system, node.attrib["id"])
                        x = word_box[0]
                        if (index != 0 or not match or confidence < 75 or anchor is None
                                or abs(x - int(anchor[0].find("bounds").attrib["x"])) > spacing
                                or number in found):
                            result.update(
                                status="review_required", reason="hand_marker_unanchored",
                                candidate={"system_index": index + 1, "staff": number, "x": round(x)},
                            )
                            return result
                        found[number] = (match[1].upper() + ".H.", anchor, word_box)
    except RuntimeError:
        result["reason"] = "ocr_engine_unavailable"
        return result

    if not found:
        result["reason"] = "no_opening_markers_detected"
        return result
    measure = parts[0].find("measure[1]")
    for staff, (word, (chord, voice), word_box) in sorted(found.items()):
        remove_text_articulations(
            systems[0], chord, word_box, opening_note(measure, staff, voice), spacing,
        )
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
