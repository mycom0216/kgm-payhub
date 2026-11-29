"""가맹점 요청 인증: HMAC 서명 + 시간 제한 + 재전송 방어.

가맹점은 모든 요청에 아래 3개 헤더를 붙인다.
    X-Merchant-Id : 가맹점 ID
    X-Timestamp   : 요청 시각 (유닉스 초)
    X-Signature   : HMAC-SHA256(signing_key, 서명 대상 문자열) 의 16진수

서명 대상 문자열 = "{timestamp}\\n{METHOD}\\n{경로?쿼리}\\n{본문 SHA-256}"
    - 본문을 해시로 넣어 본문이 한 글자만 바뀌어도 서명이 달라진다.
    - 메서드·경로를 넣어 "다른 API 로 바꿔치기"를 막는다.

signing_key 는 가맹점 비밀키(secret)의 SHA-256 이다.
    PG 는 secret 원문을 저장하지 않고 이 해시(merchant.secret_hash)만 저장한다.
    가맹점은 sha256(secret) 으로 같은 키를 만들어 서명한다.

방어하는 공격
    - 위변조      : 서명 불일치 → 401
    - 오래된 요청 : 시각 차이가 허용 범위(기본 300초)를 넘으면 → 401
    - 재전송      : 이미 본 서명이 다시 오면 → 401 (인메모리 캐시, 아래 한계 참고)

한계: 재전송 캐시가 프로세스 메모리에 있어서 서버가 여러 대면 Redis 같은 공유 저장소가 필요하다.
"""

from __future__ import annotations

import hashlib
import threading
import time

from .security import make_signature, verify_signature


class AuthError(Exception):
    """인증 실패. code 는 응답에 내려주는 오류 코드."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def build_signing_string(timestamp: str, method: str, path_query: str, body: bytes) -> str:
    """서명 대상 문자열을 만든다. 가맹점 SDK 와 서버가 똑같이 만들어야 한다."""
    body_hash = hashlib.sha256(body).hexdigest()
    return f"{timestamp}\n{method.upper()}\n{path_query}\n{body_hash}"


def sign_request(signing_key: str, timestamp: str, method: str, path_query: str,
                 body: bytes = b"") -> str:
    """가맹점 쪽에서 서명을 만드는 도우미 (테스트와 예제 코드에서도 사용)."""
    return make_signature(signing_key, build_signing_string(timestamp, method, path_query, body))


class RequestAuthenticator:
    """서명·시각·재전송을 검사한다. 스레드 안전."""

    def __init__(self, tolerance_seconds: int = 300, clock=time.time) -> None:
        self.tolerance = tolerance_seconds
        self._clock = clock
        self._seen: dict[str, float] = {}   # 서명 → 만료 시각
        self._lock = threading.Lock()

    def verify(self, signing_key: str, timestamp: str, method: str, path_query: str,
               body: bytes, signature: str) -> None:
        """통과하면 아무것도 돌려주지 않고, 실패하면 AuthError 를 던진다."""
        # (1) 시각 형식과 허용 범위
        try:
            ts = int(timestamp)
        except (TypeError, ValueError):
            raise AuthError("BAD_TIMESTAMP", "X-Timestamp 형식이 올바르지 않습니다.") from None
        now = self._clock()
        if abs(now - ts) > self.tolerance:
            raise AuthError("STALE_REQUEST", "요청 시각이 허용 범위를 벗어났습니다.")

        # (2) 서명 검증 (상수 시간 비교)
        signing_string = build_signing_string(timestamp, method, path_query, body)
        if not signature or not verify_signature(signing_key, signing_string, signature):
            raise AuthError("BAD_SIGNATURE", "서명이 올바르지 않습니다.")

        # (3) 재전송 방어: 서명이 올바른 요청만 캐시에 기록한다.
        #     (잘못된 서명으로 캐시를 채우는 공격을 막기 위해 검증 뒤에 둔다)
        with self._lock:
            self._purge(now)
            if signature in self._seen:
                raise AuthError("REPLAYED_REQUEST", "이미 처리한 요청입니다.")
            # 시각 허용 범위의 2배 동안 기억하면 허용 범위 안에서는 반드시 걸러진다.
            self._seen[signature] = now + self.tolerance * 2

    def _purge(self, now: float) -> None:
        """만료된 서명을 지워 메모리가 무한히 늘지 않게 한다."""
        for sig in [s for s, exp in self._seen.items() if exp < now]:
            del self._seen[sig]
