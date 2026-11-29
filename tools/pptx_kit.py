"""PPTX 문서를 일관된 '개발자 테마'로 만들어 주는 작은 도구 모음.

모든 문서(기획서, 명세서 등)가 같은 모양을 쓰도록 슬라이드 종류별
함수를 제공한다.  cover / bullets / table / code / image / toc / gantt
슬라이드 크기는 16:9 (13.333 x 7.5 인치).
"""

from __future__ import annotations

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Inches, Pt

# ---- 색상/글꼴 설정 ---------------------------------------------------
BG = RGBColor(0x0D, 0x11, 0x17)       # 배경 (GitHub 다크 느낌)
PANEL = RGBColor(0x16, 0x1B, 0x22)    # 카드/표 배경
PANEL2 = RGBColor(0x1F, 0x26, 0x30)   # 표 짝수 행
ACCENT = RGBColor(0x2D, 0xD4, 0xBF)   # 포인트(청록)
WARN = RGBColor(0xF5, 0x9E, 0x0B)     # 강조(주황)
TEXT = RGBColor(0xE6, 0xED, 0xF3)
MUTED = RGBColor(0x8B, 0x94, 0x9E)
FONT = "Malgun Gothic"
MONO = "Consolas"

W, H = Inches(13.333), Inches(7.5)


def new_deck() -> Presentation:
    """빈 16:9 프레젠테이션을 만든다."""
    prs = Presentation()
    prs.slide_width, prs.slide_height = W, H
    return prs


def _blank(prs: Presentation):
    """배경을 어둡게 칠한 빈 슬라이드를 추가한다."""
    slide = prs.slides.add_slide(prs.slide_layouts[6])  # 6번 = 완전히 빈 레이아웃
    fill = slide.background.fill
    fill.solid()
    fill.fore_color.rgb = BG
    return slide


def _text(slide, x, y, w, h, text, size=18, color=TEXT, bold=False, font=FONT,
          align=PP_ALIGN.LEFT, anchor=MSO_ANCHOR.TOP):
    """텍스트 상자를 추가한다. text 안의 줄바꿈(\\n)은 문단으로 나뉜다."""
    box = slide.shapes.add_textbox(x, y, w, h)
    tf = box.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = anchor
    for i, line in enumerate(str(text).split("\n")):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = align
        run = p.add_run()
        run.text = line
        run.font.size, run.font.bold, run.font.name = Pt(size), bold, font
        run.font.color.rgb = color
    return box


def _rect(slide, x, y, w, h, fill=PANEL, line=None, shape=MSO_SHAPE.ROUNDED_RECTANGLE):
    """채워진 사각형(카드)을 추가한다."""
    s = slide.shapes.add_shape(shape, x, y, w, h)
    s.fill.solid()
    s.fill.fore_color.rgb = fill
    if line is None:
        s.line.fill.background()
    else:
        s.line.color.rgb = line
        s.line.width = Pt(1.25)
    s.shadow.inherit = False
    if shape == MSO_SHAPE.ROUNDED_RECTANGLE:
        s.adjustments[0] = 0.05
    return s


def _header(slide, title, page, doc_name):
    """슬라이드 상단 제목줄과 하단 푸터를 그린다."""
    _rect(slide, Inches(0.5), Inches(0.45), Inches(0.09), Inches(0.6), fill=ACCENT,
          shape=MSO_SHAPE.RECTANGLE)
    _text(slide, Inches(0.75), Inches(0.35), Inches(11.5), Inches(0.8), title, size=28,
          bold=True, anchor=MSO_ANCHOR.MIDDLE)
    _text(slide, Inches(0.5), Inches(7.05), Inches(9), Inches(0.3),
          f"KGM PayHub  ·  {doc_name}", size=10, color=MUTED)
    _text(slide, Inches(11.8), Inches(7.05), Inches(1.0), Inches(0.3), str(page), size=10,
          color=MUTED, align=PP_ALIGN.RIGHT)


