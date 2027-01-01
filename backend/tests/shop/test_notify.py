"""매일 계산과 알림. 01 문서 7-8절 N96~N103을 화면과 예약 실행으로 끝까지 본다."""

import secrets  # 시험용 키를 만드는 도구
from concurrent.futures import ThreadPoolExecutor  # 두 실행을 겹치게 하는 도구
from datetime import UTC, date, datetime, timedelta  # 날짜와 시각, 시간의 길이
from threading import Thread  # 함께 도는 일
from time import sleep  # 잠깐 기다리기

import pytest  # 테스트 도구
from sqlalchemy import select, text, update  # 찾는 문장, SQL 글, 고치는 문장

from app import clock, jobs  # 지금 시각, 예약 실행
from app.auth.session import SESSION_COOKIE, devices, log_out  # 로그인 쿠키, 알림을 받을 기기
from app.config import settings  # 앱 설정
from app.db import SessionLocal  # DB 작업 단위를 만드는 틀
from app.idempotency import lock_workspace  # 사업장 잠그기
from app.models import (  # 표
    LoginSession,
    Product,
    PurchaseOrderLine,
    RequestKey,
    Suggestion,
    Workspace,
)
from tests.shop.conftest import day  # 날짜
from tests.shop.test_sales import Files, order  # 판매 파일 화면, 주문 줄
from tests.shop.test_speed import prepare  # N35의 판매 자료

# 예시는 2026-12-29(화)에서 시작한다. 가게는 하루 전인 28일에 알림을 켠다
SAT, MON = date(2027, 1, 2), date(2027, 1, 4)
STOP = "2주 동안 안 여셔서 알림을 멈출게요. 앱을 열면 다시 알려 드려요"


def due(n: int) -> str:
    """주문할 때가 된 상품."""
    return f"주문할 때가 된 상품이 {n}개 있어요"


def urgent(n: int) -> str:
    """내일까지 떨어질 상품."""
    return f"내일까지 다 떨어질 것 같은 상품이 {n}개 있어요"


def address(name: str = "phone") -> dict:
    """브라우저가 주는 구독 정보."""
    keys = {"p256dh": "p", "auth": "a"}
    return {"endpoint": f"https://fcm.googleapis.com/fcm/send/{name}", "keys": keys}


@pytest.fixture
def at(monkeypatch):
    """`at(29, 9)`이면 지금이 12월 29일 한국 시간 9시다. 1월은 날짜를 바로 준다."""

    def run(when: int | date, hour: int, minute: int = 0) -> None:
        on = date(2026, 12, when) if isinstance(when, int) else when
        now = datetime(on.year, on.month, on.day, hour, minute, tzinfo=clock.SEOUL).astimezone(UTC)
        monkeypatch.setattr(clock, "now", lambda: now)

    return run


@pytest.fixture
def push(monkeypatch) -> list:
    """푸시 키를 넣고, 보내는 대신 (기기, 문구, 맡아 둘 초)를 모은다."""
    sent = []
    monkeypatch.setattr(settings, "vapid_private_key", secrets.token_urlsafe(32))
    monkeypatch.setattr(settings, "vapid_subject", "mailto:test@example.com")

    def fake(subscription, text, ttl):
        sent.append((subscription["endpoint"].rsplit("/", 1)[1], text, ttl))
        return True, 201

    monkeypatch.setattr(jobs, "send_push", fake)
    return sent


@pytest.fixture
def run(at, push):
    """`run(29, 9)`이면 그 시각에 예약 실행을 한 번 하고, 이번에 보낸 문구만 준다."""

    def go(when: int | date, hour: int, minute: int = 0) -> list[str]:
        at(when, hour, minute)
        before = len(push)
        assert "못 한" not in jobs.run()
        return [text for _, text, _ in push[before:]]

    return go


