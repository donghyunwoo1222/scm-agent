import assert from "node:assert/strict"; // 값이 같은지 확인하는 도구
import { test } from "node:test"; // Node에 들어 있는 시험 도구
import { waitingText } from "./order.ts"; // 안 끝난 주문을 알리는 말
import { boughtTotal, NO_RESULT, resultBody, resultLines, type Result } from "./result.ts"; // 시험할 규칙
import type { OrderLine, Today } from "./types.ts"; // 서버가 주는 값의 모양

const line = (id: number, qty: number, unit_price: number | null, status = "approved") => ({ id, version: 1, qty, unit_price, status }) as OrderLine;
const LINES = [line(1, 300, 500), line(2, 100, 1200), line(3, 170, null)]; // 정답 예시: 수세미, 행주, 텀블러(가격 모름)
const fill = (lines: Result["lines"], more: Partial<Result> = {}): Result => ({ ...NO_RESULT, lines, ...more });

test("처음에는 모두 샀어요이고, 가격 모름은 0원으로 치지 않는다", () => {
  assert.deepEqual(boughtTotal(resultLines(LINES, NO_RESULT)), { amount: 270_000, unknown_count: 1 });
  assert.deepEqual(boughtTotal(resultLines(LINES, fill({ 3: { unit_price: 3000 } }))), { amount: 780_000, unknown_count: 0 });
});

test("산 상품만 고친 수량으로 더하고, 고친 것만 서버에 보낸다", () => {
  const result = fill({ 1: { qty: 200 }, 2: { answer: "skip" }, 3: { answer: "later" } }, { due: "2027-01-06" });
  const lines = resultLines(LINES, result);
  assert.deepEqual(boughtTotal(lines), { amount: 100_000, unknown_count: 0 });
  assert.deepEqual(resultBody(lines, result), {
    lines: [
      { id: 1, version: 1, answer: "bought", qty: 200 },
      { id: 2, version: 1, answer: "skip" },
      { id: 3, version: 1, answer: "later" },
    ],
    ordered_on: null,
    due_on: "2027-01-06",
  });
});

test("글에서 이미 뺀 상품은 묻지 않는다", () => {
  assert.deepEqual(resultLines([...LINES, line(4, 10, 100, "cancelled")], NO_RESULT).map((l) => l.id), [1, 2, 3]);
});

test("가격을 묻는 중인 주문은 안 보낸 글이라고 말하지 않는다", () => {
  const w = (asks_price: boolean, unknown_count = 1) => ({ asks_price, total: { amount: 0, unknown_count }, supplier: { id: 7, name: "하늘상사" } }) as Today["waiting"][number];
  assert.equal(waitingText([w(false)]).title, "하늘상사에게 아직 안 보냈어요");
  assert.equal(waitingText([w(true)]).title, "하늘상사에게 가격 묻는 중");
  assert.equal(waitingText([w(true, 0)]).title, "하늘상사 주문이 남아 있어요"); // 가격은 다 들었다
  assert.equal(waitingText([w(false), w(false)]).title, "아직 안 보낸 글 2개");
  assert.equal(waitingText([w(true), w(false)]).title, "아직 안 끝난 주문 2개");
});
