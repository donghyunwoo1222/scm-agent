"""다른 사업장의 번호와, 두 기기에서 동시에 보낸 요청."""

import base64  # 파일을 글자로 바꾸는 도구
from concurrent.futures import ThreadPoolExecutor  # 동시에 실행하는 도구
from threading import Barrier  # 함께 출발시키는 도구
from uuid import uuid4  # 겹치지 않는 요청 번호

import pytest  # 테스트 도구

from app.main import app  # 시험할 서버
from app.models import PurchaseOrder, Suggestion  # 표
from tests.shop.conftest import day  # 날짜


def calls(mine: dict, theirs: dict) -> dict[str, list[tuple[str, object]]]:
    """주소마다 남의 번호를 넣은 요청들. 번호를 받는 칸이 여러 개면 하나씩 바꿔 본다."""
    p, s, o, line, batch = (theirs[k] for k in ("product", "supplier", "order", "line", "batch"))
    ok_p, ok_s, ok_o = mine["product"], mine["supplier"], mine["order"]
    ref = {"id": line, "version": 1}
    count = {"shelf_qty": 1, "unshipped_qty": 0}
    arrived = {"arrived_on": None, "lines": [{**ref, "arrived_qty": 1}], "extras": []}
    seen = {"seen_qty": 170, "seen_basis": "due", "qty": 170}
    out = {"reason": "later"}
    moved = {"from_id": ok_p, "to_id": ok_p, "counts": []}  # 쇼핑몰 이름을 옮긴다
    links = [{"key": 0, "product_id": p}]  # 처음 보는 상품을 남의 상품에 잇는다
    row = {"product_id": p, "count_id": 1, "seen_qty": 1}  # 판매 파일을 넣은 뒤 묻는 상품
    returned, later = {**row, "kind": "return", "good_qty": 1}, {**row, "qty": 1}
    learned = {"kind": "late", "evidence": "count:1", "to": 8, "yes": True}
    closure = {"start_on": day(10), "end_on": day(12)}  # 거래처 쉬는 날
    return {
        "GET /api/arrival": [(f"/api/arrival?lead_days=5&supplier_id={s}", None)],  # 남의 거래처로 도착일을 미리 본다
        "PATCH /api/suppliers/{supplier_id}": [(f"/api/suppliers/{s}", {"name": "x"})],
        "GET /api/suppliers/{supplier_id}/closures": [
            (f"/api/suppliers/{s}/closures", None),  # 남의 거래처를 읽는다
            (f"/api/suppliers/{ok_s}/closures?start_on={day(10)}&end_on={day(12)}&replaces={theirs['closure']}", None),  # 남의 휴일로 미리 본다
        ],
        "POST /api/suppliers/{supplier_id}/closures": [
            (f"/api/suppliers/{s}/closures", closure),  # 남의 거래처에 적는다
        ],
        "PATCH /api/suppliers/{supplier_id}/closures/{closure_id}": [
            (f"/api/suppliers/{ok_s}/closures/{theirs['closure']}", closure),  # 남의 휴일을 고친다
            (f"/api/suppliers/{s}/closures/{mine['closure']}", closure),  # 남의 거래처를 보낸다
        ],
        "GET /api/products/{product_id}": [(f"/api/products/{p}", None)],
        "PATCH /api/products/{product_id}": [
            (f"/api/products/{p}", {"unit_price": 1}),
            (f"/api/products/{ok_p}", {"supplier_id": s}),
        ],
        "POST /api/products/assign": [
            ("/api/products/assign", {"supplier_id": s, "product_ids": [ok_p]}),
            ("/api/products/assign", {"supplier_id": ok_s, "product_ids": [ok_p, p]}),
        ],
        "POST /api/products/{product_id}/stop": [(f"/api/products/{p}/stop", None)],
        "POST /api/products/{product_id}/restart": [(f"/api/products/{p}/restart", None)],
        "POST /api/products/{product_id}/set-rule": [  # 남의 상품의 구성을 고칠 수 없다
            (f"/api/products/{p}/set-rule", {"per_sale": 2}),
        ],
        "POST /api/products/{product_id}/set-answer": [  # 남의 상품의 단위를 답할 수 없다
            (f"/api/products/{p}/set-answer", {"unit": "set"}),
        ],
        "POST /api/products/{product_id}/set-unit": [  # 남의 상품의 재고 단위를 바꿀 수 없다
            (f"/api/products/{p}/set-unit", {
                "unit": "set", "shelf_qty": 50, "unshipped_qty": 0, "unit_price": None, "incoming": [],
            }),
        ],
        "POST /api/stock/counts": [
            (
                "/api/stock/counts",
                {"items": [{"product_id": ok_p, **count}, {"product_id": p, **count}]},
            )
        ],
        "GET /api/plans": [
            (f"/api/plans?product_ids={ok_p},{p}", None),
            (f"/api/plans?product_ids={ok_p}&supplier_id={s}", None),
        ],
        "POST /api/orders/approve": [
            ("/api/orders/approve", {"supplier_id": s, "items": [{"product_id": ok_p, **seen}]}),
            ("/api/orders/approve", {"supplier_id": ok_s, "items": [{"product_id": p, **seen}]}),
        ],
        "POST /api/orders/direct": [
            (
                "/api/orders/direct",
                {
                    "supplier_id": supplier,
                    "ordered_on": day(0),
                    "lines": [{"product_id": product, "qty": 1}],
                },
            )
            for supplier, product in ((s, ok_p), (ok_s, p))
        ],
        "GET /api/orders/{order_id}": [(f"/api/orders/{o}", None)],
        "GET /api/orders/{order_id}/print": [(f"/api/orders/{o}/print", None)],  # 남의 발주서 인쇄 금지
        "POST /api/orders/{order_id}/cancel": [(f"/api/orders/{o}/cancel", {"lines": [ref]})],
        "POST /api/orders/{order_id}/ordered": [
            (f"/api/orders/{o}/ordered", {"lines": [ref]}),
            (f"/api/orders/{ok_o}/ordered", {"lines": [ref]}),
        ],
        "POST /api/orders/{order_id}/letter": [
            (f"/api/orders/{o}/letter", {"lines": [{"id": line}]})
        ],
        "POST /api/orders/{order_id}/confirm": [
            (f"/api/orders/{o}/confirm", {"due_state": "confirmed", "lines": [ref]})
        ],
        "POST /api/orders/{order_id}/undo-ordered": [(f"/api/orders/{o}/undo-ordered", None)],
        "PATCH /api/order-lines/{line_id}": [
            (f"/api/order-lines/{line}", {"version": 1, "qty": 1})
        ],
        **{
            f"POST /api/order-lines/{{line_id}}/{what}": [
                (f"/api/order-lines/{line}/{what}", {"version": 1})
            ]
            for what in ("cancel", "close", "supplier-out", "undo")
        },
        "GET /api/orders/{order_id}/receiving": [(f"/api/orders/{o}/receiving", None)],
        "PUT /api/orders/{order_id}/receiving": [
            (f"/api/orders/{order}/receiving", {"draft": arrived}) for order in (o, ok_o)
        ],
        "POST /api/orders/{order_id}/receive": [
            (f"/api/orders/{order}/receive", arrived) for order in (o, ok_o)
        ],
        "POST /api/receipts/{batch_id}/undo": [(f"/api/receipts/{batch}/undo", None)],
        "GET /api/history": [(f"/api/history?product_id={p}", None)],
        "POST /api/holds": [("/api/holds", {"product_ids": [ok_p, p], **out})],
        "POST /api/holds/end": [("/api/holds/end", {"product_ids": [p]})],
        "GET /api/orders/{order_id}/question": [(f"/api/orders/{o}/question", None)],
        "GET /api/products/{product_id}/question": [(f"/api/products/{p}/question", None)],
        "POST /api/questions/answer": [
            ("/api/questions/answer", {**learned, "order_id": o}),
            ("/api/questions/answer", {**learned, "kind": "sales", "product_id": p}),
        ],
        "POST /api/questions/{answer_id}/undo": [(f"/api/questions/{theirs['answer']}/undo", None)],
        "POST /api/products/{product_id}/speed": [
            (f"/api/products/{p}/speed", {"proposal_id": 1, "yes": True})  # 남의 상품
        ],
        "POST /api/sales/files": [("/api/sales/files", {**mine["sales"], "links": links})],
        "POST /api/sales/files/{file_id}/undo": [(f"/api/sales/files/{theirs['file']}/undo", None)],
        "POST /api/sales/items/{item_id}/move": [
            (f"/api/sales/items/{theirs['mall_item']}/move", moved)
        ],
        "GET /api/sales/items/{item_id}/move": [
            (f"/api/sales/items/{theirs['mall_item']}/move?to_id={ok_p}", None)
        ],
        "POST /api/sales/todo/returns": [("/api/sales/todo/returns", {"items": [returned]})],
        "POST /api/sales/todo/resell": [
            ("/api/sales/todo/resell", {"product_id": p, "yes": True})
        ],
        "POST /api/sales/todo/days": [
            ("/api/sales/todo/days", {"on": day(0), "channel": "smartstore", "items": [later]})
        ],
        "POST /api/sales/todo/{batch_id}/undo": [(f"/api/sales/todo/{theirs['told']}/undo", None)],
    }


