# KGM PayHub

KG모빌리언스 결제시스템(휴대폰·카드·계좌이체·가상계좌)의 핵심 흐름을 구현한
**통합 결제 중개(PG) 플랫폼**입니다. 결제 **접수 → 승인 → 취소 → 정산**과 가맹점 인증, 웹훅 통지,
거래 조회까지 처리합니다.

> **승인 기관 연동에 대해**: 카드사·통신사 승인 호출은 `Gateway` 인터페이스(`gateway.py`) 뒤에 분리되어 있고,
> 이 저장소에는 모의 구현(`MockGateway`)만 들어 있습니다. 실제 KG모빌리언스 승인망에 연결하려면
> 가맹점 계약으로 받는 연동 규격서·가맹점 ID·키가 필요합니다. 계약 후 `Gateway` 구현체를 추가하면
> 서비스·API 코드는 고치지 않고 교체할 수 있습니다.

## 핵심 기능

| 기능 | 설명 |
|------|------|
| 요청 서명 인증 | 모든 API 에 HMAC-SHA256 서명, ±300초 시각 제한, 재전송 차단 |
| 멱등성 | 같은 `idempotency_key` 요청은 기존 결제를 반환해 중복 결제를 막음 |
| 상태 전이 통제 | `READY → REQUESTED → APPROVED → (PARTIAL_)CANCELED`, 허용 표에 없는 이동은 거부 |
| 휴대폰 결제 한도 | 1회 50만원, 월 100만원 초과 시 승인 거절 |
| 전체·부분 취소 | 기관 취소 성공 후에만 DB 반영, 취소 가능 금액 초과 불가 |
| 웹훅 통지 | 승인·실패·취소를 서명해 전송, 5회 지수 백오프 재시도, 내부망 주소 차단(SSRF) |
| 거래 조회 | 본인 거래만 목록(기간·상태·페이지)·상세·이력 조회 |
| 수단별 정산 | 수수료율을 수단별로 적용, 같은 기간 이중 정산 방지 |

## API

| 메서드 | 경로 | 설명 |
|--------|------|------|
| POST | `/admin/merchants` | 가맹점 등록, 비밀키 1회 발급 (`X-Admin-Token`) |
| POST | `/payments` | 결제 접수 |
| POST | `/payments/{id}/approve` | 승인 |
| POST | `/payments/{id}/cancel` | 취소 (본문 생략 = 전체) |
| GET | `/payments` | 목록 (`status`, `date_from`, `date_to`, `limit`, `offset`) |
| GET | `/payments/{id}` , `/payments/{id}/events` | 상세, 상태 이력 |
| POST | `/settlements` | 기간 정산 |
| GET | `/health` | 생존 확인 |

가맹점 API 는 `X-Merchant-Id`, `X-Timestamp`, `X-Signature` 헤더가 필요합니다.
서명 대상은 `{timestamp}\n{METHOD}\n{경로?쿼리}\n{본문 SHA-256}` 이고 키는 `SHA-256(secret)` 입니다
(`auth.py`의 `sign_request` 참고). 서버에는 secret 원문이 저장되지 않습니다.

## 구조

```
src/kgm_payhub/
  schema.sql          9개 테이블 정의 (주석 포함)
  db.py               SQLite 연결·스키마 적용
  payment_service.py  결제 업무 로직 (핵심)
  gateway.py          승인 기관 인터페이스 + 모의 구현
  auth.py             요청 서명·시각·재전송 검증
  webhook.py          웹훅 발송·재시도·SSRF 방어
  security.py         HMAC 서명, 해시
  api.py              FastAPI REST 계층 (create_app)
  main.py             서버 진입점
tests/                자동 테스트 39건
tools/                ERD·순서도·문서(PPTX/PDF) 생성 스크립트
docs/pptx, docs/pdf   기획서 등 문서 8종
docs/images           ERD, 순서도, 구성도
```

## 실행

```powershell
pip install fastapi uvicorn httpx
python -m unittest discover -s tests -v                  # 테스트 39건
$env:KGM_ADMIN_TOKEN = "충분히-긴-임의-문자열"             # 관리 API 사용 시 (없으면 관리 API 꺼짐)
uvicorn kgm_payhub.main:app --app-dir src                 # http://127.0.0.1:8000/docs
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

## 구현 현황 (2026-11-30)

- 완료: 스키마, 결제 서비스, 서명 인증, 웹훅, 거래 조회, 정산, 가맹점 등록, 자동 테스트 39건
- 예정: MySQL 전환 검증, 성능 측정, 실제 승인 기관 연동(가맹점 계약 필요), 망취소·대사 절차

## 운영 전 알아둘 한계

- 재전송 방어 캐시가 프로세스 메모리에 있어 서버를 여러 대 두면 Redis 같은 공유 저장소가 필요합니다.
- 승인 응답이 유실된 경우를 정리하는 망취소·대사(정산 대조) 절차는 아직 없습니다.
- DB 는 SQLite 이며 연결 하나를 락으로 직렬화합니다. 트래픽이 늘면 MySQL 과 커넥션 풀로 옮겨야 합니다.

## 채용공고 분석에 대한 안내

6개 채용 사이트(사람인·잡코리아·고용24·잡플래닛·점핏·인크루트)를 웹 검색으로 확인한 결과이며
전수조사가 아닙니다. 한계와 출처는 `docs/pdf/07_순서도_채용공고분석.pdf` 에 명시했습니다.
