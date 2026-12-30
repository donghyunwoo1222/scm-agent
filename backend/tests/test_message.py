"""거래처에 보낼 글과 이름의 정답 예시(01 문서 6-6절)."""

from datetime import date  # 받은 날짜

import pytest  # 테스트 도구

from app.message import (  # 시험할 함수들
    clean_name,
    clean_option,
    letter,
    letter_text,
    needs_short_name,
    receipt_letter,
)


def test_receipt_letter_matches_option_b():  # 시안 나의 글을 그대로 비교한다
    assert receipt_letter(  # 덜 온 것과 불량과 반품을 한 글에 담는다
        [("스텐 텀블러 검정", 2)], [("머그컵 흰색", 1)], [("행주", 3)],
        shop_name="시험 가게", arrived_on=date(2026, 2, 4),
    ) == (  # 빈 줄과 끝인사도 정해진 모양이다
        "[도착 확인] 시험 가게\n2월 4일에 받은 물건이에요\n\n"
        "덜 온 상품이에요\n스텐 텀블러 검정 2개\n\n"
        "불량이 있어요\n머그컵 흰색 1개\n\n"
        "주문하지 않은 상품이라 돌려보낼게요\n행주 3개\n\n확인 부탁드려요"
    )


def test_receipt_letter_missing_and_normal():  # 모르는 값과 정상 도착을 구분한다
    assert receipt_letter([], [], [], shop_name=None, arrived_on=None) is None  # 정상은 글이 없다
    assert receipt_letter([], [], [("행주", 1000)], shop_name=None, arrived_on=None) == (  # 반품만 있어도 글을 쓴다
        "[도착 확인]\n\n"
        "주문하지 않은 상품이라 돌려보낼게요\n행주 1,000개\n\n확인 부탁드려요"
    )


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


# (줄 번호, 이름, 옵션, 수량, 한 개 가격). 01 문서 6-6절의 예시다
GOODS = [
    (1, "수세미", None, 300, 500),
    (2, "행주", None, 100, 1200),
    (3, "텀블러", "색상: 검정", 170, 3000),
]


def test_order_letter():
    """주문 글: 번호, 수량, 한 개 가격을 한 줄에 적는다."""
    assert letter_text(letter(GOODS, "하루살림")) == (
        "[주문] 하루살림\n\n"
        "1. 수세미 300개 (500원)\n2. 행주 100개 (1,200원)\n3. 텀블러 검정 170개 (3,000원)\n\n"
        "바뀐 가격과 도착일 알려 주세요"
    )


def test_asking_letter():
    """가격 문의 글: 모르는 상품에만 가격을 묻는다. 주문으로 읽히지 않게 첫 줄이 다르다."""
    unknown = [*GOODS[:2], (3, "텀블러", "색상: 검정", 170, None)]
    assert letter_text(letter(unknown, "하루살림", asks_price=True)) == (
        "[가격 문의] 하루살림\n\n"
        "1. 수세미 300개 (500원)\n2. 행주 100개 (1,200원)\n3. 텀블러 검정 170개 (얼마예요?)\n\n"
        "바뀐 가격과 도착일 알려 주세요"
    )
    # 답을 받아 가격을 다 적었으면 이제 물을 것이 없다. 주문 글이 된다
    assert letter(GOODS, None, asks_price=True)["hello"] == "[주문]"


def test_order_without_price():
    """가격 없이 주문하기: 모르는 상품은 수량만 적고, 적은 가격이 없으면 바뀐 가격도 묻지 않는다."""
    made = letter([(1, "텀블러", None, 170, None)], None)
    assert letter_text(made) == "[주문]\n\n1. 텀블러 170개\n\n도착일 알려 주세요"
    mixed = letter([GOODS[0], (2, "텀블러", None, 170, None)], None)
    assert [line["text"] for line in mixed["lines"]] == [
        "1. 수세미 300개 (500원)",
        "2. 텀블러 170개",
    ]
    assert mixed["bye"] == "바뀐 가격과 도착일 알려 주세요"


def test_letter_groups_options():
    """같은 상품은 번호와 이름을 한 번만 쓰고 옵션을 한 줄씩 적는다. 떨어져 있어도 모은다."""
    lines = [
        (1, "텀블러", "색상: 검정", 170, 3000),
        (2, "면봉", None, 1000, 50),
        (3, "텀블러", "색상: 흰색", 90, 3200),
        (4, "머그컵", "색상: 파랑", 20, None),
    ]
    assert letter(lines, "봄날상점")["lines"] == [
        {"line_id": None, "text": "1. 텀블러"},  # 뺄 수 없는 줄이라 번호가 없다
        {"line_id": 1, "text": "- 검정 170개 (3,000원)"},
        {"line_id": 3, "text": "- 흰색 90개 (3,200원)"},
        {"line_id": 2, "text": "2. 면봉 1,000개 (50원)"},
        {"line_id": 4, "text": "3. 머그컵 파랑 20개"},  # 옵션이 하나면 한 줄
    ]
