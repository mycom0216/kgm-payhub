"""프로젝트 문서 8종을 PPTX 로 생성한다.

문서 목록
  01 기획서 초안        02 요구사항분석서   03 요구사항명세서   04 데이터정의서
  05 개발일정표         06 포트폴리오       07 순서도·채용공고  08 발표자료
실행: python tools/make_docs.py   (그 뒤 tools/convert_pdf.py 로 PDF 변환)
"""

from pathlib import Path

from pptx_kit import Doc  # tools 폴더 안의 같은 이름 모듈

ROOT = Path(__file__).resolve().parents[1]
IMG = ROOT / "docs" / "images"
OUT = ROOT / "docs" / "pptx"
OUT.mkdir(parents=True, exist_ok=True)

PROJECT = "KGM PayHub"
SUB = "KG모빌리언스 결제시스템 기반 통합 결제 중개(PG) 플랫폼"

# ---------------------------------------------------------------------
# 공통 데이터: 기능 요구사항 / 비기능 요구사항 / 채용공고
# ---------------------------------------------------------------------
# (ID, 요구사항, 설명, 우선순위, 구현상태)
FR = [
    ("FR-01", "가맹점 등록·상태 관리", "사업자번호 중복 금지, 정지 가맹점은 결제 차단", "필수", "완료"),
    ("FR-02", "결제 접수", "주문과 결제를 한 트랜잭션으로 저장(READY)", "필수", "완료"),
    ("FR-03", "중복 요청 방지", "idempotency_key 가 같으면 기존 결제를 반환", "필수", "완료"),
    ("FR-04", "결제수단 4종", "카드·휴대폰·계좌이체·가상계좌, 수단별 수수료율", "필수", "완료"),
    ("FR-05", "휴대폰 결제 한도", "1회 50만원, 월 100만원 초과 시 승인 거절", "필수", "완료"),
    ("FR-06", "승인 처리", "승인 시 PG 거래번호(KGM…) 발급, 상태 APPROVED", "필수", "완료"),
    ("FR-07", "전체·부분 취소", "취소 가능 금액 초과 불가, 환불 이력 기록", "필수", "완료"),
    ("FR-08", "상태 전이·이력", "허용된 전이만 가능, 모든 변경을 이력 테이블에 기록", "필수", "완료"),
    ("FR-09", "요청 서명 검증", "HMAC-SHA256 서명, 5분 시각 제한, 재전송 차단 (모든 API 적용)", "필수", "완료"),
    ("FR-10", "웹훅 결과 통지", "승인·실패·취소를 가맹점 URL 로 서명 전송, 5회 지수 백오프 재시도, SSRF 차단", "선택", "완료"),
    ("FR-11", "기간별 정산", "수단별 수수료 차감, 같은 기간 이중 정산 금지", "필수", "완료"),
    ("FR-12", "거래 조회 API", "본인 거래만 목록(기간·상태·페이지)·상세·이력 조회", "선택", "완료"),
]
TESTS = 39  # python -m unittest 로 확인한 테스트 개수 (결과가 바뀌면 함께 고친다)
NFR = [
    ("NFR-01", "성능", "승인 API 응답 p95 1초 이내 (목표)", "측정 예정"),
    ("NFR-02", "정합성", "주문·결제·이력은 한 트랜잭션, 실패 시 전부 롤백", "완료"),
    ("NFR-03", "보안", "비밀키·휴대폰번호는 해시만 저장, 서명 비교는 상수 시간", "완료"),
    ("NFR-04", "감사 추적", "모든 상태 변경을 payment_event 에 영구 기록", "완료"),
    ("NFR-05", "확장성", "SQLite → MySQL 로 교체 가능한 SQL 표준 사용", "설계 반영"),
    ("NFR-06", "품질", "업무 규칙·API·인증·웹훅을 자동 테스트로 검증 (39건)", "완료"),
    ("NFR-07", "가용성", "목표 99.9% — 헬스체크 /health 제공, 웹훅 재시도", "일부"),
]

# (회사/출처, 직무, 요구 경력, 핵심 요구 기술·업무, 시사점)
JOBS = [
    ("KG이니시스 (캐치)", "PG승인팀 SW엔지니어", "신입(대졸)", "PG 승인 업무, 웹 개발", "신입도 PG 승인 업무로 진입 가능"),
    ("코리아페이먼트서비스 (원티드)", "전자결제(PG) 개발자", "5년 이상", "Java(Spring), MariaDB, 승인 결제·기관 연동", "승인 처리·외부 연동 역량"),
    ("페이민트 (원티드)", "백엔드 주니어", "1~3년", "Java/Kotlin, Spring Boot, MySQL 트랜잭션", "트랜잭션 이해가 핵심"),
    ("컬리 (원티드)", "핀테크 백엔드(결제)", "8년 이상", "Payment·Billing, 정산, AML, AWS·MSA", "정산·결제 설계 경험"),
    ("커스터디파이 (원티드)", "결제 플랫폼 백엔드", "공고 참조", "승인·취소·환불 흐름, 중복 처리 방지", "멱등성·상태 관리"),
    ("케이포시큐리티 (고용24)", "응용 SW 개발자", "5년 이상", "정보처리기사, 월 400~500만원", "자격증 우대 경향"),
    ("카카오모빌리티 (인크루트)", "백엔드 개발자", "3년 이상", "물류·에이전트 백엔드, 상시채용", "백엔드 수요는 꾸준"),
]
# (사이트, 검색 키워드, 확인한 내용, 한계)
SITES = [
    ("사람인", "소프트웨어 개발자 결제 PG 신입", "핀테크 기업 채용관에 '서버 개발자(Backend)', 'AI·SW 개발 신입' 공고 제목 확인", "개별 공고 상세 미확인"),
    ("잡코리아", "인공지능 개발자 2026", "AI 키워드 공고 약 1.8만 건(상반기), 'AI 서비스 개발자' 18.1%, 'AI/ML 엔지니어' 17.9%", "개별 공고 목록 미확인"),
    ("고용24", "소프트웨어 개발자 정보처리", "응용 SW 개발자 1건 확인(정보처리기사, 5년 이상)", "재게재 페이지 기준 1건"),
    ("잡플래닛", "KG모빌리언스 개발자", "회사 리뷰·연봉 페이지 존재, 업계 평균 연봉 통계(1년차 3,766만원)", "회사별 연봉 수치 미확인"),
    ("점핏", "결제 핀테크 백엔드", "점핏 자체 공고는 미확인, 유사 결제 백엔드 공고 수집", "플랫폼 직접 조회 불가"),
    ("인크루트", "KG모빌리언스 IT개발", "회사소개에서 MOBILPAY·휴대폰/카드/계좌이체/가상계좌 서비스 확인", "KG모빌리언스 개발 공고 미확인"),
]

