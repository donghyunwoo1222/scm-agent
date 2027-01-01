"""카카오에 묻는 일. 인가 코드 방식이고 회원번호만 받는다.

카카오 문서(https://developers.kakao.com/docs/ko/kakaologin/rest-api)를 2026-12-29에 확인했다.
연결 끊기(문서 이름은 "연결 해제")와 오류 번호는 2027-01-02에 확인했다.
이름이나 사진이 함께 오는 '사용자 정보' 대신 회원번호만 오는 '토큰 정보' 주소를 쓴다.
"""

import logging  # 서버 기록을 남기는 도구
from urllib.parse import urlencode  # 주소 뒤에 값을 붙이는 도구

import httpx2  # 다른 서버에 요청을 보내는 도구

from app.config import settings  # 환경 변수에서 읽은 설정

logger = logging.getLogger(__name__)  # 이 파일의 기록 이름

AUTHORIZE_URL = "https://kauth.kakao.com/oauth/authorize"  # 사용자가 로그인하는 화면
TOKEN_URL = "https://kauth.kakao.com/oauth/token"  # 인가 코드를 토큰으로 바꾸는 곳
TOKEN_INFO_URL = "https://kapi.kakao.com/v1/user/access_token_info"  # 토큰 주인의 회원번호
UNLINK_URL = "https://kapi.kakao.com/v1/user/unlink"  # 회원번호로 연결을 끊는 곳
NOT_LINKED = -101  # 카카오 오류 번호: 우리 앱과 연결되지 않은 사용자


class KakaoError(Exception):
    """카카오에 부탁한 일이 되지 않았다."""


def is_ready() -> bool:
    """카카오 개발자 앱의 값 세 개가 모두 있는지."""
    return all(
        (settings.kakao_rest_api_key, settings.kakao_client_secret, settings.kakao_redirect_uri)
    )


def login_url(state: str) -> str:
    """사용자를 보낼 카카오 로그인 화면 주소."""
    query = {
        "client_id": settings.kakao_rest_api_key,  # 어느 앱인지
        "redirect_uri": settings.kakao_redirect_uri,  # 끝나면 돌아올 곳
        "response_type": "code",  # 인가 코드 방식
        "state": state,  # 돌아왔을 때 같은 브라우저인지 확인할 값
    }
    return f"{AUTHORIZE_URL}?{urlencode(query)}"


def fetch_member_id(code: str) -> int:
    """인가 코드로 회원번호를 받는다. 시험에서는 이 함수를 바꿔 끼운다."""
    try:
        with httpx2.Client(timeout=5) as client:  # 카카오가 답이 없으면 5초 뒤 포기한다
            token = client.post(
                TOKEN_URL,
                data={
                    "grant_type": "authorization_code",  # 인가 코드를 바꾸겠다는 뜻
                    "client_id": settings.kakao_rest_api_key,
                    "client_secret": settings.kakao_client_secret,
                    "redirect_uri": settings.kakao_redirect_uri,
                    "code": code,
                },
            ).raise_for_status()
            info = client.get(
                TOKEN_INFO_URL,
                headers={"Authorization": f"Bearer {token.json()['access_token']}"},
            ).raise_for_status()
            return int(info.json()["id"])  # 토큰은 저장하지 않고 여기서 버린다
    except (httpx2.HTTPError, KeyError, TypeError, ValueError) as error:
        # 오류 글에는 코드나 토큰이 섞일 수 있어 종류와 상태 번호만 남긴다
        status = error.response.status_code if isinstance(error, httpx2.HTTPStatusError) else "-"
        logger.warning("카카오 로그인 실패: %s, 상태 %s", type(error).__name__, status)
        raise KakaoError from None


def unlink(member_id: int) -> None:
    """회원번호로 우리 앱과의 연결을 끊는다. 이미 끊겼으면 성공이고, 못 끊었으면 KakaoError."""
    if not settings.kakao_admin_key:  # 키가 없으면 카카오에 묻지 않는다
        logger.warning("카카오 연결 끊기 실패: KAKAO_ADMIN_KEY가 비어 있다")
        raise KakaoError
    try:
        with httpx2.Client(timeout=5) as client:  # 카카오가 답이 없으면 5초 뒤 포기한다
            answer = client.post(
                UNLINK_URL,
                headers={"Authorization": f"KakaoAK {settings.kakao_admin_key}"},
                data={"target_id_type": "user_id", "target_id": member_id},
            )
        if answer.status_code == 200:  # 방금 끊었다
            return
        code = answer.json().get("code")  # 카카오는 잠깐의 장애도 400으로 답해 오류 번호로 가른다
    except (httpx2.HTTPError, AttributeError, ValueError) as error:
        # 오류 글에는 키가 섞일 수 있어 종류만 남긴다
        logger.warning("카카오 연결 끊기 실패: %s", type(error).__name__)
        raise KakaoError from None
    if code != NOT_LINKED:  # 이미 끊긴 사람이면 할 일이 끝난 것이다
        # 누구인지는 남기지 않는다
        logger.warning("카카오 연결 끊기 실패: 상태 %s, 오류 번호 %s", answer.status_code, code)
        raise KakaoError
