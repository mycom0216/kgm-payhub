"""ERD 와 순서도 이미지를 matplotlib 으로 그린다.

Graphviz 같은 별도 프로그램 없이 파이썬만으로 실행되도록 직접 그렸다.
결과: docs/images/erd.png, flow_payment.png, flow_jobs.png, architecture.png
실행: python tools/make_diagrams.py
"""

from pathlib import Path

import matplotlib

matplotlib.use("Agg")  # 화면 없이 파일로만 저장
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch

OUT = Path(__file__).resolve().parents[1] / "docs" / "images"
OUT.mkdir(parents=True, exist_ok=True)
plt.rcParams["font.family"] = "Malgun Gothic"   # 한글 깨짐 방지 (Windows 기본 폰트)
plt.rcParams["axes.unicode_minus"] = False

# 색 팔레트 (개발자 테마: 어두운 배경 + 청록 포인트)
BG, PANEL, ACCENT, TEXT, MUTED, WARN = "#0d1117", "#161b22", "#2dd4bf", "#e6edf3", "#8b949e", "#f59e0b"


def box(ax, x, y, w, h, text, fc=PANEL, ec=ACCENT, fs=11, color=TEXT, bold=False):
    """둥근 사각형 + 가운데 글자를 그린다."""
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.02,rounding_size=0.15",
                                fc=fc, ec=ec, lw=1.6))
    ax.text(x + w / 2, y + h / 2, text, ha="center", va="center", fontsize=fs,
            color=color, fontweight="bold" if bold else "normal")


def arrow(ax, x1, y1, x2, y2, label="", color=ACCENT):
    ax.annotate("", xy=(x2, y2), xytext=(x1, y1),
                arrowprops=dict(arrowstyle="-|>", color=color, lw=1.6))
    if label:
        ax.text((x1 + x2) / 2 + 0.1, (y1 + y2) / 2 + 0.1, label, color=MUTED, fontsize=9)


def new_canvas(w, h, title):
    fig, ax = plt.subplots(figsize=(w, h), dpi=150)
    fig.patch.set_facecolor(BG)
    ax.set_facecolor(BG)
    ax.set_xlim(0, w)
    ax.set_ylim(0, h)
    ax.axis("off")
    ax.text(0.3, h - 0.45, title, color=ACCENT, fontsize=17, fontweight="bold")
    return fig, ax


# ---------------------------------------------------------------------
# 1) ERD
# ---------------------------------------------------------------------
TABLES = {
    # 이름: (x, y, [(컬럼, 표시용 키 구분)])
    "merchant": (0.5, 6.2, [("merchant_id", "PK"), ("name", ""), ("biz_no", "UK"),
                            ("secret_hash", ""), ("webhook_url", ""), ("status", "")]),
    "orders": (4.6, 6.2, [("order_id", "PK"), ("merchant_id", "FK"), ("merchant_order_no", "UK"),
                          ("amount", ""), ("buyer_name", "")]),
    "payment": (8.7, 5.4, [("payment_id", "PK"), ("order_id", "FK"), ("method_code", "FK"),
                           ("status", ""), ("amount", ""), ("canceled_amount", ""),
                           ("pg_tid", "UK"), ("idempotency_key", "UK"), ("phone_hash", "")]),
    "payment_method": (12.8, 6.6, [("method_code", "PK"), ("name", ""), ("fee_rate", ""),
                                   ("enabled", "")]),
    "payment_event": (12.8, 3.4, [("event_id", "PK"), ("payment_id", "FK"), ("from_status", ""),
                                  ("to_status", ""), ("reason", "")]),
    "refund": (8.7, 1.3, [("refund_id", "PK"), ("payment_id", "FK"), ("amount", ""),
                          ("reason", "")]),
    "settlement": (0.5, 2.6, [("settlement_id", "PK"), ("merchant_id", "FK"), ("period_start", ""),
                              ("period_end", ""), ("gross_amount", ""), ("fee_amount", ""),
                              ("net_amount", "")]),
    "webhook_log": (4.6, 2.6, [("log_id", "PK"), ("merchant_id", "FK"), ("payment_id", "FK"),
                               ("event_type", ""), ("http_status", ""), ("attempts", "")]),
    "mobile_usage": (12.8, 0.4, [("usage_id", "PK"), ("phone_hash", "UK"), ("usage_month", "UK"),
                                 ("used_amount", "")]),
}
ROW_H, TABLE_W = 0.3, 3.4