# 데이터정의서: 테이블 → (한글명, 설명, [(컬럼, 타입, 키, NULL, 설명)])
DICT = {
    "merchant": ("가맹점", "결제를 의뢰하는 업체", [
        ("merchant_id", "TEXT", "PK", "N", "가맹점 식별자 (예: M0001)"),
        ("name", "TEXT", "", "N", "가맹점 상호"),
        ("biz_no", "TEXT", "UK", "N", "사업자등록번호"),
        ("secret_hash", "TEXT", "", "N", "서명 비밀키의 SHA-256 해시"),
        ("webhook_url", "TEXT", "", "Y", "결과 통지 URL"),
        ("status", "TEXT", "", "N", "ACTIVE / SUSPENDED"),
        ("created_at", "TEXT", "", "N", "등록 일시")]),
    "payment_method": ("결제수단", "수단 코드와 수수료율", [
        ("method_code", "TEXT", "PK", "N", "CARD/MOBILE/TRANSFER/VACCOUNT"),
        ("name", "TEXT", "", "N", "화면 표시 이름"),
        ("fee_rate", "REAL", "", "N", "수수료율 (0.035 = 3.5%)"),
        ("enabled", "INTEGER", "", "N", "1 사용 / 0 중지")]),
    "orders": ("주문", "가맹점의 주문 단위", [
        ("order_id", "INTEGER", "PK", "N", "주문 ID (자동 증가)"),
        ("merchant_id", "TEXT", "FK", "N", "→ merchant"),
        ("merchant_order_no", "TEXT", "UK", "N", "가맹점 주문번호 (가맹점 내 유일)"),
        ("amount", "INTEGER", "", "N", "주문 금액(원), 0 초과"),
        ("buyer_name", "TEXT", "", "Y", "구매자 이름"),
        ("created_at", "TEXT", "", "N", "접수 일시")]),
    "payment": ("결제", "주문에 대한 결제 시도", [
        ("payment_id", "INTEGER", "PK", "N", "결제 ID"),
        ("order_id", "INTEGER", "FK", "N", "→ orders"),
        ("method_code", "TEXT", "FK", "N", "→ payment_method"),
        ("status", "TEXT", "", "N", "READY/REQUESTED/APPROVED/FAILED/CANCELED/PARTIAL_CANCELED"),
        ("amount", "INTEGER", "", "N", "결제 금액(원)"),
        ("canceled_amount", "INTEGER", "", "N", "누적 취소 금액"),
        ("pg_tid", "TEXT", "UK", "Y", "PG 거래번호 (승인 시 발급)"),
        ("idempotency_key", "TEXT", "UK", "N", "중복 요청 방지 키"),
        ("phone_hash", "TEXT", "", "Y", "휴대폰 번호 해시 (휴대폰 결제만)"),
        ("fail_code", "TEXT", "", "Y", "실패 사유 코드"),
        ("approved_at", "TEXT", "", "Y", "승인 일시")]),
    "payment_event": ("결제 이력", "상태 변경 감사 기록", [
        ("event_id", "INTEGER", "PK", "N", "이력 ID"),
        ("payment_id", "INTEGER", "FK", "N", "→ payment"),
        ("from_status", "TEXT", "", "Y", "이전 상태 (최초는 NULL)"),
        ("to_status", "TEXT", "", "N", "변경된 상태"),
        ("reason", "TEXT", "", "Y", "변경 사유"),
        ("created_at", "TEXT", "", "N", "발생 일시")]),
    "refund": ("환불", "취소 1건당 1행", [
        ("refund_id", "INTEGER", "PK", "N", "환불 ID"),
        ("payment_id", "INTEGER", "FK", "N", "→ payment"),
        ("amount", "INTEGER", "", "N", "이번 취소 금액"),
        ("reason", "TEXT", "", "Y", "취소 사유"),
        ("created_at", "TEXT", "", "N", "취소 일시")]),
    "settlement": ("정산", "가맹점·기간별 지급액", [
        ("settlement_id", "INTEGER", "PK", "N", "정산 ID"),
        ("merchant_id", "TEXT", "FK", "N", "→ merchant"),
        ("period_start", "TEXT", "UK", "N", "정산 시작일"),
        ("period_end", "TEXT", "UK", "N", "정산 종료일"),
        ("gross_amount", "INTEGER", "", "N", "승인 − 취소 합계"),
        ("fee_amount", "INTEGER", "", "N", "수수료 합계"),
        ("net_amount", "INTEGER", "", "N", "지급액 = gross − fee"),
        ("status", "TEXT", "", "N", "READY / PAID")]),
    "webhook_log": ("웹훅 로그", "가맹점 통지 기록", [
        ("log_id", "INTEGER", "PK", "N", "로그 ID"),
        ("merchant_id", "TEXT", "FK", "N", "→ merchant"),
        ("payment_id", "INTEGER", "FK", "N", "→ payment"),
        ("event_type", "TEXT", "", "N", "payment.approved 등"),
        ("http_status", "INTEGER", "", "Y", "가맹점 응답 코드"),
        ("attempts", "INTEGER", "", "N", "재시도 횟수")]),
    "mobile_usage": ("휴대폰 월 사용액", "월 한도 검사용 누적", [
        ("usage_id", "INTEGER", "PK", "N", "ID"),
        ("phone_hash", "TEXT", "UK", "N", "휴대폰 번호 해시"),
        ("usage_month", "TEXT", "UK", "N", "YYYY-MM"),
        ("used_amount", "INTEGER", "", "N", "당월 누적 사용액(원)")]),
}

STATE_CODE = '''ALLOWED_TRANSITIONS = {
    "READY":            {"REQUESTED"},
    "REQUESTED":        {"APPROVED", "FAILED"},
    "APPROVED":         {"CANCELED", "PARTIAL_CANCELED"},
    "PARTIAL_CANCELED": {"CANCELED", "PARTIAL_CANCELED"},
    "FAILED":           set(),
    "CANCELED":         set(),
}

def _transition(self, pay, to_status, reason, apply=True):
    # 표에 없는 이동은 무조건 거부한다.
    if to_status not in ALLOWED_TRANSITIONS[pay["status"]]:
        raise PaymentError("INVALID_STATE", "허용되지 않는 상태 변경")'''

IDEM_CODE = '''# 같은 idempotency_key 로 다시 오면 새로 만들지 않고 기존 결제를 돌려준다.
existing = self.conn.execute(
    "SELECT payment_id FROM payment WHERE idempotency_key = ?",
    (idempotency_key,),
).fetchone()
if existing:
    return existing["payment_id"]

# 주문 + 결제 + 이력을 한 트랜잭션으로 묶는다 (실패하면 전부 롤백)
with self.conn:
    cur = self.conn.execute("INSERT INTO orders ...")
    cur = self.conn.execute("INSERT INTO payment ...")
    self._log_event(payment_id, None, "READY", "결제 접수")'''

