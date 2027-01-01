import assert from "node:assert/strict"; // 값이 같은지 확인하는 도구
import { test } from "node:test"; // Node에 들어 있는 테스트 도구
import { begin, link, putRows, setColumn, stepsOf, stockBody, toLink, unansweredSets, type StockWork } from "./stockFile.ts"; // 시험할 규칙
import type { Product, StockCheck } from "./types.ts"; // 서버가 주는 값의 모양

const goods = [
  { id: 1, status: "active", stock: null },
  { id: 2, status: "active", stock: { counted_on: "2026-12-28" } },
  { id: 3, status: "active", stock: { counted_on: "2026-12-20" } },
] as Product[]; // 안 센 상품, 어제 센 상품, 9일 전에 센 상품
const row = (key: number, product_id: number | null, like_id: number | null = null) => ({ key, name: `이름${key}`, option_name: "", qty: key * 10, product_id, like_id });
const columns = { product: "상품명", option: null, stock: "재고" };
const work = (...rows: StockCheck["rows"] & {}): StockWork => begin("", [], columns, { columns: [], picked: columns, rows, skipped: 0, twice: 0, stopped: 0 });

test("순서: 물을 것이 없는 단계는 건너뛴다", () => {
  assert.deepEqual(stepsOf(work(row(1, 1))), ["pick", "when", "ready"]);
  assert.deepEqual(stepsOf({ ...work(row(1, null)), hasUnsent: true }), ["pick", "links", "when", "unsent", "ready"]);
  assert.deepEqual(stepsOf(begin("", [], columns, null)).slice(0, 2), ["pick", "columns"]);
});

test("잇기: 권하는 것이 먼저이고, 답하기 전에는 넣지 않는다. 한 상품은 한 줄에만 잇는다", () => {
  const start = work(row(1, null), row(2, null, 1));
  assert.deepEqual(toLink(start).map((r) => r.key), [2, 1]);
  assert.equal(putRows(start, goods).put.length, 0);
  const both = link(link(start, 2, 1), 1, 1); // 같은 상품을 두 줄에 골랐다
  assert.deepEqual(putRows(both, goods).put.map((r) => r.qty), [10]);
});

test("넣을 것: 고른 날보다 뒤에 센 상품은 그대로 두고, 같은 날이면 바꾼다", () => {
  const start = { ...work(row(1, 1), row(2, 2), row(3, 3)), on: "2026-12-27" };
  const { put, kept } = putRows(start, goods);
  assert.deepEqual([put.map((r) => r.product.id), kept.map((p) => p.id)], [[1, 3], [2]]);
  assert.equal(putRows({ ...start, on: "2026-12-28" }, goods).kept.length, 0);
  assert.deepEqual(putRows({ ...start, later: [1] }, goods).kept.map((p) => p.id), [1, 2]); // 서버가 알려 준 상품은 다시 보내지 않는다
  assert.deepEqual(putRows({ ...start, drop: [1] }, goods).put.map((r) => r.product.id), [3]);
});

test("보낼 내용: 안 보낸 주문은 '네'라고 했을 때만 뺀다", () => {
  const start = { ...work(row(5, 1)), on: "2026-12-27", out: { 1: "3" }, sure: [1] };
  const item = { product_id: 1, shelf_qty: 50, unshipped_qty: 3, confirm_unusual: true };
  assert.deepEqual(stockBody({ ...start, hasUnsent: true }, goods), { counted_on: "2026-12-27", items: [item] });
  assert.equal(stockBody({ ...start, hasUnsent: false }, goods).items[0].unshipped_qty, 0);
});

test("칸 고치기: 재고 칸이 바뀌면 다시 묻고, 다른 칸이면 답을 둔다", () => {
  const start = { ...work(row(1, 1)), on: "2026-12-27", hasUnsent: false };
  const answers = (now: StockWork) => [now.on, now.hasUnsent]; // 언제 셌는지, 안 보낸 주문이 있는지
  assert.deepEqual(answers(setColumn(start, "stock", "실재고")), [null, null]);
  assert.deepEqual(answers(setColumn(start, "stock", "재고")), ["2026-12-27", false]);
  assert.deepEqual(answers(setColumn(start, "option", "색상")), ["2026-12-27", false]);
});

test("세트는 보낼 줄에서만 묻고 첫 답과 기존 단위를 함께 보낸다", () => {
  const group = [ // 한 줄은 처음 답하고, 다른 줄은 이미 단위가 있다
    { ...goods[0], set_rule: { pending: true, hint: null, unit: null, per_sale: null, incoming: [] } },
    { ...goods[2], set_rule: { pending: false, hint: 2, unit: "set" as const, per_sale: 1, incoming: [] } },
  ];
  const start = { ...work(row(1, 1), row(3, 3)), on: "2026-12-27" }; // 파일에서 센 두 줄
  assert.deepEqual(unansweredSets(start, group), [1]); // 처음 묻는 상품
  assert.deepEqual(unansweredSets({ ...start, drop: [1] }, group), []); // 넣지 않는 줄은 묻지 않는다
  assert.deepEqual(unansweredSets({ ...start, setAnswers: { 1: { unit: "piece" } } }, group), [1]); // 낱개 수가 필요하다
  const answer = { unit: "piece" as const, per_sale: 3 }; // 재고를 센 실제 단위
  const ready = { ...start, setAnswers: { 1: answer } }; // 파일에 적힌 수량의 단위를 확인한다
  assert.deepEqual(unansweredSets(ready, group), []); // 이제 넣을 수 있다
  assert.equal(stockBody(ready, group).items[0].set_answer, answer); // 첫 답을 재고와 같이 보낸다
  assert.equal(stockBody(ready, group).items[1].seen_unit, "set"); // 화면을 연 뒤 바뀌었는지 확인한다
});
