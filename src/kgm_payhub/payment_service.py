"""결제 도메인 서비스: 접수 → 승인 → (부분)취소 → 정산.

이 모듈이 PayHub 의 핵심이다. 웹(API) 계층과 분리해 두었기 때문에
DB 연결만 있으면 단독으로 실행/테스트할 수 있다.

결제 상태 전이(허용되는 이동만 가능)
    READY ──요청──▶ REQUESTED ──승인──▶ APPROVED ──전체취소──▶ CANCELED
                         │                  └──일부취소──▶ PARTIAL_CANCELED
                         └──거절──▶ FAILED
"""

from __future__ import annotations

import sqlite3
import uuid
from dataclasses import dataclass

from .security import hash_phone

# ---------------------------------------------------------------------
# 정책 상수 (운영에서는 DB/설정 파일로 빼는 것이 좋다)
# ---------------------------------------------------------------------
MOBILE_SINGLE_LIMIT = 500_000    # 휴대폰 결제 1회 한도 (원)
MOBILE_MONTHLY_LIMIT = 1_000_000  # 휴대폰 결제 월 한도 (원)

# 허용되는 상태 전이 표. 여기에 없는 이동은 모두 거부한다.
ALLOWED_TRANSITIONS: dict[str, set[str]] = {
    "READY": {"REQUESTED"},
    "REQUESTED": {"APPROVED", "FAILED"},
    "APPROVED": {"CANCELED", "PARTIAL_CANCELED"},
    "PARTIAL_CANCELED": {"CANCELED", "PARTIAL_CANCELED"},
    "FAILED": set(),
    "CANCELED": set(),
}


class PaymentError(Exception):
    """결제 처리 중 발생하는 업무 오류의 공통 부모.

    code 는 가맹점에게 내려주는 오류 코드, message 는 사람이 읽는 설명이다.
    """

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass
class PaymentResult:
    """승인/취소 결과를 호출자에게 돌려주기 위한 단순 묶음."""

    payment_id: int
    status: str
    pg_tid: str | None
    amount: int
    canceled_amount: int