SIGN_CODE = '''def make_signature(secret: str, payload: str) -> str:
    digest = hmac.new(secret.encode(), payload.encode(), hashlib.sha256)
    return digest.hexdigest()

def verify_signature(secret, payload, signature) -> bool:
    expected = make_signature(secret, payload)
    # == 대신 compare_digest: 비교 시간 차이로 정보가 새는 타이밍 공격 방지
    return hmac.compare_digest(expected, signature)'''


RETRY_CODE = '''for attempt in range(1, self.max_attempts + 1):
    ts = str(int(self.clock()))          # 재시도마다 새 시각으로 서명한다
    headers = {"X-KGM-Timestamp": ts,
               "X-KGM-Signature": make_signature(secret_hash, f"{ts}.{body}")}
    try:
        http_status = self.sender(url, body, headers)
    except Exception:                    # 통신 실패 · SSRF 차단도 재시도 대상
        http_status = None
    self._record(log_id, attempt, http_status)      # webhook_log 에 매 시도 기록
    if http_status is not None and 200 <= http_status < 300:
        return
    if attempt < self.max_attempts:
        self.sleep(self.base_delay * (2 ** (attempt - 1)))   # 1s, 2s, 4s, 8s'''


def toc_for(doc, items):
    """표지 다음 장에 목차를 넣는다."""
    doc.toc(items)


# ---------------------------------------------------------------------
# 01 기획서 초안
# ---------------------------------------------------------------------
def build_proposal():
    d = Doc("프로젝트 기획서 (초안)")
    d.cover("프로젝트 기획서", f"{PROJECT} — {SUB}", "01_PROPOSAL_DRAFT")
    toc_for(d, ["프로젝트 개요", "추진 배경", "목표와 범위", "핵심 기능", "시스템 구성", "기술 스택",
                "채용공고 기반 근거", "추진 일정", "기대 효과·리스크", "제출 후 계획"])
    d.bullets("프로젝트 개요", [
        "이름: KGM PayHub (통합 결제 중개 플랫폼)",
        "주제: KG모빌리언스 결제시스템(휴대폰·카드·계좌이체·가상계좌)의 핵심 흐름 구현",
        "형태: 개인 포트폴리오 프로젝트 — Python 백엔드 + 문서 8종 + 공개 저장소",
        "제출: 기획서 초안 2026-12-04",
    ], note="실제 KG모빌리언스 시스템이 아닌, 공개 정보를 바탕으로 한 학습용 구현입니다.")
    d.bullets("추진 배경", [
        "비대면 결제가 늘며 승인·취소·정산의 정합성이 서비스 신뢰의 핵심이 됨",
        "결제 도메인 채용공고는 승인·취소·환불 흐름, 중복 처리 방지, 트랜잭션 이해를 반복 요구",
        "KG모빌리언스는 MOBILPAY(휴대폰 결제) 외 카드·계좌이체·가상계좌로 영역 확장 중",
        "→ '결제 한 건이 안전하게 끝나는 과정'을 직접 설계·구현해 보여주는 프로젝트가 필요",
    ])
    d.bullets("목표와 범위", [
        "목표 1. 결제 접수 → 승인 → 취소 → 정산 전 과정을 동작하는 코드로 구현",
        "목표 2. 중복 결제 방지·한도 검사·상태 전이 통제 같은 '결제다운' 규칙을 테스트로 증명",
        "목표 3. 기획·분석·설계 문서를 개발 산출물과 함께 공개 저장소에 정리",
        "범위 안: 가맹점, 결제수단 4종, 승인/취소, 한도, 정산, REST API",
        "  범위 밖: 실제 카드사·통신사 연동, 실제 PG 인증, 화면(UI)",
    ])
    d.table("핵심 기능", ["ID", "기능", "설명", "구현"], [[r[0], r[1], r[2], r[4]] for r in FR],
            [1.0, 2.6, 7.7, 1.0], font=12, per_slide=6)
    d.image("시스템 구성", str(IMG / "architecture.png"), "가맹점 → REST API → 결제 서비스 → DB / 외부 승인(모의)")
    d.table("기술 스택", ["영역", "선택", "이유"], [
        ["언어", "Python 3.14", "가독성이 높고 표준 라이브러리(sqlite3, hmac)만으로 핵심 구현 가능"],
        ["API", "FastAPI + Pydantic", "요청 검증·Swagger 문서 자동 생성"],
        ["DB", "SQLite → MySQL 이전 가능", "개발은 가볍게, 운영은 MySQL 을 가정한 표준 SQL"],
        ["테스트", "unittest (39건)", "외부 설치 없이 실행, 업무 규칙·API·인증·웹훅을 코드로 문서화"],
        ["문서", "python-pptx, matplotlib", "ERD·순서도·문서를 코드로 재생성 가능"],
    ], [2.0, 3.5, 6.8], font=13)
    d.table("채용공고 기반 근거 (일부)", ["출처", "직무", "경력", "핵심 요구"],
            [[j[0], j[1], j[2], j[3]] for j in JOBS[:5]], [3.0, 2.6, 1.4, 5.3], font=11, per_slide=5)
    d.bullets("채용공고 분석이 요구사항에 준 영향", [
        "승인·취소·환불 흐름 이해 → FR-06, FR-07, FR-08",
        "중복 처리 방지(멱등성) → FR-03",
        "MySQL 트랜잭션 이해 → NFR-02 (주문·결제·이력 원자적 저장)",
        "정산·수수료 계산 → FR-11",
        "자세한 수집 결과와 한계는 '07 순서도·채용공고분석' 문서 참고",
    ])
    d.gantt("추진 일정 (요약)", ["~12/4", "12/5", "12/12", "12/19", "12/26", "1/2", "1/9"], [
        ("기획서·분석·설계 문서", 0, 1, True), ("핵심 서비스 구현 (선행 완료)", 0, 1, False),
        ("REST API·서명 검증 연동", 1, 2, False), ("웹훅·거래조회 구현", 3, 2, False),
        ("테스트·보안 점검", 4, 2, False), ("최종 정리·발표", 6, 1, False)])
    d.bullets("기대 효과와 리스크", [
        "기대: 결제 도메인 이해를 코드·테스트·문서로 한 번에 증명하는 포트폴리오",
        "기대: 문서와 코드를 같은 저장소에서 추적 가능",
        "리스크 1. 실제 승인 연동 불가 → 모의 승인으로 대체, 인터페이스는 교체 가능하게 분리",
        "리스크 2. 채용공고를 직접 수집하는 데 한계 → 검색 결과 기준임을 명시",
        "리스크 3. 일정 → 핵심 기능을 먼저 구현해 위험 축소",
    ])
    d.bullets("제출 후 계획", [
        "완료(11/30): 서명 검증 연동, 웹훅 발송·재시도, 거래 조회·정산·가맹점 등록 API",
        "SQLite → MySQL 전환 점검과 성능 측정 (NFR-01)",
        "실제 승인 기관 연동: 가맹점 계약·연동 규격서를 받은 뒤 Gateway 구현체만 교체",
        "발표자료 보완 후 최종 공개",
    ], note="승인 기관(카드사·통신사) 호출은 Gateway 인터페이스 뒤에 분리되어 있고, 현재 구현체는 모의입니다.")
    d.save(str(OUT / "01_기획서_초안.pptx"))


