"""
services/error_log.py : 예상하지 못한 오류를 파일에 기록하는 도구
------------------------------------------------------------------
앱 화면에는 쉬운 안내만 보여 주고, 자세한 오류 내용(traceback)은 logs/app_errors.txt 에 남겨서
나중에 원인을 찾을 수 있게 합니다. 여러 탭에서 함께 쓰려고 별도 파일로 분리했습니다.
"""

from datetime import datetime
from pathlib import Path

ERROR_LOG = Path(__file__).resolve().parent.parent / "logs" / "app_errors.txt"


def log_error(text: str):
    """오류 내용을 시간과 함께 logs/app_errors.txt 끝에 덧붙여 기록"""
    ERROR_LOG.parent.mkdir(exist_ok=True)
    with ERROR_LOG.open("a", encoding="utf-8") as f:
        f.write(f"\n===== {datetime.now():%Y-%m-%d %H:%M:%S} =====\n{text}\n")