class PaymentService:
    """결제 업무 로직 모음. DB 연결(conn)을 주입받아 사용한다."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn

    # -----------------------------------------------------------------
    # 가맹점 등록
    # -----------------------------------------------------------------
    def register_merchant(self, merchant_id: str, name: str, biz_no: str,
                          secret_hash: str, webhook_url: str | None = None) -> None:
        """가맹점을 신규 등록한다. 사업자번호가 중복이면 DB 가 오류를 낸다."""
        self.conn.execute(
            "INSERT INTO merchant (merchant_id, name, biz_no, secret_hash, webhook_url)"
            " VALUES (?, ?, ?, ?, ?)",
            (merchant_id, name, biz_no, secret_hash, webhook_url),
        )
        self.conn.commit()

    # -----------------------------------------------------------------
    # 1단계: 결제 접수(READY)
    # -----------------------------------------------------------------
    def create_payment(self, merchant_id: str, merchant_order_no: str, amount: int,
                       method_code: str, idempotency_key: str,
                       buyer_name: str | None = None, phone: str | None = None) -> int:
        """주문과 결제를 접수하고 payment_id 를 돌려준다.

        같은 idempotency_key 로 다시 호출하면 새로 만들지 않고
        "처음 만든 결제"를 그대로 돌려준다. 네트워크 재시도로 결제가
        두 번 생기는 사고를 막기 위한 장치다.
        """
        # (1) 이미 처리한 요청인지 확인한다. (멱등성)
        existing = self.conn.execute(
            "SELECT payment_id FROM payment WHERE idempotency_key = ?",
            (idempotency_key,),
        ).fetchone()
        if existing:
            return existing["payment_id"]

        # (2) 가맹점 상태 검사: 정지된 가맹점은 결제를 받을 수 없다.
        merchant = self.conn.execute(
            "SELECT status FROM merchant WHERE merchant_id = ?", (merchant_id,)
        ).fetchone()
        if merchant is None:
            raise PaymentError("MERCHANT_NOT_FOUND", "등록되지 않은 가맹점입니다.")
        if merchant["status"] != "ACTIVE":
            raise PaymentError("MERCHANT_SUSPENDED", "정지된 가맹점입니다.")

        # (3) 결제수단 검사
        method = self.conn.execute(
            "SELECT enabled FROM payment_method WHERE method_code = ?", (method_code,)
        ).fetchone()
        if method is None or not method["enabled"]:
            raise PaymentError("METHOD_UNAVAILABLE", "사용할 수 없는 결제수단입니다.")

        # (4) 금액 검사
        if amount <= 0:
            raise PaymentError("INVALID_AMOUNT", "결제 금액은 0보다 커야 합니다.")

        # (5) 휴대폰 결제는 번호가 반드시 필요하다.
        phone_hash = None
        if method_code == "MOBILE":
            if not phone:
                raise PaymentError("PHONE_REQUIRED", "휴대폰 번호가 필요합니다.")
            phone_hash = hash_phone(phone)

        # (6) 주문 + 결제를 한 트랜잭션으로 저장한다.
        #     `with self.conn` 은 성공 시 commit, 예외 시 rollback 을 자동 수행한다.
        try:
            with self.conn:
                cur = self.conn.execute(
                    "INSERT INTO orders (merchant_id, merchant_order_no, amount, buyer_name)"
                    " VALUES (?, ?, ?, ?)",
                    (merchant_id, merchant_order_no, amount, buyer_name),
                )
                order_id = cur.lastrowid
                cur = self.conn.execute(
                    "INSERT INTO payment (order_id, method_code, amount, idempotency_key,"
                    " phone_hash) VALUES (?, ?, ?, ?, ?)",
                    (order_id, method_code, amount, idempotency_key, phone_hash),
                )
                payment_id = cur.lastrowid
                self._log_event(payment_id, None, "READY", "결제 접수")
        except sqlite3.IntegrityError as exc:
            # 같은 가맹점이 같은 주문번호로 또 접수한 경우 UNIQUE 제약에 걸린다.
            raise PaymentError("DUPLICATE_ORDER", "이미 접수된 주문번호입니다.") from exc
        return payment_id

    # -----------------------------------------------------------------
    # 2단계: 승인 요청 → 승인/실패
    # -----------------------------------------------------------------
    def approve(self, payment_id: int) -> PaymentResult:
        """결제를 승인한다. 한도 초과 등은 FAILED 로 처리한다."""
        pay = self._get_payment(payment_id)
        self._transition(pay, "REQUESTED", "승인 요청")

        # 휴대폰 결제는 1회/월 한도를 먼저 검사한다.
        if pay["method_code"] == "MOBILE":
            fail_code = self._check_mobile_limit(pay)
            if fail_code:
                return self._fail(payment_id, fail_code)

        # 외부 통신사/카드사 승인을 흉내 낸다. 실서비스에서는 여기서
        # 외부 API 를 호출한다. 이 프로젝트에서는 항상 승인한다.
        pg_tid = f"KGM{uuid.uuid4().hex[:16].upper()}"

        with self.conn:
            self.conn.execute(
                "UPDATE payment SET pg_tid = ?, approved_at = datetime('now') "
                "WHERE payment_id = ?",
                (pg_tid, payment_id),
            )
            if pay["method_code"] == "MOBILE":
                self._add_mobile_usage(pay["phone_hash"], pay["amount"])
        pay = self._get_payment(payment_id)
        self._transition(pay, "APPROVED", "승인 완료")
        return self._result(payment_id)

    def _check_mobile_limit(self, pay: sqlite3.Row) -> str | None:
        """휴대폰 결제 한도를 검사한다. 문제가 없으면 None 을 돌려준다."""
        if pay["amount"] > MOBILE_SINGLE_LIMIT:
            return "MOBILE_SINGLE_LIMIT"
        row = self.conn.execute(
            "SELECT used_amount FROM mobile_usage "
            "WHERE phone_hash = ? AND usage_month = strftime('%Y-%m', 'now')",
            (pay["phone_hash"],),
        ).fetchone()
        used = row["used_amount"] if row else 0
        if used + pay["amount"] > MOBILE_MONTHLY_LIMIT:
            return "MOBILE_MONTHLY_LIMIT"
        return None

    def _add_mobile_usage(self, phone_hash: str, amount: int) -> None:
        """월 사용액을 누적한다. 첫 사용이면 행을 만들고, 아니면 더한다(UPSERT)."""
        self.conn.execute(
            "INSERT INTO mobile_usage (phone_hash, usage_month, used_amount) "
            "VALUES (?, strftime('%Y-%m', 'now'), ?) "
            "ON CONFLICT(phone_hash, usage_month) "
            "DO UPDATE SET used_amount = used_amount + excluded.used_amount",
            (phone_hash, amount),
        )

    def _fail(self, payment_id: int, fail_code: str) -> PaymentResult:
        """결제를 FAILED 로 바꾸고 실패 사유를 기록한다."""
        self.conn.execute(
            "UPDATE payment SET fail_code = ? WHERE payment_id = ?",
            (fail_code, payment_id),
        )
        pay = self._get_payment(payment_id)
        self._transition(pay, "FAILED", f"승인 거절: {fail_code}")
        return self._result(payment_id)

    # -----------------------------------------------------------------
    # 3단계: 취소(전체/부분)
    # -----------------------------------------------------------------
    def cancel(self, payment_id: int, amount: int | None = None,
               reason: str = "고객 요청") -> PaymentResult:
        """승인된 결제를 취소한다. amount 를 생략하면 남은 금액 전체를 취소한다."""
        pay = self._get_payment(payment_id)
        remaining = pay["amount"] - pay["canceled_amount"]
        cancel_amount = remaining if amount is None else amount

        if cancel_amount <= 0:
            raise PaymentError("INVALID_AMOUNT", "취소 금액은 0보다 커야 합니다.")
        if cancel_amount > remaining:
            raise PaymentError("CANCEL_EXCEEDS", "취소 가능 금액을 초과했습니다.")

        # 전부 취소하면 CANCELED, 일부만 취소하면 PARTIAL_CANCELED
        new_status = "CANCELED" if cancel_amount == remaining else "PARTIAL_CANCELED"
        self._transition(pay, new_status, reason, apply=False)  # 먼저 전이 가능 여부만 검사

        with self.conn:
            self.conn.execute(
                "UPDATE payment SET canceled_amount = canceled_amount + ?, status = ? "
                "WHERE payment_id = ?",
                (cancel_amount, new_status, payment_id),
            )
            self.conn.execute(
                "INSERT INTO refund (payment_id, amount, reason) VALUES (?, ?, ?)",
                (payment_id, cancel_amount, reason),
            )
            self._log_event(payment_id, pay["status"], new_status, reason)
        return self._result(payment_id)

    # -----------------------------------------------------------------
    # 4단계: 정산
    # -----------------------------------------------------------------
    def settle(self, merchant_id: str, period_start: str, period_end: str) -> dict:
        """기간 내 승인 금액에서 취소와 수수료를 빼고 가맹점 지급액을 계산한다.

        결제수단마다 수수료율이 달라서, 수단별로 합산한 뒤 수수료를 계산한다.
        같은 기간을 두 번 정산하면 UNIQUE 제약에 걸려 PaymentError 가 발생한다.
        """
        rows = self.conn.execute(
            "SELECT p.method_code, m.fee_rate, "
            "       SUM(p.amount - p.canceled_amount) AS net "
            "FROM payment p "
            "JOIN orders o ON o.order_id = p.order_id "
            "JOIN payment_method m ON m.method_code = p.method_code "
            "WHERE o.merchant_id = ? AND p.approved_at IS NOT NULL "
            "  AND date(p.approved_at) BETWEEN ? AND ? "
            "GROUP BY p.method_code, m.fee_rate",
            (merchant_id, period_start, period_end),
        ).fetchall()

        gross = sum(r["net"] for r in rows)
        # 수수료는 원 단위 미만을 버린다(int). 정산 정책에 따라 반올림으로 바꿀 수 있다.
        fee = sum(int(r["net"] * r["fee_rate"]) for r in rows)
        net = gross - fee

        try:
            with self.conn:
                self.conn.execute(
                    "INSERT INTO settlement (merchant_id, period_start, period_end,"
                    " gross_amount, fee_amount, net_amount) VALUES (?, ?, ?, ?, ?, ?)",
                    (merchant_id, period_start, period_end, gross, fee, net),
                )
        except sqlite3.IntegrityError as exc:
            raise PaymentError("ALREADY_SETTLED", "이미 정산한 기간입니다.") from exc
        return {"gross": gross, "fee": fee, "net": net}

    # -----------------------------------------------------------------
    # 내부 도우미
    # -----------------------------------------------------------------
    def _get_payment(self, payment_id: int) -> sqlite3.Row:
        row = self.conn.execute(
            "SELECT * FROM payment WHERE payment_id = ?", (payment_id,)
        ).fetchone()
        if row is None:
            raise PaymentError("PAYMENT_NOT_FOUND", "결제를 찾을 수 없습니다.")
        return row

    def _transition(self, pay: sqlite3.Row, to_status: str, reason: str,
                    apply: bool = True) -> None:
        """상태 전이가 허용되는지 검사하고, apply=True 면 실제로 반영한다."""
        if to_status not in ALLOWED_TRANSITIONS[pay["status"]]:
            raise PaymentError(
                "INVALID_STATE",
                f"{pay['status']} 상태에서는 {to_status} 로 바꿀 수 없습니다.",
            )
        if apply:
            with self.conn:
                self.conn.execute(
                    "UPDATE payment SET status = ? WHERE payment_id = ?",
                    (to_status, pay["payment_id"]),
                )
                self._log_event(pay["payment_id"], pay["status"], to_status, reason)

    def _log_event(self, payment_id: int, from_status: str | None,
                   to_status: str, reason: str) -> None:
        """상태 변경 이력을 남긴다. 호출하는 쪽의 트랜잭션에 함께 묶인다."""
        self.conn.execute(
            "INSERT INTO payment_event (payment_id, from_status, to_status, reason)"
            " VALUES (?, ?, ?, ?)",
            (payment_id, from_status, to_status, reason),
        )

    def _result(self, payment_id: int) -> PaymentResult:
        p = self._get_payment(payment_id)
        return PaymentResult(p["payment_id"], p["status"], p["pg_tid"],
                             p["amount"], p["canceled_amount"])
