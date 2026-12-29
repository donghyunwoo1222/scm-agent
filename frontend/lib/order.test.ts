import assert from "node:assert/strict"; // 값이 같은지 확인하는 도구
import { test } from "node:test"; // Node에 들어 있는 시험 도구
import { addDays, approveBody, asksByOrder, daysBetween, editOf, EMPTY, forget, nextPlace, nextStep, noteOf, picksOf, rowTotal, shortText, totalOf } from "./order.ts"; // 시험할 함수들
import type { Item, Today, TodayGroup } from "./types.ts"; // 서버가 주는 값의 모양

// 하루 10개, 재고 50개라서 170개를 제안한 상품 (정답 예시 N1)
const item = (more: Partial<Item> = {}) =>
  ({ product_id: 1, group_id: 1, name: "텀블러", option_name: null, needs_short_name: false, basis: "due", order_qty: 170, unit_price: 3000, stock_expected: 50, incoming_qty: 0, unconfirmed_qty: 0, shortage: null, days_left: 5, urgent: false, ...more }) as Item;
// 곧 주문할 상품이 하나 있는 거래처 (정답 예시 N59)
const group = (more: Partial<TodayGroup> = {}) => ({ supplier: { id: 7, name: "하늘상사" }, items: [item()], soon: [item({ product_id: 2, order_qty: 90, basis: "soon" })], ...more }) as TodayGroup;
const today = (more: Partial<Today>) => ({ groups: [], arriving: [], ask_due: [], ...more }) as unknown as Today;

test("곧 주문할 상품은 직접 넣어야 주문에 들어간다", () => {
  assert.deepEqual(picksOf(group(), EMPTY).map((p) => p.qty), [170]);
  assert.deepEqual(picksOf(group(), { ...EMPTY, added: [2] }).map((p) => p.qty), [170, 90]);
  assert.deepEqual(picksOf(undefined, EMPTY), []); // 이 거래처에 주문할 것이 없다
});

test("고친 수량으로 합계를 다시 세고, 0개는 뺀다", () => {
  assert.equal(totalOf(picksOf(group(), { ...EMPTY, qty: { 1: 200 } })).amount, 600_000);
  assert.deepEqual(picksOf(group(), { ...EMPTY, qty: { 1: 0 } }), []);
});

test("가격을 모르면 0원으로 치지 않고 따로 센다", () => {
  const picks = picksOf(group({ items: [item(), item({ product_id: 3, unit_price: null })] }), EMPTY);
  assert.deepEqual(totalOf(picks), { amount: 510_000, unknown_count: 1 });
});

test("상품에서 고친 단가를, 이 화면에서 잘못 적었던 단가가 덮지 않는다", () => {
  const wrong = { ...EMPTY, price: { 1: 500 } }; // 5,000원을 500원으로 잘못 적었다
  assert.equal(picksOf(group({ items: [item({ unit_price: null })] }), wrong)[0].price, 500); // 아직 이것밖에 모른다
  const [fixed] = picksOf(group({ items: [item({ unit_price: 5000 })] }), wrong); // 상품 화면에서 고쳤다
  assert.equal(fixed.price, 5000);
  assert.equal("unit_price" in approveBody(7, [fixed]).items[0], false); // 옛 단가를 보내지 않는다
});

test("최소 주문 금액: N74는 90,000원 모자라고, 가격을 모르면 확실하지 않다", () => {
  const minimum = { amount: 600_000, short_by: 90_000 } as TodayGroup["minimum"];
  assert.match(shortText(minimum, { amount: 510_000, unknown_count: 0 })!, /90,000원 모자라요/);
  assert.match(shortText(minimum, { amount: 510_000, unknown_count: 1 })!, /확실하지 않아요/);
  assert.equal(shortText(minimum, { amount: 600_000, unknown_count: 0 }), null); // 딱 맞으면 말하지 않는다
  assert.equal(shortText(null, { amount: 0, unknown_count: 0 }), null); // 적어 둔 금액이 없다
});

test("글을 만들기 전에 이름, 가격 순서로 묻고, 가격을 모르면 어떤 글을 만들지 고를 때까지 묻는다", () => {
  const picks = picksOf(group({ items: [item({ needs_short_name: true, unit_price: null })] }), EMPTY);
  assert.equal(nextStep("하루살림", picks), "names");
  assert.equal(nextStep("하루살림", picks, true), "prices"); // 이름은 방금 물었다
  assert.equal(nextStep("하루살림", picks, true, true), null); // 가격을 모른 채 만들 글을 골랐다
  const known = picksOf(group({ items: [item({ unit_price: null })] }), { ...EMPTY, price: { 1: 500 } }); // 가격을 적었다
  assert.equal(nextStep("하루살림", known), null); // 물을 것이 없으면 화면이 하나도 늘지 않는다
  assert.equal(nextStep(null, picksOf(group(), EMPTY)), "names"); // 가게 이름을 모른다
});

test("승인할 때 화면에 보인 수량을 함께 보내고, 가격은 새로 적은 것만 보낸다", () => {
  const picks = picksOf(group({ items: [item(), item({ product_id: 3, unit_price: null })] }), { ...EMPTY, qty: { 1: 200 }, price: { 3: 500 } });
  assert.deepEqual(approveBody(7, picks), {
    supplier_id: 7,
    asks_price: false,
    items: [
      { product_id: 1, seen_qty: 170, seen_basis: "due", qty: 200 },
      { product_id: 3, seen_qty: 170, seen_basis: "due", qty: 170, unit_price: 500 },
    ],
  });
});

