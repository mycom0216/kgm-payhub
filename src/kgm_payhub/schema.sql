-- =====================================================================
-- KGM PayHub 데이터베이스 스키마 (SQLite)
-- ---------------------------------------------------------------------
-- 통합 결제 중개(PG) 시스템의 핵심 테이블 9개를 정의한다.
-- 데이터정의서(docs/pptx/04_데이터정의서.pptx)와 1:1로 대응한다.
--
-- 설계 원칙
--   1) 금액은 부동소수점 오류를 피하려 "원 단위 정수(INTEGER)"로 저장한다.
--   2) 결제 상태 변경은 PAYMENT_EVENT 에 반드시 이력으로 남긴다. (감사 추적)
--   3) 같은 요청이 두 번 와도 한 번만 처리되도록 idempotency_key 를 UNIQUE 로 둔다.
--   4) 휴대폰 번호는 원문 대신 해시(phone_hash)만 저장한다. (개인정보 최소 수집)
-- =====================================================================

PRAGMA foreign_keys = ON;  -- SQLite 는 기본값이 OFF 이므로 외래키 검사를 켠다.

-- 1) 가맹점 ------------------------------------------------------------
CREATE TABLE IF NOT EXISTS merchant (
    merchant_id     TEXT PRIMARY KEY,               -- 가맹점 식별자 (예: M0001)
    name            TEXT NOT NULL,                  -- 가맹점 상호
    biz_no          TEXT NOT NULL UNIQUE,           -- 사업자등록번호
    secret_hash     TEXT NOT NULL,                  -- 서명용 비밀키의 SHA-256 해시
    webhook_url     TEXT,                           -- 결제 결과를 통지받을 주소
    status          TEXT NOT NULL DEFAULT 'ACTIVE'  -- ACTIVE | SUSPENDED
                    CHECK (status IN ('ACTIVE', 'SUSPENDED')),
    created_at      TEXT NOT NULL DEFAULT (datetime('now'))
);

-- 2) 결제수단 코드 -----------------------------------------------------
CREATE TABLE IF NOT EXISTS payment_method (
    method_code     TEXT PRIMARY KEY,               -- CARD | MOBILE | TRANSFER | VACCOUNT
    name            TEXT NOT NULL,                  -- 화면 표시 이름
    fee_rate        REAL NOT NULL,                  -- 수수료율 (0.035 = 3.5%)
    enabled         INTEGER NOT NULL DEFAULT 1      -- 1: 사용, 0: 중지
);

-- 3) 주문 --------------------------------------------------------------
CREATE TABLE IF NOT EXISTS orders (
    order_id            INTEGER PRIMARY KEY AUTOINCREMENT,
    merchant_id         TEXT NOT NULL REFERENCES merchant(merchant_id),
    merchant_order_no   TEXT NOT NULL,              -- 가맹점이 부여한 주문번호
    amount              INTEGER NOT NULL CHECK (amount > 0),
    buyer_name          TEXT,
    created_at          TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE (merchant_id, merchant_order_no)         -- 같은 주문번호 중복 접수 방지
);

