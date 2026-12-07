#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Generator Laporan Kerja Praktik / Magang (Format Standar Kampus Indonesia)
Berdasarkan struktur template Daftar Isi, Daftar Tabel, Daftar Gambar,
Daftar Lampiran, Bab I-IV, dan Daftar Pustaka yang diberikan pengguna.

Spesifikasi Tata Letak:
- Kertas A4 (21.0 x 29.7 cm), Margin: Kiri 4 cm, Atas 4 cm, Kanan 3 cm, Bawah 3 cm
- Font: Times New Roman 12 pt (isi paragraf), spasi 1.5, rata kiri-kanan (Justify)
- Gaya Resmi Hitam-Putih Akademik (#000000)
- Penomoran Halaman:
  * Section 1 (Cover tanpa nomor; Kata Pengantar s/d Daftar Lampiran angka Romawi i, ii, ...)
  * Section 2 (Bab I s/d Lampiran angka Arab 1, 2, 3, ...)

Output:
  output/final docs/Laporan_Kerja_Praktik_ANPR_Kampus.docx
"""

import os
from pathlib import Path
import docx
from docx.shared import Cm, Inches, Pt, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.section import WD_SECTION_START
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import nsdecls, qn

PROJECT_ROOT = Path(__file__).resolve().parent.parent
OUT_DOCX = PROJECT_ROOT / "output" / "final docs" / "Laporan_Kerja_Praktik_ANPR_Kampus.docx"
ARCH_IMG = PROJECT_ROOT / "scratch" / "diagram_architecture_bw.png"
FLOW_IMG = PROJECT_ROOT / "scratch" / "diagram_workflow_bw.png"

BLACK = RGBColor(0x00, 0x00, 0x00)
BODY_FONT = "Times New Roman"


# ==============================================================================
# HELPER XML & FORMATTING WORD
# ==============================================================================
def set_update_fields_on_open(doc):
    settings = doc.settings.element
    update_fields = settings.find(qn("w:updateFields"))
    if update_fields is None:
        update_fields = OxmlElement("w:updateFields")
        settings.append(update_fields)
    update_fields.set(qn("w:val"), "true")


def configure_a4_margins(section):
    section.page_width = Cm(21.0)
    section.page_height = Cm(29.7)
    section.top_margin = Cm(4.0)
    section.left_margin = Cm(4.0)
    section.right_margin = Cm(3.0)
    section.bottom_margin = Cm(3.0)


def set_page_number_format(section, fmt="decimal", start=None):
    sectPr = section._sectPr
    for child in list(sectPr):
        if child.tag == qn("w:pgNumType"):
            sectPr.remove(child)
    pgNumType = OxmlElement("w:pgNumType")
    pgNumType.set(qn("w:fmt"), fmt)
    if start is not None:
        pgNumType.set(qn("w:start"), str(start))
    sectPr.append(pgNumType)


def add_page_number_footer(footer):
    footer.is_linked_to_previous = False
    p = footer.paragraphs[0]
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_before = Pt(0)
    p.paragraph_format.space_after = Pt(0)

    r_begin = p.add_run()
    fldChar1 = OxmlElement("w:fldChar")
    fldChar1.set(qn("w:fldCharType"), "begin")
    r_begin._r.append(fldChar1)

    r_instr = p.add_run()
    instrText = OxmlElement("w:instrText")
    instrText.set(qn("xml:space"), "preserve")
    instrText.text = " PAGE "
    r_instr._r.append(instrText)

    r_sep = p.add_run()
    fldChar2 = OxmlElement("w:fldChar")
    fldChar2.set(qn("w:fldCharType"), "separate")
    r_sep._r.append(fldChar2)

    r_val = p.add_run("1")
    r_val.font.name = BODY_FONT
    r_val.font.size = Pt(11)
    r_val.font.color.rgb = BLACK

    r_end = p.add_run()
    fldChar3 = OxmlElement("w:fldChar")
    fldChar3.set(qn("w:fldCharType"), "end")
    r_end._r.append(fldChar3)


def configure_styles(doc):
    normal = doc.styles["Normal"]
    normal.font.name = BODY_FONT
    normal.font.size = Pt(12)
    normal.font.color.rgb = BLACK
    normal.paragraph_format.line_spacing = 1.5
    normal.paragraph_format.space_before = Pt(0)
    normal.paragraph_format.space_after = Pt(6)

    for lvl, sz in [("Heading 1", 14), ("Heading 2", 12), ("Heading 3", 12)]:
        st = doc.styles[lvl]
        st.font.name = BODY_FONT
        st.font.size = Pt(sz)
        st.font.bold = True
        st.font.color.rgb = BLACK
        st.paragraph_format.line_spacing = 1.5
        st.paragraph_format.keep_with_next = True


def add_center_title(doc, text, size=14, bold=True, space_before=0, space_after=12, style_name=None):
    if style_name:
        p = doc.add_paragraph(style=style_name)
    else:
        p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_before = Pt(space_before)
    p.paragraph_format.space_after = Pt(space_after)
    p.paragraph_format.line_spacing = 1.5
    p.paragraph_format.keep_with_next = True
    r = p.add_run(text)
    r.bold = bold
    r.font.name = BODY_FONT
    r.font.size = Pt(size)
    r.font.color.rgb = BLACK
    return p


def add_chapter_heading(doc, bab_label, title_text="", page_break=True):
    if page_break:
        doc.add_page_break()
    p = doc.add_paragraph(style="Heading 1")
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_before = Pt(0)
    p.paragraph_format.space_after = Pt(12)
    p.paragraph_format.line_spacing = 1.5
    p.paragraph_format.keep_with_next = True
    full_title = f"{bab_label}\n{title_text}" if title_text else bab_label
    r = p.add_run(full_title)
    r.bold = True
    r.font.name = BODY_FONT
    r.font.size = Pt(14)
    r.font.color.rgb = BLACK
    return p


def add_h2(doc, text):
    p = doc.add_paragraph(style="Heading 2")
    p.alignment = WD_ALIGN_PARAGRAPH.LEFT
    p.paragraph_format.space_before = Pt(10)
    p.paragraph_format.space_after = Pt(4)
    p.paragraph_format.line_spacing = 1.5
    p.paragraph_format.keep_with_next = True
    r = p.add_run(text)
    r.bold = True
    r.font.name = BODY_FONT
    r.font.size = Pt(12)
    r.font.color.rgb = BLACK
    return p


def add_h3(doc, text):
    p = doc.add_paragraph(style="Heading 3")
    p.alignment = WD_ALIGN_PARAGRAPH.LEFT
    p.paragraph_format.space_before = Pt(8)
    p.paragraph_format.space_after = Pt(3)
    p.paragraph_format.line_spacing = 1.5
    p.paragraph_format.keep_with_next = True
    r = p.add_run(text)
    r.bold = True
    r.font.name = BODY_FONT
    r.font.size = Pt(12)
    r.font.color.rgb = BLACK
    return p


def add_body_p(doc, text, first_line_indent_cm=0.0, bold_prefix=None, space_after=6):
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    p.paragraph_format.line_spacing = 1.5
    p.paragraph_format.space_before = Pt(0)
    p.paragraph_format.space_after = Pt(space_after)
    if first_line_indent_cm:
        p.paragraph_format.first_line_indent = Cm(first_line_indent_cm)
    if bold_prefix:
        rb = p.add_run(bold_prefix)
        rb.bold = True
        rb.font.name = BODY_FONT
        rb.font.size = Pt(12)
        rb.font.color.rgb = BLACK
    r = p.add_run(text)
    r.font.name = BODY_FONT
    r.font.size = Pt(12)
    r.font.color.rgb = BLACK
    return p


def add_bullet_p(doc, text, bold_prefix=None):
    p = doc.add_paragraph(style="List Bullet")
    p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    p.paragraph_format.line_spacing = 1.5
    p.paragraph_format.space_before = Pt(0)
    p.paragraph_format.space_after = Pt(3)
    if bold_prefix:
        rb = p.add_run(bold_prefix)
        rb.bold = True
        rb.font.name = BODY_FONT
        rb.font.size = Pt(12)
        rb.font.color.rgb = BLACK
    r = p.add_run(text)
    r.font.name = BODY_FONT
    r.font.size = Pt(12)
    r.font.color.rgb = BLACK
    return p


def add_numbered_p(doc, num_str, text, bold_prefix=None):
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    p.paragraph_format.left_indent = Cm(0.7)
    p.paragraph_format.first_line_indent = Cm(-0.7)
    p.paragraph_format.line_spacing = 1.5
    p.paragraph_format.space_before = Pt(0)
    p.paragraph_format.space_after = Pt(3)
    rn = p.add_run(f"{num_str}  ")
    rn.font.name = BODY_FONT
    rn.font.size = Pt(12)
    rn.font.color.rgb = BLACK
    if bold_prefix:
        rb = p.add_run(bold_prefix)
        rb.bold = True
        rb.font.name = BODY_FONT
        rb.font.size = Pt(12)
        rb.font.color.rgb = BLACK
    r = p.add_run(text)
    r.font.name = BODY_FONT
    r.font.size = Pt(12)
    r.font.color.rgb = BLACK
    return p


def set_cell_margins(cell, top=70, bottom=70, left=100, right=100):
    tcPr = cell._tc.get_or_add_tcPr()
    tcPr.append(parse_xml(
        f'<w:tcMar {nsdecls("w")}>'
        f'<w:top w:w="{top}" w:type="dxa"/>'
        f'<w:bottom w:w="{bottom}" w:type="dxa"/>'
        f'<w:left w:w="{left}" w:type="dxa"/>'
        f'<w:right w:w="{right}" w:type="dxa"/>'
        f'</w:tcMar>'
    ))


def set_bw_table_borders(table, outer_sz="8", inner_sz="4"):
    tblPr = table._tbl.tblPr
    tblPr.append(parse_xml(
        f'<w:tblBorders {nsdecls("w")}>'
        f'<w:top w:val="single" w:sz="{outer_sz}" w:space="0" w:color="000000"/>'
        f'<w:bottom w:val="single" w:sz="{outer_sz}" w:space="0" w:color="000000"/>'
        f'<w:left w:val="single" w:sz="{outer_sz}" w:space="0" w:color="000000"/>'
        f'<w:right w:val="single" w:sz="{outer_sz}" w:space="0" w:color="000000"/>'
        f'<w:insideH w:val="single" w:sz="{inner_sz}" w:space="0" w:color="000000"/>'
        f'<w:insideV w:val="single" w:sz="{inner_sz}" w:space="0" w:color="000000"/>'
        f'</w:tblBorders>'
    ))


def add_table_caption(doc, label, title):
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_before = Pt(8)
    p.paragraph_format.space_after = Pt(4)
    p.paragraph_format.line_spacing = 1.15
    p.paragraph_format.keep_with_next = True
    r1 = p.add_run(f"{label} ")
    r1.bold = True
    r1.font.name = BODY_FONT
    r1.font.size = Pt(11)
    r1.font.color.rgb = BLACK
    r2 = p.add_run(title)
    r2.font.name = BODY_FONT
    r2.font.size = Pt(11)
    r2.font.color.rgb = BLACK
    return p


def add_figure_caption(doc, label, title):
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_before = Pt(4)
    p.paragraph_format.space_after = Pt(8)
    p.paragraph_format.line_spacing = 1.15
    r1 = p.add_run(f"{label} ")
    r1.bold = True
    r1.font.name = BODY_FONT
    r1.font.size = Pt(11)
    r1.font.color.rgb = BLACK
    r2 = p.add_run(title)
    r2.font.name = BODY_FONT
    r2.font.size = Pt(11)
    r2.font.color.rgb = BLACK
    return p


def add_academic_table(doc, headers, rows, col_widths_cm=None, font_size=10.0, bold_first_col=True):
    tbl = doc.add_table(rows=1 + len(rows), cols=len(headers))
    tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    set_bw_table_borders(tbl)

    hdr_cells = tbl.rows[0].cells
    for i, h in enumerate(headers):
        set_cell_margins(hdr_cells[i], top=70, bottom=70, left=90, right=90)
        tcPr = hdr_cells[i]._tc.get_or_add_tcPr()
        tcPr.append(parse_xml(
            f'<w:tcBorders {nsdecls("w")}>'
            f'<w:bottom w:val="single" w:sz="12" w:space="0" w:color="000000"/>'
            f'</w:tcBorders>'
        ))
        p = hdr_cells[i].paragraphs[0]
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.space_before = Pt(0)
        p.paragraph_format.space_after = Pt(0)
        p.paragraph_format.line_spacing = 1.15
        r = p.add_run(h)
        r.bold = True
        r.font.name = BODY_FONT
        r.font.size = Pt(font_size)
        r.font.color.rgb = BLACK
        if col_widths_cm and i < len(col_widths_cm):
            hdr_cells[i].width = Cm(col_widths_cm[i])

    for r_idx, row_vals in enumerate(rows):
        row_cells = tbl.rows[r_idx + 1].cells
        for c_idx, val in enumerate(row_vals):
            set_cell_margins(row_cells[c_idx], top=55, bottom=55, left=90, right=90)
            p = row_cells[c_idx].paragraphs[0]
            p.alignment = WD_ALIGN_PARAGRAPH.LEFT
            p.paragraph_format.space_before = Pt(0)
            p.paragraph_format.space_after = Pt(0)
            p.paragraph_format.line_spacing = 1.15
            r = p.add_run(str(val))
            r.font.name = BODY_FONT
            r.font.size = Pt(font_size)
            r.font.color.rgb = BLACK
            if bold_first_col and c_idx == 0:
                r.bold = True
            if col_widths_cm and c_idx < len(col_widths_cm):
                row_cells[c_idx].width = Cm(col_widths_cm[c_idx])

    sp = doc.add_paragraph()
    sp.paragraph_format.space_before = Pt(0)
    sp.paragraph_format.space_after = Pt(4)
    return tbl


def add_placeholder_box(doc, title_text, height_cm=4.5):
    tbl = doc.add_table(rows=1, cols=1)
    tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    set_bw_table_borders(tbl, outer_sz="6", inner_sz="4")
    cell = tbl.rows[0].cells[0]
    cell.width = Cm(12.5)
    trPr = tbl.rows[0]._tr.get_or_add_trPr()
    trPr.append(parse_xml(f'<w:trHeight {nsdecls("w")} w:val="{int(height_cm * 567)}" w:hRule="atLeast"/>'))
    tcPr = cell._tc.get_or_add_tcPr()
    tcPr.append(parse_xml(f'<w:vAlign {nsdecls("w")} w:val="center"/>'))
    p = cell.paragraphs[0]
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_before = Pt(0)
    p.paragraph_format.space_after = Pt(0)
    r = p.add_run(title_text)
    r.italic = True
    r.font.name = BODY_FONT
    r.font.size = Pt(11)
    r.font.color.rgb = BLACK


def add_code_box(doc, code_text):
    tbl = doc.add_table(rows=1, cols=1)
    tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    set_bw_table_borders(tbl, outer_sz="4", inner_sz="4")
    cell = tbl.rows[0].cells[0]
    cell.width = Cm(13.8)
    set_cell_margins(cell, top=80, bottom=80, left=120, right=120)
    p = cell.paragraphs[0]
    p.alignment = WD_ALIGN_PARAGRAPH.LEFT
    p.paragraph_format.space_before = Pt(0)
    p.paragraph_format.space_after = Pt(0)
    p.paragraph_format.line_spacing = 1.08
    r = p.add_run(code_text)
    r.font.name = "Consolas"
    r.font.size = Pt(8.5)
    r.font.color.rgb = BLACK

    sp = doc.add_paragraph()
    sp.paragraph_format.space_before = Pt(0)
    sp.paragraph_format.space_after = Pt(4)


def add_list_entry_with_dots(doc, label, page_hint="...", indent_cm=0.0, bold=False):
    p = doc.add_paragraph()
    p.paragraph_format.left_indent = Cm(indent_cm)
    p.paragraph_format.space_before = Pt(0)
    p.paragraph_format.space_after = Pt(2)
    p.paragraph_format.line_spacing = 1.25
    # Right-aligned tab stop with dot leader at 14.0 cm (within 21 - 4 - 3 = 14.0 cm text width)
    pPr = p._p.get_or_add_pPr()
    tabs = parse_xml(
        f'<w:tabs {nsdecls("w")}>'
        f'<w:tab w:val="right" w:leader="dot" w:pos="7938"/>'
        f'</w:tabs>'
    )
    pPr.append(tabs)

    r1 = p.add_run(label)
    r1.bold = bold
    r1.font.name = BODY_FONT
    r1.font.size = Pt(11)
    r1.font.color.rgb = BLACK

    r_tab = p.add_run("\t")
    r_tab.font.name = BODY_FONT
    r_tab.font.size = Pt(11)

    r2 = p.add_run(page_hint)
    r2.bold = bold
    r2.font.name = BODY_FONT
    r2.font.size = Pt(11)
    r2.font.color.rgb = BLACK
    return p


def add_word_toc_with_cached_entries(doc, toc_entries):
    """Menambahkan field TOC asli Word (begin..separate..cached entries..end) tanpa duplikasi saat update."""
    p_start = doc.add_paragraph()
    p_start.paragraph_format.space_before = Pt(0)
    p_start.paragraph_format.space_after = Pt(2)

    r_begin = p_start.add_run()
    fc1 = OxmlElement("w:fldChar")
    fc1.set(qn("w:fldCharType"), "begin")
    r_begin._r.append(fc1)

    r_instr = p_start.add_run()
    it = OxmlElement("w:instrText")
    it.set(qn("xml:space"), "preserve")
    it.text = ' TOC \\o "1-3" \\h \\z \\u '
    r_instr._r.append(it)

    r_sep = p_start.add_run()
    fc2 = OxmlElement("w:fldChar")
    fc2.set(qn("w:fldCharType"), "separate")
    r_sep._r.append(fc2)

    for lbl, pg, ind, bld in toc_entries:
        add_list_entry_with_dots(doc, lbl, pg, indent_cm=ind, bold=bld)

    p_end = doc.add_paragraph()
    p_end.paragraph_format.space_before = Pt(0)
    p_end.paragraph_format.space_after = Pt(0)
    r_end = p_end.add_run()
    fc3 = OxmlElement("w:fldChar")
    fc3.set(qn("w:fldCharType"), "end")
    r_end._r.append(fc3)


# ==============================================================================
# PEMBANGUNAN DOKUMEN UTAMA
# ==============================================================================
def build_report():
    doc = docx.Document()
    set_update_fields_on_open(doc)
    configure_styles(doc)

    # --------------------------------------------------------------------------
    # SECTION 1: COVER + BAGIAN AWAL (Romawi i, ii, iii, ...)
    # --------------------------------------------------------------------------
    sec1 = doc.sections[0]
    configure_a4_margins(sec1)
    sec1.different_first_page_header_footer = True
    set_page_number_format(sec1, fmt="lowerRoman", start=1)
    add_page_number_footer(sec1.footer)

    # COVER HALAMAN DEPAN (Tanpa Nomor Halaman)
    add_center_title(doc, "LAPORAN KERJA PRAKTIK (MAGANG)", size=16, bold=True, space_before=12, space_after=6)
    add_center_title(
        doc,
        "IMPLEMENTASI DAN OPTIMASI SISTEM AUTOMATIC NUMBER PLATE RECOGNITION (ANPR)\n"
        "BERBASIS COMPUTER VISION DAN INTEGRASI REST API ALPR KIT 2.9\n"
        "PADA SISTEM PERPARKIRAN PARKOUR",
        size=13,
        bold=True,
        space_before=18,
        space_after=24,
    )

    add_center_title(doc, "Diajukan Sebagai Salah Satu Syarat Kelulusan Mata Kuliah Kerja Praktik", size=12, bold=False, space_before=6, space_after=24)
    add_placeholder_box(doc, "[Tempel Logo Universitas di Sini]", height_cm=4.2)

    p_sp = doc.add_paragraph()
    p_sp.paragraph_format.space_after = Pt(18)

    add_center_title(doc, "Disusun Oleh:", size=12, bold=False, space_before=6, space_after=4)
    add_center_title(doc, "[Isi Nama Lengkap Mahasiswa (Nami)]", size=12, bold=True, space_before=0, space_after=2)
    add_center_title(doc, "NIM: [Isi NIM Mahasiswa]", size=12, bold=True, space_before=0, space_after=18)

    add_center_title(doc, "Pembimbing Akademik: [Isi Nama Dosen Pembimbing]", size=11, bold=False, space_before=0, space_after=2)
    add_center_title(doc, "Supervisor Lapangan: [Isi Nama Supervisor Perusahaan]", size=11, bold=False, space_before=0, space_after=28)

    add_center_title(
        doc,
        "PROGRAM STUDI [ISI PROGRAM STUDI]\n"
        "FAKULTAS [ISI FAKULTAS]\n"
        "[ISI NAMA UNIVERSITAS, MIS. UNIVERSITAS PRESIDENT]\n"
        "2026",
        size=12,
        bold=True,
        space_before=12,
        space_after=0,
    )

    # KATA PENGANTAR (Halaman i)
    doc.add_page_break()
    add_center_title(doc, "KATA PENGANTAR", size=14, bold=True, space_before=0, space_after=12, style_name="Heading 1")

    add_body_p(
        doc,
        "Puji dan syukur penulis panjatkan ke hadirat Tuhan Yang Maha Esa atas limpahan rahmat, kesehatan, "
        "dan kelancaran sehingga penulis dapat menyelesaikan pelaksanaan Kerja Praktik sekaligus menyusun "
        "Laporan Kerja Praktik yang berjudul \"Implementasi dan Optimasi Sistem Automatic Number Plate Recognition "
        "(ANPR) Berbasis Computer Vision dan Integrasi REST API ALPR Kit 2.9 pada Sistem Perparkiran Parkour\" ini dengan baik.",
        first_line_indent_cm=1.0,
    )
    add_body_p(
        doc,
        "Pelaksanaan Kerja Praktik di [Isi Nama Perusahaan] selama periode [Isi Periode Magang] memberikan "
        "pengalaman nyata bagi penulis dalam mengembangkan, menguji, serta menstabilkan sistem pengenalan plat "
        "nomor kendaraan otomatis berbasis kecerdasan buatan (AI/Computer Vision) agar memenuhi standar integrasi "
        "gerbang parkir produksi secara luring (offline LAN). Pada kesempatan ini, penulis menyampaikan terima kasih "
        "yang sebesar-besarnya kepada:",
        first_line_indent_cm=1.0,
    )
    add_numbered_p(doc, "1.", "[Isi Nama Rektor / Dekan Fakultas], selaku pimpinan di [Isi Nama Universitas].")
    add_numbered_p(doc, "2.", "[Isi Nama Kaprodi], selaku Ketua Program Studi [Isi Program Studi].")
    add_numbered_p(doc, "3.", "[Isi Nama Dosen Pembimbing], selaku Dosen Pembimbing Kerja Praktik yang telah memberikan arahan akademik.")
    add_numbered_p(doc, "4.", "[Isi Nama Supervisor Lapangan], selaku Supervisor Lapangan di [Isi Nama Perusahaan] yang telah membimbing secara teknis sepanjang proyek ANPR berlangsung.")
    add_numbered_p(doc, "5.", "Seluruh tim teknis Parkour serta keluarga dan rekan-rekan yang senantiasa memberikan dukungan moral dan teknis.")
    add_body_p(
        doc,
        "Penulis menyadari bahwa laporan ini masih memiliki keterbatasan dan terbuka terhadap kritik serta saran yang membangun. "
        "Semoga laporan ini dapat memberikan manfaat bagi pembaca, pihak perusahaan, maupun pengembangan sistem perparkiran cerdas selanjutnya.",
        first_line_indent_cm=1.0,
    )

    p_ttd = doc.add_paragraph()
    p_ttd.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    p_ttd.paragraph_format.space_before = Pt(18)
    r_ttd = p_ttd.add_run("[Isi Kota], Desember 2026\n\n\n[Isi Nama Lengkap Mahasiswa]")
    r_ttd.font.name = BODY_FONT
    r_ttd.font.size = Pt(12)
    r_ttd.font.color.rgb = BLACK

    # DAFTAR ISI
    doc.add_page_break()
    add_center_title(doc, "DAFTAR ISI", size=14, bold=True, space_before=0, space_after=8, style_name="Heading 1")

    toc_entries = [
        ("KATA PENGANTAR", "i", 0.0, True),
        ("DAFTAR ISI", "ii", 0.0, True),
        ("DAFTAR TABEL", "iv", 0.0, True),
        ("DAFTAR GAMBAR", "v", 0.0, True),
        ("DAFTAR LAMPIRAN", "vi", 0.0, True),
        ("BAB I  PENDAHULUAN", "1", 0.0, True),
        ("1.1 Latar Belakang", "1", 0.6, False),
        ("1.2 Tujuan", "1", 0.6, False),
        ("1.2.1 Tujuan Umum", "1", 1.2, False),
        ("1.2.2 Tujuan Khusus", "2", 1.2, False),
        ("1.3 Manfaat", "2", 0.6, False),
        ("1.3.1 Bagi Mahasiswa", "2", 1.2, False),
        ("1.3.2 Bagi [Isi Nama Perusahaan]", "2", 1.2, False),
        ("1.3.3 Bagi [Isi Nama Universitas]", "3", 1.2, False),
        ("1.4 Batasan Masalah", "3", 0.6, False),
        ("BAB II  GAMBARAN UMUM TEMPAT KERJA PRAKTIK", "4", 0.0, True),
        ("2.1 Profil Perusahaan/Organisasi", "4", 0.6, False),
        ("2.1.1 Profil dan Sejarah [Isi Nama Perusahaan]", "4", 1.2, False),
        ("2.1.2 Logo Perusahaan", "4", 1.2, False),
        ("2.1.3 Visi, Misi, dan Nilai Perusahaan", "5", 1.2, False),
        ("2.1.4 Struktur Organisasi", "6", 1.2, False),
        ("2.1.5 Lokasi/Unit Pelaksanaan Kerja", "7", 1.2, False),
        ("BAB III  PELAKSANAAN KERJA PRAKTIK", "8", 0.0, True),
        ("3.1 Waktu Pelaksanaan", "8", 0.6, False),
        ("3.2 Tempat Pelaksanaan", "8", 0.6, False),
        ("3.3 Program Kerja Praktik", "8", 0.6, False),
        ("3.3.1 Target Pemecahan Masalah KP", "8", 1.2, False),
        ("3.3.2 Metode Pelaksanaan/Pemecahan Masalah", "9", 1.2, False),
        ("3.3.3 Rencana dan Penjadwalan Kerja", "10", 1.2, False),
        ("3.4 Hasil Implementasi dan Evaluasi Sistem ANPR", "11", 0.6, False),
        ("BAB IV  PENUTUP", "18", 0.0, True),
        ("4.1 Kesimpulan", "18", 0.6, False),
        ("4.2 Saran", "18", 0.6, False),
        ("DAFTAR PUSTAKA", "19", 0.0, True),
    ]
    add_word_toc_with_cached_entries(doc, toc_entries)

    # DAFTAR TABEL
    doc.add_page_break()
    add_center_title(doc, "DAFTAR TABEL", size=14, bold=True, space_before=0, space_after=10, style_name="Heading 1")
    tabel_entries = [
        ("Tabel 3. 1 Jadwal dan Tahapan Pelaksanaan Kerja Praktik (Sep – Des 2026)", "10"),
        ("Tabel 3. 2 Komposisi Model AI dan Konfigurasi Runtime Sistem ANPR", "12"),
        ("Tabel 3. 3 Pemetaan Endpoint REST API Standar ALPR Kit 2.9", "14"),
        ("Tabel 3. 4 Hasil Pengukuran Resource Server pada PC Uji RAM 8 GB (CPU-Only)", "16"),
        ("Tabel 3. 5 Hasil Pengujian Latensi Endpoint /get_plate dan Stabilitas Sistem", "16"),
        ("Tabel 3. 6 Perbandingan Konfigurasi Mode Kerja Engine dan Deployment OS", "17"),
    ]
    for lbl, pg in tabel_entries:
        add_list_entry_with_dots(doc, lbl, pg, indent_cm=0.0, bold=False)

    # DAFTAR GAMBAR
    doc.add_page_break()
    add_center_title(doc, "DAFTAR GAMBAR", size=14, bold=True, space_before=0, space_after=10, style_name="Heading 1")
    gambar_entries = [
        ("Gambar 2. 1 Logo [Isi Nama Perusahaan]", "4"),
        ("Gambar 2. 2 Struktur Organisasi [Isi Nama Perusahaan]", "6"),
        ("Gambar 2. 3 Lokasi Kantor/Unit Pelaksanaan Kerja", "7"),
        ("Gambar 3. 1 Arsitektur Sistem ANPR Parking (Single Binary Multi-Terminal)", "12"),
        ("Gambar 3. 2 Alur Kerja Pipeline Deteksi Kendaraan hingga Transaksi Parkour", "13"),
        ("Gambar 3. 3 Ilustrasi Siklus Housekeeping dan Log Harian (Rolling 10 Hari)", "15"),
    ]
    for lbl, pg in gambar_entries:
        add_list_entry_with_dots(doc, lbl, pg, indent_cm=0.0, bold=False)

    # DAFTAR LAMPIRAN
    doc.add_page_break()
    add_center_title(doc, "DAFTAR LAMPIRAN", size=14, bold=True, space_before=0, space_after=10, style_name="Heading 1")
    lampiran_entries = [
        ("Lampiran 1. Surat Permohonan Magang dari Kampus", "20"),
        ("Lampiran 2. Surat Jawaban Permohonan Magang", "21"),
        ("Lampiran 3. Formulir Penilaian PKL Mahasiswa", "22"),
        ("Lampiran 4. Dokumentasi Kegiatan Kerja Praktik & Riwayat Pengembangan Git", "23"),
    ]
    for lbl, pg in lampiran_entries:
        add_list_entry_with_dots(doc, lbl, pg, indent_cm=0.0, bold=False)

    # --------------------------------------------------------------------------
    # SECTION 2: BAB I - IV + DAFTAR PUSTAKA + LAMPIRAN (Angka Arab 1, 2, 3...)
    # --------------------------------------------------------------------------
    sec2 = doc.add_section(WD_SECTION_START.NEW_PAGE)
    configure_a4_margins(sec2)
    sec2.different_first_page_header_footer = False
    set_page_number_format(sec2, fmt="decimal", start=1)
    add_page_number_footer(sec2.footer)

    # ==========================================================================
    # BAB I PENDAHULUAN
    # ==========================================================================
    add_chapter_heading(doc, "BAB I", "PENDAHULUAN", page_break=False)

    add_h2(doc, "1.1 Latar Belakang")
    add_body_p(
        doc,
        "Perkembangan sistem manajemen perparkiran modern menuntut tingkat otomatisasi, akurasi, dan keandalan yang "
        "tinggi di setiap gerbang masuk maupun gerbang keluar kendaraan. Pada operasional parkir konvensional, pencatatan "
        "nomor polisi kendaraan masih dilakukan secara manual oleh petugas sehingga rentan terjadi kesalahan pengetikan, "
        "memperlambat antrean pada jam sibuk, serta menyulitkan proses pencocokan kendaraan masuk dan keluar.",
        first_line_indent_cm=1.0,
    )
    add_body_p(
        doc,
        "Teknologi Automatic Number Plate Recognition (ANPR) hadir untuk membaca nomor plat kendaraan secara otomatis "
        "dari tangkapan kamera CCTV menggunakan pendekatan Computer Vision dan Deep Learning. Meskipun demikian, penerapan "
        "ANPR di lingkungan gerbang parkir nyata memiliki sejumlah tantangan teknis, antara lain keterbatasan waktu tunggu "
        "(timeout) mesin dispenser Parkour sebesar 2 detik, keterbatasan komputasi perangkat keras di lapangan (Raspberry Pi 4 "
        "berbasis ARM64 maupun PC tanpa GPU berkapasitas RAM 8 GB), gangguan koneksi video RTSP apabila perangkat mengalami sleep "
        "atau kehilangan paket video H.264, serta potensi penuhnya media penyimpanan akibat penumpukan file foto snapshot dan log harian.",
        first_line_indent_cm=1.0,
    )
    add_body_p(
        doc,
        "Berdasarkan kebutuhan tersebut, selama pelaksanaan Kerja Praktik di [Isi Nama Perusahaan], penulis terlibat langsung "
        "dalam perancangan, optimasi pipeline inferensi AI, penyelarasan kontrak REST API ALPR Kit 2.9 dengan sistem Parkour, "
        "pembangunan arsitektur Single Binary Multi-Terminal, penerapan mekanisme logging dan housekeeping otomatis, hingga "
        "persiapan skrip deployment produksi 24/7 (Set-and-Forget).",
        first_line_indent_cm=1.0,
    )

    add_h2(doc, "1.2 Tujuan")
    add_h3(doc, "1.2.1 Tujuan Umum")
    add_numbered_p(doc, "1.", "Mengaplikasikan ilmu pengetahuan dan keterampilan teknik informatika/komputer di dunia kerja profesional.")
    add_numbered_p(doc, "2.", "Memahami alur pengembangan perangkat lunak berskala produksi serta koordinasi teknis antara tim engineer, supervisor, dan klien operasional.")
    add_numbered_p(doc, "3.", "Menghasilkan solusi sistem ANPR yang andal, efisien, dan siap diintegrasikan secara luring (offline LAN) pada gerbang parkir.")

    add_h3(doc, "1.2.2 Tujuan Khusus")
    add_numbered_p(doc, "1.", "Mengintegrasikan engine ANPR berbasis YOLO dan OCR (PaddleOCR / RapidOCR ONNX) dengan dispenser Parkour melalui standar REST API ALPR Kit 2.9 dengan waktu respons di bawah 1 detik.")
    add_numbered_p(doc, "2.", "Mengoptimalkan arsitektur aplikasi menjadi Single Binary Multi-Terminal (Terminal 1 Port 5000, Terminal 2 Port 5001, serta mode 1 proses hemat RAM) untuk menekan penggunaan memori dan CPU.")
    add_numbered_p(doc, "3.", "Menerapkan fitur ketahanan operasional meliputi Auto-Reconnect RTSP anti-lag/freeze, Windows Keep-Awake, Anti-Bisu OCR, Daily Rolling Logger 10 hari, dan Housekeeping otomatis.")
    add_numbered_p(doc, "4.", "Menyediakan paket skrip deployment otomatis (Auto-Start dan Auto-Respawn) untuk Linux systemd dan Windows Task Scheduler guna kesiapan operasional 24/7.")

    add_h2(doc, "1.3 Manfaat")
    add_h3(doc, "1.3.1 Bagi Mahasiswa")
    add_numbered_p(doc, "1.", "Memperoleh pengalaman langsung menangani permasalahan nyata sistem Computer Vision pada perangkat keras terbatas (Raspberry Pi 4 ARM64 dan PC CPU-only).")
    add_numbered_p(doc, "2.", "Melatih kemampuan analisis bottleneck CPU/RAM, debugging integrasi API HTTP lintas jaringan LAN, serta penyusunan dokumentasi teknis standar industri.")

    add_h3(doc, "1.3.2 Bagi [Isi Nama Perusahaan]")
    add_numbered_p(doc, "1.", "Mendapatkan engine ANPR yang stabil, bebas timeout dengan dispenser Parkour, serta terdokumentasi lengkap dari fase eksperimen hingga kesiapan produksi.")
    add_numbered_p(doc, "2.", "Memperoleh hasil pengukuran kapasitas perangkat keras aktual (benchmark 1, 2, dan 4 kamera) sebagai acuan pengadaan perangkat di lapangan.")

    add_h3(doc, "1.3.3 Bagi [Isi Nama Universitas]")
    add_numbered_p(doc, "1.", "Mempererat hubungan kerja sama antara lingkungan akademik dengan industri di bidang kecerdasan buatan dan sistem otomasi perparkiran.")
    add_numbered_p(doc, "2.", "Menjadi referensi pembelajaran dan studi kasus implementasi Computer Vision serta integrasi sistem berbasis REST API.")

    add_h2(doc, "1.4 Batasan Masalah")
    add_numbered_p(doc, "1.", "Sistem dirancang berjalan 100% secara lokal (offline LAN) menggunakan kamera IP CCTV Hikvision melalui protokol RTSP dan terhubung ke client Parkour via HTTP REST API standar ALPR Kit 2.9.")
    add_numbered_p(doc, "2.", "Deteksi difokuskan pada kendaraan Indonesia (mobil, motor, bus, truk) serta klasifikasi bodi kendaraan dan pembacaan plat nomor sipil maupun dinas standar Indonesia.")
    add_numbered_p(doc, "3.", "Skrip Auto-Start dan Auto-Respawn di folder deploy/ telah disiapkan dalam status siap pakai untuk tahap produksi dan baru diaktifkan secara selektif pada unit uji Raspberry Pi sesuai arahan supervisor.")
    add_numbered_p(doc, "4.", "Akurasi pengenalan karakter OCR tetap dipengaruhi oleh kondisi fisik pencahayaan, sudut kamera, serta kejernihan citra plat nomor.")

    # ==========================================================================
    # BAB II GAMBARAN UMUM TEMPAT KERJA PRAKTIK
    # ==========================================================================
    add_chapter_heading(doc, "BAB II", "GAMBARAN UMUM TEMPAT KERJA PRAKTIK", page_break=True)

    add_h2(doc, "2.1 Profil Perusahaan/Organisasi")

    add_h3(doc, "2.1.1 Profil dan Sejarah [Isi Nama Perusahaan]")
    add_body_p(
        doc,
        "[Isi Paragraf Profil dan Sejarah Perusahaan: Jelaskan secara ringkas tahun berdirinya perusahaan, bidang usaha utama "
        "(misalnya penyedia solusi sistem perparkiran, perangkat lunak otomasi, dan integrasi perangkat keras gerbang parkir), "
        "serta perkembangan produk perusahaan hingga mengadopsi sistem ANPR berbasis AI.]",
        first_line_indent_cm=1.0,
    )

    add_h3(doc, "2.1.2 Logo Perusahaan")
    add_placeholder_box(doc, "[Tempel Gambar Logo Perusahaan Resmi di Sini]", height_cm=4.2)
    add_figure_caption(doc, "Gambar 2. 1", "Logo [Isi Nama Perusahaan]")
    add_body_p(
        doc,
        "[Isi Penjelasan Singkat Makna Logo Perusahaan sesuai panduan resmi perusahaan.]",
        first_line_indent_cm=1.0,
    )

    add_h3(doc, "2.1.3 Visi, Misi, dan Nilai Perusahaan")
    add_body_p(doc, "[Isi Visi Perusahaan].", bold_prefix="Visi: ")
    add_body_p(doc, "", bold_prefix="Misi:", space_after=2)
    add_numbered_p(doc, "1.", "[Isi poin misi perusahaan ke-1].")
    add_numbered_p(doc, "2.", "[Isi poin misi perusahaan ke-2].")
    add_numbered_p(doc, "3.", "[Isi poin misi perusahaan ke-3].")
    add_body_p(doc, "[Isi Nilai-Nilai Budaya Kerja Perusahaan].", bold_prefix="Nilai Perusahaan: ")

    add_h3(doc, "2.1.4 Struktur Organisasi")
    add_placeholder_box(doc, "[Tempel Gambar Bagan Struktur Organisasi Perusahaan / Divisi IT di Sini]", height_cm=5.0)
    add_figure_caption(doc, "Gambar 2. 2", "Struktur Organisasi [Isi Nama Perusahaan]")
    add_body_p(
        doc,
        "[Isi penjelasan ringkas mengenai posisi divisi tempat penulis melaksanakan Kerja Praktik serta garis koordinasi "
        "dengan Supervisor Lapangan.]",
        first_line_indent_cm=1.0,
    )

    add_h3(doc, "2.1.5 Lokasi/Unit Pelaksanaan Kerja")
    add_placeholder_box(doc, "[Tempel Foto Kantor / Area Lab Pengujian Gerbang Parkir di Sini]", height_cm=4.5)
    add_figure_caption(doc, "Gambar 2. 3", "Lokasi Kantor/Unit Pelaksanaan Kerja")
    add_body_p(
        doc,
        "Kegiatan Kerja Praktik dilaksanakan pada unit pengembangan perangkat lunak dan pengujian integrasi perangkat keras di "
        "[Isi Nama Perusahaan], yang beralamat di [Isi Alamat Lengkap Perusahaan]. Lingkungan pengujian terdiri atas jaringan "
        "LAN lokal yang menghubungkan IP CCTV Hikvision (Gate Masuk dan Gate Keluar), unit komputasi (Raspberry Pi 4 dan PC Server "
        "Windows), serta mesin Dispenser Parkour.",
        first_line_indent_cm=1.0,
    )

    # ==========================================================================
    # BAB III PELAKSANAAN KERJA PRAKTIK
    # ==========================================================================
    add_chapter_heading(doc, "BAB III", "PELAKSANAAN KERJA PRAKTIK", page_break=True)

    add_h2(doc, "3.1 Waktu Pelaksanaan")
    add_body_p(
        doc,
        "Kerja Praktik dilaksanakan selama [Isi Durasi, mis. 3 Bulan / 16 Minggu] terhitung mulai tanggal "
        "[Isi Tanggal Mulai, mis. 22 September 2026] sampai dengan [Isi Tanggal Selesai, mis. Desember 2026], "
        "dengan jadwal kerja efektif setiap hari [Isi Hari Kerja, mis. Senin s.d. Jumat] pukul [Isi Jam Kerja, mis. 08.30 – 17.30 WIB].",
        first_line_indent_cm=1.0,
    )

    add_h2(doc, "3.2 Tempat Pelaksanaan")
    add_body_p(
        doc,
        "Pelaksanaan Kerja Praktik bertempat di [Isi Nama Perusahaan], Departemen/Divisi [Isi Nama Divisi, mis. IT / Engineering ANPR], "
        "yang berlokasi di [Isi Alamat Lengkap Perusahaan].",
        first_line_indent_cm=1.0,
    )

    add_h2(doc, "3.3 Program Kerja Praktik")
    add_h3(doc, "3.3.1 Target Pemecahan Masalah KP")
    add_body_p(
        doc,
        "Berdasarkan kondisi sistem awal dan hasil evaluasi berkala bersama Supervisor Lapangan, ditetapkan empat target utama pemecahan masalah:",
        first_line_indent_cm=1.0,
    )
    add_numbered_p(doc, "1.", "Memastikan kesesuaian format data dan respons waktu < 1 detik pada endpoint /get_plate agar tidak memicu TimedOut di sisi Dispenser Parkour (batas timeout 2 detik).")
    add_numbered_p(doc, "2.", "Menyatukan arsitektur kode agar mampu berjalan pada Raspberry Pi 4 (Fase 1, 1 gate) maupun PC multi-kamera dengan konsep Single Binary Multi-Terminal (Fase 2: Terminal 1 Port 5000 & Terminal 2 Port 5001) tanpa menyalin folder kode berulang.")
    add_numbered_p(doc, "3.", "Menerapkan prinsip operasional Set-and-Forget melalui Daily Rolling Logger (retensi 10 hari), Housekeeping otomatis (batas 5 GB), Anti-Lag/Auto-Reconnect RTSP, Windows Keep-Awake, serta skrip Auto-Start/Auto-Respawn (systemd & Task Scheduler).")
    add_numbered_p(doc, "4.", "Mengukur kapasitas riil CPU dan RAM sebagai dasar rekomendasi spesifikasi perangkat keras untuk operasional 1, 2, hingga 4 kamera.")

    add_h3(doc, "3.3.2 Metode Pelaksanaan/Pemecahan Masalah")
    add_body_p(
        doc,
        "Penyelesaian tugas dilakukan secara iteratif (*agile engineering*) dalam tahapan sebagai berikut:",
        first_line_indent_cm=1.0,
    )
    add_bullet_p(doc, "Mengaudit log transaksi Dispenser Parkour (reqwest timeout, struktur JSON ALPR Kit 2.9, perilaku endpoint /delete_image) serta mengidentifikasi karakter yang sering tertukar pada OCR.", bold_prefix="1. Analisis Masalah dan Kontrak API: ")
    add_bullet_p(doc, "Mengembangkan arsitektur multi-konfigurasi YAML (backend/config.py), memisahkan jalur RTSP persistent worker dengan executor fresh-scan berbatas waktu ketat (< 1 detik), dan menerapkan Adaptive Idle CPU Saver serta Lazy JPEG encoding.", bold_prefix="2. Perancangan dan Implementasi Kode: ")
    add_bullet_p(doc, "Menguji langsung pada Raspberry Pi 4 (192.168.110.7) dan PC Server Windows (192.168.110.120) terhubung ke CCTV Hikvision Gate Masuk (192.168.110.64) serta Gate Keluar (192.168.110.8) dan Dispenser Parkour (192.168.1.11).", bold_prefix="3. Pengujian Lapangan (Commissioning): ")
    add_bullet_p(doc, "Mengelola versi kode pada repositori GitHub (184+ commit hingga 9e73409) serta menyusun dokumentasi teknis handover dan panduan konfigurasi operasional.", bold_prefix="4. Dokumentasi dan Handover: ")

    add_h3(doc, "3.3.3 Rencana dan Penjadwalan Kerja")
    add_body_p(
        doc,
        "Rangkaian kegiatan pengembangan dan pengujian yang tercatat selama masa Kerja Praktik dirangkum pada Tabel 3.1 berikut.",
        first_line_indent_cm=1.0,
    )
    add_table_caption(doc, "Tabel 3. 1", "Jadwal dan Tahapan Pelaksanaan Kerja Praktik (Sep – Des 2026)")
    add_academic_table(
        doc,
        ["Periode", "Tahap Kegiatan", "Fokus Teknis & Output Utama"],
        [
            ["Minggu 1 – 2\n(Akhir Sep 2026)", "Inisiasi Pipeline AI & Klasifikasi Bodi", "Integrasi model YOLO kendaraan, plat nomor, klasifikasi 12 kelas bodi Indonesia, dan kalibrasi ROI."],
            ["Minggu 3 – 4\n(Okt 2026)", "Optimasi OCR & Validasi Plat", "Disambiguasi karakter plat Indonesia, temporal voting OCR, dan pengujian ground-truth video gate."],
            ["Minggu 5 – 8\n(Nov 2026)", "Integrasi Parkour & Arsitektur Multi-Gate", "Penyelarasan kontrak JSON ALPR Kit 2.9 (C1–C8), uji Raspberry Pi 4 (Fase 1), serta jaminan respons /get_plate < 1 detik."],
            ["Minggu 9 – 11\n(1–7 Des 2026)", "Single Binary, Set-and-Forget & Dokumentasi", "Implementasi Single Binary Multi-Config, Daily Rolling Log 10 hari, Housekeeping, Anti-Lag/Auto-Reconnect RTSP, Windows Keep-Awake, Anti-Bisu OCR, skrip deploy systemd/Windows, pembersihan Raspi, serta penyusunan TechDocs & Laporan KP."],
        ],
        col_widths_cm=[3.2, 4.3, 6.3],
        font_size=9.5,
    )

    add_h2(doc, "3.4 Hasil Implementasi dan Evaluasi Sistem ANPR")

    add_h3(doc, "3.4.1 Arsitektur dan Pipeline Kecerdasan Buatan")
    add_body_p(
        doc,
        "Sistem ANPR dikembangkan menggunakan satu basis kode lintas platform (backend/app.py) yang mampu beroperasi pada dua "
        "skenario perangkat keras: Fase 1 berbasis Raspberry Pi 4 (ARM64 4 GB RAM, 1 kamera via start_backend.sh dan anpr.service) "
        "serta Fase 2 berbasis PC Server menggunakan arsitektur Single Binary Multi-Terminal (Terminal 1 Port 5000 dan Terminal 2 "
        "Port 5001, ditambah opsi start_multi_gates_hemat_ram.bat 1 proses shared-model). Arsitektur menyeluruh dan alur kerja "
        "pemrosesan citra disajikan pada Gambar 3.1 dan Gambar 3.2.",
        first_line_indent_cm=1.0,
    )

    if ARCH_IMG.exists():
        p_img1 = doc.add_paragraph()
        p_img1.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p_img1.add_run().add_picture(str(ARCH_IMG), width=Cm(13.6))
    else:
        add_placeholder_box(doc, "[Gambar Diagram Arsitektur ANPR]", height_cm=5.0)
    add_figure_caption(doc, "Gambar 3. 1", "Arsitektur Sistem ANPR Parking (Single Binary Multi-Terminal)")

    if FLOW_IMG.exists():
        p_img2 = doc.add_paragraph()
        p_img2.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p_img2.add_run().add_picture(str(FLOW_IMG), width=Cm(13.6))
    else:
        add_placeholder_box(doc, "[Gambar Diagram Alur Sistem ANPR]", height_cm=4.5)
    add_figure_caption(doc, "Gambar 3. 2", "Alur Kerja Pipeline Deteksi Kendaraan hingga Transaksi Parkour")

    add_table_caption(doc, "Tabel 3. 2", "Komposisi Model AI dan Konfigurasi Runtime Sistem ANPR")
    add_academic_table(
        doc,
        ["Komponen / Model", "File Bobot / Modul", "Fungsi Utama", "Ukuran / Parameter"],
        [
            ["Vehicle Detector", "models/vehicle/best.pt", "Deteksi objek kendaraan (car, motorcycle, bus, truck)", "5 kelas | imgsz 384 (Raspi) / 640 (PC)"],
            ["Plate Detector", "models/plate/best.pt & legacy.pt", "Lokalisasi kotak plat nomor di area bumper kendaraan", "3 kelas | fallback deteksi gelap"],
            ["Body Style Classifier", "models/body_type/best.pt", "Klasifikasi sub-tipe bodi kendaraan Indonesia", "11 kelas (SUV, MPV, Sedan, Hatchback, dll.)"],
            ["Character & OCR", "models/character/best.pt + RapidOCR/PaddleOCR", "Pembacaan karakter & fusi struktur plat Indonesia", "36 kelas karakter (A–Z, 0–9)"],
            ["Konfigurasi Lokal", ".env & config/*.yaml", "Manajemen IP CCTV, ROI, Port, Log Dir, Housekeeping", "Terpisah dari Git (.env gitignored)"],
        ],
        col_widths_cm=[3.0, 3.8, 4.0, 3.0],
        font_size=9.0,
    )

    add_h3(doc, "3.4.2 Integrasi Endpoint ALPR Kit 2.9, Housekeeping, dan Rolling Logger")
    add_body_p(
        doc,
        "Seluruh komunikasi antara mesin Dispenser Parkour (192.168.1.11) dan server ANPR berlangsung melalui antarmuka HTTP REST "
        "API standar ALPR Kit 2.9 di jaringan LAN lokal tanpa ketergantungan internet. Untuk menjamin operasional berkelanjutan "
        "(Set-and-Forget), sistem dilengkapi Daily Rolling Logger (backend/daily_logger.py) dengan pencatatan stempel waktu otomatis "
        "dan siklus retensi 10 hari (hari ke-11 menghapus log hari ke-1), serta pekerja latar belakang Housekeeping yang memeriksa "
        "folder penyimpanan setiap 30 menit dengan batas retensi 10 hari (240 jam) dan kuota kapasitas keras 5.000 MB agar disk tidak "
        "penuh meskipun Parkour tidak memanggil endpoint /delete_image.",
        first_line_indent_cm=1.0,
    )

    add_table_caption(doc, "Tabel 3. 3", "Pemetaan Endpoint REST API Standar ALPR Kit 2.9")
    add_academic_table(
        doc,
        ["Endpoint", "Metode", "Fungsi dalam Transaksi Parkour"],
        [
            ["/get_plate", "GET / POST", "Mengambil hasil pembacaan plat nomor kendaraan aktif beserta path snapshot JSON ALPR 2.9 dalam waktu < 1 detik."],
            ["/capture_image", "GET / POST", "Memicu pengambilan foto snapshot baru beserta hasil ANPR (mengisi field cap_file pada response)."],
            ["/get_image", "GET / POST", "Mengunduh file citra JPEG snapshot hasil tangkapan berdasarkan parameter image_path (dilengkapi proteksi path traversal)."],
            ["/delete_image", "POST / DELETE", "Menghapus snapshot transaksi dari disk setelah diarsipkan oleh server Parkour dan mereset state konsumsi track."],
            ["/api/health", "GET", "Pemeriksaan kesehatan engine, status koneksi RTSP CCTV, FPS aktif, dan kesiapan seluruh model AI."],
            ["/ & /api/live_stream", "GET", "Antarmuka Web Dashboard monitoring langsung dengan Lazy On-Demand JPEG encoding (hemat CPU saat browser tertutup)."],
        ],
        col_widths_cm=[3.2, 2.3, 8.3],
        font_size=9.0,
    )

    add_placeholder_box(
        doc,
        "[Opsional: Tempel Screenshot Dashboard Live / Log Housekeeping di Sini\n"
        "(atau gunakan diagram_bukti_komparasi_sebelum_sesudah_delete.png dari folder output/)]",
        height_cm=3.5,
    )
    add_figure_caption(doc, "Gambar 3. 3", "Ilustrasi Siklus Housekeeping dan Log Harian (Rolling 10 Hari)")

    add_h3(doc, "3.4.3 Pengujian Lapangan, Pengukuran Resource, dan Evaluasi OCR")
    add_body_p(
        doc,
        "Pengujian dilakukan secara langsung pada perangkat PC Server Windows (RAM 8 GB, CPU-only, 2 kamera aktif) dan "
        "unit Raspberry Pi 4 Model B (RAM 4 GB, OS Debian 13 trixie aarch64). Hasil pengukuran aktual menunjukkan bahwa pada "
        "PC uji RAM 8 GB tanpa GPU dengan dua proses terpisah (Port 5000 dan Port 5001), utilisasi total PC mencapai sekitar "
        "90% CPU dan 80% RAM (~1 GB RAM per proses). Sementara pada Raspberry Pi 4 4 GB, penggunaan stream Channel 101 (1080p) "
        "sempat memicu error decoding H.264 dan gambar pecah di bagian bawah (6,5 FPS); setelah beralih ke sub-stream Channel 102 "
        "disertai protokol TCP dan resolusi AI 384, aliran video berjalan stabil pada 28,1 FPS dengan nol error H.264 dan suhu "
        "terjaga aman di 53,5°C.",
        first_line_indent_cm=1.0,
    )

    add_table_caption(doc, "Tabel 3. 4", "Hasil Pengukuran Resource Server pada PC Uji RAM 8 GB (CPU-Only)")
    add_academic_table(
        doc,
        ["Proses / Komponen", "CPU (%)", "RAM (MB)", "Jaringan LAN", "Rekomendasi Kapasitas"],
        [
            ["Python Terminal 1 (:5000)", "56,5%", "1.042,9 MB", "1,4 Mbps", "Maksimal 1–2 kamera untuk PC 8 GB CPU-only (disarankan mode hemat RAM 1 proses)."],
            ["Python Terminal 2 (:5001)", "30,8%", "1.022,6 MB", "3,3 Mbps", "Untuk ekspansi 3–4 kamera wajib upgrade ke 16–32 GB RAM + GPU NVIDIA."],
            ["Total Keseluruhan PC Uji", "~90%", "~80% (~6,4 GB)", "4,7 Mbps", "Raspberry Pi 4 (RAM 4 GB) efektif melayani maksimal 1 kamera (1 gate)."],
        ],
        col_widths_cm=[3.5, 1.6, 2.2, 2.0, 4.5],
        font_size=9.0,
    )

    add_table_caption(doc, "Tabel 3. 5", "Hasil Pengujian Latensi Endpoint /get_plate dan Stabilitas Sistem")
    add_academic_table(
        doc,
        ["Skenario Pengujian", "Sebelum Optimasi", "Sesudah Optimasi", "Status"],
        [
            ["Respons /get_plate (Gerbang Kosong / Active)", "TimedOut (> 2.000 ms) saat fresh scan", "83 – 109 ms (kosong) / 868 ms (pending_wait)", "TERATASI (Lolos batas < 2 detik Parkour)"],
            ["Kamera Lag & Freeze setelah PC Sleep", "Frame macet permanen, wajib restart manual", "Auto-Reconnect RTSP (< 6s) & Windows Keep-Awake", "TERATASI (Otomatis pulih sendiri)"],
            ["Pembacaan OCR Berhenti pada Percobaan ke-2/3", "Terhenti permanen setelah 5 gagal blur", "Anti-Bisu OCR: retry berkala tiap 1,5 detik", "TERATASI"],
            ["Kesiapan Auto-Start & Auto-Respawn 24/7", "Hanya startup manual (.bat)", "Skrip siap pakai systemd (anpr@.service) & Task Scheduler (deploy/)", "TERSEDIA (Siap deploy produksi)"],
            ["Akurasi OCR Karakter Mirip (Confusion)", "Sesekali tertukar: 0/O, Q/O, 7/1, O/E (TOH -> TEH)", "Disambiguasi posisi angka/huruf aktif; sesama huruf perlu data latih ulang & kualitas kamera", "CATATAN EVALUASI"],
        ],
        col_widths_cm=[3.8, 3.2, 3.8, 3.0],
        font_size=9.0,
    )

    add_h3(doc, "3.4.4 Konfigurasi Operasional (.env) dan Mode Kerja Sistem")
    add_body_p(
        doc,
        "Agar teknisi lapangan dapat menyesuaikan parameter IP/channel CCTV, area deteksi (ROI), resolusi AI (384 atau 640), "
        "port HTTP, format plat (ANPR_COMPACT_PLATE=1 tanpa spasi), serta mode log tanpa mengubah kode program, seluruh pengaturan "
        "dipusatkan pada file konfigurasi YAML dan .env dengan rincian mode kerja pada Tabel 3.6.",
        first_line_indent_cm=1.0,
    )

    add_table_caption(doc, "Tabel 3. 6", "Perbandingan Konfigurasi Mode Kerja Engine dan Deployment OS")
    add_academic_table(
        doc,
        ["Mode / Konfigurasi", "Parameter Kunci", "Perilaku & Penggunaan"],
        [
            ["Setengah On-Demand (Default & Rekomendasi)", "ANPR_AUTO_START_CCTV=1\nANPR_ADAPTIVE_IDLE=1", "Kamera RTSP stand-by agar /get_plate < 1s; AI istirahat saat gerbang kosong; video Dashboard Lazy JPEG On-Demand saat dibuka."],
            ["Stream Penuh Real-Time", "ANPR_AUTO_START_CCTV=1\nANPR_ADAPTIVE_IDLE=0", "Kamera dan AI bekerja terus-menerus tanpa jeda idle; hanya disarankan untuk PC ber-GPU."],
            ["Deployment Produksi 24/7 (Linux / Windows)", "deploy/linux/anpr@.service\ndeploy/windows/anpr_watchdog.bat", "Menjalankan engine otomatis saat sistem booting (Auto-Start) dan menghidupkan kembali dalam 5 detik jika crash (Auto-Respawn)."],
        ],
        col_widths_cm=[3.5, 4.0, 6.3],
        font_size=9.0,
    )

    # ==========================================================================
    # BAB IV PENUTUP
    # ==========================================================================
    add_chapter_heading(doc, "BAB IV", "PENUTUP", page_break=True)

    add_h2(doc, "4.1 Kesimpulan")
    add_numbered_p(doc, "1.", "Sistem ANPR berbasis Computer Vision (YOLO + OCR) berhasil diintegrasikan secara luring (offline LAN) dengan mesin Dispenser Parkour sesuai kontrak REST API ALPR Kit 2.9 (/get_plate, /capture_image, /get_image, /delete_image) dengan waktu respons di bawah 1 detik (83–868 ms), sehingga bebas dari error timeout.")
    add_numbered_p(doc, "2.", "Penerapan arsitektur Single Binary Multi-Terminal mampu mengoperasikan dua gerbang (Port 5000 dan Port 5001) serta mode hemat RAM dari satu basis kode lintas platform yang sama untuk Windows dan Linux/Raspberry Pi.")
    add_numbered_p(doc, "3.", "Ketahanan operasional jangka panjang (Set-and-Forget) telah didukung oleh Daily Rolling Logger 10 hari, Housekeeping otomatis (batas 5.000 MB), Auto-Reconnect RTSP anti-lag/sleep, Windows Keep-Awake, Anti-Bisu OCR, serta skrip Auto-Start dan Auto-Respawn siap pakai di folder deploy/.")
    add_numbered_p(doc, "4.", "Berdasarkan pengukuran aktual, PC RAM 8 GB tanpa GPU hanya memadai maksimal untuk 1–2 kamera (~90% CPU, ~80% RAM), sedangkan Raspberry Pi 4 RAM 4 GB optimal untuk 1 kamera per unit dengan resolusi AI 384.")

    add_h2(doc, "4.2 Saran")
    add_numbered_p(doc, "1.", "Untuk pengembangan lokasi dengan 3–4 kamera aktif bersamaan, disarankan menggunakan PC Server berkapasitas minimal 16–32 GB RAM yang dilengkapi GPU NVIDIA agar beban CPU turun drastis dan inferensi berjalan lebih cepat.")
    add_numbered_p(doc, "2.", "Untuk mengantisipasi kesalahan pengenalan karakter huruf yang mirip secara visual pada OCR (seperti O/E, O/Q, dan 7/1), perlu dilakukan pengumpulan dataset plat lokal lapangan untuk pelatihan ulang (retraining) model karakter sekaligus kalibrasi pencahayaan/posisi CCTV.")
    add_numbered_p(doc, "3.", "Untuk skenario antrean kendaraan yang berhenti sangat rapat di titik koordinat yang sama (< 4,5 detik), pada tahap pengembangan berikutnya disarankan menambahkan deteksi perubahan tampilan visual (Visual Swap Detector) pada track terkunci serta menyinkronkan pembaruan Housekeeping ke seluruh unit Raspberry Pi produksi.")

    # ==========================================================================
    # DAFTAR PUSTAKA
    # ==========================================================================
    add_chapter_heading(doc, "DAFTAR PUSTAKA", "", page_break=True)

    refs = [
        "Bradski, G. (2000). The OpenCV Library. Dr. Dobb's Journal of Software Tools.",
        "Jocher, G., Chaurasia, A., & Qiu, J. (2023). Ultralytics YOLOv8: Real-Time Object Detection and Image Classification. https://docs.ultralytics.com/",
        "PaddlePaddle Authors. (2024). PaddleOCR: Awesome Multilingual OCR Toolkits based on PaddlePaddle. https://github.com/PaddlePaddle/PaddleOCR",
        "RapidAI. (2024). RapidOCR ONNX Runtime: Cross-Platform Optical Character Recognition Library. https://github.com/RapidAI/RapidOCR",
        "Ronacher, A. (2024). Flask: Web Development, One Drop at a Time (Version 3.x). Pallets Projects. https://flask.palletsprojects.com/",
        "Tim Teknis ANPR & Parkour. (2026). Dokumentasi Teknis Master Sistem ANPR Parking (Single Binary Multi-Terminal & Mapping Endpoint ALPR Kit 2.9). Repositori Internal PROJECT-ANPR2.",
    ]
    for r_txt in refs:
        p_ref = doc.add_paragraph()
        p_ref.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
        p_ref.paragraph_format.left_indent = Cm(1.0)
        p_ref.paragraph_format.first_line_indent = Cm(-1.0)
        p_ref.paragraph_format.line_spacing = 1.5
        p_ref.paragraph_format.space_after = Pt(6)
        rr = p_ref.add_run(r_txt)
        rr.font.name = BODY_FONT
        rr.font.size = Pt(12)
        rr.font.color.rgb = BLACK

    # ==========================================================================
    # LAMPIRAN
    # ==========================================================================
    add_chapter_heading(doc, "LAMPIRAN", "DOKUMEN PENDUKUNG KERJA PRAKTIK", page_break=True)

    add_h2(doc, "Lampiran 1. Surat Permohonan Magang dari Kampus")
    add_placeholder_box(doc, "[Lampirkan Scan / Salinan Surat Permohonan Magang Resmi dari Kampus]", height_cm=5.0)

    add_h2(doc, "Lampiran 2. Surat Jawaban Permohonan Magang")
    add_placeholder_box(doc, "[Lampirkan Scan / Salinan Surat Penerimaan Magang dari Perusahaan]", height_cm=5.0)

    add_h2(doc, "Lampiran 3. Formulir Penilaian PKL Mahasiswa")
    add_placeholder_box(doc, "[Lampirkan Scan / Salinan Formulir Penilaian dari Supervisor Lapangan]", height_cm=5.0)

    doc.add_page_break()
    add_h2(doc, "Lampiran 4. Dokumentasi Kegiatan Kerja Praktik & Riwayat Pengembangan")
    add_body_p(
        doc,
        "Berikut adalah cuplikan contoh konfigurasi operasional (.env) pada unit Raspberry Pi serta ringkasan "
        "milestone pengembangan repositori PROJECT-ANPR2 yang telah dipublikasikan hingga commit 9e73409.",
        first_line_indent_cm=1.0,
    )
    add_code_box(
        doc,
        "# Contoh Ringkas Konfigurasi Produksi Raspberry Pi (~/.env)\n"
        "ANPR_AUTO_START_CCTV=1            # 1 = Stream stand-by | 0 = Manual\n"
        "ANPR_ADAPTIVE_IDLE=1              # 1 = Hemat CPU saat gerbang kosong\n"
        "ANPR_CCTV_STREAM_URL='rtsp://admin:***@192.168.110.64:554/Streaming/Channels/102'\n"
        "ANPR_IMG_SIZE=384                 # Resolusi AI optimal CPU ARM64\n"
        "ANPR_COMPACT_PLATE=1              # Format tanpa spasi (standar Parkour)\n"
        "ANPR_PORT=5000                    # Port REST API ALPR Kit 2.9\n"
        "DISABLE_PADDLE=1                  # Gunakan RapidOCR ONNX ringan",
    )
    add_placeholder_box(
        doc,
        "[Tempel Foto Dokumentasi Kegiatan Magang / Uji Coba Kamera & Gate di Lapangan di Sini]",
        height_cm=6.0,
    )

    OUT_DOCX.parent.mkdir(parents=True, exist_ok=True)
    try:
        doc.save(str(OUT_DOCX))
        print(f"[OK] Tersimpan: {OUT_DOCX} ({OUT_DOCX.stat().st_size / 1024:.1f} KB)")
    except PermissionError:
        alt_out = OUT_DOCX.with_name("Laporan_Kerja_Praktik_ANPR_Kampus_Baru.docx")
        doc.save(str(alt_out))
        print(f"[OK] File utama sedang terbuka, tersimpan ke: {alt_out}")


if __name__ == "__main__":
    build_report()
