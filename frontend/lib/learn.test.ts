import assert from "node:assert/strict"; // 맞는지 확인하는 도구
import { test } from "node:test"; // Node에 들어 있는 시험 도구
import { basisText } from "./format.ts"; // 자료 기준
import { cardText, learnedText } from "./learn.ts"; // 시험할 문장

const trip = { evidence: "batch:1", from: 5, to: 8, arrived_on: "2027-01-02", skips_weekends: false }; // 토요일에 온 주문

test("걸린 날을 묻고, 주말을 빼고 셌으면 그렇다고 말한다", () => {
  const card = cardText({ ...trip, kind: "late" });
  assert.deepEqual([card.text, card.no], ["이번에는 8일 걸렸어요. 앞으로 8일로 계산할까요?", "이번만 늦었어요"]);
  assert.match(cardText({ ...trip, kind: "late", to: 11, skips_weekends: true }).text, /^이번에는 주말 빼고 11일/);
});

test("주말은 요일을 말하고, 날수까지 바뀔 때만 덧붙인다", () => {
  const card = cardText({ ...trip, kind: "weekend" });
  assert.deepEqual([card.text, card.note], ["토요일에 왔네요. 주말에도 와요?", "토·일도 넣어 8일로 셀게요"]);
  assert.equal(cardText({ ...trip, kind: "weekend", to: 5 }).note, undefined);
});

test("판매량은 어림값이라고 말한다", () => {
  const sales = { kind: "sales", evidence: "count:3", from: [10, 1], to: [4, 1], from_text: "하루 10개", to_text: "하루 4개" } as const;
  assert.equal(cardText({ ...sales, from: [10, 1], to: [4, 1] }).text, "다시 세어 보니 하루 4개쯤 팔렸어요(어림값). 하루 10개를 4개로 바꿀까요?");
  assert.match(cardText({ ...sales, from: [10, 1], to: [1, 30], to_text: "한 달에 1개" }).text, /하루 10개를 한 달에 1개로/);
});

test("다시 센 재고로 배운 판매량은 직접 알려 준 값이라고 하지 않는다", () => {
  const item = { data_as_of: "2027-01-02", daily_text: "하루 4개", source: "assumed" } as const;
  assert.match(basisText(item), /직접 알려 주신 값/);
  assert.match(basisText({ ...item, learned: { answer_id: 1, kind: "sales", before_qty: 170 } }), /다시 센 재고로 어림한 값/);
});

test("계산 보기에 전 값을 남기고, 때가 아니었으면 개수를 지어내지 않는다", () => {
  assert.match(learnedText({ answer_id: 1, kind: "sales", before_qty: 1170 }, 58), /^파는 양.*전에는 1,170개였어요$/);
  assert.match(learnedText({ answer_id: 1, kind: "late", before_qty: 170 }, 170), /전에도 170개였어요$/);
  assert.match(learnedText({ answer_id: 1, kind: "late", before_qty: null }, 150), /아직 주문할 때가 아니었어요$/);
});