# 번호를 받지 않는 주소. 보는 주소는 아래 시험에서 남의 자료가 섞이지 않는지 본다
LISTS = (
    "/api/account",  # 설정 요약도 로그인한 사업장만 읽는다
    "/api/me",
    "/api/suppliers",
    "/api/products",
    "/api/today",
    "/api/orders",
    "/api/history",
    "/api/sales",
    "/api/sales/todo",
)
NO_IDS = {
    "GET /api/legal",  # 로그인 전에도 읽는 공개 값. 사업장 자료가 없다
    "POST /api/account/logout-all",  # 로그인한 본인의 기기만 끊는다
    "POST /api/account/agree",  # 로그인한 본인의 동의만 적는다
    "POST /api/account/leave",  # 로그인에서만 사업장을 고른다
    "POST /api/account/restore",  # 복구 선택
    "POST /api/account/reset",  # 삭제 확인
    *(f"GET {path}" for path in LISTS),
    "PATCH /api/workspace",
    "PUT /api/push",
    "PATCH /api/notify",
    "POST /api/suppliers",
    "POST /api/products",
    "POST /api/sales/check",
    "POST /api/stock/file",
}


KEEP = {"approved": "separate"}  # 승인해 둔 것과는 다른 주문이다


def fill(shop, name: str) -> dict:
    """가게에 거래처, 상품, 승인한 발주서를 하나씩 만든다."""
    supplier = shop.supplier(f"{name}상사")
    product = shop.product(f"{name}컵", supplier=supplier)
    order = shop.approve(supplier, product)
    line = order["lines"][0]["id"]
    saved = shop.post(  # 각 사업장에 쉬는 날을 적는다
        f"/api/suppliers/{supplier}/closures", {"start_on": day(10), "end_on": day(12)}
    )
    return {"supplier": supplier, "product": product, "order": order["id"], "line": line,
            "closure": saved["closures"][0]["id"]}  # 자기 사업장의 쉬는 날 번호


