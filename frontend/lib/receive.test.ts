import assert from "node:assert/strict"; // 맞는지 확인하는 도구
import { test } from "node:test"; // Node에 들어 있는 시험 도구
import { answer, freshDraft, gapText, makeSaver, openDraft, rebase } from "./receive.ts"; // 시험할 규칙
import type { Order, OrderLine } from "./types.ts"; // 서버가 주는 값의 모양

const TODAY = "2026-12-29"; // 고정한 오늘
// 시험에 쓸 주문 줄과 주문. 필요한 칸만 채운다
const line = (id: number, part: Partial<OrderLine> = {}) => ({ id, version: 1, status: "ordered", qty: 40, received_qty: 0, remaining_qty: 40, ...part }) as OrderLine;
const order = (...lines: OrderLine[]) => ({ id: 7, lines }) as Order;

test("처음에는 남은 수량을 채워 두고 하나도 확인하지 않는다", () => {
  const draft = freshDraft(order(line(1, { remaining_qty: 15 }), line(2, { status: "received" })), TODAY);
  assert.deepEqual(draft, { arrived_on: TODAY, lines: [{ id: 1, version: 1, arrived_qty: 15, rejected_qty: 0, checked: false, in_count: null }], extras: [] });
});

test("이어 셀 때는 휴대폰에 남은 것이 먼저고, 주문이 바뀌었으면 새로 센다", () => {
  const now = order(line(1));
  const phone = { ...freshDraft(now, TODAY), arrived_on: null }; // 서버에 못 보낸 것
  const server = freshDraft(now, "2026-12-28"); // 서버에 저장한 것
  assert.equal(openDraft(now, TODAY, phone, server), phone);
  assert.equal(openDraft(now, TODAY, null, server), server);
  assert.deepEqual(openDraft(order(line(1, { version: 2 })), TODAY, phone, null).arrived_on, TODAY); // 번호가 다르면 버린다
  assert.equal(openDraft(order(line(1), line(2)), TODAY, phone).lines.length, 2); // 줄이 늘었으면 버린다
});

test("주문이 바뀌어도 내가 확인한 수량은 남긴다", () => {
  const draft = freshDraft(order(line(1), line(2)), TODAY);
  draft.lines[0] = { ...draft.lines[0], arrived_qty: 35, rejected_qty: 2, checked: true, in_count: true, count_id: 3 };
  const next = rebase(draft, order(line(1, { version: 5 }), line(2, { version: 4, remaining_qty: 10 })));
  assert.deepEqual(next.lines[0], { id: 1, version: 5, arrived_qty: 35, rejected_qty: 2, checked: true, in_count: null }); // 전에 한 답은 지운다
  assert.deepEqual([next.lines[1].arrived_qty, next.lines[1].checked], [10, false]); // 안 센 줄은 새로 채운다
});

test("되돌린 도착은 적었던 수량으로 다시 연다", () => {
  const extras = [{ product_id: null, name: "잘못 온 컵", qty: 3, keep: false }]; // 돌려보낼 상품
  const arrival = { arrived_on: null, lines: [{ id: 1, version: 1, arrived_qty: 25, rejected_qty: 2, checked: true, in_count: true, count_id: 3 }], extras };
  const draft = rebase(arrival, order(line(1, { version: 3 })));
  assert.deepEqual([draft.lines[0].arrived_qty, draft.lines[0].version, draft.lines[0].checked], [25, 3, true]);
  assert.equal(draft.arrived_on, null); // 온 날을 몰랐으면 오늘로 바꾸지 않는다. 바꾸면 이미 센 물건을 또 더한다
  assert.deepEqual(draft.extras, extras);
});

test("주문과 다른 점만 말한다", () => {
  assert.equal(gapText(40, 40, 0), "");
  assert.equal(gapText(40, 25, 2), "15개 덜 왔어요, 불량 2개"); // N16
  assert.equal(gapText(40, 45, 0), "5개 더 왔어요");
  assert.equal(gapText(40, 45, 1, "set"), "5세트 더 왔어요, 불량 1세트"); // 세트로 세는 상품
  assert.equal(gapText(40, 0, 0), "안 왔어요");
});

test("센 재고에 들어 있는지의 답은 물은 상품에만 적는다", () => {
  const draft = { ...freshDraft(order(line(1), line(2)), TODAY), extras: [{ product_id: 9, name: "머그컵", qty: 3, keep: true }] };
  const next = answer(draft, [{ line_id: 1, product_id: 5, counted: 50, count_id: 11 }, { line_id: null, product_id: 9, counted: 5, count_id: 12 }], false);
  assert.deepEqual(next.lines.map((l) => [l.in_count, l.count_id]), [[false, 11], [null, undefined]]);
  assert.deepEqual([next.extras[0].in_count, next.extras[0].count_id], [false, 12]);
});

test("빠르게 여러 번 눌러도 하나씩 보내고 마지막 것이 남는다", async () => {
  const sent: number[] = []; // 서버에 간 순서
  let free = () => {}; // 첫 요청의 답을 늦춘다
  const save = makeSaver((n: number) => (sent.push(n), n === 1 ? new Promise<void>((done) => (free = done)) : Promise.resolve()));
  const first = save(1);
  assert.deepEqual([await save(2), await save(3)], [false, false]); // 먼저 보내던 쪽이 이어서 보낸다
  free();
  assert.equal(await first, true);
  assert.deepEqual(sent, [1, 3]); // 2는 보낼 필요가 없다
});

test("저장에 실패하면 알리고, 다시 보낼 수 있다", async () => {
  let down = true; // 인터넷이 끊겼는지
  const save = makeSaver(async () => {
    if (down) throw new Error("끊김");
  });
  await assert.rejects(save(1));
  down = false;
  assert.equal(await save(1), true);
});
