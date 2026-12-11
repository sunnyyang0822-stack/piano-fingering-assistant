"""Engrave whole-score downloads and preview the systems of that same layout."""

import os
from pathlib import Path
from xml.etree import ElementTree as ET


SVG = "{http://www.w3.org/2000/svg}"
ET.register_namespace("", SVG[1:-1])
ET.register_namespace("xlink", "http://www.w3.org/1999/xlink")


class EngravingError(RuntimeError):
    """The MusicXML could not be turned into usable score assets."""


def _has_class(element, name):
    return name in element.get("class", "").split()


def _find_layout(page):
    definition = next((child for child in page if _has_class(child, "definition-scale")), None)
    if definition is not None:
        margin = next((child for child in definition if _has_class(child, "page-margin")), None)
        if margin is not None:
            return definition, margin
    raise EngravingError("排版结果缺少乐谱内容，请重试生成。")


def _normalize_viewport(page):
    # The Verovio document uses a nested SVG viewport. Express its scale as
    # a group transform so the PDF converter and browser use the same units.
    _, _, width, height = map(float, page.attrib["viewBox"].split())
    definition, _ = _find_layout(page)
    _, _, inner_width, inner_height = map(float, definition.attrib.pop("viewBox").split())
    definition.tag = SVG + "g"
    definition.set("transform", f"scale({width / inner_width}, {height / inner_height})")
    page.set("width", str(width))
    page.set("height", str(height))
    # MuPDF's SVG importer does not apply Verovio's stylesheet to these
    # strokes. Give staff lines, stems and barlines explicit paint.
    for element in list(definition.iter()):
        if "stroke-width" in element.attrib and "stroke" not in element.attrib:
            element.set("stroke", "#000")
        if _has_class(element, "fing"):
            element.set("font-weight", "bold")
        for child in list(element):
            if _has_class(child, "placeholder"):
                element.remove(child)


def _system_svg(page, definition, margin, system):
    preview = ET.Element(page.tag, page.attrib)
    inner = ET.Element(definition.tag, definition.attrib)
    wrapper = ET.SubElement(inner, margin.tag, margin.attrib)
    wrapper.append(system)
    for child in page:
        preview.append(inner if child is definition else child)
    return preview


def _as_pdf(pymupdf, svg):
    with pymupdf.open(stream=svg, filetype="svg") as source:
        return pymupdf.open(stream=source.convert_to_pdf(), filetype="pdf")


def _toolkit(verovio):
    resources = Path(verovio.__file__).with_name("data")
    resource_path = str(resources)
    if os.name == "nt" and not resource_path.isascii():
        # The Windows wheel opens these files with narrow paths. A path
        # relative to the workspace avoids passing its non-ASCII name.
        try:
            resource_path = os.path.relpath(resources)
        except ValueError:  # The installed package is on another drive.
            pass
    toolkit = verovio.toolkit(False)
    if not toolkit.setResourcePath(resource_path):
        raise EngravingError("排版组件无法读取乐谱字体，请检查 Verovio 的安装路径。")
    return toolkit


def _crop_preview(pymupdf, svg):
    with _as_pdf(pymupdf, ET.tostring(svg, encoding="utf-8")) as document:
        page = document[0]
        bounds = pymupdf.Rect()
        for kind, rect in page.get_bboxlog():
            if kind != "ignore-text":
                bounds |= pymupdf.Rect(rect)
        if bounds.is_empty or bounds.is_infinite:
            raise EngravingError("预览谱行为空，请重试生成。")
        # MuPDF reports ink in PDF points. Map it back to the outer SVG units
        # and keep room for browser text metrics, strokes, and the brace.
        x, y, width, height = map(float, svg.attrib["viewBox"].split())
        px = width / page.rect.width
        py = height / page.rect.height
        left = x + bounds.x0 * px - 16
        top = y + bounds.y0 * py - 16
        cropped_width = bounds.width * px + 32
        cropped_height = bounds.height * py + 32

    # Move the isolated system into the new, smaller viewport.
    for child in svg:
        if _has_class(child, "definition-scale"):
            child.set("transform", f"translate({-left:.2f}, {-top:.2f}) {child.attrib['transform']}")
    svg.set("viewBox", f"0 0 {cropped_width:.2f} {cropped_height:.2f}")
    svg.set("width", f"{cropped_width:.2f}")
    svg.set("height", f"{cropped_height:.2f}")
    svg.set("overflow", "hidden")