def turn_on(shop, name: str = "phone", **values) -> None:
    """이 기기로 알림을 켜고 오늘 화면을 한 번 연다."""
    shop.send("PUT", "/api/push", address(name))
    shop.patch("/api/notify", {"on": True, **values})
    shop.today()


@pytest.fixture
def bell(shop, push):
    """28일에 알림을 켜 둔 가게."""
    turn_on(shop)
    return shop


def test_speed_is_told_once_in_the_morning(bell, at, run):  # 이름 없는 알림은 처음 한 번이다
    at(29, 8)  # 알림을 켠 다음 날 아침에 시작한다
    prepare(bell, stock=500)  # 주문할 때는 아직 멀다
    assert len(bell.today()["speeds"]) == 1  # 화면에서 먼저 보아도 알림은 온다
    assert run(29, 9) == ["판매 속도가 달라진 상품이 1개 있어요"]
    assert run(29, 15) == []  # 오후에는 속도를 알리지 않는다
    assert run(30, 9) == []  # 다음 날 아침에 같은 질문을 알리지 않는다
    assert len(bell.today()["speeds"]) == 1  # 답하기 전에는 화면에 남는다


def test_n96_due(bell, at, run):
    """N96: 재고 50이 3개, 11이 1개."""
    at(29, 8)
    supplier = bell.supplier()
    for n, stock in enumerate((50, 50, 50, 11)):
        bell.product(f"상품{n}", stock=stock, supplier=supplier)
    assert run(29, 8, 55) == []  # 아직 9시가 아니다
    assert run(29, 9) == [due(4)]
    assert run(29, 9, 5) == []  # 하루에 한 번
    assert run(29, 15) == []


def test_n97_urgent_first(bell, at, run):
    """N97: 재고 10이 1개, 50이 3개."""
    at(29, 8)
    supplier = bell.supplier()
    for n, stock in enumerate((10, 50, 50, 50)):
        bell.product(f"상품{n}", stock=stock, supplier=supplier)
    assert run(29, 9) == [urgent(1) + ". 확인할 것이 더 있어요"]
    assert run(29, 15) == []


def test_n98_urgent_in_the_afternoon(bell, at, run):
    """N98: 9시에 재고 50, 13시에 다시 세어 10. 그 뒤로 급하다고 또 알리지 않는다."""
    at(29, 8)
    product = bell.product(supplier=bell.supplier())
    assert run(29, 9) == [due(1)]
    at(29, 13)
    bell.count(product, 10)
    assert run(29, 13, 5) == []
    assert run(29, 15) == [urgent(1)]
    assert run(29, 15, 5) == []
    for when in (30, 31):
        assert run(when, 9) == [due(1)]
        assert run(when, 15) == []


def test_n99_not_ordered_yet(bell, at, run):
    """N99: 승인만 했으면 알리고, 주문했으면 알리지 않는다."""
    at(29, 8)
    supplier = bell.supplier()
    product = bell.product(supplier=supplier)
    order = bell.approve(supplier, product)
    assert run(29, 9) == ["아직 주문을 안 보낸 상품이 1개 있어요"]
    bell.ordered(order)
    assert run(30, 9) == []


def test_n100_late_once(bell, at, run):
    """N100: 늦은 물건은 예정일마다 한 번. 주말에 안 오는 곳은 월요일에 알린다."""
    at(29, 8)
    supplier = bell.supplier(delivers_weekend=False)
    product = bell.product(stock=300, supplier=supplier)
    lines = [{"product_id": product, "qty": 40}]
    order = bell.direct(supplier, lines, ordered_on="2026-12-29", due_on="2027-01-01")
    line = order["lines"][0]
    text = ["도착했는지 확인할 상품이 1개 있어요"]
    assert run(date(2027, 1, 1), 9) == []
    assert run(SAT, 9) == run(date(2027, 1, 3), 9) == []
    assert run(MON, 9) == text
    assert run(date(2027, 1, 5), 9) == []
    # 알렸다고 줄의 번호가 바뀌면, 열어 둔 화면에서 답할 수 없게 된다
    body = {"version": line["version"], "due_on": "2027-01-06"}
    bell.patch(f"/api/order-lines/{line['id']}", body)
    assert run(date(2027, 1, 6), 9) == []
    assert run(date(2027, 1, 7), 9) == text
    assert run(date(2027, 1, 8), 9) == []


