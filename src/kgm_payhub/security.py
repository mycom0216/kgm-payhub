"""보안 유틸리티 모듈.

결제 시스템에서 가장 중요한 두 가지를 담당한다.
  1) 요청 위변조 방지  : HMAC-SHA256 서명 생성/검증
  2) 개인정보 최소 보관: 휴대폰 번호를 해시로 변환
"""

from __future__ import annotations

import hashlib
import hmac


def sha256_hex(value: str) -> str:
    """문자열을 SHA-256 해시(16진수 문자열)로 바꾼다.

    가맹점 비밀키와 휴대폰 번호처럼 "원문을 DB에 남기면 안 되는 값"에 사용한다.
    """
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def hash_phone(phone: str, pepper: str = "kgm-payhub") -> str:
    """휴대폰 번호를 해시로 변환한다.

    - 하이픈 같은 숫자 외 문자는 제거해서 "010-1234-5678"과 "01012345678"이
      같은 사용자로 취급되게 한다.
    - pepper(고정 문자열)를 섞어 단순 사전 대입 공격을 어렵게 한다.
      (실서비스에서는 pepper 를 환경변수/비밀관리 서비스에서 읽어야 한다.)
    """
    digits = "".join(ch for ch in phone if ch.isdigit())
    return sha256_hex(f"{pepper}:{digits}")


def make_signature(secret: str, payload: str) -> str:
    """HMAC-SHA256 서명을 만든다.

    가맹점과 PG 가 같은 비밀키(secret)를 알고 있으므로, 같은 payload 에서
    같은 서명이 나온다. payload 가 한 글자라도 바뀌면 서명이 달라져 위변조를
    알아챌 수 있다.
    """
    digest = hmac.new(secret.encode("utf-8"), payload.encode("utf-8"), hashlib.sha256)
    return digest.hexdigest()


def verify_signature(secret: str, payload: str, signature: str) -> bool:
    """서명이 올바른지 검사한다.

    == 로 비교하면 "몇 글자까지 맞았는지"가 응답 시간 차이로 새어 나갈 수 있다
    (타이밍 공격). hmac.compare_digest 는 항상 같은 시간에 비교해 이를 막는다.
    """
    expected = make_signature(secret, payload)
    return hmac.compare_digest(expected, signature)