# ---------------------------------------------------------------------
# 02 요구사항분석서
# ---------------------------------------------------------------------
def build_analysis():
    d = Doc("요구사항 분석서")
    d.cover("요구사항 분석서", f"{PROJECT} — 개요 · 이해관계자 · 분석 결과", "02_REQUIREMENTS_ANALYSIS")
    d.toc(["문서 개요", "이해관계자", "현황과 문제 정의", "업무 흐름 분석", "상태 전이 분석",
           "기능 요구사항 분석", "비기능 요구사항 분석", "제약·가정", "추적성(채용공고→요구)",
           "미결 사항"])
    d.bullets("1. 문서 개요", [
        "목적: KGM PayHub 가 해결해야 할 요구를 빠짐없이 정리하고 명세서의 기준을 만든다",
        "범위: 가맹점 결제 접수, 승인, 취소, 정산, 한도 관리",
        "독자: 기획 심사자, 개발자, 테스트 담당자",
        "관련 문서: 02 요구사항명세서, 04 데이터정의서, 07 순서도",
        "작성일: 2026-11-29 (초안)",
    ])
    d.table("2. 이해관계자", ["구분", "관심사", "요구"], [
        ["가맹점", "결제가 정확히 한 번 처리되길 원함", "중복 결제 없음, 취소 즉시 반영, 정산 내역 투명"],
        ["구매자", "한도·수단 선택", "휴대폰 결제 한도 안내, 실패 사유 명확"],
        ["운영자", "장애·분쟁 대응", "상태 이력 추적, 오류 코드 일관성"],
        ["심사자", "프로젝트 완성도", "동작하는 코드, 테스트, 문서"],
    ], [2.0, 4.5, 5.8], font=13)
    d.bullets("3. 현황과 문제 정의", [
        "문제 1. 네트워크 재시도로 같은 결제가 두 번 생길 수 있다 → 멱등성 필요",
        "문제 2. 승인 전 취소처럼 잘못된 순서의 요청이 들어올 수 있다 → 상태 전이 통제 필요",
        "문제 3. 휴대폰 결제는 1회·월 한도가 있어 초과 시 거절해야 한다",
        "문제 4. 부분 취소가 반복되면 취소 가능 금액 계산이 틀어지기 쉽다",
        "문제 5. 정산 시 수단별 수수료율이 달라 합계 계산이 복잡하다",
    ])
    d.image("4. 업무 흐름 분석 (순서도)", str(IMG / "flow_payment.png"),
            "결제 요청부터 정산까지의 처리 순서. 분기는 멱등성, 입력 검증, 한도 검사.")
    d.code("5. 상태 전이 분석", STATE_CODE,
           "허용 전이를 표로 선언하고 한 곳에서만 검사 → 규칙 변경과 테스트가 쉬움", size=12)
    d.table("6. 기능 요구사항 분석 (1/2)", ["ID", "요구사항", "분석 의견", "우선순위"],
            [[r[0], r[1], r[2], r[3]] for r in FR[:6]], [1.0, 2.8, 7.2, 1.3], font=12, per_slide=6)
    d.table("6. 기능 요구사항 분석 (2/2)", ["ID", "요구사항", "분석 의견", "우선순위"],
            [[r[0], r[1], r[2], r[3]] for r in FR[6:]], [1.0, 2.8, 7.2, 1.3], font=12, per_slide=6)
    d.table("7. 비기능 요구사항 분석", ["ID", "구분", "내용", "상태"], [list(r) for r in NFR],
            [1.2, 1.6, 7.6, 1.9], font=12, per_slide=7)
    d.bullets("8. 제약과 가정", [
        "제약: 실제 통신사·카드사 승인 API 를 호출할 수 없어 승인은 모의 처리",
        "제약: 금액은 원 단위 정수만 사용 (소수 금액 없음)",
        "가정: 가맹점 서명용 비밀키는 사전에 안전하게 전달됨",
        "가정: 시간은 서버(UTC) 기준이며 정산 기간은 일 단위",
    ])
    d.table("9. 추적성: 채용공고 → 요구사항", ["공고에서 반복된 요구", "반영한 요구사항"], [
        ["승인·취소·환불 흐름 이해", "FR-06, FR-07, FR-08"],
        ["중복 처리 방지", "FR-03"],
        ["MySQL 트랜잭션", "NFR-02, NFR-05"],
        ["정산·수수료", "FR-11"],
        ["Java/Spring 대신 Python 선택 근거", "언어 중립적 설계 (상태기계·SQL) 로 이식 가능"],
    ], [5.5, 6.8], font=14)
    d.bullets("10. 미결 사항", [
        "웹훅 재시도 간격과 최대 횟수 정책 확정 (FR-10)",
        "정산 수수료 반올림 정책: 현재는 절사",
        "가상계좌 입금 대기 상태(PENDING)를 상태 전이에 추가할지 결정",
        "성능 목표(NFR-01)를 측정할 부하 테스트 도구 선정",
    ])
    d.save(str(OUT / "02_요구사항분석서.pptx"))


