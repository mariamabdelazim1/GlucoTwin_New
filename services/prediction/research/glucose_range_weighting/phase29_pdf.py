"""Lay out the Phase 29 report and figures as a landscape presentation PDF."""
from __future__ import annotations

import re
from html import escape

from reportlab import rl_config
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.utils import ImageReader
from reportlab.platypus import Image, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from report_phase29 import FIGURES, REPORT, RESULTS, report_sections

NAVY = colors.HexColor("#183043")
MUTED = colors.HexColor("#536579")
ACCENT = colors.HexColor("#26756c")
LIGHT = colors.HexColor("#eff5f6")
LINE = colors.HexColor("#d7e2e7")
WIDTH, HEIGHT = landscape(A4)
MARGIN = 43
BODY = ParagraphStyle("body", fontName="Helvetica", fontSize=10.3, leading=13.8,
                      textColor=NAVY, spaceAfter=8, splitLongWords=True)
TITLE = ParagraphStyle("title", parent=BODY, fontName="Helvetica-Bold", fontSize=25,
                       leading=30, spaceAfter=15)
COVER = ParagraphStyle("cover", parent=TITLE, fontSize=34, leading=40, spaceAfter=8)
SMALL = ParagraphStyle("small", parent=BODY, fontSize=9.2, leading=12.4, textColor=MUTED)
CELL = ParagraphStyle("cell", parent=BODY, fontSize=9.15, leading=11.8, spaceAfter=0)
CELL_CENTER = ParagraphStyle("cell centered", parent=CELL, alignment=TA_CENTER)
HEADER = ParagraphStyle("header cell", parent=CELL, fontName="Helvetica-Bold", textColor=colors.white)
HEADER_CENTER = ParagraphStyle("header centered", parent=HEADER, alignment=TA_CENTER)


def rich_text(value):
    value = escape(value.replace("→", "to"), quote=False)
    value = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"<font color='#26756c'>\1</font>", value)
    value = re.sub(r"\*\*([^*]+)\*\*", r"<b>\1</b>", value)
    return re.sub(r"`([^`]+)`", r"<font face='Courier'>\1</font>", value)


def render_table(block, span):
    rows = [[c.strip() for c in line.strip("|").split("|")] for line in block.splitlines()]
    header, data = rows[0], rows[2:]
    if len(header) == 2 and header[0] == "Active component":
        widths = [0.24 * span, 0.76 * span]
        numeric = False
    else:
        widths = [span * 0.27, *([span * 0.73 / (len(header) - 1)] * (len(header) - 1))]
        numeric = True
    cells = [[Paragraph(rich_text(value), HEADER_CENTER if numeric and i else HEADER)
              for i, value in enumerate(header)]]
    cells.extend([Paragraph(rich_text(value), CELL_CENTER if numeric and i else CELL)
                  for i, value in enumerate(row)] for row in data)
    tab = Table(cells, colWidths=widths, repeatRows=1, hAlign="LEFT")
    tab.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), NAVY),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [LIGHT, colors.white]),
        ("LINEBELOW", (0, -1), (-1, -1), 0.55, LINE),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 3.05),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3.05),
        ("LEFTPADDING", (0, 0), (-1, -1), 11),
        ("RIGHTPADDING", (0, 0), (-1, -1), 11),
    ]))
    return [tab, Spacer(1, 10)]


def render_body(body, span):
    for block in body.split("\n\n"):
        if block.startswith("|"):
            yield from render_table(block, span)
        elif block.startswith("- "):
            for line in block.splitlines():
                yield Paragraph(rich_text(line[2:]), BODY, bulletText="•")
        else:
            yield Paragraph(rich_text(block), BODY)


def page_footer(canvas, doc):
    canvas.setFillColor(ACCENT)
    canvas.rect(0, HEIGHT - 6, WIDTH, 6, fill=1, stroke=0)
    canvas.setStrokeColor(LINE)
    canvas.line(MARGIN, 33, WIDTH - MARGIN, 33)
    canvas.setFillColor(MUTED)
    canvas.setFont("Helvetica", 8.5)
    canvas.drawString(MARGIN, 20, "GLUCOTWIN  /  PHASE 29  /  EXPLORATORY PADOVA EVALUATION")
    canvas.drawRightString(WIDTH - MARGIN, 20, f"{doc.page:02d}")


def main():
    rl_config.useA85 = False
    doc = SimpleDocTemplate(
        str(REPORT.with_suffix(".pdf")), pagesize=(WIDTH, HEIGHT),
        title="GlucoTwin Phase 29 | Final A0 vs R6 seed 123",
        leftMargin=MARGIN, rightMargin=MARGIN, topMargin=40, bottomMargin=42,
    )
    span = doc.width - 12
    story = []
    for index, (heading, body) in enumerate(report_sections()):
        if index == 0:
            story.extend([
                Paragraph("GLUCOTWIN  /  GRADUATION PROJECT  /  PHASE 29", SMALL),
                Paragraph("A0 vs R6 seed 123", COVER),
                Paragraph("Frozen deployment-proxy forecasts and offline bolus optimizer evaluation", SMALL),
                Spacer(1, 6),
            ])
        else:
            story.extend([PageBreak(), Paragraph(heading, TITLE)])
        story.extend(render_body(body, span))
    for stem, label in FIGURES:
        filename = str(RESULTS / "figures" / f"{stem}.png")
        width, height = ImageReader(filename).getSize()
        scale = min(span / width, (doc.height - 24) / height)
        story.extend([PageBreak(), Paragraph(f"PHASE 29  /  FIGURE  /  {escape(label.upper())}", SMALL),
                      Image(filename, width=scale * width, height=scale * height)])
    doc.build(story, onFirstPage=page_footer, onLaterPages=page_footer)


if __name__ == "__main__":
    main()
