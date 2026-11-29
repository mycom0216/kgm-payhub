"""REST API · 서명 인증 · 웹훅 통합 테스트.

실행:  python -m unittest discover -s tests -v
메모리 DB, 가짜 웹훅 발송기, 가짜 시계를 주입해 외부 네트워크 없이 빠르게 돈다.
"""

import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from fastapi.testclient import TestClient  # noqa: E402

from kgm_payhub.api import create_app  # noqa: E402
from kgm_payhub.auth import sign_request  # noqa: E402
from kgm_payhub.gateway import MockGateway  # noqa: E402
from kgm_payhub.security import make_signature, sha256_hex  # noqa: E402
from kgm_payhub.webhook import WebhookUrlError, validate_webhook_url  # noqa: E402

NOW = 1_800_000_000          # 가짜 현재 시각 (유닉스 초)
ADMIN = "admin-token-for-test"


class FakeSender:
    """웹훅 발송기 대역. 응답 코드를 순서대로 돌려주고, 받은 요청을 기록한다."""

    def __init__(self, statuses=(200,)):
        self.statuses = list(statuses)
        self.calls = []

    def __call__(self, url, body, headers):
        self.calls.append((url, body, headers))
        s = self.statuses.pop(0) if len(self.statuses) > 1 else self.statuses[0]
        if s is None:
            raise ConnectionError("연결 실패")
        return s


class ApiTestBase(unittest.TestCase):
    gateway = None

    def setUp(self):
        self.sender = FakeSender()
        self.sleeps = []
        self.now = NOW
        self.app = create_app(":memory:", gateway=self.gateway, webhook_sender=self.sender,
                              webhook_sleep=self.sleeps.append, admin_token=ADMIN,
                              clock=lambda: self.now)
        self.client = TestClient(self.app)
        self.m1 = self.register("M0001", "111-11-11111", "https://shop.example.com/hook")
        self.m2 = self.register("M0002", "222-22-22222", None)

    # ---- 도우미 -------------------------------------------------------
    def register(self, mid, biz, hook):
        r = self.client.post("/admin/merchants", headers={"X-Admin-Token": ADMIN},
                             json={"merchant_id": mid, "name": "상점" + mid, "biz_no": biz,
                                   "webhook_url": hook})
        self.assertEqual(r.status_code, 201, r.text)
        return r.json()["secret"]

    def call(self, method, path, secret, mid="M0001", body=None, ts=None, sig=None):
        """서명 헤더를 붙여 요청한다. 가맹점 SDK 가 하는 일을 그대로 흉내 낸다."""
        raw = json.dumps(body).encode() if body is not None else b""
        ts = str(self.now if ts is None else ts)
        signature = sig or sign_request(sha256_hex(secret), ts, method, path, raw)
        headers = {"X-Merchant-Id": mid, "X-Timestamp": ts, "X-Signature": signature,
                   "Content-Type": "application/json"}
        return self.client.request(method, path, content=raw, headers=headers)

    def new_payment(self, secret=None, **over):
        body = {"merchant_order_no": f"O-{len(self.sender.calls)}-{over.get('n', 0)}",
                "amount": 10_000, "method_code": "CARD", "idempotency_key": "idem-key-0001"}
        body.update({k: v for k, v in over.items() if k != "n"})
        r = self.call("POST", "/payments", secret or self.m1, body=body)
        self.assertEqual(r.status_code, 201, r.text)
        return r.json()["payment_id"]