def table_rect(name):
    x, y, cols = TABLES[name]
    h = ROW_H * (len(cols) + 1)
    return x, y, TABLE_W, h


def draw_erd():
    fig, ax = new_canvas(17, 9, "KGM PayHub ERD")
    for name, (x, y, cols) in TABLES.items():
        _, _, w, h = table_rect(name)
        ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.01,rounding_size=0.08",
                                    fc=PANEL, ec=ACCENT, lw=1.4))
        ax.text(x + 0.15, y + h - ROW_H / 2, name, color=ACCENT, fontsize=11,
                fontweight="bold", va="center")
        ax.plot([x, x + w], [y + h - ROW_H, y + h - ROW_H], color=ACCENT, lw=1)
        for i, (col, key) in enumerate(cols):
            cy = y + h - ROW_H * (i + 1.5)
            ax.text(x + 0.15, cy, col, color=TEXT, fontsize=9, va="center", family="Consolas")
            if key:
                kc = WARN if key == "PK" else MUTED
                ax.text(x + w - 0.15, cy, key, color=kc, fontsize=8, va="center", ha="right",
                        fontweight="bold")
    # 관계선 (1:N). 부모 → 자식 방향
    rel = [("merchant", "orders"), ("orders", "payment"), ("payment_method", "payment"),
           ("payment", "payment_event"), ("payment", "refund"), ("merchant", "settlement"),
           ("merchant", "webhook_log")]
    for parent, child in rel:
        px, py, pw, ph = table_rect(parent)
        cx, cy, cw, ch = table_rect(child)
        # 가로로 가까운 면끼리 이어 붙인다.
        if cx > px:
            x1, x2 = px + pw, cx
        elif cx < px:
            x1, x2 = px, cx + cw
        else:
            x1 = x2 = px + pw / 2
        y1 = py + ph / 2 if cx != px else py
        y2 = cy + ch / 2 if cx != px else cy + ch
        ax.plot([x1, x2], [y1, y2], color=MUTED, lw=1.2)
        ax.text(x1 + (x2 - x1) * 0.15, y1 + (y2 - y1) * 0.15 + 0.08, "1", color=WARN, fontsize=9)
        ax.text(x1 + (x2 - x1) * 0.85, y1 + (y2 - y1) * 0.85 + 0.08, "N", color=WARN, fontsize=9)
    ax.text(0.5, 0.35, "PK 기본키 · FK 외래키 · UK 유일키    /    1 = 부모, N = 자식(여러 건)",
            color=MUTED, fontsize=10)
    fig.savefig(OUT / "erd.png", facecolor=BG, bbox_inches="tight")
    plt.close(fig)


# ---------------------------------------------------------------------
# 2) 결제 처리 순서도
# ---------------------------------------------------------------------
def diamond(ax, cx, cy, w, h, text, fs=10):
    ax.fill([cx, cx + w / 2, cx, cx - w / 2], [cy + h / 2, cy, cy - h / 2, cy],
            fc=PANEL, ec=WARN, lw=1.6)
    ax.text(cx, cy, text, ha="center", va="center", fontsize=fs, color=TEXT)


def draw_payment_flow():
    fig, ax = new_canvas(15, 10, "결제 처리 순서도 (접수 → 승인 → 취소 → 정산)")
    box(ax, 0.6, 8.2, 2.6, 0.8, "시작: 결제 요청", fc=ACCENT, color=BG, bold=True)
    box(ax, 4.2, 8.2, 3.2, 0.8, "서명(HMAC) 검증")
    diamond(ax, 9.6, 8.6, 2.8, 1.4, "멱등키\n처리 이력?")
    box(ax, 12.2, 8.2, 2.5, 0.8, "기존 결과 반환", ec=MUTED)
    arrow(ax, 3.2, 8.6, 4.2, 8.6)
    arrow(ax, 7.4, 8.6, 8.2, 8.6)
    arrow(ax, 11.0, 8.6, 12.2, 8.6, "있음", MUTED)

    diamond(ax, 9.6, 6.7, 2.8, 1.4, "가맹점·수단\n·금액 정상?")
    arrow(ax, 9.6, 7.9, 9.6, 7.4, "없음")
    box(ax, 12.2, 6.3, 2.5, 0.8, "오류 코드 응답", ec=WARN)
    arrow(ax, 11.0, 6.7, 12.2, 6.7, "아니오", WARN)

    box(ax, 8.2, 4.9, 2.8, 0.8, "주문·결제 저장 (READY)")
    arrow(ax, 9.6, 6.0, 9.6, 5.7, "예")
    diamond(ax, 9.6, 3.7, 2.8, 1.4, "휴대폰 결제의\n한도 이내?")
    arrow(ax, 9.6, 4.9, 9.6, 4.4)
    box(ax, 12.2, 3.3, 2.5, 0.8, "FAILED 기록", ec=WARN)
    arrow(ax, 11.0, 3.7, 12.2, 3.7, "초과", WARN)

    box(ax, 8.2, 1.6, 2.8, 0.8, "승인 → APPROVED + 이력")
    arrow(ax, 9.6, 3.0, 9.6, 2.4, "이내/타 수단")
    box(ax, 4.2, 1.6, 3.0, 0.8, "웹훅으로 가맹점 통지")
    arrow(ax, 8.2, 2.0, 7.2, 2.0)
    box(ax, 0.6, 1.6, 2.8, 0.8, "취소 시 환불 기록")
    arrow(ax, 4.2, 2.0, 3.4, 2.0)
    box(ax, 0.6, 0.3, 2.8, 0.8, "기간별 정산(수수료 차감)", fc=ACCENT, color=BG, bold=True)
    arrow(ax, 2.0, 1.6, 2.0, 1.1)
    fig.savefig(OUT / "flow_payment.png", facecolor=BG, bbox_inches="tight")
    plt.close(fig)


