"""데이터베이스 연결/초기화 모듈."""

from __future__ import annotations

import sqlite3
from pathlib import Path

# schema.sql 은 이 파일과 같은 폴더에 있다.
SCHEMA_PATH = Path(__file__).with_name("schema.sql")


def connect(db_path: str = ":memory:") -> sqlite3.Connection:
    """SQLite 연결을 만들고 스키마까지 적용해서 돌려준다.

    db_path 기본값 ":memory:" 는 메모리 DB 라서 테스트에 쓰기 좋다.
    파일에 저장하려면 "payhub.db" 같은 경로를 넘기면 된다.
    """
    conn = sqlite3.connect(db_path, check_same_thread=False)
    # 컬럼 이름으로 접근(row["amount"])할 수 있게 한다.
    conn.row_factory = sqlite3.Row
    # 최초 연결에 스키마를 적용한다. CREATE IF NOT EXISTS가 기존 테이블을 무조건 다시 만드는 것은 아니며 스키마 변경에는 별도 마이그레이션이 필요하다.
    conn.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
    return conn
