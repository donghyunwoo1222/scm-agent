"""지금 시각과 오늘 날짜. 앱의 모든 '지금'과 '오늘'은 여기에서만 정한다.

기존 SCM AX의 app/clock.py에서 seoul_today를 가져와, 시험에서 now만 바꾸면 되게 나눴다.
"""

from datetime import UTC, date, datetime, timedelta, timezone  # 날짜와 시각

SEOUL = timezone(timedelta(hours=9))  # 한국 시간은 세계 표준시보다 늘 9시간 빠르다


def now() -> datetime:
    """지금 시각(세계 표준시). 시험에서는 이 함수를 바꿔 끼운다."""
    return datetime.now(UTC)


def seoul_today() -> date:
    """한국 시간으로 오늘. 예) 서버 시각 1월 1일 15시 10분이면 한국은 1월 2일 0시 10분이다."""
    return now().astimezone(SEOUL).date()
