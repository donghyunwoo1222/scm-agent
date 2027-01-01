"""환경 변수에서 설정을 읽는다."""

import re  # 글자 모양을 확인하는 도구
from datetime import date  # 날짜
from typing import Literal, Self  # 정해 둔 값만 받게 하는 타입, 자기 자신 타입

from pydantic import model_validator  # 값들을 함께 확인하는 도구
from pydantic_settings import BaseSettings, SettingsConfigDict  # 환경 변수를 읽는 도구


class Settings(BaseSettings):
    """앱 설정 한 벌. 이름이 같은 환경 변수(대문자)에서 값을 읽는다."""

    model_config = SettingsConfigDict(
        hide_input_in_errors=True,  # 멈출 때 비밀번호나 카카오 키가 오류 글에 찍히지 않게 한다
        env_ignore_empty=True,  # "이름="처럼 비워 둔 값은 안 적은 것으로 본다
    )

    # 안 적으면 배포로 본다. 개발용 기능이 실수로 배포에서 켜지지 않게 하려는 것이다
    app_env: Literal["development", "production"] = "production"
    # DB 주소. 기본값이 없어서 빠뜨리면 서버가 시작하지 않는다
    database_url: str
    # 화면 주소. 바꾸는 요청이 우리 화면에서 왔는지 이 값과 비교한다
    app_origin: str = "http://localhost:3010"
    # 카카오 없이 들어가는 시험용 로그인. 개발할 때만 켤 수 있다
    dev_login_enabled: bool = False
    support_url: str = ""  # 문의하기 주소. 비어 있으면 화면에서 숨긴다
    # 처리방침과 이용약관에 넣을 값 여덟 개. 공개 저장소에 적지 않고, 하나라도 비면 두 문서를 숨긴다
    legal_service_name: str = ""  # 서비스 이름
    legal_operator: str = ""  # 운영자 이름
    legal_support_contact: str = ""  # 운영자에게 문의할 연락처
    legal_privacy_officer: str = ""  # 개인정보 보호책임자
    legal_privacy_contact: str = ""  # 개인정보 문의를 받을 연락처
    legal_aws_entity: str = ""  # 서버를 맡긴 AWS 계약 법인
    legal_aws_contact: str = ""  # 그 법인의 연락처
    legal_effective_on: date | None = None  # 시행일(예: 2027-01-31). 날짜가 아니면 서버가 멈춘다
    # 카카오 개발자 앱에서 받는 값 세 개. 하나라도 비면 "준비 중"으로 답한다
    kakao_rest_api_key: str = ""  # 앱을 알아보는 키
    kakao_client_secret: str = ""  # 우리 서버만 아는 비밀 값
    kakao_redirect_uri: str = ""  # 로그인이 끝나면 돌아올 주소
    # 탈퇴한 사람의 연결을 서버가 끊을 때 쓰는 비밀 키. 비면 끊지 못한 사람을 남겨 두고 기다린다
    kakao_admin_key: str = ""
    # 휴대폰 알림 시험 기능. 켠다고 적지 않으면 꺼져 있다
    push_test_enabled: bool = False
    # 알림을 우리가 보냈다고 증명하는 비밀 키(VAPID). 저장소에 넣지 않는다
    vapid_private_key: str = ""
    # 푸시 서버가 문제를 알릴 연락처. mailto: 또는 https:// 로 시작한다
    vapid_subject: str = ""

    @property
    def is_dev(self) -> bool:
        """개발 환경인지."""
        return self.app_env == "development"

    @property
    def allowed_origins(self) -> set[str]:
        """바꾸는 요청을 보내도 되는 화면 주소들."""
        # 내 컴퓨터에서는 localhost와 127.0.0.1을 섞어 쓰므로 둘 다 받는다
        return {self.app_origin} | ({"http://127.0.0.1:3010"} if self.is_dev else set())

    @model_validator(mode="after")
    def check_production(self) -> Self:
        """배포에서 위험한 설정이면 서버를 시작하지 않는다."""
        # https 주소면 휴대폰 시험처럼 인터넷에 연 것이라 개발 환경이어도 막는다
        if self.dev_login_enabled and self.app_origin.startswith("https://"):
            raise ValueError("인터넷에 여는 주소(https)에서는 DEV_LOGIN_ENABLED를 false로 적어 주세요")
        if self.is_dev:  # 나머지는 개발할 때 확인하지 않는다
            return self
        if self.dev_login_enabled:  # 누구나 들어올 수 있게 된다
            raise ValueError("배포에서는 시험용 로그인(DEV_LOGIN_ENABLED)을 켤 수 없어요")
        # 끝에 /가 붙으면 브라우저가 보내는 값과 달라 모든 저장이 막히므로 모양까지 본다
        if not re.fullmatch(r"https://[^/\s]+", self.app_origin):
            raise ValueError("배포에서는 APP_ORIGIN을 https://주소 모양으로 적어야 해요(끝에 / 없이)")
        return self


settings = Settings()  # 앱 어디서나 이 한 벌을 가져다 쓴다
