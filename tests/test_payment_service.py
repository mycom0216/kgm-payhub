"""PaymentService 단위 테스트.

실행:  python -m unittest discover -s tests -v
메모리 DB 를 쓰므로 파일이 생기지 않고, 테스트마다 깨끗한 상태로 시작한다.
"""

import sys
import unittest
from pathlib import Path

# src 폴더를 import 경로에 추가 (설치하지 않고도 테스트할 수 있게 한다)
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from kgm_payhub.db import connect  # noqa: E402
from kgm_payhub.payment_service import PaymentError, PaymentService  # noqa: E402
from kgm_payhub.security import make_signature, sha256_hex, verify_signature  # noqa: E402


class PaymentServiceTest(unittest.TestCase):
    def setUp(self) -> None:
        """각 테스트 직전에 새 DB 와 가맹점 1곳을 준비한다."""
        self.conn = connect(":memory:")
        self.svc = PaymentService(self.conn)
        self.svc.register_merchant("M0001", "테스트상점", "123-45-67890", sha256_hex("secret"))

    # ---- 정상 흐름 ----------------------------------------------------
    def test_card_payment_approve_and_cancel(self):
        pid = self.svc.create_payment("M0001", "ORD-1", 10_000, "CARD", "key-1")
        result = self.svc.approve(pid)
        self.assertEqual(result.status, "APPROVED")
        self.assertTrue(result.pg_tid.startswith("KGM"))

        canceled = self.svc.cancel(pid)  # 금액 생략 = 전체 취소
        self.assertEqual(canceled.status, "CANCELED")
        self.assertEqual(canceled.canceled_amount, 10_000)

    def test_partial_cancel_twice_then_full(self):
        pid = self.svc.create_payment("M0001", "ORD-2", 10_000, "CARD", "key-2")
        self.svc.approve(pid)
        self.assertEqual(self.svc.cancel(pid, 3_000).status, "PARTIAL_CANCELED")
        self.assertEqual(self.svc.cancel(pid, 2_000).status, "PARTIAL_CANCELED")
        self.assertEqual(self.svc.cancel(pid, 5_000).status, "CANCELED")

    # ---- 멱등성 -------------------------------------------------------
    def test_idempotency_returns_same_payment(self):
        a = self.svc.create_payment("M0001", "ORD-3", 5_000, "CARD", "same-key")
        b = self.svc.create_payment("M0001", "ORD-3", 5_000, "CARD", "same-key")
        self.assertEqual(a, b)

    def test_duplicate_order_number_is_rejected(self):
        self.svc.create_payment("M0001", "ORD-4", 5_000, "CARD", "k-a")
        with self.assertRaises(PaymentError) as ctx:
            self.svc.create_payment("M0001", "ORD-4", 5_000, "CARD", "k-b")
        self.assertEqual(ctx.exception.code, "DUPLICATE_ORDER")

    # ---- 휴대폰 결제 한도 --------------------------------------------
    def test_mobile_single_limit_fails(self):
        pid = self.svc.create_payment("M0001", "ORD-5", 600_000, "MOBILE", "k5",
                                      phone="010-1111-2222")
        result = self.svc.approve(pid)
        self.assertEqual(result.status, "FAILED")

    def test_mobile_monthly_limit_fails_on_third(self):
        # 40만 + 40만 = 80만 (통과), 여기에 40만을 더하면 120만 > 100만 (실패)
        results = []
        for i in range(3):
            pid = self.svc.create_payment("M0001", f"ORD-M{i}", 400_000, "MOBILE",
                                          f"km{i}", phone="01012345678")
            results.append(self.svc.approve(pid).status)
        self.assertEqual(results, ["APPROVED", "APPROVED", "FAILED"])

    def test_mobile_requires_phone(self):
        with self.assertRaises(PaymentError) as ctx:
            self.svc.create_payment("M0001", "ORD-6", 1_000, "MOBILE", "k6")
        self.assertEqual(ctx.exception.code, "PHONE_REQUIRED")

    # ---- 상태 전이/취소 오류 -----------------------------------------
    def test_cannot_cancel_before_approval(self):
        pid = self.svc.create_payment("M0001", "ORD-7", 1_000, "CARD", "k7")
        with self.assertRaises(PaymentError) as ctx:
            self.svc.cancel(pid)
        self.assertEqual(ctx.exception.code, "INVALID_STATE")

    def test_cancel_more_than_remaining_is_rejected(self):
        pid = self.svc.create_payment("M0001", "ORD-8", 1_000, "CARD", "k8")
        self.svc.approve(pid)
        with self.assertRaises(PaymentError) as ctx:
            self.svc.cancel(pid, 2_000)
        self.assertEqual(ctx.exception.code, "CANCEL_EXCEEDS")

    def test_event_history_is_recorded(self):
        pid = self.svc.create_payment("M0001", "ORD-9", 1_000, "CARD", "k9")
        self.svc.approve(pid)
        rows = self.conn.execute(
            "SELECT to_status FROM payment_event WHERE payment_id = ? ORDER BY event_id",
            (pid,),
        ).fetchall()
        self.assertEqual([r["to_status"] for r in rows], ["READY", "REQUESTED", "APPROVED"])

    # ---- 정산 ---------------------------------------------------------
    def test_settlement_applies_fee_by_method(self):
        # 카드 100,000원(수수료 2.5%) + 계좌이체 100,000원(1.5%) 가운데 카드 20,000원 취소
        p1 = self.svc.create_payment("M0001", "S-1", 100_000, "CARD", "s1")
        p2 = self.svc.create_payment("M0001", "S-2", 100_000, "TRANSFER", "s2")
        self.svc.approve(p1)
        self.svc.approve(p2)
        self.svc.cancel(p1, 20_000)
        r = self.svc.settle("M0001", "2000-01-01", "2999-12-31")
        # 카드 순매출 80,000 × 2.5% = 2,000 / 계좌이체 100,000 × 1.5% = 1,500
        self.assertEqual(r, {"gross": 180_000, "fee": 3_500, "net": 176_500})

    def test_same_period_cannot_be_settled_twice(self):
        p = self.svc.create_payment("M0001", "S-3", 1_000, "CARD", "s3")
        self.svc.approve(p)
        self.svc.settle("M0001", "2000-01-01", "2999-12-31")
        with self.assertRaises(PaymentError) as ctx:
            self.svc.settle("M0001", "2000-01-01", "2999-12-31")
        self.assertEqual(ctx.exception.code, "ALREADY_SETTLED")


class SecurityTest(unittest.TestCase):
    def test_signature_roundtrip_and_tamper_detection(self):
        sig = make_signature("secret", "amount=1000")
        self.assertTrue(verify_signature("secret", "amount=1000", sig))
        self.assertFalse(verify_signature("secret", "amount=9999", sig))  # 변조 탐지


if __name__ == "__main__":
    unittest.main()
