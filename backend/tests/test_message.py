"""거래처에 보낼 글과 이름의 정답 예시(01 문서 6-6절)."""

import pytest  # 테스트 도구

from app.message import clean_name, clean_option, letter, needs_short_name  # 시험할 함수들


@pytest.mark.parametrize(
    ("name", "want"),
    [
        ("[무료배송] 와플 행주", "와플 행주"),  # 광고 문구를 뺀다
        ("와플 [당일발송]  행주[무료배송]", "와플 행주"),  # 어디에 있어도 빼고 빈칸은 하나로
        ("[10개입] 면봉", "[10개입] 면봉"),  # 다른 괄호는 남긴다
        ("[100개입] 면봉", "[100개입] 면봉"),
        ("[무료배송]", "[무료배송]"),  # 남는 글자가 없으면 그대로
    ],
)
def test_clean_name(name, want):
    """정해 둔 광고 문구만 뺀다."""
    assert clean_name(name) == want


@pytest.mark.parametrize(
    ("option", "want"),
    [
        ("색상: 검정", "검정"),  # 칸 이름을 뺀다
        ("색상:차콜 그레이 / 사이즈 : L", "차콜 그레이 / L"),  # 여러 칸이어도 값은 그대로
        ("무게: 1kg", "무게: 1kg"),  # 모르는 칸 이름은 남긴다
        ("배색상: 흰색", "배색상: 흰색"),  # 끝이 비슷한 말은 건드리지 않는다
        ("색상:", "색상:"),  # 값이 없으면 그대로
    ],
)
def test_clean_option(option, want):
    """옵션의 값은 바꾸지 않는다. 거래처가 다른 색을 보낼 수 있다."""
    assert clean_option(option) == want


def test_long_name():
    """12자까지는 그대로 쓰고 13자부터 묻는다. 이미 적었으면 묻지 않는다."""
    assert not needs_short_name("가" * 12, None)
    assert needs_short_name("가" * 13, None)
    assert not needs_short_name("[무료배송] " + "가" * 12, None)  # 정리한 이름으로 센다
    assert not needs_short_name("가" * 13, "짧은 이름")


def test_letter_groups_options():
    """같은 상품은 이름을 한 번만 쓰고 옵션을 한 줄씩 적는다. 떨어져 있어도 모은다."""
    lines = [
        (1, "텀블러", "색상: 검정", 170),
        (2, "면봉", None, 1000),
        (3, "텀블러", "색상: 흰색", 90),
        (4, "머그컵", "색상: 파랑", 20),
    ]
    made = letter(lines, "봄날상점")
    assert made["hello"] == "안녕하세요, 봄날상점입니다. 아래 상품 주문할게요."
    assert made["lines"] == [
        {"line_id": None, "text": "텀블러"},  # 뺄 수 없는 줄이라 번호가 없다
        {"line_id": 1, "text": "- 검정 170개"},
        {"line_id": 3, "text": "- 흰색 90개"},
        {"line_id": 2, "text": "면봉 1,000개"},
        {"line_id": 4, "text": "머그컵 파랑 20개"},  # 옵션이 하나면 한 줄
    ]
    assert made["bye"] == "도착 예정일도 알려 주세요."