# ---------------------------------------------------------------------
# 03 요구사항명세서
# ---------------------------------------------------------------------
def build_spec():
    d = Doc("요구사항 명세서")
    d.cover("요구사항 명세서", f"{PROJECT} — 기능·비기능 요구사항과 인수 기준", "03_REQUIREMENTS_SPEC")
    d.toc(["명세 규칙", "기능 요구사항", "인수 기준(테스트 매핑)", "비기능 요구사항", "오류 코드 명세",
           "API 명세", "변경 이력"])
    d.bullets("명세 규칙", [
        "ID 규칙: FR-nn 기능, NFR-nn 비기능",
        "우선순위: 필수(반드시) / 선택(일정 여유 시)",
        "구현 상태: 완료 / 부분 / 예정 — 2026-11-29 기준",
        "각 요구사항은 '테스트로 확인 가능한 문장'으로 쓴다",
    ])
    d.table("기능 요구사항", ["ID", "요구사항", "상세 설명", "우선", "상태"], [list(r) for r in FR],
            [0.9, 2.4, 6.4, 1.0, 1.0], font=11, per_slide=6)
    d.table("인수 기준 ↔ 테스트", ["ID", "인수 기준", "테스트 함수"], [
        ["FR-02/06", "접수 후 승인하면 APPROVED 와 KGM… 거래번호", "test_card_payment_approve_and_cancel"],
        ["FR-03", "같은 키로 두 번 접수하면 같은 payment_id", "test_idempotency_returns_same_payment"],
        ["FR-03", "같은 주문번호는 DUPLICATE_ORDER", "test_duplicate_order_number_is_rejected"],
        ["FR-05", "60만원 휴대폰 결제는 FAILED", "test_mobile_single_limit_fails"],
        ["FR-05", "40만×3회 중 3번째는 월 한도로 FAILED", "test_mobile_monthly_limit_fails_on_third"],
        ["FR-07", "3천+2천+5천 취소 후 CANCELED", "test_partial_cancel_twice_then_full"],
        ["FR-07", "취소 가능 금액 초과는 CANCEL_EXCEEDS", "test_cancel_more_than_remaining_is_rejected"],
    ], [1.3, 5.6, 5.4], font=11, per_slide=7, mono_cols=(2,))
    d.table("인수 기준 ↔ 테스트 (계속)", ["ID", "인수 기준", "테스트 함수"], [
        ["FR-08", "READY→REQUESTED→APPROVED 이력이 순서대로 기록", "test_event_history_is_recorded"],
        ["FR-08", "승인 전 취소는 INVALID_STATE", "test_cannot_cancel_before_approval"],
        ["FR-11", "수단별 수수료 차감 후 지급액 계산 (176,500원)", "test_settlement_applies_fee_by_method"],
        ["FR-11", "같은 기간 재정산은 ALREADY_SETTLED", "test_same_period_cannot_be_settled_twice"],
        ["FR-09", "서명이 다르면 검증 실패", "test_signature_roundtrip_and_tamper_detection"],
        ["FR-05", "휴대폰 결제에 번호 없으면 PHONE_REQUIRED", "test_mobile_requires_phone"],
    ], [1.3, 5.6, 5.4], font=11, per_slide=7, mono_cols=(2,))
    d.table("인수 기준 ↔ 테스트 (API·웹훅)", ["ID", "인수 기준", "테스트 함수"], [
        ["FR-09", "본문을 바꾸면 BAD_SIGNATURE", "test_tampered_body_is_rejected"],
        ["FR-09", "301초 지난 요청은 STALE_REQUEST", "test_stale_timestamp_is_rejected"],
        ["FR-09", "같은 서명 재전송은 REPLAYED_REQUEST", "test_replayed_request_is_rejected"],
        ["FR-10", "실패 2회 후 성공, 대기 1s→2s", "test_retries_with_exponential_backoff_until_success"],
        ["FR-10", "5회 실패해도 결제 결과는 유지", "test_gives_up_after_max_attempts_and_logs_it"],
        ["FR-10", "내부망·http 주소는 등록 거부", "test_webhook_url_validation_blocks_ssrf_targets"],
        ["FR-12", "남의 결제는 404, 목록에 섞이지 않음", "test_other_merchant_cannot_see_or_touch_payment"],
    ], [1.3, 5.2, 5.8], font=11, per_slide=7, mono_cols=(2,))
    d.table("비기능 요구사항", ["ID", "구분", "내용", "상태"], [list(r) for r in NFR],
            [1.2, 1.6, 7.6, 1.9], font=12, per_slide=7)
    d.table("오류 코드 명세", ["코드", "HTTP", "의미"], [
        ["BAD_SIGNATURE", "401", "서명 불일치 (가맹점 ID 가 없어도 같은 응답)"],
        ["STALE_REQUEST", "401", "요청 시각이 ±300초를 벗어남"],
        ["REPLAYED_REQUEST", "401", "이미 처리한 서명의 재전송"],
        ["MERCHANT_NOT_FOUND", "404", "등록되지 않은 가맹점"],
        ["MERCHANT_SUSPENDED", "403", "정지된 가맹점"],
        ["PAYMENT_NOT_FOUND", "404", "없는 결제 (남의 결제도 동일 응답)"],
        ["METHOD_UNAVAILABLE", "400", "사용할 수 없는 결제수단"],
        ["INVALID_AMOUNT", "400", "금액이 0 이하"],
        ["PHONE_REQUIRED", "400", "휴대폰 결제인데 번호 없음"],
        ["DUPLICATE_ORDER", "409", "이미 접수된 주문번호"],
        ["INVALID_STATE", "409", "허용되지 않는 상태 변경"],
        ["CANCEL_EXCEEDS", "400", "취소 가능 금액 초과"],
        ["GATEWAY_CANCEL_FAILED", "502", "승인 기관 취소 실패 (결제는 승인 상태 유지)"],
        ["ALREADY_SETTLED", "409", "이미 정산한 기간"],
    ], [4.2, 1.4, 6.7], font=11, per_slide=7, mono_cols=(0,))
    d.table("API 명세", ["메서드", "경로", "설명", "응답"], [
        ["POST", "/admin/merchants", "가맹점 등록, 비밀키 1회 발급 (관리 토큰)", "201 {merchant_id, secret}"],
        ["POST", "/payments", "결제 접수 (READY)", "201 {payment_id}"],
        ["POST", "/payments/{id}/approve", "승인 (FAILED 일 수 있음)", "200 {status, pg_tid …}"],
        ["POST", "/payments/{id}/cancel", "전체/부분 취소 (본문 생략=전체)", "200 {status, canceled_amount}"],
        ["GET", "/payments", "목록: status·date_from·date_to·limit·offset", "200 {total, items}"],
        ["GET", "/payments/{id}", "거래 상세", "200 {…}"],
        ["GET", "/payments/{id}/events", "상태 변경 이력", "200 [{…}]"],
        ["POST", "/settlements", "기간 정산 (기간당 1회)", "201 {gross, fee, net}"],
        ["GET", "/health", "생존 확인", "200 {status: ok}"],
    ], [1.3, 3.8, 4.6, 2.6], font=11, per_slide=5, mono_cols=(0, 1))
    d.code("인증 명세 (모든 가맹점 API)", '''# 가맹점이 보내는 헤더
X-Merchant-Id: M0001
X-Timestamp:   1800000000                 # 유닉스 초, 서버 시각과 ±300초 이내
X-Signature:   HMAC-SHA256(signing_key, 서명 대상 문자열) 의 16진수

# 서명 대상 문자열 (줄바꿈 \\n 으로 연결)
{timestamp}\\n{METHOD}\\n{경로?쿼리}\\n{본문의 SHA-256}

# signing_key = SHA-256(가맹점 secret)   ← 서버는 secret 원문을 저장하지 않는다
# 같은 서명이 다시 오면 REPLAYED_REQUEST, 남의 결제는 PAYMENT_NOT_FOUND''',
           "서명으로 위변조·재전송·경로 바꿔치기를 막는다", size=13)
    d.code("웹훅 명세 (PG → 가맹점)", '''POST {가맹점 webhook_url}      # https 만 허용, 내부망 주소는 차단(SSRF)
X-KGM-Event-Id:  evt_12              # 중복 수신 판별용 (같은 통지가 여러 번 올 수 있음)
X-KGM-Timestamp: 1800000000
X-KGM-Signature: HMAC-SHA256(signing_key, "{timestamp}.{본문}")

{"event":"payment.approved", "payment_id":1, "status":"APPROVED",
 "amount":10000, "canceled_amount":0, "pg_tid":"KGM...", "fail_code":null}

# 이벤트: payment.approved / failed / canceled / partial_canceled
# 2xx 가 아니면 1s·2s·4s·8s 간격으로 최대 5회 시도, 결과는 webhook_log 에 기록''',
           "가맹점은 서명과 시각을 검증하고, event_id 로 중복을 걸러야 한다", size=13)
    d.table("변경 이력", ["버전", "일자", "내용"], [
        ["0.1", "2026-11-29", "초안 작성 (기획서 제출용)"],
        ["0.2", "예정", "웹훅·거래조회 상세 명세 추가"],
    ], [1.5, 2.5, 8.3], font=14)
    d.save(str(OUT / "03_요구사항명세서.pptx"))


