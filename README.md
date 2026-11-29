# KGM PayHub

KG모빌리언스 결제시스템(휴대폰·카드·계좌이체·가상계좌)의 핵심 흐름을 학습·포트폴리오 목적으로 구현한
**통합 결제 중개(PG) 플랫폼**입니다. 결제 **접수 → 승인 → 취소 → 정산**을 처리합니다.

> 이 프로젝트는 공개 정보를 바탕으로 만든 학습용 구현이며, 실제 KG모빌리언스 시스템과 무관합니다.
> 실제 통신사·카드사 승인은 호출하지 않고 모의 처리합니다.

## 핵심 기능

| 기능 | 설명 |
|------|------|
| 멱등성 | 같은 `idempotency_key` 요청은 기존 결제를 반환해 중복 결제를 막음 |
| 상태 전이 통제 | `READY → REQUESTED → APPROVED → (PARTIAL_)CANCELED`, 허용 표에 없는 이동은 거부 |
| 휴대폰 결제 한도 | 1회 50만원, 월 100만원 초과 시 승인 거절 |
| 전체·부분 취소 | 취소 가능 금액 초과 불가, 환불 이력 기록 |
| 수단별 정산 | 수수료율을 수단별로 적용, 같은 기간 이중 정산 방지 |
| 요청 서명 | HMAC-SHA256 서명 생성·검증 (상수 시간 비교) |

## 구조

```
src/kgm_payhub/
  schema.sql          9개 테이블 정의 (주석 포함)
  db.py               SQLite 연결·스키마 적용
  payment_service.py  결제 업무 로직 (핵심)
  security.py         HMAC 서명, 해시
  api.py              FastAPI REST 계층
tests/                단위 테스트 13건
tools/                ERD·순서도·문서(PPTX/PDF) 생성 스크립트
docs/pptx, docs/pdf   기획서 등 문서 8종
docs/images           ERD, 순서도, 구성도
```

## 실행

```powershell
pip install fastapi uvicorn httpx
python -m unittest discover -s tests -v          # 테스트 13건
uvicorn kgm_payhub.api:app --app-dir src          # http://127.0.0.1:8000/docs
```

## 문서 (docs/pptx · docs/pdf)

1. 기획서 초안  2. 요구사항분석서(개요·목차 포함)  3. 요구사항명세서  4. 데이터정의서(ERD 포함)
5. 개발일정표  6. 포트폴리오  7. 순서도·채용공고분석  8. 발표자료

문서와 이미지는 코드로 다시 만들 수 있습니다.

```powershell
pip install python-pptx matplotlib pillow pywin32
python tools/make_diagrams.py      # ERD·순서도 이미지
python tools/make_docs.py          # PPTX 8종
python tools/convert_pdf.py        # PDF 변환 (Windows + PowerPoint 필요)
```

## 구현 현황 (2026-11-29)

- 완료: 스키마, 결제 서비스, 보안 유틸, 단위 테스트, 기본 REST API
- 예정: API 서명 검증 연동, 웹훅 발송·재시도, 거래 조회, MySQL 전환 검증

## 채용공고 분석에 대한 안내

6개 채용 사이트(사람인·잡코리아·고용24·잡플래닛·점핏·인크루트)를 웹 검색으로 확인한 결과이며
전수조사가 아닙니다. 한계와 출처는 `docs/pdf/07_순서도_채용공고분석.pdf` 에 명시했습니다.
