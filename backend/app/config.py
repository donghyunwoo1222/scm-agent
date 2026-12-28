"""환경 변수에서 설정을 읽는다."""

from typing import Literal  # 정해 둔 값만 받게 하는 타입

from pydantic_settings import BaseSettings  # 환경 변수를 읽는 도구


class Settings(BaseSettings):
    """앱 설정 한 벌. 이름이 같은 환경 변수(대문자)에서 값을 읽는다."""

    # 안 적으면 배포로 본다. 개발용 기능이 실수로 배포에서 켜지지 않게 하려는 것이다
    app_env: Literal["development", "production"] = "production"
    # DB 주소. 기본값이 없어서 빠뜨리면 서버가 시작하지 않는다
    database_url: str
    # 사용자가 브라우저에서 여는 우리 앱 주소. 다른 사이트에서 보낸 요청을 가려낼 때 쓴다
    app_origin: str = "http://localhost:3010"
    # 휴대폰 알림 시험 기능. 켠다고 적지 않으면 꺼져 있다
    push_test_enabled: bool = False
    # 알림을 우리가 보냈다고 증명하는 비밀 키(VAPID). 저장소에 넣지 않는다
    vapid_private_key: str = ""
    # 푸시 서버가 문제를 알릴 연락처. mailto: 또는 https:// 로 시작한다
    vapid_subject: str = ""


settings = Settings()  # 앱 어디서나 이 한 벌을 가져다 쓴다