# ---------------------------------------------------------------------
# 04 데이터정의서
# ---------------------------------------------------------------------
def build_dictionary():
    d = Doc("데이터 정의서")
    d.cover("데이터 정의서", f"{PROJECT} — ERD · 테이블 · 컬럼 정의", "04_DATA_DICTIONARY")
    d.toc(["ERD", "테이블 목록", "테이블별 컬럼 정의", "코드값 정의", "무결성 규칙", "개인정보 처리"])
    d.image("ERD (개체 관계도)", str(IMG / "erd.png"), "PK 기본키 · FK 외래키 · UK 유일키 · 1:N 관계")
    d.table("테이블 목록", ["테이블", "한글명", "설명", "컬럼 수"],
            [[k, v[0], v[1], str(len(v[2]))] for k, v in DICT.items()],
            [2.8, 2.6, 5.4, 1.5], font=12, per_slide=9, mono_cols=(0,))
    for name, (kor, desc, cols) in DICT.items():
        d.table(f"{name} ({kor})", ["컬럼", "타입", "키", "NULL", "설명"], [list(c) for c in cols],
                [2.6, 1.4, 0.8, 0.9, 6.6], font=11, per_slide=8, mono_cols=(0, 1))
    d.table("코드값 정의", ["항목", "값", "의미"], [
        ["payment.status", "READY", "접수됨"], ["", "REQUESTED", "승인 요청 중"],
        ["", "APPROVED / FAILED", "승인 완료 / 승인 거절"],
        ["", "CANCELED / PARTIAL_CANCELED", "전체 취소 / 부분 취소"],
        ["method_code", "CARD · MOBILE · TRANSFER · VACCOUNT", "카드 · 휴대폰 · 계좌이체 · 가상계좌"],
        ["merchant.status", "ACTIVE / SUSPENDED", "정상 / 정지"],
        ["settlement.status", "READY / PAID", "지급 대기 / 지급 완료"],
    ], [3.0, 5.2, 4.1], font=12, per_slide=7, mono_cols=(0, 1))
    d.bullets("무결성 규칙", [
        "금액 컬럼은 CHECK (amount > 0) 로 0 이하 입력 차단",
        "UNIQUE(merchant_id, merchant_order_no) 로 같은 주문번호 중복 접수 방지",
        "UNIQUE(idempotency_key) 로 같은 요청의 이중 처리 방지",
        "UNIQUE(merchant_id, period_start, period_end) 로 이중 정산 방지",
        "외래키 검사를 PRAGMA foreign_keys = ON 으로 활성화",
    ])
    d.bullets("개인정보 처리", [
        "휴대폰 번호 원문은 저장하지 않고 SHA-256 해시(phone_hash)만 보관",
        "가맹점 비밀키도 해시만 저장 (원문은 가맹점만 보유)",
        "해시에 고정 문자열(pepper)을 섞어 단순 대입 공격을 어렵게 함",
        "운영 단계에서는 pepper 를 환경변수·비밀 관리 서비스로 이동 예정",
    ])
    d.save(str(OUT / "04_데이터정의서.pptx"))


# ---------------------------------------------------------------------
# 05 개발일정표
# ---------------------------------------------------------------------
def build_schedule():
    d = Doc("개발 일정표")
    d.cover("개발 일정표", f"{PROJECT} — 2026.11.29 ~ 2027.01.15", "05_SCHEDULE")
    d.toc(["일정 요약", "간트 차트", "단계별 산출물", "마일스톤", "진행 현황", "위험과 대응"])
    d.table("일정 요약", ["단계", "기간", "주요 작업"], [
        ["1. 기획·분석·설계", "11/29 ~ 12/4", "기획서 초안, 요구사항 분석·명세, 데이터 정의, 순서도"],
        ["2. 핵심 구현", "11/29 ~ 12/4 (선행)", "DB 스키마, 결제 서비스, 보안 유틸, 단위 테스트"],
        ["3. API 연동", "12/5 ~ 12/18", "REST API, HMAC 서명 검증, 오류 코드 일원화"],
        ["4. 고도화", "12/19 ~ 12/31", "웹훅 재시도, 거래 조회, 로그"],
        ["5. 검증", "12/26 ~ 1/8", "부하 측정, 보안 점검, MySQL 전환 검증"],
        ["6. 마무리", "1/9 ~ 1/15", "문서 보강, 발표 준비, 공개"],
    ], [3.0, 3.0, 6.3], font=13)
    d.gantt("간트 차트", ["~12/4", "12/5", "12/12", "12/19", "12/26", "1/2", "1/9"], [
        ("기획서·요구사항·데이터 정의", 0, 1, True), ("DB·결제 서비스·테스트", 0, 1, False),
        ("REST API 구현", 1, 1, False), ("HMAC 서명 검증 연동", 1, 2, False),
        ("웹훅 발송·재시도", 3, 2, False), ("거래 조회 API", 3, 1, False),
        ("부하·보안 점검", 4, 2, False), ("MySQL 전환 검증", 5, 1, False),
        ("문서 보강·발표", 6, 1, True)])
    d.table("단계별 산출물", ["단계", "산출물", "저장 위치"], [
        ["1", "기획서·분석서·명세서·데이터정의서·순서도 (PPTX/PDF)", "docs/pptx, docs/pdf"],
        ["2", "schema.sql, payment_service.py, security.py, gateway.py", "src/kgm_payhub/"],
        ["3", "api.py, auth.py (서명 인증), main.py, 자동 테스트 39건", "src/, tests/"],
        ["4", "webhook.py (재시도·SSRF 차단), 조회·정산 API", "src/kgm_payhub/"],
        ["5", "성능·보안 점검 보고", "docs/"],
        ["6", "최종 발표자료", "docs/pptx, docs/pdf"],
    ], [1.2, 7.3, 3.8], font=13, mono_cols=(2,))
    d.table("마일스톤", ["일자", "마일스톤", "완료 기준"], [
        ["2026-12-04", "기획서 초안 제출", "문서 8종 + 공개 저장소 push"],
        ["2026-12-18", "API 연동 완료", "서명 검증 포함 3개 엔드포인트 동작"],
        ["2026-12-31", "고도화 완료", "웹훅·조회 구현, 테스트 통과"],
        ["2027-01-08", "검증 완료", "성능 p95 측정치, 보안 점검 체크리스트"],
        ["2027-01-15", "최종 공개", "발표자료 확정"],
    ], [2.2, 4.0, 6.1], font=13)
    d.table("진행 현황 (2026-11-30)", ["항목", "상태", "근거"], [
        ["DB 스키마 9개 테이블", "완료", "schema.sql"],
        ["결제 서비스(접수·승인·취소·정산)", "완료", "payment_service.py"],
        ["자동 테스트", "완료", "39건 통과"],
        ["REST API (접수·승인·취소·조회·정산)", "완료", "api.py, 서명 검증 포함"],
        ["요청 서명·재전송 방어", "완료", "auth.py"],
        ["웹훅 발송·재시도·SSRF 차단", "완료", "webhook.py"],
        ["MySQL 전환 검증·성능 측정", "예정", "NFR-01, NFR-05"],
        ["실제 승인 기관 연동", "계약 필요", "Gateway 구현체 교체"],
    ], [5.0, 1.6, 5.7], font=13)
    d.table("위험과 대응", ["위험", "영향", "대응"], [
        ["일정 지연", "문서 품질 저하", "필수 요구를 먼저 구현, 선택 요구는 후순위"],
        ["실제 승인 연동 불가", "현실성 의문", "모의 승인 인터페이스를 분리해 교체 가능하게 유지"],
        ["MySQL 전환 시 SQL 차이", "이전 비용", "표준 SQL 위주, 전환 테스트를 일정에 포함"],
    ], [3.2, 3.0, 6.1], font=13)
    d.save(str(OUT / "05_개발일정표.pptx"))