def _write_systems(pymupdf, page, output_dir, measures, annotated_ids, staff_count,
                   start, number):
    definition, margin = _find_layout(page)
    consumed = start
    for system in (child for child in margin if _has_class(child, "system")):
        bars = [child for child in system if _has_class(child, "measure")]
        if not bars:
            continue
        systems_measures = measures[consumed:consumed + len(bars)]
        if len(systems_measures) != len(bars):
            raise EngravingError("排版后的小节与原谱不一致，请重试生成。")
        rendered_staves = [sum(_has_class(child, "staff") for child in bar) for bar in bars]
        if any(count != staff_count for count in rendered_staves):
            raise EngravingError("排版缺少谱表，请重试生成。")

        ids = [measure["id"] for measure in systems_measures]
        added = [id_ for id_ in ids if id_ in annotated_ids]
        for id_, bar in zip(ids, bars):
            if id_ in annotated_ids and not any(_has_class(item, "fing") for item in bar.iter()):
                raise EngravingError("排版未显示已写回的指法，请重试生成。")

        number += 1
        consumed += len(bars)
        svg_path = output_dir / f"system-{number}.svg"
        svg = _system_svg(page, definition, margin, system)
        _crop_preview(pymupdf, svg)
        ET.ElementTree(svg).write(svg_path, encoding="utf-8", xml_declaration=True)
        yield {
            "measureIds": ids,
            "annotatedMeasureIds": added,
            "staffCount": staff_count,
            "svgPath": svg_path,
        }


def engrave(musicxml_path: Path, output_dir: Path, measures: list[dict[str, str]],
            annotated_ids: set[str], staff_count: int) -> dict:
    """Write the full PDF and SVGs of its complete systems in reading order."""
    try:
        import pymupdf
        import verovio
    except ImportError as exc:
        raise EngravingError("排版组件未安装，需要 Verovio 和 PyMuPDF。") from exc

    try:
        musicxml = musicxml_path.read_text(encoding="utf-8-sig")
        score = ET.fromstring(musicxml)
        encoded_breaks = any(
            element.get("new-system") == "yes" or element.get("new-page") == "yes"
            for element in score.iter() if element.tag.rsplit("}", 1)[-1] == "print"
        )
        toolkit = _toolkit(verovio)
        toolkit.setOptions({
            "breaks": "encoded" if encoded_breaks else "auto",
            "footer": "none",
            "pageWidth": 2100,
            "pageHeight": 2970,
            "scale": 45,
            "svgViewBox": True,
            "xmlIdSeed": 42,
        })
        if not toolkit.loadData(musicxml) or not toolkit.getPageCount():
            raise EngravingError("无法排版已生成的 MusicXML，请重试生成。")

        systems = []
        measure_offset = 0
        pdf_path = output_dir / "score.pdf"
        with pymupdf.open() as pdf:
            for page_number in range(1, toolkit.getPageCount() + 1):
                svg = ET.fromstring(toolkit.renderToSVG(page_number))
                _normalize_viewport(svg)
                with _as_pdf(pymupdf, ET.tostring(svg, encoding="utf-8")) as rendered:
                    page = pdf.new_page(width=595.28, height=841.89)
                    print_area = page.rect + (18, 18, -18, -18)
                    page.show_pdf_page(print_area, rendered, 0)
                page_systems = list(_write_systems(
                    pymupdf, svg, output_dir, measures, annotated_ids, staff_count,
                    measure_offset, len(systems),
                ))
                measure_offset += sum(len(system["measureIds"]) for system in page_systems)
                systems.extend(page_systems)
            if not systems or measure_offset != len(measures):
                raise EngravingError("排版后的小节与原谱不一致，请重试生成。")
            pdf.save(pdf_path, deflate=True, no_new_id=True)
        return {"systems": systems, "pdfPath": pdf_path}
    except EngravingError:
        raise
    except (OSError, RuntimeError, ValueError, ET.ParseError) as exc:
        raise EngravingError("生成 PDF 或预览谱行失败，请重试。") from exc