class AuthTest(ApiTestBase):
    def test_unsigned_request_is_rejected(self):
        r = self.client.post("/payments", json={})
        self.assertEqual(r.status_code, 401)

    def test_wrong_secret_is_rejected(self):
        r = self.call("GET", "/payments", "wrong-secret")
        self.assertEqual((r.status_code, r.json()["code"]), (401, "BAD_SIGNATURE"))

    def test_unknown_merchant_looks_like_bad_signature(self):
        r = self.call("GET", "/payments", self.m1, mid="NOPE")
        self.assertEqual((r.status_code, r.json()["code"]), (401, "BAD_SIGNATURE"))

    def test_tampered_body_is_rejected(self):
        body = {"merchant_order_no": "O-1", "amount": 1000, "method_code": "CARD",
                "idempotency_key": "idem-key-0001"}
        ts = str(self.now)
        sig = sign_request(sha256_hex(self.m1), ts, "POST", "/payments", json.dumps(body).encode())
        body["amount"] = 1  # 서명 후에 금액을 바꿔치기
        r = self.call("POST", "/payments", self.m1, body=body, ts=ts, sig=sig)
        self.assertEqual(r.json()["code"], "BAD_SIGNATURE")

    def test_signature_is_bound_to_path(self):
        ts = str(self.now)
        sig = sign_request(sha256_hex(self.m1), ts, "GET", "/health")  # 다른 경로용 서명
        r = self.call("GET", "/payments", self.m1, ts=ts, sig=sig)
        self.assertEqual(r.json()["code"], "BAD_SIGNATURE")

    def test_stale_timestamp_is_rejected(self):
        r = self.call("GET", "/payments", self.m1, ts=NOW - 301)
        self.assertEqual((r.status_code, r.json()["code"]), (401, "STALE_REQUEST"))

    def test_replayed_request_is_rejected(self):
        ts = str(self.now)
        sig = sign_request(sha256_hex(self.m1), ts, "GET", "/payments")
        self.assertEqual(self.call("GET", "/payments", self.m1, ts=ts, sig=sig).status_code, 200)
        r = self.call("GET", "/payments", self.m1, ts=ts, sig=sig)
        self.assertEqual((r.status_code, r.json()["code"]), (401, "REPLAYED_REQUEST"))

    def test_admin_api_requires_token(self):
        r = self.client.post("/admin/merchants", headers={"X-Admin-Token": "bad"},
                             json={"merchant_id": "M9999", "name": "x", "biz_no": "333-33-33333"})
        self.assertEqual(r.status_code, 401)

    def test_admin_api_disabled_without_configured_token(self):
        app = create_app(":memory:")  # admin_token 없음
        r = TestClient(app).post("/admin/merchants", json={
            "merchant_id": "M9999", "name": "x", "biz_no": "333-33-33333"})
        self.assertEqual(r.status_code, 503)

    def test_secret_is_stored_only_as_hash(self):
        row = self.app.state.conn.execute(
            "SELECT secret_hash FROM merchant WHERE merchant_id='M0001'").fetchone()
        self.assertEqual(row["secret_hash"], sha256_hex(self.m1))
        self.assertNotEqual(row["secret_hash"], self.m1)

    def test_suspended_merchant_is_blocked(self):
        self.app.state.conn.execute("UPDATE merchant SET status='SUSPENDED' WHERE merchant_id='M0001'")
        r = self.call("GET", "/payments", self.m1)
        self.assertEqual((r.status_code, r.json()["code"]), (403, "MERCHANT_SUSPENDED"))