# ---------------------------------------------------------------------
# 06 포트폴리오
# ---------------------------------------------------------------------
def build_portfolio():
    d = Doc("포트폴리오")
    d.cover("포트폴리오", f"{PROJECT} — 결제가 안전하게 끝나는 과정을 코드로", "06_PORTFOLIO")
    d.toc(["프로젝트 한눈에 보기", "문제 정의", "아키텍처", "핵심 구현 ① 상태 전이", "핵심 구현 ② 멱등성",
           "핵심 구현 ③ 서명", "핵심 구현 ④ 웹훅 재시도", "데이터 설계", "테스트와 검증", "배운 점",
           "다음 단계"])
    d.bullets("프로젝트 한눈에 보기", [
        "한 줄 소개: 휴대폰·카드·계좌이체·가상계좌 결제를 접수부터 정산까지 처리하는 PG 백엔드",
        "기술: Python, FastAPI, SQLite(MySQL 이전 가능), unittest",
        "규모: 테이블 9개, REST API 9개, 자동 테스트 39건",
        "차별점: 중복 요청 방지, 상태 전이 통제, 휴대폰 한도, 서명·재전송 방어, 웹훅 재시도, 수단별 정산",
    ], note="승인 기관 호출은 Gateway 로 분리되어 있고 현재는 모의 구현입니다. 실제 연동은 가맹점 계약 후 교체합니다.")
    d.bullets("문제 정의", [
        "결제는 '한 번만, 올바른 순서로, 정확한 금액으로' 처리되어야 한다",
        "네트워크 재시도 → 중복 결제 위험",
        "잘못된 순서(승인 전 취소) → 데이터 불일치",
        "부분 취소 누적 → 금액 계산 오류",
    ])
    d.image("아키텍처", str(IMG / "architecture.png"))
    d.code("핵심 구현 ① 상태 전이", STATE_CODE,
           "허용 전이를 표로 선언해 한 곳에서 검사 — 규칙 변경이 쉽고 테스트하기 좋다", size=12)
    d.code("핵심 구현 ② 멱등성과 트랜잭션", IDEM_CODE,
           "재시도해도 결제는 한 건, 저장은 전부 성공 또는 전부 취소", size=12)
    d.code("핵심 구현 ③ 요청 서명", SIGN_CODE, "위변조 탐지 + 타이밍 공격 방지", size=13)
    d.code("핵심 구현 ④ 웹훅 재시도", RETRY_CODE,
           "일시 장애는 재시도로 흡수, 영구 실패는 로그로 남기고 결제 결과는 건드리지 않는다", size=12)
    d.image("데이터 설계 (ERD)", str(IMG / "erd.png"), "9개 테이블, 1:N 관계")
    d.code("테스트와 검증", '''$ python -m unittest discover -s tests -v
test_idempotency_returns_same_payment ....... ok
test_mobile_monthly_limit_fails_on_third .... ok
test_tampered_body_is_rejected .............. ok
test_replayed_request_is_rejected ........... ok
test_retries_with_exponential_backoff ....... ok
test_other_merchant_cannot_see_or_touch ..... ok
test_cancel_outage_keeps_payment_approved ... ok
... (39 tests)
Ran 39 tests in 9s
OK''', "2026-11-30 실행 결과. 업무 규칙·인증·웹훅·장애 시 정합성을 자동으로 검증", size=14)
    d.bullets("배운 점", [
        "결제는 기능보다 '실패하는 경우'를 먼저 정의해야 안전해진다",
        "상태 전이를 데이터(표)로 두면 규칙과 코드가 분리되어 검증이 쉽다",
        "DB 제약(UNIQUE, CHECK)은 코드 버그를 한 번 더 막아 주는 마지막 방어선",
        "문서를 코드로 생성하면 변경 때 일관성을 유지하기 쉽다",
    ])
    d.bullets("다음 단계", [
        "MySQL 전환 및 p95 응답 시간 측정",
        "실제 승인 기관 연동: 가맹점 계약·규격서를 받은 뒤 Gateway 구현체 추가",
        "승인 응답 유실에 대비한 망취소·대사(정산 대조) 절차",
        "가상계좌 입금 대기 상태 추가, 웹훅 재처리 큐",
    ])
    d.save(str(OUT / "06_포트폴리오.pptx"))