def test_unknown_due_is_asked_once_more(bell, at, run):
    """언제 올지 모른다고 답하면 다음 날 한 번 더 묻는다."""
    at(29, 8)
    supplier = bell.supplier()
    product = bell.product(stock=300, supplier=supplier)
    line = bell.direct(supplier, [{"product_id": product, "qty": 40}], ordered_on="2026-12-29")[
        "lines"
    ][0]
    body = {"version": line["version"], "due_state": "unknown"}
    bell.patch(f"/api/order-lines/{line['id']}", body)
    assert run(29, 9) == []
    assert run(30, 9) == ["도착했는지 확인할 상품이 1개 있어요"]
    assert run(31, 9) == []


def test_n101_weekend(bell, at, run):
    """N101: 토요일에는 주말에도 오는 거래처의 상품만 센다."""
    at(SAT, 8)
    rests = bell.supplier("쉬는상사", delivers_weekend=False)
    for name, supplier in (("가", rests), ("나", rests), ("다", bell.supplier())):
        bell.product(name, supplier=supplier)
    assert run(SAT, 9) == [due(1)]
    assert run(MON, 9) == [due(3)]


def test_weekend_urgent_waits_for_monday(bell, at, run):
    """토요일에 급해진 상품도 거래처가 쉬면 월요일에 처음 알린다."""
    at(SAT, 8)
    bell.product(stock=10, supplier=bell.supplier(delivers_weekend=False))
    assert run(SAT, 9) == run(SAT, 15) == []
    assert run(MON, 9) == [urgent(1)]


def test_n102_late_start_and_overlap(bell, at, run, push):
    """N102: 11시 30분에 켜져도 한 번, 두 실행이 겹쳐도 한 번, 21시 10분이면 그날은 없다."""
    at(29, 8)
    bell.product(supplier=bell.supplier())
    at(29, 11, 30)
    with ThreadPoolExecutor(2) as pool:  # 두 실행이 함께 돈다
        lines = [job.result() for job in [pool.submit(jobs.run) for _ in range(2)]]
    assert push == [("phone", due(1), 9.5 * 60 * 60)]  # 21시까지만 맡아 달라고 한다
    assert sorted(lines) == ["계산 0곳, 보냄 0건, 실패 0건", "계산 1곳, 보냄 1건, 실패 0건"]
    assert run(30, 21, 10) == []
    assert run(31, 9) == [due(1)]


def test_n103_stops_after_two_weeks(shop, at, run):
    """N103: 14일 동안 안 열면 한 번 알리고 멈춘다. 계산도 쉰다. 열면 다음 날부터 다시 한다."""
    at(15, 12)  # 마지막으로 연 날
    shop.product(supplier=shop.supplier())
    turn_on(shop)
    assert run(28, 9) == [urgent(1)]  # 13일째
    assert run(29, 9) == [STOP]
    assert run(29, 15) == run(30, 9) == []
    assert [row.computed_on.day for row in shop.rows(Suggestion) if row.status == "open"] == [29]
    at(30, 10)
    shop.today()
    assert run(30, 10, 5) == run(30, 15) == []  # 열자마자 울리지 않는다
    assert run(31, 9) == [due(1)]


def test_urgent_again_after_refill(bell, at, run):
    """다시 넉넉해졌다가 또 급해지면 또 알린다."""
    at(29, 8)
    product = bell.product(stock=10, supplier=bell.supplier())
    assert run(29, 9) == [urgent(1)]
    bell.count(product, 300)
    assert run(30, 9) == []
    bell.count(product, 10)
    assert run(31, 9) == [urgent(1)]


