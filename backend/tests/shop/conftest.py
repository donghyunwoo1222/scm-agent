"""업무 주소 시험이 함께 쓰는 준비 작업. 화면처럼 주소로만 자료를 넣는다."""

from collections.abc import Callable, Iterator  # 함수 타입, 하나씩 내주는 타입
from datetime import UTC, date, datetime, timedelta  # 날짜와 시각
from uuid import uuid4  # 겹치지 않는 요청 번호

import pytest  # 테스트 도구
from sqlalchemy import select  # 찾는 문장

from app import clock  # 지금 시각
from app.auth.session import SESSION_COOKIE  # 로그인 쿠키 이름
from app.models import StockEvent  # 재고 이력 표

TODAY = date(2026, 12, 28)  # 고정한 오늘 (월요일)


def day(n: int) -> str:
    """오늘부터 n일 뒤를 화면이 보내는 글자로."""
    return (TODAY + timedelta(days=n)).isoformat()


class Shop:
    """한 가게의 화면. 정답 예시의 공통 조건(하루 10개, 5일, 단가 3,000원)으로 시작한다."""

    def __init__(self, http, db, me):
        self.http, self.db, self.me = http, db, me

    def send(self, method: str, path: str, body=None, status: int = 200, key: str | None = None):
        """요청을 보내고 상태 번호를 확인한 뒤 답을 돌려준다. 오류면 error 안쪽을 준다."""
        headers = {"Idempotency-Key": key or str(uuid4())}  # 버튼을 누를 때마다 새 번호
        response = self.http.request(method, path, json=body, headers=headers)
        assert response.status_code == status, response.text
        return response.json() if status < 400 else response.json()["error"]

    def get(self, path: str, status: int = 200):
        """보기."""
        return self.send("GET", path, status=status)

    def post(self, path: str, body=None, status: int = 200, key: str | None = None):
        """바꾸기."""
        return self.send("POST", path, body, status, key)

    def patch(self, path: str, body: dict, status: int = 200):
        """일부 고치기."""
        return self.send("PATCH", path, body, status)

    def supplier(self, name: str = "하늘상사", **values) -> int:
        """거래처를 만들고 번호를 준다."""
        return self.post("/api/suppliers", {"name": name, **values})["id"]

    def product(
        self, name="텀블러", stock=50, daily=10, supplier=None, price=3000, **values
    ) -> int:
        """상품을 만들고 번호를 준다. stock이 None이면 안 센 상품이다."""
        item = {"name": name, "sales_qty": daily, "sales_days": 1, "shelf_qty": stock, **values}
        added = self.post("/api/products", {"items": [item]})["products"][0]["id"]
        self.patch(f"/api/products/{added}", {"supplier_id": supplier, "unit_price": price})
        return added

    def count(self, product: int, stock: int, sure: bool = False) -> None:
        """재고를 다시 센다. sure면 "며칠치예요. 맞나요?"에 "네"라고 한 것이다."""
        item = {"product_id": product, "shelf_qty": stock, "unshipped_qty": 0}
        item["confirm_unusual"] = sure
        self.post("/api/stock/counts", {"items": [item]})

    def today(self) -> dict:
        """오늘 화면을 연다."""
        return self.get("/api/today")

    def items(self) -> dict[int, dict]:
        """오늘 제안하는 상품들."""
        return {i["product_id"]: i for group in self.today()["groups"] for i in group["items"]}

    def read(self, product: int) -> dict:
        """상품 화면을 연다."""
        return self.get(f"/api/products/{product}")

    def approve(self, supplier: int, *products: int, status: int = 200, **changes):
        """오늘 화면에 보이는 그대로 승인한다. changes로 바꿔 보낼 수 있다."""
        seen = self.items()
        items = [
            {
                "product_id": p,
                "seen_qty": seen[p]["order_qty"],
                "seen_basis": seen[p]["basis"],
                "qty": seen[p]["order_qty"],
                **changes,
            }
            for p in products
        ]
        return self.post("/api/orders/approve", {"supplier_id": supplier, "items": items}, status)

    def ordered(self, order: dict, status: int = 200) -> dict:
        """주문했어요."""
        return self.post(f"/api/orders/{order['id']}/ordered", {"lines": refs(order)}, status)

    def cancel(self, order: dict, status: int = 200) -> dict:
        """발주서를 통째로 취소한다."""
        return self.post(f"/api/orders/{order['id']}/cancel", {"lines": refs(order)}, status)

    def direct(self, supplier: int, lines: list[dict], status: int = 200, **values) -> dict:
        """직접 주문 적기."""
        body = {"supplier_id": supplier, "ordered_on": day(0), "lines": lines, **values}
        return self.post("/api/orders/direct", body, status)

    def arrive(self, order: dict, *got, status: int = 200, key: str | None = None, **values):
        """도착 '끝내기'. got과 values는 arrival과 같다."""
        return self.post(
            f"/api/orders/{order['id']}/receive", self.arrival(order, *got, **values), status, key
        )

    def arrival(self, order: dict, *got, in_count: bool | None = False, **values) -> dict:
        """도착 화면이 보내는 내용. got은 줄마다 온 수량이거나 (온 수량, 불량)이고, 비우면 다 왔다.

        in_count는 "지금 센 재고에 들어 있나요?"의 답이다. None이면 아직 답하지 않은 것이다.
        """
        lines = [line for line in order["lines"] if line["status"] == "ordered"]  # 오는 중인 줄
        counts = {e.product_id: e.id for e in self.rows(StockEvent) if e.kind == "count"}
        sent = []
        for line, qty in zip(lines, got or [row["remaining_qty"] for row in lines], strict=True):
            arrived, rejected = qty if isinstance(qty, tuple) else (qty, 0)
            answer = {} if in_count is None else {"count_id": counts.get(line["product_id"])}
            sent.append(
                {
                    "id": line["id"],
                    "version": line["version"],
                    "arrived_qty": arrived,
                    "rejected_qty": rejected,
                    "checked": True,
                    "in_count": in_count,
                    **answer,
                }
            )
        return {
            "arrived_on": clock.seoul_today().isoformat(),
            "lines": sent,
            "extras": [],
            **values,
        }

    def undo_receipt(self, batch_id: str, status: int = 200) -> dict:
        """도착을 되돌린다."""
        return self.post(f"/api/receipts/{batch_id}/undo", status=status)

    def stock(self, product: int) -> tuple[int, int]:
        """(예상 재고, 오는 중)."""
        seen = self.read(product)
        return seen["stock"]["expected"], seen["incoming_qty"]

    def rows(self, model) -> list:
        """표의 줄을 모두 새로 읽는다."""
        self.db.rollback()
        self.db.expire_all()
        return list(self.db.scalars(select(model).order_by(model.id)))


