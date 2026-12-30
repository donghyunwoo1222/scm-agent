import assert from "node:assert/strict"; // 값이 같은지 확인하는 도구
import { beforeEach, mock, test } from "node:test"; // Node에 들어 있는 테스트 도구
import { ApiError, get, isCode, requestId, send, takeBack } from "./api.ts"; // 시험할 통신
import { clearAllDrafts, loadDraft, saveDraft } from "./draft.ts"; // 시험할 보관함
import { arrive, changeText, count, dotDay, emptyText, hasWeekend, leftText, monthDay, orderBy, reasonLine, salesRows, signed, soonText, totalText, warnText, won } from "./format.ts"; // 시험할 문장
import { makeGuard } from "./guard.ts"; // 시험할 두 번 누름 막기
import type { Item } from "./types.ts"; // 제안의 모양

// 브라우저 보관함을 흉내 낸다. 열쇠가 진짜처럼 객체의 칸으로 보인다
function fakeStorage(): Storage {
  const box = {} as Record<string, string>; // 넣은 것
  const hide = (value: unknown) => ({ value, enumerable: false }); // 함수는 목록에 안 보이게 한다
  return Object.defineProperties(box, {
    getItem: hide((k: string) => (Object.hasOwn(box, k) ? box[k] : null)),
    setItem: hide((k: string, v: string) => void (box[k] = v)),
    removeItem: hide((k: string) => void delete box[k]),
  }) as unknown as Storage;
}

const moved: string[] = []; // 옮겨 간 주소
beforeEach(() => {
  moved.length = 0; // 앞 시험의 기록을 비운다
  Object.assign(globalThis, {
    localStorage: fakeStorage(),
    sessionStorage: fakeStorage(),
    location: { pathname: "/orders/3", search: "?a=1", replace: (path: string) => moved.push(path) },
  });
});

// 서버의 답을 정해 준다. 보낸 요청 번호를 모아 돌려준다
function answer(...list: (Response | Error)[]) {
  const keys: string[] = []; // 보낸 요청 번호
  mock.method(globalThis, "fetch", async (_: string, init: RequestInit) => {
    keys.push((init.headers as Record<string, string>)?.["Idempotency-Key"]);
    const next = list.shift()!; // 차례대로 하나씩
    if (next instanceof Error) throw next; // 끊김
    return next;
  });
  return keys;
}
const refuse = (status: number, code: string, details: unknown = null) => Response.json({ error: { code, message: "안 돼요", details } }, { status }); // 서버의 거절

const MON = "2026-12-28"; // 월요일

test("금액: 모르는 가격을 0원으로 쓰지 않는다", () => {
  assert.equal(won(510000), "510,000원");
  assert.equal(won(null), "가격 모름");
  assert.equal(won(0), "0원"); // 정말 0원인 것은 0원이다
  assert.equal(totalText({ amount: 510000, unknown_count: 1 }), "510,000원 + 가격 모름 1개"); // N9
  assert.equal(totalText({ amount: 0, unknown_count: 3 }), "가격 모름");
  assert.equal(totalText({ amount: 510000, unknown_count: 0 }), "510,000원");
});

test("수량: 쉼표와 부호", () => {
  assert.equal(count(1200), "1,200개");
  assert.equal(signed(-50), "−50개");
  assert.equal(signed(1200), "+1,200개");
  assert.equal(signed(0), "0개");
  assert.equal(changeText(170, 150), "170개 → 150개");
  assert.equal(changeText(170, 0), "주문하지 않아도 돼요");
});

test("날짜: 월과 일", () => {
  assert.equal(monthDay("2027-01-02"), "1월 2일");
  assert.equal(dotDay("2026-12-28"), "12.28");
});

test("언제까지: 요일 7가지와 7일 뒤", () => {
  const days = ["28", "29", "30", "31"].map((d) => `2026-12-${d}`).concat(["2027-01-01", "2027-01-02", "2027-01-03", "2027-01-04"]);
  assert.deepEqual(
    days.map((d) => orderBy(d, MON)),
    ["오늘까지", "내일까지", "수요일까지", "목요일까지", "금요일까지", "토요일까지", "일요일까지", "1월 4일까지"],
  );
  assert.equal(orderBy("2026-12-20", MON), "오늘까지"); // 이미 늦었으면 오늘까지
});