def test_held_and_stopped_are_silent(bell, at, run):
    """미룬 상품과 안 파는 상품은 떨어져도 알리지 않는다."""
    at(29, 8)
    supplier = bell.supplier()
    held, stopped = (bell.product(n, stock=10, supplier=supplier) for n in ("가", "나"))
    until = {"reason": "supplier_out", "until_on": "2027-01-10"}
    bell.post("/api/holds", {"product_ids": [held], **until})
    bell.post(f"/api/products/{stopped}/stop")
    assert run(29, 9) == run(29, 15) == []


def test_held_but_ordered_elsewhere(bell, at, run):
    """보류한 상품도 다른 곳에서 산 것은 알린다. 보내기 전과 예정일이 지난 뒤 모두."""
    at(29, 8)
    usual, other = bell.supplier("가"), bell.supplier("나")
    product = bell.product(stock=20, supplier=usual)
    until = {"reason": "supplier_out", "until_on": "2027-01-20"}
    bell.post("/api/holds", {"product_ids": [product], **until})
    plans = bell.get(f"/api/plans?product_ids={product}&supplier_id={other}")
    qty = plans["items"][0]["order_qty"]
    item = {"product_id": product, "seen_qty": qty, "seen_basis": "moved", "qty": qty}
    order = bell.post("/api/orders/approve", {"supplier_id": other, "items": [item]})
    assert run(29, 9) == ["아직 주문을 안 보낸 상품이 1개 있어요"]
    bell.ordered(order)  # 5일 뒤인 1월 3일에 온다
    assert run(MON, 9) == [urgent(1)]  # 0개인데 도착했는지 답하지 않았다
    assert run(date(2027, 1, 5), 9) == []


def test_waiting_for_late_order_is_not_refilled(bell, at, run):
    """물건이 안 와서 계속 0개면 급하다고 또 알리지 않고, 도착했는지 묻는다."""
    at(29, 8)
    supplier = bell.supplier()
    product = bell.product(stock=10, supplier=supplier)
    assert run(29, 9) == [urgent(1)]
    lines = [{"product_id": product, "qty": 170}]
    bell.direct(supplier, lines, ordered_on="2026-12-29", due_on="2026-12-31")
    assert run(30, 9) == run(31, 9) == []
    assert run(date(2027, 1, 1), 9) == ["도착했는지 확인할 상품이 1개 있어요"]
    assert run(SAT, 9) == []


def test_turning_on_starts_tomorrow(shop, run, push):
    """켜자마자 울리지 않는다."""
    shop.product(supplier=shop.supplier())
    turn_on(shop)
    assert run(28, 16) == run(28, 16, 5) == []
    assert run(29, 9) == [due(1)]


def test_change_time(bell, at, run):
    """시간을 바꿔도 하루에 한 번만 온다."""
    at(29, 8)
    bell.product(supplier=bell.supplier())
    assert run(29, 9) == [due(1)]
    bell.patch("/api/notify", {"on": True, "hour": 14})
    assert run(29, 14) == []
    assert run(30, 9) == []
    assert run(30, 14) == [due(1)]
    bell.patch("/api/notify", {"on": True, "hour": 20})
    assert run(31, 19, 55) == []
    assert run(31, 20) == [due(1)]


def test_missed_bundle_goes_before_urgent(bell, at, run):
    """묶음이 밀려 있으면 묶음 먼저. 거기서 알린 급한 상품은 다음 실행에서 또 알리지 않는다."""
    at(29, 8)
    supplier = bell.supplier()
    bell.product("가", stock=10, supplier=supplier)
    calm = bell.product("나", stock=300, supplier=supplier)
    assert run(29, 15, 10) == [urgent(1)]
    bell.count(calm, 10)
    assert run(29, 15, 15) == [urgent(1)]  # 그 사이 새로 급해진 것만