def refs(order: dict) -> list[dict]:
    """발주서의 줄 번호와 화면에서 본 번호."""
    return [{"id": line["id"], "version": line["version"]} for line in order["lines"]]


@pytest.fixture
def set_day(monkeypatch) -> Callable:
    """`set_day(3)`이면 오늘이 3일 뒤가 된다. 날짜를 바로 줘도 된다."""

    def run(when: int | date) -> None:
        on = when if isinstance(when, date) else TODAY + timedelta(days=when)
        noon = datetime(on.year, on.month, on.day, 3, tzinfo=UTC)  # 한국 시간 낮 12시
        monkeypatch.setattr(clock, "now", lambda: noon)

    return run


@pytest.fixture
def open_shop(clean, db, login, set_day) -> Iterator[Callable]:
    """`open_shop(1)`이면 1번 사용자로 로그인한 가게를 연다."""
    from fastapi.testclient import TestClient  # 서버를 띄우지 않고 요청하는 도구

    from app.main import app  # 시험할 서버
    from tests.conftest import ORIGIN  # 우리 화면 주소

    set_day(0)  # 오늘을 고정한다

    def run(kakao_id: int) -> Shop:
        me, token = login(kakao_id)
        http = TestClient(app, headers={"Origin": ORIGIN}, cookies={SESSION_COOKIE: token})
        shop = Shop(http, db, me)
        shop.patch("/api/workspace", {"lead_days": 5, "delivers_weekend": True})  # 공통 조건
        return shop

    yield run


@pytest.fixture
def shop(open_shop) -> Shop:
    """공통 조건의 가게 하나."""
    return open_shop(1)