test("언제 오나: 달력의 주로 말하고 멀면 날짜를 쓴다", () => {
  assert.equal(arrive("2027-01-04", MON), "오늘 주문하면 다음 주 월요일에 와요");
  assert.equal(arrive("2027-01-02", MON), "오늘 주문하면 토요일에 와요"); // 달이 바뀌어도 같은 주
  assert.equal(arrive("2026-12-29", MON), "오늘 주문하면 내일 와요");
  assert.equal(arrive("2027-01-05", "2027-01-01"), "오늘 주문하면 다음 주 화요일에 와요"); // 금요일에 주문
  assert.equal(arrive("2027-01-05", "2027-01-03"), "오늘 주문하면 다음 주 화요일에 와요"); // 일요일에 주문
  assert.equal(arrive("2027-01-27", MON), "오늘 주문하면 1월 27일 수요일에 와요"); // N85
});

test("언제 떨어지나, 다음에 언제 주문하나", () => {
  assert.equal(leftText(0, 0), "다 떨어졌어요");
  assert.equal(leftText(null, 0), "다 떨어졌어요"); // 안 팔리는 상품도 0개면 떨어진 것이다
  assert.equal(leftText(0, 5), "오늘 떨어져요");
  assert.equal(leftText(1, 10), "내일 떨어져요");
  assert.equal(leftText(5, 50), "5일 뒤 떨어져요");
  assert.equal(leftText(null, 50), "당분간 안 떨어져요");
  assert.deepEqual([null, 0, 1, 5].map(soonText), ["한참 뒤", "오늘", "내일쯤", "5일 뒤쯤"]);
  assert.deepEqual([1, 4].map(emptyText), ["하루쯤은", "4일쯤은"]);
});

test("계산 보기: 줄 이름과 먼저 알릴 말", () => {
  assert.equal(reasonLine({ kind: "until_arrival", days: 7, qty: 70 }, true), "물건이 오는 7일(주말 포함) 동안 팔 것");
  assert.equal(reasonLine({ kind: "after_arrival", days: 14, qty: 140 }), "온 뒤 2주 동안 팔 것");
  assert.equal(reasonLine({ kind: "safety", days: 3, qty: 30 }), "늦게 올 때를 위한 3일치");
  assert.equal(hasWeekend("2027-01-04", 7), true); // 월요일부터 월요일까지
  assert.equal(hasWeekend("2027-01-01", 4), false); // 화·수·목·금
  // 하루 10개, 재고 50개, 7일 뒤 도착
  const item = { stockout_on: "2027-01-02", arrival_on: "2027-01-04", stock_expected: 50, empty_days: 2, shortage: null, unconfirmed_qty: 0 } as Item;
  assert.equal(warnText(item), "지금 있는 50개는 오기 전에 다 팔려요. 오늘 주문해도 2일쯤은 팔 물건이 없어요");
  assert.equal(warnText({ ...item, stockout_on: "2027-01-04", empty_days: 0 }), ""); // 오는 날까지 버티면 말이 없다
  const late = { arrives_on: "2027-01-19", days: 22, qty: 170, empty_days: 14 }; // 오는 물건을 기다리다 빈다
  assert.equal(warnText({ ...item, empty_days: 0, shortage: late }), "170개가 22일 뒤에 와서 그 전에 14일쯤 비어요");
  assert.deepEqual(salesRows({ daily_text: "하루 10개", source: "assumed", places: [] }), [{ label: "하루 판매량", value: "10개", note: "직접 알려 주신 값" }]);
});

test("요청 번호: 끊기면 다시 쓰고, 성공하거나 거절되면 버린다", async () => {
  const body = { name: "컵받침" }; // 보낼 내용
  const keys = answer(new TypeError("끊김"), new Response("고장", { status: 502 }), Response.json({ ok: true }), refuse(409, "DUPLICATE_PRODUCT"), Response.json({ ok: true }));
  await assert.rejects(send("POST", "/api/products", body), (e) => isCode(e, "OFFLINE")); // 1. 끊겼다
  await assert.rejects(send("POST", "/api/products", body), (e) => isCode(e, "SERVER_DOWN")); // 2. 서버가 고장 났다
  await send("POST", "/api/products", body); // 3. 성공했다
  await assert.rejects(send("POST", "/api/products", body), (e) => isCode(e, "DUPLICATE_PRODUCT")); // 4. 거절했다
  await send("POST", "/api/products", body); // 5. 다시 눌렀다
  assert.equal(keys[0], keys[1]); // 저장됐는지 모르니 같은 번호
  assert.equal(keys[1], keys[2]);
  assert.equal(new Set(keys).size, 3); // 성공한 뒤와 거절된 뒤에는 새 번호
});

