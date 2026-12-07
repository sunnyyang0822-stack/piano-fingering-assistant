"""Attach the beginner-mode practice label to the same note as its fingering."""

from xml.etree import ElementTree as ET

CROSSING_LABELS = {
    "thumb_under": "拇指穿过",
    "finger_over_thumb": "其他手指跨过拇指",
}


def mark_crossing(note: ET.Element, fingering: ET.Element, crossing: str | None) -> None:
    from pianoplayer.musicxml_io import _children, _qname

    for notation in _children(note, "notations"):
        for technical in _children(notation, "technical"):
            for previous in _children(technical, "other-technical"):
                if previous.text in CROSSING_LABELS.values():
                    technical.remove(previous)
            if crossing and fingering in technical:
                ET.SubElement(technical, _qname(technical, "other-technical"),
                              {"placement": "above"}).text = CROSSING_LABELS[crossing]
