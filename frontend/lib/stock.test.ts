import assert from "node:assert/strict"; // 맞는지 확인하는 도구
import { test } from "node:test"; // Node에 들어 있는 시험 도구
import { byLeft, calmText, groupAlike, lastMonths, orderState, stockLine } from "./stock.ts"; // 시험할 규칙
import type { OrderSummary, Product, StockRow } from "./types.ts"; // 서버가 주는 값의 모양

// 시험에 쓸 상품, 내역, 주문. 필요한 칸만 채운다
const product = (display_name: string, expected = 50, days_left: number | null = 5) => ({ display_name, option_name: null, days_left, reorder_point: 80, stock: { expected } }) as Product;
const row = (part: Partial<StockRow>) => ({ on: "2026-12-29", kind: "sale_estimate", change: -10, stock_after: 40, order_id: null, note: null, ...part }) as StockRow;
const past = (on: string, status: OrderSummary["status"], amount: number, unknown_count = 0, id = 1) => ({ on, status, supplier: { id, name: "하늘상사" }, total: { amount, unknown_count } }) as OrderSummary;

test("먼저 떨어지는 상품이 앞에 온다", () => {
  const list = [product("당분간", 900, null), product("닷새", 50, 5), product("없음", 0, null), product("내일", 10, 1)];
  assert.deepEqual(byLeft(list).map((p) => p.display_name), ["없음", "내일", "닷새", "당분간"]);
});

test("비슷한 이름끼리 묶고 큰 묶음부터 보여 준다", () => {
  const groups = groupAlike(["유리 물병", "청소 솔", "진공 텀블러", "유리 뚜껑", "큰 텀블러", "주전자", "작은 텀블러"].map((n) => product(n)));
  assert.deepEqual(groups.map((g) => [g.word, g.items.length]), [["텀블러", 3], ["유리", 2], ["그 밖", 2]]);
});

test("요즘 안 팔린 상품은 이름이 비슷해도 맨 뒤에 따로 모은다", () => {
  const still = ["옛 텀블러", "겨울 텀블러", "낡은 텀블러"].map((n) => ({ ...product(n), reorder_point: 0 })); // 하루 0개
  const groups = groupAlike([...still, product("큰 텀블러"), product("작은 텀블러"), product("주전자")]);
  assert.deepEqual(groups.map((g) => [g.word, g.items.length]), [["텀블러", 2], ["그 밖", 1], ["요즘 안 팔린 상품", 3]]);
  const pending = { ...product("양말 2개 세트"), reorder_point: null, set_rule: { pending: true } } as Product; // 낱개인지 세트인지 아직 모른다
  assert.equal(groupAlike([pending])[0].word, "그 밖"); // 안 팔린 상품으로 부르지 않는다
});

test("예상 판매와 실제 기록을 구분한다", () => {
  assert.deepEqual([stockLine(row({ stock_unit: "set" })).right, stockLine(row({ stock_unit: "set" })).rightNote], ["−10세트", "40세트"]); // 세트로 세는 상품
  assert.deepEqual(stockLine(row({})), { title: "예상 판매", note: "실제 기록이 아니라 계산이에요", right: "−10개", rightTone: "sub", rightNote: "40개" });
  assert.equal(stockLine(row({ kind: "receipt", change: 38, note: "불량 2개" })).note, "불량 2개");
  assert.equal(stockLine(row({ kind: "receipt", change: 40, stock_after: null })).rightNote, "아직 안 셌어요"); // 0개가 아니다
});

test("센 재고는 계산과 얼마나 달랐는지 말한다", () => {
  const counted = (change: number | null) => stockLine(row({ kind: "count", change }));
  assert.deepEqual([counted(null).right, counted(null).note], ["", "이 숫자부터 계산해요"]);
  assert.deepEqual([counted(0).right, counted(0).note], ["그대로", "계산과 같았어요"]);
  assert.deepEqual([counted(-3).right, counted(-3).note], ["−3개", "계산보다 3개 적었어요"]);
});

test("일부만 온 주문은 오는 중에서 보인다", () => {
  assert.deepEqual(orderState({ status: "ordered", partly_received: true }), { text: "일부 도착했어요", tone: "ac", filter: "오는 중" });
  assert.equal(orderState({ status: "cancelled", partly_received: false }).filter, undefined); // 전체에서만 보인다
});

test("최근 3개월은 이 거래처에 실제로 한 주문만 센다", () => {
  const orders = [past("2026-12-29", "ordered", 510_000), past("2026-12-01", "received", 90_000, 1), past("2026-12-20", "approved", 1), past("2026-12-20", "cancelled", 1), past("2026-09-29", "received", 1), past("2026-12-20", "received", 1, 0, 2)];
  assert.deepEqual(lastMonths(orders, 1, "2026-12-29"), { times: 2, total: { amount: 600_000, unknown_count: 1 } });
});

test("모르는 상품이 있으면 주문할 것이 없다고 단정하지 않는다", () => {
  assert.equal(calmText(64, 64, 0).title, "오늘은\n주문할 것이 없어요");
  assert.equal(calmText(64, 20, 0).title, "센 상품 중에는\n주문할 것이 없어요");
  assert.equal(calmText(64, 20, 0).sub, "아직 안 센 44개는 주문할 때를 몰라요");
  assert.equal(calmText(64, 0, 0).title, "재고를 적으면\n주문할 때를 알려 드려요");
  assert.equal(calmText(0, 0, 2).title, "판매 파일을 올리면\n주문할 때를 알려 드려요"); // 파일을 모두 되돌렸다
  assert.equal(calmText(3, 3, 2).sub, "판매량을 모르는 2개는 주문할 때를 몰라요");
});