def test_off(bell, at, run):
    """끄면 보내지 않지만 계산은 한다. 다시 켜면 급한 것을 처음 알린다."""
    at(29, 8)
    bell.product(stock=20, supplier=bell.supplier())
    bell.patch("/api/notify", {"on": False})
    assert run(30, 9) == []
    assert [row.computed_on.day for row in bell.rows(Suggestion)] == [30]
    bell.patch("/api/notify", {"on": True})
    assert run(31, 9) == [urgent(1)]


def test_no_key(bell, at, monkeypatch, push):
    """푸시 키가 없어도 서버와 계산은 돌고, 보내기만 건너뛴다."""
    monkeypatch.setattr(settings, "vapid_private_key", "")
    assert bell.get("/api/me")["notify"]["public_key"] is None
    at(29, 8)
    bell.product(stock=10, supplier=bell.supplier())
    at(29, 9)
    assert jobs.run() == "계산 1곳, 보냄 0건, 실패 0건"
    assert push == []
    assert len(bell.rows(Suggestion)) == 1
    assert not bell.rows(Product)[0].urgent_told  # 못 알렸으면 알렸다고 적지 않는다


def test_log_out(bell, at, run, db):
    """로그아웃한 기기에는 보내지 않고, 구독도 지운다."""
    at(29, 8)
    bell.product(supplier=bell.supplier())
    assert bell.http.post("/api/auth/logout").status_code == 204
    assert run(29, 9) == []
    assert db.scalars(devices(bell.me.workspace_id)).all() == []


def test_same_phone_other_account(open_shop, at, run, push):
    """같은 휴대폰에서 다른 계정으로 들어가면, 앞 계정의 알림은 그 휴대폰에 오지 않는다."""
    a, b = open_shop(1), open_shop(2)
    turn_on(a)
    turn_on(b)  # 같은 구독 주소
    assert [shop.get("/api/me")["notify"]["devices"] for shop in (a, b)] == [0, 1]
    at(29, 8)
    a.product(supplier=a.supplier())
    assert run(29, 9) == []
    b.product(stock=10, supplier=b.supplier())
    assert run(30, 9) == [urgent(1)]


def test_shops_do_not_mix(open_shop, at, run, push):
    """사업장마다 자기 상품만 세어 자기 기기로만 보낸다."""
    a, b = open_shop(1), open_shop(2)
    turn_on(a, "a")
    turn_on(b, "b", hour=10)
    at(29, 8)
    a.product(supplier=a.supplier())
    supplier = b.supplier()
    for name in ("가", "나"):
        b.product(name, supplier=supplier)
    run(29, 9)
    run(29, 10)
    assert [(name, text) for name, text, _ in push] == [("a", due(1)), ("b", due(2))]


def test_two_devices(open_shop, at, run, push):
    """휴대폰과 PC에서 켜면 둘 다 받는다."""
    phone, pc = open_shop(1), open_shop(1)
    turn_on(phone, "phone")
    turn_on(pc, "pc")
    at(29, 8)
    pc.product(supplier=pc.supplier())
    run(29, 9)
    assert [name for name, _, _ in push] == ["phone", "pc"]
    assert pc.get("/api/me")["notify"]["devices"] == 2


@pytest.mark.parametrize("meanwhile", ["other-account", "off", "log-out", "night"])
def test_second_device_is_checked_again(open_shop, at, monkeypatch, push, meanwhile):
    """첫 기기의 답을 기다리는 동안 바뀐 것이 있으면 둘째 기기에는 보내지 않는다."""
    phone, pc, other = open_shop(1), open_shop(1), open_shop(2)
    turn_on(phone, "phone")
    turn_on(pc, "pc")
    at(29, 8)
    pc.product(supplier=pc.supplier())
    sent = []

    def slow(subscription, text, ttl):
        sent.append((subscription["endpoint"].rsplit("/", 1)[1], ttl))
        if meanwhile == "other-account":
            other.send("PUT", "/api/push", address("pc"))
        elif meanwhile == "off":
            pc.patch("/api/notify", {"on": False})
        elif meanwhile == "log-out":
            assert pc.http.post("/api/auth/logout").status_code == 204
        else:
            at(29, 21)
        return True, 201

    monkeypatch.setattr(jobs, "send_push", slow)
    at(29, 20, 59)
    assert jobs.run() == "계산 1곳, 보냄 1건, 실패 0건"
    assert sent == [("phone", 60)]


