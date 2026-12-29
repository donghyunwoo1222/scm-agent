import assert from "node:assert/strict"; // 값이 같은지 확인하는 도구
import { test } from "node:test"; // Node에 들어 있는 테스트 도구
import { asksOf, countedText, dayBody, dayText, dayTold, returnsBody, returnsTold } from "./todo.ts"; // 시험할 규칙
import type { TodoDay, TodoReturn } from "./types.ts"; // 서버가 주는 값의 모양

const AT = "2026-12-28T12:10:00Z"; // 한국 시간 저녁 9시 10분
const row = (id: number, part: Partial<TodoReturn> = {}): TodoReturn => ({ product_id: id, name: "머그컵", option_name: "화이트", count_id: 5, counted_on: "2026-12-28", counted_at: AT, qty: 3, kind: "return", ...part });
const day: TodoDay = { on: "2026-12-28", channel: "smartstore", items: [row(1, { qty: 10 }), row(2)] };

test("묻는 순서: 반품이 3개부터는 한 번에 묻고, 상품마다 다르면 하나씩 묻는다", () => {
  const keys = (n: number, each = false) => asksOf({ resell: [], returns: Array.from({ length: n }, (_, i) => row(i + 1)), days: [day] }, each).map((a) => a.key);
  assert.deepEqual(keys(2), ["return 1", "return 2", "2026-12-28 smartstore"]);
  assert.deepEqual(keys(3), ["all", "2026-12-28 smartstore"]);
  assert.equal(keys(15, true).length, 16);
  assert.deepEqual(asksOf({ resell: [], returns: [], days: [] }), []);
  const again = { product_id: 9, name: "컵", option_name: null, qty: 3, stopped_on: "2026-12-20" }; // 그만 팔았는데 다시 팔린 상품
  assert.deepEqual(asksOf({ resell: [again], returns: [row(1)], days: [] }).map((a) => a.key), ["resell 9", "return 1"]);
});

test("보낼 내용: 적지 않은 상품은 0개다", () => {
  assert.deepEqual(returnsBody([row(1, { kind: "exchange" })], { good: 2, sent: 3 }).items, [{ product_id: 1, kind: "exchange", seen_qty: 3, count_id: 5, good_qty: 2, sent_qty: 3, in_count: false }]);
  assert.deepEqual(dayBody(day, { 1: "4" }).items.map((i) => i.qty), [4, 0]);
});

test("문장: 센 때와 방금 한 답", () => {
  assert.equal(countedText([row(1)]), "12월 28일에 센 재고");
  assert.equal(countedText([row(1), row(2, { counted_on: "2026-12-29" })]), "마지막으로 센 재고");
  assert.equal(dayText(day), "스마트스토어, 12월 28일 저녁 9시쯤 센 상품 2개");
  assert.equal(dayText({ ...day, items: [row(1), row(2, { counted_at: "2026-12-28T03:00:00Z" })] }), "스마트스토어, 12월 28일에 센 상품 2개");
  assert.equal(dayText({ ...day, items: [row(1, { counted_at: null })] }), "스마트스토어, 12월 28일에 센 상품 1개"); // 재고 파일은 몇 시인지 모른다
  assert.equal(returnsTold([row(1)], { good: 2 }), "머그컵 화이트, 2개를 더했어요");
  assert.equal(returnsTold([row(1)], { good: 2, sent: 3 }), "머그컵 화이트, 3개를 빼고 2개를 더했어요");
  assert.equal(returnsTold([row(1)], { good: 0, sent: 3 }), "머그컵 화이트, 3개를 뺐어요");
  assert.equal(returnsTold([row(1), row(2)], { good: 0, inCount: true }), "상품 2개, 재고는 그대로예요");
  assert.equal(dayTold({ 1: "4", 2: "1" }), "더 팔린 5개를 재고에서 뺐어요");
  assert.equal(dayTold({}), "재고는 그대로예요");
});
