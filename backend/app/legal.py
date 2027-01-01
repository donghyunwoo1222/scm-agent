"""처리방침과 이용약관을 공개하고, 이용약관에 동의한 기록을 남긴다."""

import re  # 빈칸을 찾는 도구

from sqlalchemy.orm import Session  # DB 작업 단위

from app import legal_text  # 확정한 글과 약관의 판
from app.config import settings  # 환경 변수에서 읽은 설정
from app.models import TermsAgreement  # 동의 기록 표


def published() -> dict | None:
    """빈칸을 채운 두 글. 글이나 값이 하나라도 없으면 None이고 아무것도 공개하지 않는다."""
    on = settings.legal_effective_on  # 시행일
    values = {  # 왼쪽 이름은 글 속의 {중괄호} 빈칸과 같다
        "SERVICE_NAME": settings.legal_service_name.strip(),  # 서비스 이름
        "EFFECTIVE_DATE": f"{on.year}년 {on.month}월 {on.day}일" if on else "",  # 시행일
        "OPERATOR_NAME": settings.legal_operator.strip(),  # 운영자 이름
        "SUPPORT_CONTACT": settings.legal_support_contact.strip(),  # 문의 연락처
        "PRIVACY_OFFICER": settings.legal_privacy_officer.strip(),  # 개인정보 보호책임자
        "PRIVACY_CONTACT": settings.legal_privacy_contact.strip(),  # 개인정보 연락처
        "AWS_ENTITY": settings.legal_aws_entity.strip(),  # AWS 계약 법인
        "AWS_CONTACT": settings.legal_aws_contact.strip(),  # 그 법인의 연락처
    }
    texts = {"privacy": legal_text.PRIVACY, "terms": legal_text.TERMS}  # 두 글
    if not all(values.values()) or not all(texts.values()):  # 미완성이다
        return None
    filled = {  # 모르는 이름의 빈칸은 그대로 남긴다
        name: re.sub(r"\{(\w+)\}", lambda m: values.get(m[1], m[0]), text)
        for name, text in texts.items()
    }
    if any(re.search(r"\{\w+\}", text) for text in filled.values()):  # 채우지 못한 빈칸이 있다
        return None
    return filled | {"version": legal_text.TERMS_VERSION}  # 화면이 본 판을 동의할 때 돌려보낸다


def needs_terms(db: Session, workspace_id: int, user_id: int) -> bool:
    """지금 판의 이용약관에 동의를 받아야 하는지. 공개하기 전에는 묻지 않는다."""
    if published() is None:
        return False
    return db.get(TermsAgreement, (workspace_id, user_id, legal_text.TERMS_VERSION)) is None
