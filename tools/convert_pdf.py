"""docs/pptx 안의 모든 PPTX 를 PowerPoint 로 열어 PDF 로 저장한다.

Windows + Microsoft PowerPoint 가 설치되어 있어야 한다 (COM 자동화 사용).
선택 인자: --png  → 각 슬라이드를 PNG 로도 내보내 docs/_preview 에 저장(눈으로 점검용)
실행: python tools/convert_pdf.py
"""

import sys
from pathlib import Path

import win32com.client  # pip install pywin32

ROOT = Path(__file__).resolve().parents[1]
SRC, DST = ROOT / "docs" / "pptx", ROOT / "docs" / "pdf"
PREVIEW = ROOT / "docs" / "_preview"
DST.mkdir(parents=True, exist_ok=True)

app = win32com.client.Dispatch("PowerPoint.Application")
try:
    for pptx in sorted(SRC.glob("*.pptx")):
        pres = app.Presentations.Open(str(pptx), WithWindow=False)
        pres.SaveAs(str(DST / (pptx.stem + ".pdf")), 32)  # 32 = ppSaveAsPDF
        if "--png" in sys.argv:
            out = PREVIEW / pptx.stem
            out.mkdir(parents=True, exist_ok=True)
            pres.Export(str(out), "PNG", 1280, 720)
        pres.Close()
        print("PDF:", pptx.stem)
finally:
    app.Quit()
