"""서버 실행 진입점.

    uvicorn kgm_payhub.main:app --app-dir src

환경변수
    KGM_DB           SQLite 파일 경로 (기본 payhub.db)
    KGM_ADMIN_TOKEN  관리 API(가맹점 등록) 토큰. 없으면 관리 API 는 꺼진다.
"""

import os

from .api import create_app

app = create_app(db_path=os.environ.get("KGM_DB", "payhub.db"),
                 admin_token=os.environ.get("KGM_ADMIN_TOKEN"))
