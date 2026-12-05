"""외부 승인 게이트웨이 인터페이스.

PayHub 는 카드사·통신사 같은 외부 기관과 직접 통신하는 코드를 이 인터페이스 뒤로 숨긴다.
  - PaymentService 는 "Gateway" 규칙(authorize / cancel)만 알고, 누구와 통신하는지 모른다.
  - 실제 연동 구현체(예: KG모빌리언스 가맹점 계약 후 받는 전문·키를 쓰는 HTTP 클라이언트)는
    Gateway 를 상속해 authorize/cancel 만 구현하면 서비스 코드를 고치지 않고 교체할 수 있다.
  - 이 저장소에는 계약 없이 쓸 수 있는 MockGateway 만 들어 있다.

오류 처리 규칙
  - 기관이 "거절"하면 GatewayResult(approved=False, fail_code=...) 를 돌려준다. (정상적인 업무 결과)
  - 통신 장애·타임아웃처럼 결과를 알 수 없으면 GatewayError 를 던진다. (서비스가 FAILED 로 처리)
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Callable, Protocol


class GatewayError(Exception):
    """기관과의 통신 실패(타임아웃, 5xx 등). 승인 여부를 확정할 수 없는 상태."""


@dataclass(frozen=True)
class GatewayRequest:
    """승인 요청에 필요한 정보. 개인정보 원문(휴대폰 번호)은 담지 않는다."""

    payment_id: int
    method_code: str
    amount: int
    phone_hash: str | None = None


@dataclass(frozen=True)
class GatewayResult:
    """승인 결과. approved 가 True 면 tid 가 반드시 있다."""

    approved: bool
    tid: str | None = None
    fail_code: str | None = None


class Gateway(Protocol):
    """외부 승인 게이트웨이가 지켜야 하는 규칙."""

    def authorize(self, request: GatewayRequest) -> GatewayResult:
        """결제 승인을 요청한다."""

    def cancel(self, tid: str, amount: int) -> None:
        """승인된 거래를 취소한다. 실패하면 GatewayError 를 던진다."""


# 테스트에서 실제 결제사 대신 이 구현을 주입한다. 승인 결과를 바꿔도 결제 서비스의 상태 전이는 같은 코드로 검증할 수 있다.
class MockGateway:
    """테스트·데모용 게이트웨이. 항상 승인하고, 필요하면 규칙으로 거절/장애를 흉내 낸다.

    decide: 요청을 받아 거절 사유 코드를 돌려주는 함수. None 이면 승인한다.
            예) MockGateway(decide=lambda r: "CARD_DECLINED" if r.amount == 13 else None)
    """

    def __init__(self, decide: Callable[[GatewayRequest], str | None] | None = None,
                 fail_cancel: bool = False) -> None:
        self._decide = decide
        self._fail_cancel = fail_cancel
        self.canceled: list[tuple[str, int]] = []  # 테스트에서 취소 호출을 확인하는 용도

    def authorize(self, request: GatewayRequest) -> GatewayResult:
        reason = self._decide(request) if self._decide else None
        if reason:
            return GatewayResult(approved=False, fail_code=reason)
        # 거래번호는 추측하기 어렵게 UUID 로 만든다.
        return GatewayResult(approved=True, tid=f"KGM{uuid.uuid4().hex[:16].upper()}")

    def cancel(self, tid: str, amount: int) -> None:
        if self._fail_cancel:
            raise GatewayError("모의 취소 장애")
        self.canceled.append((tid, amount))