# ---------------------------------------------------------------------
# 07 순서도 + 채용공고 분석
# ---------------------------------------------------------------------
def build_flow_jobs():
    d = Doc("순서도 · 채용공고 분석")
    d.cover("순서도 · 채용공고 분석", "결제 처리 순서도와 6개 채용 사이트 검색 결과", "07_FLOWCHART_JOBS")
    d.toc(["결제 처리 순서도", "분석 절차 순서도", "수집 방법과 한계", "사이트별 검색 결과",
           "수집한 결제·핀테크 공고", "요구 역량 정리", "프로젝트 반영"])
    d.image("결제 처리 순서도", str(IMG / "flow_payment.png"), "접수 → 검증 → 승인 → 통지 → 취소 → 정산")
    d.image("채용공고 분석 순서도", str(IMG / "flow_jobs.png"), "키워드 → 6개 사이트 → 수집 → 추출 → 집계 → 반영")
    d.bullets("수집 방법과 한계 (중요)", [
        "검색 키워드: 소프트웨어 개발자, 개발자, 인공지능 개발자 (+ 결제·PG·핀테크)",
        "대상: 사람인, 잡코리아, 고용24, 잡플래닛, 점핏, 인크루트",
        "방법: 웹 검색으로 노출된 공고·채용관·회사 페이지를 확인 (2026-11-29)",
        "한계 1. 각 사이트의 전체 공고 목록을 직접 조회하지 못했고, 검색에 노출된 범위만 반영",
        "한계 2. 일부 공고는 마감 여부 확인이 불가 — 제출 전 원문 재확인 필요",
        "한계 3. KG모빌리언스 IT개발 개별 공고는 이번 검색에서 확인되지 않음",
    ], note="수치와 표는 '검색 결과 기준의 참고 자료'이며 전수조사가 아닙니다.", size=18)
    d.table("사이트별 검색 결과", ["사이트", "검색 키워드", "확인한 내용", "한계"],
            [list(s) for s in SITES], [1.4, 2.7, 5.4, 2.8], font=11, per_slide=6)
    d.table("수집한 결제·핀테크 공고", ["출처", "직무", "경력", "핵심 요구·업무", "시사점"],
            [list(j) for j in JOBS], [2.4, 2.2, 1.2, 3.9, 2.6], font=10, per_slide=7)
    d.bullets("KG모빌리언스 관련 확인 사항", [
        "MOBILPAY: 국내 최초로 전 이동통신사 고객 대상 휴대폰 결제를 제공 (인크루트 회사소개)",
        "신용카드·계좌이체·가상계좌 등 결제 수단을 함께 운영",
        "2026년 상반기 서비스전략·신사업·IT개발·경영지원 등 11개 부문 순차 채용 보도 (2026-01-30)",
        "선불카드·알뜰폰 등으로 사업을 넓히는 디지털 금융사 전환 중",
    ])
    d.table("공고에서 반복된 요구 역량", ["역량", "언급한 공고", "비고"], [
        ["Java/Kotlin + Spring", "코리아페이먼트, 페이민트, 컬리", "본 프로젝트는 Python 으로 개념 증명"],
        ["MySQL/MariaDB·트랜잭션", "코리아페이먼트, 페이민트", "SQLite 로 구현, MySQL 이전 가능 설계"],
        ["승인·취소·환불 흐름", "커스터디파이, 코리아페이먼트", "FR-06~08 로 구현"],
        ["중복 처리 방지", "커스터디파이", "FR-03 멱등성"],
        ["정산·회계 연동", "컬리", "FR-11 정산"],
        ["AI 서비스 개발 수요 증가", "잡코리아 AI 채용 동향", "향후 이상거래 탐지(FDS) 확장 후보"],
    ], [3.4, 4.0, 4.9], font=12)
    d.bullets("프로젝트 반영", [
        "결제 도메인 핵심(승인·취소·환불·정산)을 필수 요구사항으로 확정",
        "멱등성·트랜잭션을 비기능 요구(NFR-02)로 명시",
        "언어는 Python 이지만 상태기계와 표준 SQL 중심이라 Java/Spring 이전도 가능",
        "AI 수요는 확장 아이디어로 보류: 이상거래 탐지 모듈",
    ])
    d.save(str(OUT / "07_순서도_채용공고분석.pptx"))


# ---------------------------------------------------------------------
# 08 발표자료
# ---------------------------------------------------------------------
def build_presentation():
    d = Doc("발표자료")
    d.cover("KGM PayHub", f"{SUB}\n기획서 초안 발표", "08_PRESENTATION")
    d.bullets("왜 결제 시스템인가", [
        "결제는 '한 번만, 올바른 순서로, 정확한 금액으로' 처리되어야 한다",
        "KG모빌리언스: 휴대폰 결제(MOBILPAY)에서 카드·계좌이체·가상계좌까지 확장",
        "채용공고도 승인·취소·환불, 중복 방지, 트랜잭션 이해를 반복 요구",
    ])
    d.bullets("프로젝트 목표", [
        "결제 접수 → 승인 → 취소 → 정산을 동작하는 코드로 구현",
        "결제다운 규칙(멱등성·상태 전이·한도)을 테스트로 증명",
        "기획·분석·설계 문서와 코드를 한 저장소에 공개",
    ])
    d.image("시스템 구성", str(IMG / "architecture.png"))
    d.image("처리 흐름", str(IMG / "flow_payment.png"))
    d.code("핵심 ① 상태 전이를 표로 통제", STATE_CODE, "잘못된 순서의 요청은 코드가 아니라 '규칙 표'가 막는다", size=12)
    d.code("핵심 ② 중복 요청 방지", IDEM_CODE, "재시도해도 결제는 한 건", size=12)
    d.image("데이터 설계", str(IMG / "erd.png"), "9개 테이블")
    d.table("요구사항 현황", ["구분", "전체", "완료", "부분/예정"], [
        ["기능 요구사항", str(len(FR)), str(sum(1 for r in FR if r[4] == "완료")),
         str(sum(1 for r in FR if r[4] != "완료"))],
        ["비기능 요구사항", str(len(NFR)), str(sum(1 for r in NFR if r[3] in ("완료",))),
         str(sum(1 for r in NFR if r[3] not in ("완료",)))],
    ], [4.0, 2.5, 2.5, 3.3], font=18)
    d.code("검증 결과", "Ran 39 tests in 9s\nOK\n\n# 한도 · 취소 · 정산 · 멱등성 · 서명 위변조·재전송 · 웹훅 재시도 · 기관 장애", size=18)
    d.gantt("추진 일정", ["~12/4", "12/5", "12/12", "12/19", "12/26", "1/2", "1/9"], [
        ("기획·분석·설계", 0, 1, True), ("핵심 구현 (선행)", 0, 1, False), ("API·서명 연동", 1, 2, False),
        ("웹훅·조회", 3, 2, False), ("검증", 4, 2, False), ("마무리", 6, 1, False)])
    d.bullets("정리", [
        "접수·승인·취소·조회·정산 API 와 서명·웹훅까지 동작하고 테스트로 보호된다",
        "남은 일: MySQL 검증·성능 측정, 계약 후 실제 승인 기관 연동",
        "채용공고는 검색 결과 기준 참고 자료이며 제출 전 원문 재확인 예정",
        "감사합니다",
    ])
    d.save(str(OUT / "08_발표자료.pptx"))


if __name__ == "__main__":
    for fn in (build_proposal, build_analysis, build_spec, build_dictionary,
               build_schedule, build_portfolio, build_flow_jobs, build_presentation):
        fn()
        print("생성:", fn.__name__)
    print("완료:", OUT)