test("상품 줄은 고친 것, 비는 날, 늦는 물건 순서로 알린다", () => {
  assert.equal(noteOf(item(), 200).note, "제안은 170개였어요");
  assert.deepEqual(noteOf(item(), 1700), { note: "제안은 170개였어요. 10배가 넘는데 맞나요?", hot: true }); // 0을 하나 더 눌렀다
  assert.equal(noteOf(item(), 0).note, "0개라서 주문하지 않아요");
  assert.deepEqual(noteOf(item({ shortage: { empty_days: 14 } as Item["shortage"] })), { note: "오는 물건 전에 14일쯤 비어요", hot: true }); // N88
});

test("주문이 끝난 상품만 지운다", () => {
  const draft = { ...EMPTY, qty: { 1: 200, 3: 5 }, added: [2, 4], changed: [{ name: "텀블러", text: "170개→180개" }] };
  assert.deepEqual(forget(draft, [1, 2], true), { qty: { 3: 5 }, added: [4], price: {}, changed: [] });
  assert.deepEqual(forget(draft, [1]).added, [2, 4]); // 수량만 달라졌으면 넣은 것은 그대로다
});

test("다음 거래처로 가고, 없으면 오늘 화면으로 간다", () => {
  assert.equal(nextPlace(today({ groups: [group()] }), 7), "/"); // 방금 끝낸 곳은 다시 가지 않는다
  assert.equal(nextPlace(today({ groups: [group()] })), "/order/7");
  assert.equal(nextPlace(today({ groups: [group(), group({ supplier: null })] }), 7), "/order/new"); // 거래처를 정할 상품이 남았다
});

test("도착을 물을 물건만 주문마다 묶는다", () => {
  const found = asksByOrder(today({ arriving: [{ order_id: 1 }, { order_id: 2 }] as Today["arriving"], ask_due: [{ order_id: 2, line_id: 5 }] as Today["ask_due"] }));
  assert.deepEqual(found.map((a) => [a.order.order_id, a.lines.length]), [[2, 1]]);
});

test("날짜는 해가 바뀌어도 맞게 센다", () => {
  assert.equal(addDays("2026-12-28", 5), "2027-01-02");
  assert.equal(daysBetween("2026-12-28", "2027-01-02"), 5);
});

test("목록의 금액: 가격을 모르는 상품이 있으면 몇 가지인지 함께 적는다", () => {
  assert.deepEqual(rowTotal({ amount: 510_000, unknown_count: 0 }, "텀블러"), { right: "510,000원", note: "텀블러" });
  assert.deepEqual(rowTotal({ amount: 510_000, unknown_count: 1 }, "텀블러 외 1가지"), { right: "510,000원", note: "텀블러 외 1가지, 1가지는 가격 모름" });
  assert.equal(rowTotal({ amount: 0, unknown_count: 1 }, "텀블러").right, "가격 모름"); // 0원이라고 하지 않는다
});

test("보낸 뒤 고치기: 받은 25개보다 줄일 수 없고, 똑같으면 끝낸다 (N26)", () => {
  const line = { qty: 40, unit_price: 3000, received_qty: 25 }; // 40개 가운데 25개를 받았다
  const edit = (qty: string) => editOf(line, { qty, price: null });
  assert.deepEqual([edit("24").body, edit("24").label], [null, "이미 25개를 받아서 그보다 줄일 수 없어요"]);
  assert.deepEqual([edit("25").body, edit("25").label], [{ qty: 25 }, "25개로 끝내기"]);
  assert.deepEqual([edit("26").body, edit("26").label], [{ qty: 26 }, "저장"]);
  assert.deepEqual([edit("").body, edit("0").body], [null, null]); // 빈칸과 0개는 저장하지 않는다
});

test("보낸 뒤 고치기: 바뀐 칸만 보내고 전 숫자를 알린다", () => {
  const line = { qty: 100, unit_price: 3000, received_qty: 0 };
  assert.deepEqual(editOf(line, { qty: "80", price: null }), { body: { qty: 80 }, label: "저장", done: "100개에서 80개로 고쳤어요" });
  assert.deepEqual(editOf(line, { qty: "100", price: "2800" }).body, { unit_price: 2800 }); // 같은 수량은 보내지 않는다
  assert.equal(editOf(line, { qty: "80", price: "2800" }).done, "100개에서 80개로, 한 개 3,000원에서 2,800원으로 고쳤어요");
  assert.equal(editOf({ ...line, unit_price: null }, { qty: null, price: "2800" }).done, "가격 모름에서 2,800원으로 고쳤어요");
  assert.equal(editOf(line, { qty: null, price: null }).body, null); // 달라진 것이 없다
  assert.equal(editOf(line, { qty: "80", price: "" }).body, null); // 알던 가격을 지울 수는 없다
  assert.deepEqual(editOf({ ...line, unit_price: 2500 }, { qty: "80", price: null }).body, { qty: 80 }); // 그 사이 바뀐 가격은 건드리지 않는다
});