class Doc:
    """문서 한 권을 만드는 빌더. 페이지 번호와 문서 이름을 자동으로 관리한다."""

    def __init__(self, doc_name: str) -> None:
        self.prs = new_deck()
        self.doc_name = doc_name
        self.page = 0

    # -- 슬라이드 종류별 메서드 -------------------------------------
    def cover(self, title: str, subtitle: str, tag: str = "DOCUMENT") -> None:
        s = _blank(self.prs)
        self.page += 1
        _text(s, Inches(0.9), Inches(1.4), Inches(8), Inches(0.5), f"// {tag}", size=18,
              color=ACCENT, font=MONO)
        _text(s, Inches(0.9), Inches(2.1), Inches(11.5), Inches(1.6), title, size=46, bold=True)
        _text(s, Inches(0.9), Inches(3.9), Inches(11.5), Inches(1.0), subtitle, size=22,
              color=MUTED)
        # 가짜 터미널 줄로 개발자스러운 분위기를 낸다.
        _rect(s, Inches(0.9), Inches(5.2), Inches(8.4), Inches(1.3), fill=PANEL, line=ACCENT)
        _text(s, Inches(1.1), Inches(5.3), Inches(8.0), Inches(1.1),
              "$ python -m unittest discover -s tests\nRan 39 tests ... OK\n$ uvicorn kgm_payhub.main:app --app-dir src",
              size=14, color=ACCENT, font=MONO)
        _text(s, Inches(9.7), Inches(5.3), Inches(3.2), Inches(1.2),
              "2026.12 기획서 초안\nKG모빌리언스 결제시스템", size=13, color=MUTED,
              align=PP_ALIGN.RIGHT)

    def toc(self, items: list[str], title: str = "목차") -> None:
        s = _blank(self.prs)
        self.page += 1
        _header(s, title, self.page, self.doc_name)
        for i, item in enumerate(items):
            col, row = divmod(i, 6)
            x, y = Inches(0.8 + col * 6.1), Inches(1.5 + row * 0.9)
            _text(s, x, y, Inches(0.9), Inches(0.7), f"{i + 1:02d}", size=26, color=ACCENT,
                  font=MONO, bold=True)
            _text(s, x + Inches(0.9), y + Inches(0.05), Inches(4.9), Inches(0.7), item,
                  size=20)

    def bullets(self, title: str, items: list[str], note: str | None = None,
                size: int = 20) -> None:
        """글머리표 슬라이드. 항목이 '  '로 시작하면 하위 항목으로 작게 표시한다."""
        s = _blank(self.prs)
        self.page += 1
        _header(s, title, self.page, self.doc_name)
        _rect(s, Inches(0.5), Inches(1.4), Inches(12.3), Inches(5.3 if not note else 4.6))
        box = s.shapes.add_textbox(Inches(0.9), Inches(1.65), Inches(11.5), Inches(4.8))
        tf = box.text_frame
        tf.word_wrap = True
        for i, item in enumerate(items):
            sub = item.startswith("  ")
            p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
            p.space_after = Pt(9)
            r1 = p.add_run()
            r1.text = ("      – " if sub else "▸ ")
            r1.font.color.rgb, r1.font.size, r1.font.name = (MUTED if sub else ACCENT), Pt(size - (3 if sub else 0)), FONT
            r2 = p.add_run()
            r2.text = item.strip()
            r2.font.color.rgb = MUTED if sub else TEXT
            r2.font.size, r2.font.name = Pt(size - (3 if sub else 0)), FONT
        if note:
            _rect(s, Inches(0.5), Inches(6.15), Inches(12.3), Inches(0.75), fill=PANEL2, line=WARN)
            _text(s, Inches(0.75), Inches(6.2), Inches(11.8), Inches(0.65), note, size=14,
                  color=WARN, anchor=MSO_ANCHOR.MIDDLE)

    def table(self, title: str, headers: list[str], rows: list[list[str]],
              widths: list[float], font: int = 12, per_slide: int = 7,
              mono_cols: tuple[int, ...] = ()) -> None:
        """표 슬라이드. 행이 많으면 per_slide 개씩 나눠 여러 장으로 만든다."""
        chunks = [rows[i:i + per_slide] for i in range(0, len(rows), per_slide)] or [[]]
        for n, chunk in enumerate(chunks):
            s = _blank(self.prs)
            self.page += 1
            suffix = f" ({n + 1}/{len(chunks)})" if len(chunks) > 1 else ""
            _header(s, title + suffix, self.page, self.doc_name)
            row_h = Inches(0.62)
            shape = s.shapes.add_table(len(chunk) + 1, len(headers), Inches(0.5), Inches(1.4),
                                       Inches(sum(widths)), row_h * (len(chunk) + 1))
            tbl = shape.table
            for c, wd in enumerate(widths):
                tbl.columns[c].width = Inches(wd)
            for c, htxt in enumerate(headers):
                self._cell(tbl.cell(0, c), htxt, ACCENT, BG, font, bold=True)
            for r, row in enumerate(chunk, start=1):
                for c, val in enumerate(row):
                    self._cell(tbl.cell(r, c), val, PANEL if r % 2 else PANEL2, TEXT, font,
                               mono=c in mono_cols)

    @staticmethod
    def _cell(cell, text, fill, color, size, bold=False, mono=False) -> None:
        cell.fill.solid()
        cell.fill.fore_color.rgb = fill
        cell.vertical_anchor = MSO_ANCHOR.MIDDLE
        cell.margin_left = cell.margin_right = Inches(0.08)
        cell.margin_top = cell.margin_bottom = Inches(0.04)
        tf = cell.text_frame
        tf.word_wrap = True
        tf.paragraphs[0].text = ""
        run = tf.paragraphs[0].add_run()
        run.text = str(text)
        run.font.size, run.font.bold = Pt(size), bold
        run.font.name = MONO if mono else FONT
        run.font.color.rgb = color

    def code(self, title: str, code: str, caption: str | None = None, size: int = 13) -> None:
        """코드 블록 슬라이드(고정폭 글꼴)."""
        s = _blank(self.prs)
        self.page += 1
        _header(s, title, self.page, self.doc_name)
        _rect(s, Inches(0.5), Inches(1.4), Inches(12.3), Inches(4.9 if caption else 5.4),
              fill=PANEL, line=ACCENT)
        for i, c in enumerate((RGBColor(0xFF, 0x5F, 0x56), RGBColor(0xFF, 0xBD, 0x2E),
                               RGBColor(0x27, 0xC9, 0x3F))):
            d = s.shapes.add_shape(MSO_SHAPE.OVAL, Inches(0.75 + i * 0.3), Inches(1.55),
                                   Inches(0.18), Inches(0.18))
            d.fill.solid()
            d.fill.fore_color.rgb = c
            d.line.fill.background()
        _text(s, Inches(0.8), Inches(1.95), Inches(11.7), Inches(4.3), code, size=size,
              color=TEXT, font=MONO)
        if caption:
            _text(s, Inches(0.5), Inches(6.4), Inches(12.3), Inches(0.6), caption, size=15,
                  color=WARN)

    def image(self, title: str, path: str, caption: str | None = None) -> None:
        """이미지를 슬라이드 중앙에 비율을 유지하며 맞춰 넣는다."""
        from PIL import Image

        s = _blank(self.prs)
        self.page += 1
        _header(s, title, self.page, self.doc_name)
        with Image.open(path) as im:
            iw, ih = im.size
        max_w, max_h = 12.3, 5.35 if caption else 5.55
        scale = min(max_w / iw, max_h / ih)
        w, h = iw * scale, ih * scale
        x = (13.333 - w) / 2
        s.shapes.add_picture(path, Inches(x), Inches(1.35), Inches(w), Inches(h))
        if caption:
            _text(s, Inches(0.5), Inches(6.6), Inches(12.3), Inches(0.4), caption, size=13,
                  color=MUTED, align=PP_ALIGN.CENTER)

    def gantt(self, title: str, start_label: list[str], tasks: list[tuple[str, int, int, bool]],
              unit: str = "주") -> None:
        """간트 차트. tasks 항목은 (작업명, 시작 칸, 칸 수, 강조 여부)."""
        s = _blank(self.prs)
        self.page += 1
        _header(s, title, self.page, self.doc_name)
        left, top = Inches(4.2), Inches(1.5)
        n = len(start_label)
        cell = (Inches(12.8) - left) / n
        for i, lab in enumerate(start_label):
            _text(s, left + cell * i, top, cell, Inches(0.4), lab, size=11, color=MUTED,
                  align=PP_ALIGN.CENTER)
        row_h = Inches(0.52)
        for r, (name, st, ln, hot) in enumerate(tasks):
            y = top + Inches(0.5) + row_h * r
            _text(s, Inches(0.5), y, Inches(3.7), row_h, name, size=13,
                  anchor=MSO_ANCHOR.MIDDLE)
            _rect(s, left, y + Inches(0.05), cell * n, row_h - Inches(0.1), fill=PANEL,
                  shape=MSO_SHAPE.RECTANGLE)
            _rect(s, left + cell * st, y + Inches(0.08), cell * ln, row_h - Inches(0.16),
                  fill=WARN if hot else ACCENT)

    def save(self, path: str) -> None:
        self.prs.save(path)