-- 4) 결제 --------------------------------------------------------------
CREATE TABLE IF NOT EXISTS payment (
    payment_id      INTEGER PRIMARY KEY AUTOINCREMENT,
    order_id        INTEGER NOT NULL REFERENCES orders(order_id),
    method_code     TEXT NOT NULL REFERENCES payment_method(method_code),
    status          TEXT NOT NULL DEFAULT 'READY'
                    CHECK (status IN ('READY','REQUESTED','APPROVED','FAILED',
                                      'CANCELED','PARTIAL_CANCELED')),
    amount          INTEGER NOT NULL CHECK (amount > 0),
    canceled_amount INTEGER NOT NULL DEFAULT 0,     -- 지금까지 취소된 누적 금액
    pg_tid          TEXT UNIQUE,                    -- PG 거래번호 (승인 시 발급)
    idempotency_key TEXT NOT NULL UNIQUE,           -- 중복 요청 방지 키
    phone_hash      TEXT,                           -- 휴대폰 결제일 때만 사용
    fail_code       TEXT,                           -- 실패 사유 코드
    approved_at     TEXT,
    created_at      TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS ix_payment_order ON payment(order_id);
CREATE INDEX IF NOT EXISTS ix_payment_status ON payment(status);

-- payment는 현재 상태·누적 취소액을 읽기 쉽게 보관하고, payment_event는 앞으로 상태가 어떻게 바뀌는지 추적하는 이력이다.
-- 5) 결제 상태 변경 이력 -----------------------------------------------
CREATE TABLE IF NOT EXISTS payment_event (
    event_id        INTEGER PRIMARY KEY AUTOINCREMENT,
    payment_id      INTEGER NOT NULL REFERENCES payment(payment_id),
    from_status     TEXT,                           -- 최초 생성 시에는 NULL
    to_status       TEXT NOT NULL,
    reason          TEXT,
    created_at      TEXT NOT NULL DEFAULT (datetime('now'))
);

-- 6) 환불/취소 ---------------------------------------------------------
CREATE TABLE IF NOT EXISTS refund (
    refund_id       INTEGER PRIMARY KEY AUTOINCREMENT,
    payment_id      INTEGER NOT NULL REFERENCES payment(payment_id),
    amount          INTEGER NOT NULL CHECK (amount > 0),
    reason          TEXT,
    created_at      TEXT NOT NULL DEFAULT (datetime('now'))
);

-- 7) 정산 --------------------------------------------------------------
CREATE TABLE IF NOT EXISTS settlement (
    settlement_id   INTEGER PRIMARY KEY AUTOINCREMENT,
    merchant_id     TEXT NOT NULL REFERENCES merchant(merchant_id),
    period_start    TEXT NOT NULL,                  -- 정산 시작일 (YYYY-MM-DD)
    period_end      TEXT NOT NULL,                  -- 정산 종료일
    gross_amount    INTEGER NOT NULL,               -- 승인 합계 - 취소 합계
    fee_amount      INTEGER NOT NULL,               -- 수수료 합계
    net_amount      INTEGER NOT NULL,               -- 가맹점 지급액 = gross - fee
    status          TEXT NOT NULL DEFAULT 'READY'   -- READY | PAID
                    CHECK (status IN ('READY', 'PAID')),
    created_at      TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE (merchant_id, period_start, period_end)  -- 같은 기간 이중 정산 방지
);

-- 8) 웹훅 발송 로그 ----------------------------------------------------
CREATE TABLE IF NOT EXISTS webhook_log (
    log_id          INTEGER PRIMARY KEY AUTOINCREMENT,
    merchant_id     TEXT NOT NULL REFERENCES merchant(merchant_id),
    payment_id      INTEGER NOT NULL REFERENCES payment(payment_id),
    event_type      TEXT NOT NULL,                  -- payment.approved 등
    http_status     INTEGER,                        -- 가맹점 서버의 응답 코드
    attempts        INTEGER NOT NULL DEFAULT 1,     -- 재시도 횟수
    created_at      TEXT NOT NULL DEFAULT (datetime('now'))
);

-- 9) 휴대폰 월 사용액 --------------------------------------------------
CREATE TABLE IF NOT EXISTS mobile_usage (
    usage_id        INTEGER PRIMARY KEY AUTOINCREMENT,
    phone_hash      TEXT NOT NULL,
    usage_month     TEXT NOT NULL,                  -- YYYY-MM
    used_amount     INTEGER NOT NULL DEFAULT 0,
    UNIQUE (phone_hash, usage_month)                -- 사용자-월 단위로 한 줄만 유지
);

-- 기본 결제수단 시드 데이터 ---------------------------------------------
INSERT OR IGNORE INTO payment_method (method_code, name, fee_rate) VALUES
    ('CARD',     '신용카드',   0.0250),
    ('MOBILE',   '휴대폰결제', 0.0350),
    ('TRANSFER', '계좌이체',   0.0150),
    ('VACCOUNT', '가상계좌',   0.0100);
