"""REST API 계층 (FastAPI).

가맹점이 호출하는 HTTP 진입점이다. 업무 규칙은 payment_service.py 에 있고,
이 파일은 "요청 검증 → 서비스 호출 → 오류를 HTTP 상태코드로 변환"만 한다.

실행:  uvicorn kgm_payhub.api:app --app-dir src --reload
문서:  http://127.0.0.1:8000/docs  (Swagger UI 자동 제공)
"""

from __future__ import annotations

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from .db import connect
from .payment_service import PaymentError, PaymentService

app = FastAPI(title="KGM PayHub", version="0.1.0",
              description="통합 결제 중개(PG) 시스템 - 학습/포트폴리오용")

# 데모용 파일 DB. 서버를 껐다 켜도 데이터가 남는다.
_conn = connect("payhub.db")
_service = PaymentService(_conn)


class PaymentRequest(BaseModel):
    """결제 접수 요청 본문. Field 제약을 어기면 FastAPI 가 422 로 자동 거절한다."""

    merchant_id: str
    merchant_order_no: str
    amount: int = Field(gt=0, description="원 단위 정수")
    method_code: str = Field(pattern="^(CARD|MOBILE|TRANSFER|VACCOUNT)$")
    idempotency_key: str = Field(min_length=8, description="중복 요청 방지 키")
    buyer_name: str | None = None
    phone: str | None = None


class CancelRequest(BaseModel):
    amount: int | None = Field(default=None, gt=0, description="생략하면 전체 취소")
    reason: str = "고객 요청"


# 업무 오류 코드 → HTTP 상태코드 매핑. 목록에 없으면 400 으로 처리한다.
_HTTP_STATUS = {
    "MERCHANT_NOT_FOUND": 404, "PAYMENT_NOT_FOUND": 404,
    "DUPLICATE_ORDER": 409, "INVALID_STATE": 409, "ALREADY_SETTLED": 409,
    "MERCHANT_SUSPENDED": 403,
}


def _raise(exc: PaymentError) -> None:
    """PaymentError 를 HTTPException 으로 바꿔 던진다."""
    raise HTTPException(_HTTP_STATUS.get(exc.code, 400),
                        detail={"code": exc.code, "message": exc.message})


@app.post("/payments", status_code=201)
def create_payment(req: PaymentRequest) -> dict:
    """결제를 접수한다 (상태: READY)."""
    try:
        pid = _service.create_payment(**req.model_dump())
    except PaymentError as exc:
        _raise(exc)
    return {"payment_id": pid}


@app.post("/payments/{payment_id}/approve")
def approve(payment_id: int) -> dict:
    """결제를 승인한다. 한도 초과 등이면 status 가 FAILED 로 내려간다."""
    try:
        return _service.approve(payment_id).__dict__
    except PaymentError as exc:
        _raise(exc)


@app.post("/payments/{payment_id}/cancel")
def cancel(payment_id: int, req: CancelRequest) -> dict:
    """결제를 전체 또는 부분 취소한다."""
    try:
        return _service.cancel(payment_id, req.amount, req.reason).__dict__
    except PaymentError as exc:
        _raise(exc)


@app.get("/health")
def health() -> dict:
    """로드밸런서/모니터링이 서버 생존을 확인하는 용도."""
    return {"status": "ok"}
