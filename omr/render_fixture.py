"""Rasterize the authored fixture with Verovio 6.4.1 and resvg-py 0.2.6."""
import argparse
from pathlib import Path

import resvg_py
import verovio


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reference", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--transparent", action="store_true")
    args = parser.parse_args()

    toolkit = verovio.toolkit()
    toolkit.setOptions({
        "pageWidth": 1700, "pageHeight": 1200, "scale": 67,
        "breaks": "encoded", "header": "none", "footer": "none",
        "adjustPageHeight": True, "noJustification": False,
        "pageMarginTop": 90, "pageMarginBottom": 90,
        "pageMarginLeft": 75, "pageMarginRight": 75,
    })
    if not toolkit.loadFile(str(args.reference)) or toolkit.getPageCount() != 1:
        parser.error("expected the one-page fixture")
    svg = toolkit.renderToSVG(1)
    background = None if args.transparent else "white"
    args.output.write_bytes(resvg_py.svg_to_bytes(svg_string=svg, zoom=2, background=background))


if __name__ == "__main__":
    main()