@pytest.mark.parametrize(("answer", "left"), [(404, 0), (410, 0), (500, 1), ("Timeout", 1)])
def test_failed_push(bell, at, monkeypatch, answer, left):
    """없어진 기기(404, 410)만 지운다. 실패해도 그날 다시 보내지 않는다."""
    tries = []

    def fail(subscription, text, ttl):
        tries.append(text)
        return False, answer

    monkeypatch.setattr(jobs, "send_push", fail)
    at(29, 8)
    bell.product(supplier=bell.supplier())
    at(29, 9)
    assert jobs.run() == "계산 1곳, 보냄 0건, 실패 1건"
    assert jobs.run() == "계산 0곳, 보냄 0건, 실패 0건"
    assert len(tries) == 1
    assert bell.get("/api/me")["notify"]["devices"] == left


def test_gone_keeps_new_subscription(bell, monkeypatch, db):
    """보내는 사이 새로 등록한 구독은 옛 주소의 404로 지우지 않는다."""
    row = db.scalars(devices(bell.me.workspace_id)).one()
    until = clock.now() + timedelta(minutes=1)
    old = jobs.Outbox(bell.me.workspace_id, "문구", until, [(row.id, row.push)])
    db.rollback()

    def register_then_gone(*_):
        bell.send("PUT", "/api/push", address("new"))
        return False, 404

    monkeypatch.setattr(jobs, "send_push", register_then_gone)
    assert jobs.deliver(old) == [False]
    assert bell.get("/api/me")["notify"]["devices"] == 1


def test_broken_shop_does_not_stop_others(open_shop, at, push, monkeypatch):
    """한 곳에서 오류가 나도 다음 곳은 보낸다. 오류 난 곳은 다음 실행에서 다시 한다."""
    a, b = open_shop(1), open_shop(2)
    turn_on(a, "a")
    turn_on(b, "b")
    at(29, 8)
    for shop in (a, b):
        shop.product("비밀상품", supplier=shop.supplier("비밀상사"))
    real = jobs.refresh_suggestions

    def broken(db, workspace_id, today):
        if workspace_id == a.me.workspace_id:
            raise ValueError("비밀상품에서 오류")
        return real(db, workspace_id, today)

    monkeypatch.setattr(jobs, "refresh_suggestions", broken)
    at(29, 9)
    line = jobs.run()
    assert line == "계산 1곳, 보냄 1건, 실패 0건, 계산 못 한 곳 1곳(ValueError)"
    monkeypatch.setattr(jobs, "refresh_suggestions", real)
    assert jobs.run() == "계산 1곳, 보냄 1건, 실패 0건"
    assert [name for name, _, _ in push] == ["b", "a"]


def test_change_hour_keeps_alert_choice(shop):  # 시간만 고르면 받겠다는 답은 그대로 둔다
    saved = shop.patch("/api/notify", {"hour": 7})["notify"]  # 받을지 묻기 전에도 바꾼다
    assert (saved["on"], saved["hour"]) == (None, 7)
    shop.patch("/api/notify", {"on": False})  # 받지 않기로 고른 뒤에도 시간을 바꾼다
    saved = shop.patch("/api/notify", {"hour": 20})["notify"]
    assert (saved["on"], saved["hour"]) == (False, 20)
    shop.patch("/api/notify", {"on": True})  # 켠 뒤에는 다시 켜지도 끄지도 않는다
    saved = shop.patch("/api/notify", {"hour": 9})["notify"]
    assert (saved["on"], saved["hour"]) == (True, 9)
    shop.patch("/api/notify", {}, status=422)  # 고친 값이 하나는 있어야 한다


