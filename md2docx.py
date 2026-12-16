# -*- coding: utf-8 -*-
"""交付包 md → docx（公文排版：黑体二号标题 + 仿宋_GB2312三号正文）

作为模块用：import md2docx; md2docx.convert(src, dst)
命令行：python3 md2docx.py <输入.md> <输出.docx>
支持：# 标题、## 一级、### 二级、#### 三级、| 表格 |、- 列表、**加粗**、> 说明行、--- 分隔。
"""
import re
import sys

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt

BODY_FONT = "仿宋_GB2312"
HEAD_FONT = "黑体"
KAI_FONT = "楷体"
PAGE_W = 15.6  # 版心宽 cm


def set_run(run, size=16, font=BODY_FONT, bold=False):
    run.font.size = Pt(size)
    run.font.name = font
    run.font.bold = bold
    run._element.rPr.rFonts.set(qn("w:eastAsia"), font)


def add_inline(par, text, size=16, font=BODY_FONT):
    for i, seg in enumerate(re.split(r"\*\*(.+?)\*\*", text)):
        if seg:
            set_run(par.add_run(seg), size=size, font=font, bold=(i % 2 == 1))


def body(doc, text, indent=True, size=16, prefix=""):
    p = doc.add_paragraph()
    pf = p.paragraph_format
    pf.line_spacing = Pt(28)
    pf.space_before = Pt(0)
    pf.space_after = Pt(0)
    pf.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    if indent:
        pf.first_line_indent = Cm(0.74)
    if prefix:
        set_run(p.add_run(prefix), size=size)
    add_inline(p, text, size=size)
    return p


def heading(doc, text, level):
    p = doc.add_paragraph()
    pf = p.paragraph_format
    pf.line_spacing = Pt(28)
    pf.space_before = Pt(10 if level == 1 else 6)
    pf.space_after = Pt(4)
    pf.keep_with_next = True
    font = HEAD_FONT if level == 1 else (KAI_FONT if level == 2 else BODY_FONT)
    set_run(p.add_run(text), size=16, font=font, bold=True)
    return p


def cell_text(cell, text, bold=False):
    cell.text = ""
    p = cell.paragraphs[0]
    p.paragraph_format.line_spacing = Pt(14)
    p.paragraph_format.space_before = Pt(1)
    p.paragraph_format.space_after = Pt(1)
    for i, seg in enumerate(re.split(r"\*\*(.+?)\*\*", text)):
        if seg:
            set_run(p.add_run(seg), size=9, font=(HEAD_FONT if bold else BODY_FONT),
                    bold=(bold or i % 2 == 1))


def cant_split(row, header=False):
    tr_pr = row._tr.get_or_add_trPr()
    tr_pr.append(OxmlElement("w:cantSplit"))
    if header:
        tr_pr.append(OxmlElement("w:tblHeader"))


def add_table(doc, rows):
    ncol = max(len(r) for r in rows)
    rows = [r + [""] * (ncol - len(r)) for r in rows]
    t = doc.add_table(rows=len(rows), cols=ncol)
    t.style = "Table Grid"
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    t.autofit = False
    widths = {2: [3.4, 12.2], 3: [3.6, 6.4, 5.6], 4: [2.6, 4.6, 4.6, 3.8],
              5: [2.2, 3.6, 3.9, 3.4, 2.5]}.get(ncol, [PAGE_W / ncol] * ncol)
    for j, h in enumerate(rows[0]):
        cell_text(t.rows[0].cells[j], h, bold=True)
    for i, r in enumerate(rows[1:], start=1):
        for j in range(ncol):
            cell_text(t.rows[i].cells[j], r[j])
    for i, row in enumerate(t.rows):
        cant_split(row, header=(i == 0))
        for j, cell in enumerate(row.cells):
            cell.width = Cm(widths[j])
    doc.add_paragraph()


def convert(src, dst):
    lines = open(src, encoding="utf-8").read().splitlines()
    doc = Document()
    sec = doc.sections[0]
    sec.page_width, sec.page_height = Cm(21), Cm(29.7)
    sec.top_margin, sec.bottom_margin = Cm(3.7), Cm(3.5)
    sec.left_margin, sec.right_margin = Cm(2.8), Cm(2.6)
    normal = doc.styles["Normal"]
    normal.font.size = Pt(16)
    normal.font.name = BODY_FONT
    normal.element.rPr.rFonts.set(qn("w:eastAsia"), BODY_FONT)

    i, n, title_done = 0, len(lines), False
    while i < n:
        line = lines[i].rstrip().strip()
        if not line or line == "---":
            i += 1
            continue
        if line.startswith("# ") and not title_done:
            p = doc.add_paragraph()
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            p.paragraph_format.space_before = Pt(12)
            p.paragraph_format.space_after = Pt(10)
            set_run(p.add_run(line[2:].strip()), size=22, font=HEAD_FONT, bold=True)
            title_done = True
        elif re.match(r"^#{4,6}\s+", line):
            heading(doc, re.sub(r"^#{4,6}\s+", "", line), 3)
        elif line.startswith("## "):
            heading(doc, line[3:].strip(), 1)
        elif line.startswith("### "):
            heading(doc, line[4:].strip(), 2)
        elif line.startswith(">"):
            p = doc.add_paragraph()
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            p.paragraph_format.line_spacing = Pt(22)
            add_inline(p, line.lstrip("> ").strip(), size=12, font=KAI_FONT)
        elif line.startswith("|"):
            block = []
            while i < n and lines[i].strip().startswith("|"):
                s = lines[i].strip()
                if not re.fullmatch(r"[\s:\-|]+", s):
                    block.append([c.strip() for c in s.strip("|").split("|")])
                i += 1
            if len(block) >= 2:
                add_table(doc, block)
            continue
        elif re.match(r"^[-*]\s+", line):
            body(doc, re.sub(r"^[-*]\s+", "", line), prefix="·")
        else:
            body(doc, line)
        i += 1

    doc.save(dst)
    return str(dst)


def main():
    print("已生成", convert(sys.argv[1], sys.argv[2]))


if __name__ == "__main__":
    main()