# ---------------------------------------------------------------------
# 3) 채용공고 기반 요구 역량 도출 순서도
# ---------------------------------------------------------------------
def draw_job_flow():
    fig, ax = new_canvas(15, 6, "채용공고 분석 순서도")
    steps = ["검색 키워드\n소프트웨어개발자\n개발자·인공지능개발자",
             "6개 채용 사이트\n사람인·잡코리아·고용24\n잡플래닛·점핏·인크루트",
             "공고 수집\n(결제·핀테크\n직무 우선)", "요구 기술\n키워드 추출\nJava·Spring·SQL",
             "빈도 집계\n핵심 역량 선정", "프로젝트 요구사항\n·기술 스택에 반영"]
    for i, s in enumerate(steps):
        x = 0.4 + i * 2.4
        box(ax, x, 2.4, 2.0, 1.6, s, fs=9.5, fc=ACCENT if i in (0, 5) else PANEL,
            color=BG if i in (0, 5) else TEXT, bold=i in (0, 5))
        if i < len(steps) - 1:
            arrow(ax, x + 2.0, 3.2, x + 2.4, 3.2)
    ax.text(0.4, 1.3, "※ 실제 수집 결과와 한계는 '채용공고 분석' 문서의 표를 참고", color=MUTED, fontsize=10)
    fig.savefig(OUT / "flow_jobs.png", facecolor=BG, bbox_inches="tight")
    plt.close(fig)


# ---------------------------------------------------------------------
# 4) 시스템 구성도
# ---------------------------------------------------------------------
def draw_architecture():
    fig, ax = new_canvas(14, 6.5, "KGM PayHub 시스템 구성도")
    box(ax, 0.5, 2.6, 2.4, 1.2, "가맹점 서버\n(쇼핑몰)", fs=11)
    box(ax, 4.0, 2.6, 2.6, 1.2, "REST API\nFastAPI", fs=11, bold=True)
    box(ax, 7.7, 3.9, 2.6, 1.2, "PaymentService\n상태 전이·한도", fs=11)
    box(ax, 7.7, 1.3, 2.6, 1.2, "정산 모듈\n수수료 계산", fs=11)
    box(ax, 11.2, 3.9, 2.3, 1.2, "SQLite\n(→ MySQL)", fs=11)
    box(ax, 11.2, 1.3, 2.3, 1.2, "통신사·카드사\n(모의 승인)", fs=11, ec=WARN)
    arrow(ax, 2.9, 3.2, 4.0, 3.2, "HTTPS+서명")
    arrow(ax, 6.6, 3.4, 7.7, 4.4)
    arrow(ax, 6.6, 3.0, 7.7, 1.9)
    arrow(ax, 10.3, 4.5, 11.2, 4.5)
    arrow(ax, 10.3, 1.9, 11.2, 1.9)
    arrow(ax, 8.9, 3.9, 8.9, 2.5, "")
    fig.savefig(OUT / "architecture.png", facecolor=BG, bbox_inches="tight")
    plt.close(fig)


if __name__ == "__main__":
    draw_erd()
    draw_payment_flow()
    draw_job_flow()
    draw_architecture()
    print("이미지 4개 생성 완료:", OUT)
