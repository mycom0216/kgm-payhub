"""REST API 계층 (FastAPI).

가맹점이 호출하는 HTTP 진입점이다. 업무 규칙은 payment_service.py 에 있고,
이 파일은 "인증 → 요청 검증 → 서비스 호출 → 웹훅 예약 → 오류를 HTTP 로 변환"만 한다.

create_app() 으로 앱을 만든다. (테스트는 메모리 DB·가짜 발송기를 넣어 격리한다.)
실행용 앱 인스턴스는 main.py 에 있다.

인증
  - 일반 API : X-Merchant-Id / X-Timestamp / X-Signature  (auth.py 참고)
  - 관리 API : X-Admin-Token 헤더가 환경변수 KGM_ADMIN_TOKEN 과 같아야 한다.
               환경변수가 없으면 관리 API 는 꺼진다.
"""

from __future__ import annotations

import hmac
import secrets
import sqlite3
import threading

from fastapi import BackgroundTasks, Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from .auth import AuthError, RequestAuthenticator
from .db import connect
from .gateway import Gateway
from .payment_service import PaymentError, PaymentService
from .security import sha256_hex
from .webhook import Sender, WebhookDispatcher, WebhookUrlError, default_sender, validate_webhook_url

# 업무 오류 코드 → HTTP 상태코드. 목록에 없으면 400.
_HTTP_STATUS = {
    "MERCHANT_NOT_FOUND": 404, "PAYMENT_NOT_FOUND": 404,
    "DUPLICATE_ORDER": 409, "INVALID_STATE": 409, "ALREADY_SETTLED": 409,
    "MERCHANT_SUSPENDED": 403, "GATEWAY_CANCEL_FAILED": 502,
}


class PaymentRequest(BaseModel):
    """결제 접수 본문. 가맹점 ID 는 본문이 아니라 '인증된 헤더'에서 가져온다."""

    merchant_order_no: str = Field(min_length=1, max_length=64)
    amount: int = Field(gt=0, description="원 단위 정수")
    method_code: str = Field(pattern="^(CARD|MOBILE|TRANSFER|VACCOUNT)$")
    idempotency_key: str = Field(min_length=8, max_length=100, description="중복 요청 방지 키")
    buyer_name: str | None = Field(default=None, max_length=50)
    phone: str | None = Field(default=None, max_length=20)


class CancelRequest(BaseModel):
    amount: int | None = Field(default=None, gt=0, description="생략하면 전체 취소")
    reason: str = Field(default="고객 요청", max_length=100)


class SettleRequest(BaseModel):
    period_start: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    period_end: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")


class MerchantCreate(BaseModel):
    merchant_id: str = Field(pattern=r"^[A-Za-z0-9_-]{3,32}$")
    name: str = Field(min_length=1, max_length=100)
    biz_no: str = Field(pattern=r"^\d{3}-\d{2}-\d{5}$")
    webhook_url: str | None = None