def test_settings(shop, push):
    """아직 안 물었으면 on이 비어 있다. 받을 수 있는 시간은 7시부터 20시까지다."""
    before = shop.get("/api/me")["notify"]
    assert (before["on"], before["hour"], before["devices"]) == (None, 9, 0)
    assert len(before["public_key"]) == 87  # 브라우저가 받는 모양의 공개 키
    assert shop.patch("/api/notify", {"on": False})["notify"]["on"] is False
    after = shop.patch("/api/notify", {"on": True, "hour": 20})["notify"]
    assert (after["on"], after["hour"]) == (True, 20)
    for hour in (6, 21):
        shop.patch("/api/notify", {"on": True, "hour": hour}, 422)
    assert [w.notify_hour for w in shop.rows(Workspace)] == [20]


def test_register_needs_login_and_known_server(shop, client):
    """로그인하지 않았거나 모르는 주소면 등록하지 않는다."""
    bad = {**address(), "endpoint": "https://127.0.0.1/a"}
    assert shop.send("PUT", "/api/push", bad, 400)["code"] == "BAD_PUSH_ADDRESS"
    key = {"Idempotency-Key": "12345678"}
    assert client.put("/api/push", json=address(), headers=key).status_code == 401
    assert client.patch("/api/notify", json={"on": True}, headers=key).status_code == 401
    assert shop.get("/api/me")["notify"]["devices"] == 0


def test_told_line_keeps_version(bell, at, run, db):
    """알렸다고 적어도 주문 줄의 번호는 그대로다."""
    at(29, 8)
    supplier = bell.supplier()
    product = bell.product(stock=300, supplier=supplier)
    lines = [{"product_id": product, "qty": 40}]
    bell.direct(supplier, lines, ordered_on="2026-12-29", due_on="2026-12-30")
    assert run(31, 9) == ["도착했는지 확인할 상품이 1개 있어요"]
    db.rollback()
    line = db.scalars(select(PurchaseOrderLine)).one()
    assert (line.version, line.due_told_on) == (1, date(2026, 12, 30))


def test_log_out_while_registering(shop, push):
    """등록이 기다리는 사이 로그아웃하면 끊은 로그인에 구독을 남기지 않는다."""
    answers = []
    headers = {"Idempotency-Key": "12345678"}
    register = lambda: answers.append(
        shop.http.put("/api/push", json=address(), headers=headers).status_code
    )
    with SessionLocal() as lock:
        lock_workspace(lock, shop.me.workspace_id)  # 등록이 여기서 기다리게 한다
        waiting = Thread(target=register)
        waiting.start()
        with SessionLocal() as db:
            blocked = text("SELECT count(*) FROM pg_stat_activity WHERE wait_event_type = 'Lock'")
            while not db.scalar(blocked):  # 로그인 확인을 지나 잠금 앞에 설 때까지
                db.rollback()
                sleep(0.01)
            log_out(db, shop.http.cookies.get(SESSION_COOKIE))
        lock.rollback()  # 잠금을 푼다
    waiting.join()
    assert answers == [401]
    assert shop.rows(LoginSession)[0].push is None


def test_two_accounts_register_same_phone(open_shop, push):
    """두 계정이 같은 구독 주소를 함께 등록해도 오류 없이 한 곳에만 남는다."""
    shops = [open_shop(1), open_shop(2)]
    with ThreadPoolExecutor(2) as pool:
        for _ in range(5):
            list(pool.map(lambda shop: shop.send("PUT", "/api/push", address()), shops))
    assert sum(shop.get("/api/me")["notify"]["devices"] for shop in shops) == 1


def test_bad_key_text(shop, push):
    """DB에 넣을 수 없는 글자가 든 키는 받지 않는다."""
    bad = {**address(), "keys": {"p256dh": "a\u0000", "auth": "b"}}
    shop.send("PUT", "/api/push", bad, 422)


