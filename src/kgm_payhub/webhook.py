"""웹훅(결과 통지) 발송기.

결제가 승인/실패/취소되면 가맹점 서버에 HTTP POST 로 알려준다.

신뢰성
  - 가맹점 서버가 일시적으로 죽어 있을 수 있으므로 지수 백오프로 재시도한다.
    (기본 5회, 대기 1s → 2s → 4s → 8s)
  - 시도 결과는 webhook_log 에 남긴다. (attempts, 마지막 http_status)
  - 가맹점은 같은 통지를 여러 번 받을 수 있다. payload 의 event_id 로 중복을 걸러야 한다.

보안
  - 본문에 HMAC 서명을 붙여 가맹점이 "PG 가 보낸 것"임을 검증할 수 있다.
      X-KGM-Timestamp, X-KGM-Signature = HMAC(signing_key, "{timestamp}.{본문}")
    signing_key = sha256(가맹점 secret)  (요청 인증과 같은 키)
  - SSRF 방어: 가맹점이 등록한 URL 로 서버가 요청을 보내므로, 내부망·로컬 주소로 향하는
    URL 은 등록도, 발송도 막는다. (https 만 허용)
"""

from __future__ import annotations

import ipaddress
import json
import socket
import threading
import time
from typing import Callable
from urllib.parse import urlparse

import httpx

from .security import make_signature

# 발송 함수 규칙: (url, 본문 바이트, 헤더) → HTTP 상태코드. 통신 실패는 예외를 던진다.
Sender = Callable[[str, bytes, dict], int]


class WebhookUrlError(ValueError):
    """허용되지 않는 웹훅 URL."""


def _is_blocked_ip(ip: str) -> bool:
    """내부망·루프백·링크로컬·예약 대역이면 True."""
    addr = ipaddress.ip_address(ip)
    return (addr.is_private or addr.is_loopback or addr.is_link_local or addr.is_reserved
            or addr.is_multicast or addr.is_unspecified)


def validate_webhook_url(url: str) -> None:
    """등록 시점 검사. https 이고 호스트가 내부 주소가 아니어야 한다.

    호스트 이름이 DNS 로 어떤 IP 를 가리키는지는 "발송 시점"에 다시 검사한다.
    (등록할 때만 검사하면, 등록 후 DNS 를 내부 IP 로 바꾸는 우회가 가능하기 때문)
    """
    parsed = urlparse(url)
    if parsed.scheme != "https":
        raise WebhookUrlError("웹훅 URL 은 https 만 허용합니다.")
    host = parsed.hostname
    if not host:
        raise WebhookUrlError("웹훅 URL 의 호스트가 비어 있습니다.")
    if host.lower() in {"localhost", "localhost.localdomain"}:
        raise WebhookUrlError("localhost 로는 보낼 수 없습니다.")
    try:  # 호스트가 IP 주소 형태면 바로 검사한다.
        if _is_blocked_ip(host):
            raise WebhookUrlError("내부망/예약 IP 로는 보낼 수 없습니다.")
    except ValueError as exc:
        if isinstance(exc, WebhookUrlError):
            raise
        # IP 형식이 아니면 도메인 이름이므로 통과 (발송 시점에 DNS 결과를 검사)


def default_sender(url: str, body: bytes, headers: dict) -> int:
    """실제 HTTP 발송. 발송 직전에 DNS 결과를 다시 검사해 SSRF 를 막는다."""
    validate_webhook_url(url)
    host = urlparse(url).hostname
    for info in socket.getaddrinfo(host, None):
        if _is_blocked_ip(info[4][0]):
            raise WebhookUrlError("호스트가 내부 주소로 해석되어 발송을 중단합니다.")
    # follow_redirects=False: 리다이렉트로 내부 주소에 우회 접근하는 것을 막는다.
    resp = httpx.post(url, content=body, headers=headers, timeout=5.0, follow_redirects=False)
    return resp.status_code


class WebhookDispatcher:
    """결제 이벤트를 가맹점에 보내고 결과를 기록한다."""

    def __init__(self, conn, lock: threading.RLock, sender: Sender = default_sender,
                 max_attempts: int = 5, base_delay: float = 1.0,
                 sleep: Callable[[float], None] = time.sleep, clock=time.time) -> None:
        self.conn = conn
        self.lock = lock           # sqlite 연결은 스레드 간 동시 사용이 안전하지 않아 락으로 보호
        self.sender = sender
        self.max_attempts = max_attempts
        self.base_delay = base_delay
        self.sleep = sleep
        self.clock = clock

    def dispatch(self, payment_id: int, event_type: str) -> None:
        """통지를 만들어 보낸다. 가맹점에 웹훅 URL 이 없으면 아무것도 하지 않는다."""
        with self.lock:
            row = self.conn.execute(
                "SELECT m.merchant_id, m.webhook_url, m.secret_hash, p.status, p.amount,"
                "       p.canceled_amount, p.pg_tid, p.method_code, p.fail_code, o.merchant_order_no"
                " FROM payment p JOIN orders o ON o.order_id = p.order_id"
                " JOIN merchant m ON m.merchant_id = o.merchant_id WHERE p.payment_id = ?",
                (payment_id,),
            ).fetchone()
            if row is None or not row["webhook_url"]:
                return
            cur = self.conn.execute(
                "INSERT INTO webhook_log (merchant_id, payment_id, event_type, attempts)"
                " VALUES (?, ?, ?, 0)", (row["merchant_id"], payment_id, event_type))
            self.conn.commit()
            log_id = cur.lastrowid
            event_id = f"evt_{log_id}"

        payload = {
            "event_id": event_id,            # 가맹점이 중복 수신을 걸러내는 키
            "event": event_type,
            "payment_id": payment_id,
            "merchant_order_no": row["merchant_order_no"],
            "method_code": row["method_code"],
            "status": row["status"],
            "amount": row["amount"],
            "canceled_amount": row["canceled_amount"],
            "pg_tid": row["pg_tid"],
            "fail_code": row["fail_code"],
        }
        body = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")

        http_status: int | None = None
        for attempt in range(1, self.max_attempts + 1):
            # 재시도마다 새 타임스탬프로 서명한다. (가맹점의 시각 검증을 통과시키기 위해)
            ts = str(int(self.clock()))
            headers = {
                "Content-Type": "application/json",
                "X-KGM-Event-Id": event_id,
                "X-KGM-Timestamp": ts,
                "X-KGM-Signature": make_signature(row["secret_hash"], f"{ts}.{body.decode('utf-8')}"),
            }
            try:
                http_status = self.sender(row["webhook_url"], body, headers)
            except Exception:  # 통신 실패·SSRF 차단 등 모든 실패를 재시도 대상으로 본다.
                http_status = None
            self._record(log_id, attempt, http_status)
            if http_status is not None and 200 <= http_status < 300:
                return
            if attempt < self.max_attempts:
                self.sleep(self.base_delay * (2 ** (attempt - 1)))  # 1s, 2s, 4s, 8s ...

    def _record(self, log_id: int, attempts: int, http_status: int | None) -> None:
        with self.lock:
            self.conn.execute(
                "UPDATE webhook_log SET attempts = ?, http_status = ? WHERE log_id = ?",
                (attempts, http_status, log_id))
            self.conn.commit()