def create_app(db_path: str = "payhub.db", gateway: Gateway | None = None,
               webhook_sender: Sender = default_sender, webhook_sleep=None,
               admin_token: str | None = None, tolerance_seconds: int = 300,
               clock=None) -> FastAPI:
    """앱을 조립한다. 모든 의존성(DB, 게이트웨이, 발송기)을 인자로 바꿀 수 있다."""
    import time as _time

    clock = clock or _time.time
    conn = connect(db_path)
    lock = threading.RLock()   # sqlite 연결 하나를 여러 스레드가 쓰므로 직렬화한다.
    service = PaymentService(conn, gateway)
    dispatcher = WebhookDispatcher(conn, lock, sender=webhook_sender,
                                   sleep=webhook_sleep or _time.sleep, clock=clock)
    authenticator = RequestAuthenticator(tolerance_seconds, clock=clock)

    app = FastAPI(title="KGM PayHub", version="0.2.0",
                  description="통합 결제 중개(PG) 시스템")

    # ---- 오류 변환 ----------------------------------------------------
    @app.exception_handler(PaymentError)
    async def _payment_error(_: Request, exc: PaymentError):
        return JSONResponse(status_code=_HTTP_STATUS.get(exc.code, 400),
                            content={"code": exc.code, "message": exc.message})

    @app.exception_handler(AuthError)
    async def _auth_error(_: Request, exc: AuthError):
        # 인증 실패 사유는 코드로만 알리고, 헤더로 재인증을 요구한다.
        return JSONResponse(status_code=401, content={"code": exc.code, "message": exc.message})

    # ---- 인증 의존성 --------------------------------------------------
    async def authenticate(request: Request,
                           x_merchant_id: str = Header(default=""),
                           x_timestamp: str = Header(default=""),
                           x_signature: str = Header(default="")) -> str:
        """서명을 검증하고 인증된 merchant_id 를 돌려준다."""
        body = await request.body()
        path_query = request.url.path + (f"?{request.url.query}" if request.url.query else "")
        with lock:
            merchant = service.get_merchant_auth(x_merchant_id)
        # 가맹점이 없는 경우도 '서명 불일치'와 같은 응답으로 숨긴다. (ID 존재 여부 노출 방지)
        if merchant is None:
            raise AuthError("BAD_SIGNATURE", "서명이 올바르지 않습니다.")
        authenticator.verify(merchant["secret_hash"], x_timestamp, request.method,
                             path_query, body, x_signature)
        if merchant["status"] != "ACTIVE":
            raise PaymentError("MERCHANT_SUSPENDED", "정지된 가맹점입니다.")
        return merchant["merchant_id"]

    def require_admin(x_admin_token: str = Header(default="")) -> None:
        if not admin_token:
            raise HTTPException(503, detail={"code": "ADMIN_DISABLED",
                                             "message": "관리 API 가 비활성화되어 있습니다."})
        if not hmac.compare_digest(x_admin_token.encode(), admin_token.encode()):
            raise HTTPException(401, detail={"code": "BAD_ADMIN_TOKEN", "message": "관리 토큰 오류"})

    def _notify(background: BackgroundTasks, payment_id: int, status: str) -> None:
        """상태에 맞는 웹훅 이벤트를 응답 뒤에 발송하도록 예약한다."""
        event = {"APPROVED": "payment.approved", "FAILED": "payment.failed",
                 "CANCELED": "payment.canceled",
                 "PARTIAL_CANCELED": "payment.partial_canceled"}.get(status)
        if event:
            background.add_task(dispatcher.dispatch, payment_id, event)

    # ---- 관리 API -----------------------------------------------------
    @app.post("/admin/merchants", status_code=201, dependencies=[Depends(require_admin)])
    def create_merchant(req: MerchantCreate) -> dict:
        """가맹점을 등록하고 비밀키를 '한 번만' 알려준다. 서버에는 해시만 남는다."""
        if req.webhook_url:
            try:
                validate_webhook_url(req.webhook_url)
            except WebhookUrlError as exc:
                raise HTTPException(400, detail={"code": "BAD_WEBHOOK_URL", "message": str(exc)})
        secret = secrets.token_urlsafe(32)
        try:
            with lock:
                service.register_merchant(req.merchant_id, req.name, req.biz_no,
                                          sha256_hex(secret), req.webhook_url)
        except sqlite3.IntegrityError:
            raise HTTPException(409, detail={"code": "DUPLICATE_MERCHANT",
                                             "message": "이미 등록된 가맹점 ID 또는 사업자번호입니다."})
        return {"merchant_id": req.merchant_id, "secret": secret,
                "notice": "secret 은 다시 조회할 수 없습니다. 안전한 곳에 보관하세요."}

    # ---- 결제 API -----------------------------------------------------
    @app.post("/payments", status_code=201)
    def create_payment(req: PaymentRequest, merchant_id: str = Depends(authenticate)) -> dict:
        """결제를 접수한다 (상태: READY)."""
        with lock:
            pid = service.create_payment(merchant_id=merchant_id, **req.model_dump())
        return {"payment_id": pid}

    @app.post("/payments/{payment_id}/approve")
    def approve(payment_id: int, background: BackgroundTasks,
                merchant_id: str = Depends(authenticate)) -> dict:
        """결제를 승인한다. 한도 초과·기관 거절이면 status 가 FAILED 로 내려간다."""
        with lock:
            service.assert_owner(merchant_id, payment_id)   # 남의 결제는 승인 불가
            result = service.approve(payment_id)
        _notify(background, payment_id, result.status)
        return result.__dict__

    @app.post("/payments/{payment_id}/cancel")
    def cancel(payment_id: int, background: BackgroundTasks,
               req: CancelRequest | None = None,
               merchant_id: str = Depends(authenticate)) -> dict:
        """결제를 전체 또는 부분 취소한다. 본문을 생략하면 남은 금액 전체를 취소한다."""
        req = req or CancelRequest()
        with lock:
            service.assert_owner(merchant_id, payment_id)
            result = service.cancel(payment_id, req.amount, req.reason)
        _notify(background, payment_id, result.status)
        return result.__dict__

    # ---- 조회 API -----------------------------------------------------
    @app.get("/payments")
    def list_payments(status: str | None = Query(default=None, pattern="^[A-Z_]{1,20}$"),
                      date_from: str | None = Query(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$"),
                      date_to: str | None = Query(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$"),
                      limit: int = Query(default=50, ge=1, le=200),
                      offset: int = Query(default=0, ge=0),
                      merchant_id: str = Depends(authenticate)) -> dict:
        """내 거래 목록 (기간·상태 필터, 최신순, 페이지)."""
        with lock:
            return service.list_payments(merchant_id, status, date_from, date_to, limit, offset)

    @app.get("/payments/{payment_id}")
    def get_payment(payment_id: int, merchant_id: str = Depends(authenticate)) -> dict:
        """거래 1건 상세."""
        with lock:
            return service.get_payment_detail(merchant_id, payment_id)

    @app.get("/payments/{payment_id}/events")
    def get_events(payment_id: int, merchant_id: str = Depends(authenticate)) -> list[dict]:
        """상태 변경 이력."""
        with lock:
            return service.list_events(merchant_id, payment_id)

    # ---- 정산 API -----------------------------------------------------
    @app.post("/settlements", status_code=201)
    def settle(req: SettleRequest, merchant_id: str = Depends(authenticate)) -> dict:
        """기간 정산을 만든다. 같은 기간은 한 번만 가능하다."""
        with lock:
            return service.settle(merchant_id, req.period_start, req.period_end)

    @app.get("/health")
    def health() -> dict:
        """로드밸런서/모니터링이 서버 생존을 확인하는 용도."""
        return {"status": "ok"}

    # 테스트에서 내부 객체에 접근할 수 있도록 노출한다.
    app.state.conn, app.state.service, app.state.dispatcher = conn, service, dispatcher
    return app