class PaymentFlowTest(ApiTestBase):
    def test_full_flow_with_webhooks(self):
        pid = self.new_payment()
        r = self.call("POST", f"/payments/{pid}/approve", self.m1)
        self.assertEqual((r.status_code, r.json()["status"]), (200, "APPROVED"))
        r = self.call("POST", f"/payments/{pid}/cancel", self.m1, body={"amount": 4_000})
        self.assertEqual(r.json()["status"], "PARTIAL_CANCELED")

        # 웹훅 2건: 승인, 부분취소 — 서명이 가맹점 키로 검증되어야 한다.
        events = [json.loads(c[1])["event"] for c in self.sender.calls]
        self.assertEqual(events, ["payment.approved", "payment.partial_canceled"])
        url, body, headers = self.sender.calls[0]
        self.assertEqual(url, "https://shop.example.com/hook")
        expected = make_signature(sha256_hex(self.m1),
                                  f"{headers['X-KGM-Timestamp']}.{body.decode()}")
        self.assertEqual(headers["X-KGM-Signature"], expected)

    def test_cancel_without_body_cancels_everything(self):
        pid = self.new_payment()
        self.call("POST", f"/payments/{pid}/approve", self.m1)
        r = self.call("POST", f"/payments/{pid}/cancel", self.m1)   # 본문 없음 = 전체 취소
        self.assertEqual((r.status_code, r.json()["status"], r.json()["canceled_amount"]),
                         (200, "CANCELED", 10_000))

    def test_get_detail_and_events(self):
        pid = self.new_payment()
        self.call("POST", f"/payments/{pid}/approve", self.m1)
        detail = self.call("GET", f"/payments/{pid}", self.m1).json()
        self.assertEqual((detail["status"], detail["amount"]), ("APPROVED", 10_000))
        events = self.call("GET", f"/payments/{pid}/events", self.m1).json()
        self.assertEqual([e["to_status"] for e in events], ["READY", "REQUESTED", "APPROVED"])

    def test_other_merchant_cannot_see_or_touch_payment(self):
        pid = self.new_payment()
        for method, path in (("GET", f"/payments/{pid}"), ("GET", f"/payments/{pid}/events"),
                             ("POST", f"/payments/{pid}/approve")):
            r = self.call(method, path, self.m2, mid="M0002")
            self.assertEqual((r.status_code, r.json()["code"]), (404, "PAYMENT_NOT_FOUND"), path)

    def test_list_filters_and_paging(self):
        for i in range(3):
            self.new_payment(n=i, idempotency_key=f"idem-key-000{i}")
        ids = [self.new_payment(n=9, idempotency_key="idem-key-9999")]
        self.call("POST", f"/payments/{ids[0]}/approve", self.m1)
        r = self.call("GET", "/payments?status=APPROVED", self.m1).json()
        self.assertEqual(r["total"], 1)
        page = self.call("GET", "/payments?limit=2&offset=0", self.m1).json()
        self.assertEqual((page["total"], len(page["items"])), (4, 2))
        self.assertGreater(page["items"][0]["payment_id"], page["items"][1]["payment_id"])  # 최신순
        # 다른 가맹점의 목록에는 섞이지 않는다.
        self.assertEqual(self.call("GET", "/payments", self.m2, mid="M0002").json()["total"], 0)

    def test_invalid_input_is_rejected_by_validation(self):
        r = self.call("POST", "/payments", self.m1, body={
            "merchant_order_no": "O-1", "amount": -5, "method_code": "BITCOIN",
            "idempotency_key": "short"})
        self.assertEqual(r.status_code, 422)

    def test_settlement_endpoint_once_per_period(self):
        pid = self.new_payment()
        self.call("POST", f"/payments/{pid}/approve", self.m1)
        body = {"period_start": "2000-01-01", "period_end": "2999-12-31"}
        r = self.call("POST", "/settlements", self.m1, body=body)
        self.assertEqual((r.status_code, r.json()), (201, {"gross": 10_000, "fee": 250, "net": 9_750}))
        self.now += 1  # 같은 시각·같은 본문이면 재전송으로 막히므로, 새 요청처럼 시각을 바꾼다
        r = self.call("POST", "/settlements", self.m1, body=body)
        self.assertEqual((r.status_code, r.json()["code"]), (409, "ALREADY_SETTLED"))