def test_old_sales_file(bell, at, run):
    """27일까지의 판매 파일. 8일째인 1월 4일(월)에 한 번 알리고, 오늘 화면에도 보여 준다."""
    Files(bell).put([order(1, -1, 1)])  # 28일에 올렸다
    at(MON - timedelta(days=1), 10)
    assert bell.today()["old_sales"] is None  # 7일째
    text = "판매 자료가 오래됐어요. 새 파일을 올려 주세요"
    assert run(MON, 9) == [text]
    assert bell.today()["old_sales"] == {"channel": "smartstore", "days_old": 8}
    assert run(MON + timedelta(days=1), 9) == []


def test_oldest_shop_is_told(shop, set_day):
    """두 곳이면 더 묵은 곳을 알려 준다. 파일을 되돌렸거나 올린 적이 없으면 없다."""
    files = Files(shop)
    assert shop.today()["old_sales"] is None
    file = files.put([order(1, -9, 1)])
    files.put([["9", "컵", "", 1, day(-1), "배송완료"]], "coupang")
    assert shop.today()["old_sales"] == {"channel": "smartstore", "days_old": 9}
    files.undo(file)
    assert shop.today()["old_sales"] is None


def test_끝난_로그인과_요청_기록은_30일_뒤에_지운다(shop, at, push):
    """로그아웃하지 않고 알림을 받는 기기는 기간이 끝나도 남긴다."""
    at(29, 10)
    now = clock.now()
    edge, almost = now - timedelta(days=30), now - timedelta(days=30) + timedelta(seconds=1)
    ahead = now + timedelta(days=1)  # 아직 쓸 수 있는 로그인
    with SessionLocal() as db:
        mine = db.scalars(select(LoginSession)).one()  # 시험하는 사람의 로그인
        who = {"workspace_id": mine.workspace_id, "user_id": mine.user_id}
        db.add_all(
            LoginSession(**who, token_hash=name, expires_at=ends, revoked_at=out, push=to)
            for name, ends, out, to in [
                ("로그아웃 30일", ahead, edge, None),
                ("로그아웃 30일 전", ahead, almost, None),
                ("만료된 뒤 방금 로그아웃", edge, now, None),
                ("만료 30일", edge, None, None),
                ("만료 30일 전", almost, None, None),
                ("만료됐지만 알림 받음", edge, None, address("old")),
                ("알림 주소가 사라짐", edge, None, address("gone")),
            ]
        )
        db.add_all(
            RequestKey(
                **who, key=key, method="POST", path="/", body_hash="", response={}, created_at=made
            )
            for key, made in [("old-key-1", edge), ("new-key-1", almost)]
        )
        db.flush()
        # 푸시 서버가 없는 주소라고 답했을 때와 같은 방법으로 비운다
        gone = LoginSession.token_hash == "알림 주소가 사라짐"
        db.execute(update(LoginSession).where(gone).values(push=None))
        db.commit()
        kept = mine.token_hash

    jobs.run()

    with SessionLocal() as db:
        assert set(db.scalars(select(LoginSession.token_hash))) == {
            kept, "로그아웃 30일 전", "만료된 뒤 방금 로그아웃", "만료 30일 전", "만료됐지만 알림 받음"
        }
        keys = set(db.scalars(select(RequestKey.key)))
        assert "new-key-1" in keys and "old-key-1" not in keys


def test_오래된_기록을_못_지워도_계산은_한다(shop, at, push, monkeypatch):
    """실패는 종류만 남기고 다음 일을 계속한다."""
    at(28, 9)
    turn_on(shop)

    def broken(db, now):
        raise RuntimeError("안에 적힌 내용")

    monkeypatch.setattr(jobs, "purge_old", broken)
    at(29, 9)
    line = jobs.run()
    assert line.startswith("계산 1곳") and line.endswith("오래된 기록 못 지움(RuntimeError)")