test("요청 번호: 내용이 달라지거나 오래되면 새로 만든다", () => {
  const slot = "key:POST /api/orders/approve"; // 승인
  const at = Date.parse("2026-12-28T09:00:00+09:00"); // 처음 누른 때
  const minute = 60 * 1000; // 1분
  const first = requestId(slot, "가", at);
  assert.equal(requestId(slot, "가", at + 9 * minute), first); // 9분 뒤에도 같다
  assert.notEqual(requestId(slot, "가", at + 11 * minute), first); // 11분 뒤에는 새 번호
  const second = requestId(slot, "가", at);
  assert.notEqual(requestId(slot, "나", at), second); // 내용이 다르면 새 번호
  const direct = "key:POST /api/orders/direct"; // 직접 적은 주문
  const written = requestId(direct, "가", at);
  assert.equal(requestId(direct, "가", at + 14 * 60 * minute), written); // 그날 밤 11시에도 같다
  assert.notEqual(requestId(direct, "가", at + 16 * 60 * minute), written); // 다음 날 새벽에는 새 번호
});

test("409: 덧붙인 내용을 그대로 꺼낸다", async () => {
  answer(refuse(409, "PLAN_CHANGED", [{ product_id: 1, before: 170, now: 150 }]));
  await assert.rejects(send("POST", "/api/orders/approve", {}), (e) => isCode(e, "PLAN_CHANGED") && e.status === 409 && (e.details as { now: number }[])[0].now === 150);
});

test("401: 보던 주소를 적어 두고 로그인 화면으로 간다", async () => {
  answer(refuse(401, "LOGIN_REQUIRED"));
  await assert.rejects(get("/api/orders/3"), ApiError);
  assert.deepEqual(moved, ["/login"]);
  assert.equal(takeBack(), "/orders/3?a=1"); // 로그인 뒤 돌아갈 곳
  assert.equal(takeBack(), null); // 한 번만 쓴다
});

test("두 번 누름: 하는 중이거나 끝난 지 0.5초 안이면 버린다", async () => {
  let clock = 1000; // 시험용 시계
  let done = 0; // 실제로 한 횟수
  const guard = makeGuard(() => clock);
  const first = guard.run(async () => void done++); // 첫 번째 누름
  await guard.run(() => done++); // 하는 중에 또 눌렀다
  await first;
  assert.equal(done, 1);
  clock += 499;
  await guard.run(() => done++); // 아직 이르다
  assert.equal(done, 1);
  clock += 1;
  await guard.run(() => done++); // 0.5초가 지났다
  assert.equal(done, 2);
  guard.release(); // 숫자판을 눌렀다
  await guard.run(() => done++); // 바로 받는다
  assert.equal(done, 3);
  guard.release();
  await assert.rejects(guard.run(() => Promise.reject(new Error("실패")))); // 실패해도
  guard.release();
  await guard.run(() => done++); // 잠긴 채로 남지 않는다
  assert.equal(done, 4);
});

test("보관함: 계정과 날짜를 나누고 로그아웃하면 지운다", () => {
  saveDraft("a", "수량", { 1: 90 }, MON);
  assert.deepEqual(loadDraft("a", "수량", MON), { 1: 90 });
  assert.equal(loadDraft("a", "수량", "2026-12-29"), null); // 날짜가 바뀌면 버린다
  assert.equal(loadDraft("b", "수량", MON), null); // 다른 계정에는 없다
  requestId("key:POST /api/x", "", 0); // 요청 번호도 하나 만든다
  localStorage.setItem("other", "1"); // 우리 것이 아닌 값
  clearAllDrafts();
  assert.deepEqual(Object.keys(localStorage), ["other"]);
  localStorage.setItem("draft:a:깨짐", "{"); // 읽을 수 없는 내용
  assert.equal(loadDraft("a", "깨짐"), null);
});