def sales_file(name: str, status: str = "배송완료") -> dict:
    """어제 한 건이 든 판매 파일."""
    text = f"상품주문번호,상품명,수량,결제일,주문상태\n1,{name},1,{day(-1)},{status}"
    return {"channel": "smartstore", "data": base64.b64encode(text.encode()).decode()}


def ready(shop, file: dict) -> dict:
    """확인한 뒤 넣을 때 보내는 내용."""
    seen = shop.post("/api/sales/check", file)
    return file | {"columns": seen["picked"], "seen": seen["seen"]}


def test_other_workspace_is_not_found_everywhere(open_shop):
    """다른 사업장의 번호로 부르면 모든 주소에서 "없음"이다."""
    a, b = open_shop(1), open_shop(2)
    fill(b, "가"), fill(b, "나")  # 번호가 우연히 같지 않게 하나 더 만든다
    mine, theirs = fill(a, "내"), fill(b, "다")
    sent = b.direct(theirs["supplier"], [{"product_id": theirs["product"], "qty": 5, **KEEP}])
    theirs["batch"] = b.arrive(sent)["batch_id"]  # 남의 도착
    line = {"product_id": theirs["product"], "qty": 5, **KEEP}
    late = b.arrive(b.direct(theirs["supplier"], [line], ordered_on=day(-8)))["order"]["id"]
    asked = b.get(f"/api/orders/{late}/question")["question"]
    body = {k: asked[k] for k in ("kind", "evidence", "to")} | {"order_id": late, "yes": True}
    theirs["answer"] = b.post("/api/questions/answer", body)["id"]  # 남의 답
    file = ready(b, sales_file("다컵", "반품완료")) | {"sells_on": []}
    theirs["file"] = b.post("/api/sales/files", file)["file_id"]  # 남의 판매 파일
    theirs["mall_item"] = b.get(f"/api/products/{theirs['product']}")["mall_items"][0]["id"]
    row = b.get("/api/sales/todo")["returns"][0]
    body = {k: row[k] for k in ("product_id", "kind", "count_id")} | {"seen_qty": 1, "good_qty": 1}
    theirs["told"] = b.post("/api/sales/todo/returns", {"items": [body]})["batch_id"]  # 남의 답
    mine["sales"] = ready(a, sales_file("새 컵"))
    before = b.get("/api/orders"), b.get("/api/products"), b.get("/api/sales")
    asked = calls(mine, theirs)
    for address, many in asked.items():
        for path, body in many:
            error = a.send(address.split()[0], path, body, 404)
            assert (address, error["code"]) == (address, "NOT_FOUND")
    after = b.get("/api/orders"), b.get("/api/products"), b.get("/api/sales")
    assert after == before  # 아무것도 바뀌지 않았다
    assert a.get("/api/sales")["files"] == []  # 남의 파일은 안 보인다
    for path in LISTS:  # 목록에도 남의 것이 섞이지 않는다
        for secret in ("가상사", "나상사", "다상사", "가컵", "나컵", "다컵"):
            assert secret not in str(a.get(path)), path

    # 주소를 새로 만들면 여기서 실패한다. 위의 목록에 더해야 통과한다
    every = {
        f"{method.upper()} {path}"
        for path, methods in app.openapi()["paths"].items()
        for method in methods
        if path.startswith("/api/") and not path.startswith("/api/auth/")
    }
    assert every == asked.keys() | NO_IDS


