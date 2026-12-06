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
from dataclasses import dataclass

from .gateway import Gateway, GatewayError, GatewayRequest, MockGateway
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

    def __init__(self, conn: sqlite3.Connection, gateway: Gateway | None = None) -> None:
        self.conn = conn
        # 외부 승인 기관과의 통신은 gateway 뒤에 숨긴다. 지정하지 않으면 모의 게이트웨이를 쓴다.
        self.gateway: Gateway = gateway or MockGateway()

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
        # 휴대폰 결제에서만 월 사용액에 연결할 식별자가 필요하다. 번호 원문은 결제 레코드가 아닌 해시 계산에만 쓴다.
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
        # 승인 요청 상태를 먼저 기록한다. 이후 한도 실패나 PG 거절도 상태표에 따라 FAILED로 이동한다.
        self._transition(pay, "REQUESTED", "승인 요청")

        # 휴대폰 결제는 1회/월 한도를 먼저 검사한다.
        if pay["method_code"] == "MOBILE":
            fail_code = self._check_mobile_limit(pay)
            if fail_code:
                return self._fail(payment_id, fail_code)

        # 외부 기관(카드사·통신사)에 승인을 요청한다.
        try:
            result = self.gateway.authorize(GatewayRequest(
                payment_id=payment_id, method_code=pay["method_code"],
                amount=pay["amount"], phone_hash=pay["phone_hash"]))
        except GatewayError:
            # 통신 장애: 승인 여부를 확정할 수 없으므로 실패로 처리한다.
            # (실서비스에서는 '망취소'로 기관 쪽 승인 여부를 정리하는 절차가 추가로 필요하다.)
            return self._fail(payment_id, "GATEWAY_ERROR")
        if not result.approved:
            return self._fail(payment_id, result.fail_code or "GATEWAY_DECLINED")
        pg_tid = result.tid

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
        # 부분 취소 횟수와 관계없이 남은 금액은 원금에서 누적 취소액을 뺀 값이다. 인자를 생략하면 나머지 전부를 취소한다.
        remaining = pay["amount"] - pay["canceled_amount"]
        cancel_amount = remaining if amount is None else amount

        if cancel_amount <= 0:
            raise PaymentError("INVALID_AMOUNT", "취소 금액은 0보다 커야 합니다.")
        if cancel_amount > remaining:
            raise PaymentError("CANCEL_EXCEEDS", "취소 가능 금액을 초과했습니다.")

        # 전부 취소하면 CANCELED, 일부만 취소하면 PARTIAL_CANCELED
        new_status = "CANCELED" if cancel_amount == remaining else "PARTIAL_CANCELED"
        self._transition(pay, new_status, reason, apply=False)  # 먼저 전이 가능 여부만 검사

        # 외부 기관 취소를 먼저 성공시킨 뒤에 우리 DB 를 바꾼다.
        # (순서가 반대면 DB 는 취소인데 기관은 승인 상태로 남는 불일치가 생긴다.)
        try:
            self.gateway.cancel(pay["pg_tid"], cancel_amount)
        except GatewayError as exc:
            raise PaymentError("GATEWAY_CANCEL_FAILED",
                               "승인 기관 취소에 실패했습니다. 잠시 후 다시 시도하세요.") from exc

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

        # 여기서 gross는 승인 원금이 아니라 취소를 반영한 금액이다. 수수료를 뺀 최종 지급액은 별도다.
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
    # 조회 (가맹점 본인의 거래만 볼 수 있다)
    # -----------------------------------------------------------------
    _DETAIL_SQL = (
        "SELECT p.payment_id, o.merchant_order_no, p.method_code, p.status, p.amount,"
        "       p.canceled_amount, p.pg_tid, p.fail_code, p.approved_at, p.created_at"
        " FROM payment p JOIN orders o ON o.order_id = p.order_id"
    )

    # 결제 ID는 데이터 조회 키일 뿐 접근 권한을 증명하지 않습니다.
    # 가맹점 단위 조회에서는 존재하지 않는 결제뿐 아니라 다른 가맹점의 결제 ID도 별도로 검증해야 합니다.
    def assert_owner(self, merchant_id: str, payment_id: int) -> None:
        """payment_id 가 merchant_id 의 거래가 아니면 '없는 거래'로 응답한다.

        남의 거래를 '권한 없음(403)'이 아니라 '없음(404)'으로 답해, 다른 가맹점의
        결제 ID 가 존재하는지 짐작하지 못하게 한다.
        """
        row = self.conn.execute(
            "SELECT 1 FROM payment p JOIN orders o ON o.order_id = p.order_id"
            " WHERE p.payment_id = ? AND o.merchant_id = ?", (payment_id, merchant_id)
        ).fetchone()
        if row is None:
            raise PaymentError("PAYMENT_NOT_FOUND", "결제를 찾을 수 없습니다.")

    def get_payment_detail(self, merchant_id: str, payment_id: int) -> dict:
        """거래 1건의 상세를 돌려준다."""
        self.assert_owner(merchant_id, payment_id)
        row = self.conn.execute(self._DETAIL_SQL + " WHERE p.payment_id = ?",
                                (payment_id,)).fetchone()
        return dict(row)

    def list_payments(self, merchant_id: str, status: str | None = None,
                      date_from: str | None = None, date_to: str | None = None,
                      limit: int = 50, offset: int = 0) -> dict:
        """기간·상태로 거래 목록을 조회한다. 최신순, 페이지 단위."""
        limit = max(1, min(limit, 200))   # 한 번에 너무 많이 가져가지 못하게 상한을 둔다.
        offset = max(0, offset)
        where, args = ["o.merchant_id = ?"], [merchant_id]
        if status:
            where.append("p.status = ?")
            args.append(status)
        if date_from:
            where.append("date(p.created_at) >= ?")
            args.append(date_from)
        if date_to:
            where.append("date(p.created_at) <= ?")
            args.append(date_to)
        clause = " WHERE " + " AND ".join(where)   # 값은 모두 ? 로 바인딩 (SQL 인젝션 방지)
        total = self.conn.execute(
            "SELECT COUNT(*) FROM payment p JOIN orders o ON o.order_id = p.order_id" + clause,
            args).fetchone()[0]
        rows = self.conn.execute(
            self._DETAIL_SQL + clause + " ORDER BY p.payment_id DESC LIMIT ? OFFSET ?",
            [*args, limit, offset]).fetchall()
        return {"total": total, "limit": limit, "offset": offset,
                "items": [dict(r) for r in rows]}

    def list_events(self, merchant_id: str, payment_id: int) -> list[dict]:
        """결제 상태 변경 이력을 시간순으로 돌려준다."""
        self.assert_owner(merchant_id, payment_id)
        rows = self.conn.execute(
            "SELECT from_status, to_status, reason, created_at FROM payment_event"
            " WHERE payment_id = ? ORDER BY event_id", (payment_id,)).fetchall()
        return [dict(r) for r in rows]

    def get_merchant_auth(self, merchant_id: str) -> sqlite3.Row | None:
        """인증에 필요한 가맹점 정보(서명 키 해시, 상태)를 읽는다."""
        return self.conn.execute(
            "SELECT merchant_id, secret_hash, status FROM merchant WHERE merchant_id = ?",
            (merchant_id,)).fetchone()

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