class WebhookTest(ApiTestBase):
    def test_retries_with_exponential_backoff_until_success(self):
        self.sender.statuses = [500, None, 200]   # 실패(500) → 연결 실패 → 성공
        pid = self.new_payment()
        self.call("POST", f"/payments/{pid}/approve", self.m1)
        self.assertEqual(len(self.sender.calls), 3)
        self.assertEqual(self.sleeps, [1.0, 2.0])
        log = self.app.state.conn.execute("SELECT attempts, http_status FROM webhook_log").fetchone()
        self.assertEqual((log["attempts"], log["http_status"]), (3, 200))

    def test_gives_up_after_max_attempts_and_logs_it(self):
        self.sender.statuses = [503]
        pid = self.new_payment()
        r = self.call("POST", f"/payments/{pid}/approve", self.m1)
        self.assertEqual(r.json()["status"], "APPROVED")   # 웹훅 실패가 결제 결과를 바꾸지 않는다
        self.assertEqual(len(self.sender.calls), 5)
        self.assertEqual(self.sleeps, [1.0, 2.0, 4.0, 8.0])
        log = self.app.state.conn.execute("SELECT attempts, http_status FROM webhook_log").fetchone()
        self.assertEqual((log["attempts"], log["http_status"]), (5, 503))

    def test_merchant_without_url_gets_no_calls(self):
        body = {"merchant_order_no": "X-1", "amount": 1000, "method_code": "CARD",
                "idempotency_key": "idem-key-m2m2"}
        pid = self.call("POST", "/payments", self.m2, mid="M0002", body=body).json()["payment_id"]
        self.call("POST", f"/payments/{pid}/approve", self.m2, mid="M0002")
        self.assertEqual(self.sender.calls, [])

    def test_failed_payment_also_notifies(self):
        body = {"merchant_order_no": "X-2", "amount": 600_000, "method_code": "MOBILE",
                "idempotency_key": "idem-key-mob1", "phone": "010-1234-5678"}
        pid = self.call("POST", "/payments", self.m1, body=body).json()["payment_id"]
        r = self.call("POST", f"/payments/{pid}/approve", self.m1)
        self.assertEqual(r.json()["status"], "FAILED")
        payload = json.loads(self.sender.calls[0][1])
        self.assertEqual((payload["event"], payload["fail_code"]),
                         ("payment.failed", "MOBILE_SINGLE_LIMIT"))

    def test_webhook_url_validation_blocks_ssrf_targets(self):
        for bad in ("http://shop.example.com/h", "https://localhost/h", "https://127.0.0.1/h",
                    "https://10.0.0.5/h", "https://169.254.169.254/latest", "https://[::1]/h"):
            with self.assertRaises(WebhookUrlError, msg=bad):
                validate_webhook_url(bad)
        validate_webhook_url("https://shop.example.com/hook")  # 정상 주소는 통과

    def test_registering_merchant_with_internal_url_is_rejected(self):
        r = self.client.post("/admin/merchants", headers={"X-Admin-Token": ADMIN}, json={
            "merchant_id": "M0003", "name": "x", "biz_no": "444-44-44444",
            "webhook_url": "https://127.0.0.1/hook"})
        self.assertEqual((r.status_code, r.json()["detail"]["code"]), (400, "BAD_WEBHOOK_URL"))


class GatewayFailureTest(ApiTestBase):
    gateway = MockGateway(decide=lambda r: "CARD_DECLINED" if r.amount == 13_000 else None)

    def test_gateway_decline_becomes_failed_with_code(self):
        pid = self.new_payment(amount=13_000)
        r = self.call("POST", f"/payments/{pid}/approve", self.m1).json()
        self.assertEqual(r["status"], "FAILED")
        self.assertEqual(self.call("GET", f"/payments/{pid}", self.m1).json()["fail_code"],
                         "CARD_DECLINED")


class GatewayOutageTest(ApiTestBase):
    gateway = MockGateway(fail_cancel=True)

    def test_cancel_outage_keeps_payment_approved(self):
        pid = self.new_payment()
        self.call("POST", f"/payments/{pid}/approve", self.m1)
        r = self.call("POST", f"/payments/{pid}/cancel", self.m1)
        self.assertEqual((r.status_code, r.json()["code"]), (502, "GATEWAY_CANCEL_FAILED"))
        # 기관 취소가 실패하면 우리 DB 도 승인 상태 그대로여야 한다. (불일치 방지)
        detail = self.call("GET", f"/payments/{pid}", self.m1).json()
        self.assertEqual((detail["status"], detail["canceled_amount"]), ("APPROVED", 0))


if __name__ == "__main__":
    unittest.main()