def test_login_and_key_are_required(shop):
    """로그인하지 않으면 401, 바꾸는 요청에 요청 번호가 없으면 422다."""
    body = {"name": "하늘상사"}
    assert shop.http.post("/api/suppliers", json=body).status_code == 422
    shop.http.cookies.clear()
    for path in (*LISTS, "/api/arrival?lead_days=5", "/api/plans?product_ids=1"):
        assert shop.http.get(path).status_code == 401
    headers = {"Idempotency-Key": str(uuid4())}
    assert shop.http.post("/api/suppliers", json=body, headers=headers).status_code == 401


@pytest.fixture
def devices(open_shop):
    """같은 사람의 휴대폰과 PC, 그리고 재고 50인 상품."""
    phone, pc = open_shop(1), open_shop(1)
    supplier = phone.supplier()
    return phone, pc, supplier, phone.product(supplier=supplier)


def together(*works) -> list:
    """함께 출발시켜 동시에 보내고 답을 모은다."""
    gate = Barrier(len(works))

    def run(work):
        gate.wait()  # 모두 모이면 함께 출발한다
        return work()

    with ThreadPoolExecutor(len(works)) as pool:
        return list(pool.map(run, works))


def approval(device, supplier: int, product: int):
    """이미 열어 둔 화면에서 승인을 누르는 일. 요청 번호는 기기마다 다르다."""
    item = {"product_id": product, "seen_qty": 170, "seen_basis": "due", "qty": 170}
    body = {"supplier_id": supplier, "items": [item]}
    headers = {"Idempotency-Key": str(uuid4())}
    return lambda: device.http.post("/api/orders/approve", json=body, headers=headers)


ROUNDS = 5  # 우연히 겹치지 않을 수 있어 여러 번 한다


def test_approve_on_two_devices_at_once(devices):
    """휴대폰과 PC에서 동시에 승인해도 발주서는 하나다."""
    phone, pc, supplier, product = devices
    phone.today()
    for n in range(1, ROUNDS + 1):
        answers = together(approval(phone, supplier, product), approval(pc, supplier, product))
        assert sorted(answer.status_code for answer in answers) == [200, 409]
        late = next(answer for answer in answers if answer.status_code == 409)
        assert late.json()["error"]["code"] == "ALREADY_APPROVED"
        orders = phone.rows(PurchaseOrder)
        assert len(orders) == n
        phone.cancel(phone.get(f"/api/orders/{orders[-1].id}"))


def test_open_today_on_two_devices_at_once(devices, set_day):
    """오늘 화면을 동시에 열어도 열린 제안은 하나고 오류가 없다."""
    phone, pc, _, _ = devices
    for n in range(ROUNDS):
        set_day(n)  # 날마다 어제 제안을 닫고 새로 넣는다
        answers = together(*(lambda d=d: d.http.get("/api/today") for d in (phone, pc)))
        assert [answer.status_code for answer in answers] == [200, 200]
        assert [row.status for row in phone.rows(Suggestion)].count("open") == 1


def test_open_today_while_approving(devices):
    """한쪽이 승인하는 동안 다른 쪽이 화면을 열어도, 승인한 상품에 열린 제안이 남지 않는다."""
    phone, pc, supplier, product = devices
    for _ in range(ROUNDS):
        opened, approved = together(
            lambda: pc.http.get("/api/today"), approval(phone, supplier, product)
        )
        assert (opened.status_code, approved.status_code) == (200, 200)
        assert "open" not in [row.status for row in phone.rows(Suggestion)]
        phone.cancel(approved.json())
