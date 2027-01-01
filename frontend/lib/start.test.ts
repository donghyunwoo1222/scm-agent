import assert from "node:assert/strict"; // 값이 같은지 확인하는 도구
import { test } from "node:test"; // Node에 들어 있는 테스트 도구
import { changes, clashes, isFromFile, missing, nextSpot, nextStep, openSpot, resumeSpot, toRows, withBlank, type DraftRow } from "./start.ts"; // 시험할 규칙
import type { Product } from "./types.ts"; // 상품의 모양

const TODAY = "2026-12-29"; // 시험에서 쓰는 오늘
const row = (name: string, sold: string, stock: string, more: Partial<DraftRow> = {}): DraftRow => ({ name, sold, stock, unit: 7, ...more }); // 적은 줄
const saved = (id: number, name: string, sold: number, counted: number | null, more: Partial<Product> = {}) =>
  ({ id, name, display_name: name, option_name: null, sales_qty: sold, sales_days: 7, status: "active", stock: counted === null ? null : { counted, counted_on: TODAY }, ...more }) as Product; // 저장된 상품

test("첫 화면에서 갈 곳", () => {
  assert.equal(nextStep(null, []), "/start"); // 상품이 없다
  assert.equal(nextStep(null, [{ status: "active" }]), "/start/lead"); // 며칠 걸리는지 모른다
  assert.equal(nextStep(5, [{ status: "active" }]), null); // 다 답했다
  assert.equal(nextStep(5, [{ status: "stopped" }]), "/start"); // 파는 상품이 없다
});

test("적기 순서: 이름 → 파는 양 → 재고 → 다음 줄", () => {
  const rows = withBlank([row("텀블러 검정", "70", "")]); // 한 줄을 적으면 빈 줄이 생긴다
  assert.equal(rows.length, 2);
  assert.deepEqual(nextSpot(rows, { at: 0, f: "name" }), { at: 0, f: "sold" });
  assert.deepEqual(nextSpot(rows, { at: 0, f: "sold" }), { at: 0, f: "stock" });
  assert.deepEqual(nextSpot(rows, { at: 0, f: "stock" }), { at: 1, f: "name" }); // 재고를 비워도 넘어간다
});

test("적기 순서: 덜 적은 줄이 있으면 거기부터 간다", () => {
  const rows = withBlank([row("텀블러", "", "50"), row("머그컵", "56", "60")]);
  assert.deepEqual(nextSpot(rows, { at: 1, f: "stock" }), { at: 0, f: "sold" });
  assert.deepEqual(openSpot(rows), { at: 0, f: "sold" }); // 다시 열어도 같은 자리
  assert.equal(missing([row("컵", "7", ""), row(" 컵 ", "7", "")], 1), "name"); // 같은 이름은 다시 적는다
  assert.equal(missing([row("", "7", "")], 0), "name"); // 이름을 지웠으면 다시 묻는다
});

test("다시 열기: 적던 상품의 재고가 비었으면 거기부터 이어 적는다", () => {
  const first = row("텀블러", "70", "50"); // 다 적은 줄
  assert.deepEqual(resumeSpot(withBlank([first, row("머그컵", "56", "")])), { at: 1, f: "stock" });
  assert.deepEqual(resumeSpot(withBlank([first])), { at: 1, f: "name" });
  assert.deepEqual(resumeSpot(withBlank([row("머그컵", "56", "", { id: 2 })])), { at: 1, f: "name" }); // 안 센 채로 저장한 상품은 다시 묻지 않는다
  assert.deepEqual(resumeSpot(withBlank([])), { at: 0, f: "name" }); // 처음 온 사람
});

test("저장할 것: 새 상품만 있으면 한 번에 보내고, 빈 재고는 0이 아니라 안 보낸다", () => {
  const { adds, edits, counts } = changes(withBlank([row(" 텀블러 ", "70", "50"), row("컵받침", "63", "")]), [], TODAY);
  assert.deepEqual(adds, [
    { name: "텀블러", sales_qty: 70, sales_days: 7, shelf_qty: 50 },
    { name: "컵받침", sales_qty: 63, sales_days: 7 },
  ]);
  assert.deepEqual([edits, counts], [[], []]);
});

test("첫 설정에서 새 세트의 답과 이미 정한 세트의 단위를 재고와 함께 보낸다", () => {
  const setAnswer = { unit: "set" as const }; // 세트로 센다는 답
  const fresh = row("컵 2입", "35", "50", { setAnswer }); // 처음 적은 재고
  const later = row("컵 2입", "35", "", { setAnswer }); // 재고를 나중에 셀 때
  const old = saved(1, "컵 2입", 35, null, { set_rule: { unit: "set", per_sale: 1, hint: 2, pending: false, incoming: [] } }); // 이미 답한 상품
  assert.deepEqual(changes([fresh], [], TODAY).adds[0].set_answer, setAnswer);
  assert.equal(changes([later], [], TODAY).adds[0].set_answer, undefined);
  assert.equal(changes([fresh], [old], TODAY).counts[0].seen_unit, "set");
});

test("저장할 것: 저장된 상품은 달라진 칸만 보낸다", () => {
  const products = [saved(1, "텀블러", 70, 50), saved(2, "머그컵", 56, null), saved(3, "접시", 35, 30)];
  assert.deepEqual(changes(toRows(products, TODAY), products, TODAY), { again: [], edits: [], counts: [], adds: [] }); // 그대로면 보낼 것이 없다
  const rows = [row("텀블러 검정", "10", "50", { id: 1, unit: 1 }), row("머그컵", "56", "60", { id: 2 }), row("접시", "35", "30")]; // 접시는 답을 못 받아 번호가 없다
  assert.deepEqual(changes(rows, products, TODAY), {
    again: [],
    edits: [{ id: 1, body: { name: "텀블러 검정", sales_qty: 10, sales_days: 1 } }],
    counts: [{ product_id: 2, shelf_qty: 60, unshipped_qty: 0 }],
    adds: [],
  });
});

test("저장할 것: 지웠던 상품을 다시 적으면 새로 넣지 않고 다시 판다", () => {
  const products = [{ ...saved(1, "텀블러", 70, 50), status: "stopped" as const }];
  assert.deepEqual(changes([row("텀블러", "70", "40")], products, TODAY), { again: [1], edits: [], counts: [{ product_id: 1, shelf_qty: 40, unshipped_qty: 0 }], adds: [] });
  assert.deepEqual(changes([row("머그컵", "56", "")], products, TODAY).again, []); // 안 적은 상품은 되살리지 않는다
});

test("저장할 것: 맞다고 답한 재고만 확인 표시를 붙인다", () => {
  assert.equal(changes([row("컵", "35", "500", { sure: "500" })], [], TODAY).adds[0].confirm_unusual, true);
  assert.equal(changes([row("컵", "35", "900", { sure: "500" })], [], TODAY).adds[0].confirm_unusual, undefined); // 답한 뒤 고쳤으면 다시 묻는다
});

test("새 상품 더하기: 이미 파는 상품과 이름이 같으면 막아서 기존 값을 지킨다", () => {
  const products = [saved(1, "텀블러", 70, 50), saved(2, "머그컵", 56, 60, { option_name: "흰색" }), saved(3, "접시", 35, 30, { status: "stopped" })];
  assert.equal(clashes(row(" 텀블러 ", "", ""), products, TODAY), true); // 이름만 적었을 때부터 막는다
  assert.equal(clashes(row("텀블러", "70", "40"), products, TODAY), true); // 재고만 달라도 덮어쓰게 된다
  assert.equal(clashes(row("머그컵 흰색", "7", ""), products, TODAY), true); // 화면에는 같은 이름으로 보인다
  assert.equal(clashes(row("보온병", "7", ""), [saved(4, "스테인리스 진공 보온병", 7, 5, { display_name: "보온병" })], TODAY), true); // 짧은 이름과 같다
  assert.equal(clashes(row("접시", "35", "30"), products, TODAY), false); // 안 파는 상품은 다시 판다
  assert.equal(clashes(row("컵받침", "7", ""), products, TODAY), false);
  assert.equal(clashes(row("", "", ""), products, TODAY), false); // 맨 아래 빈 줄
});

test("새 상품 더하기: 저장됐는데 답을 못 받고 다시 눌러도 막히지 않는다", () => {
  const products = [saved(1, "텀블러", 70, 50), saved(2, "컵받침", 63, null)]; // 방금 누른 것이 이미 들어갔다
  const rows = [row("텀블러", "70", "50"), row("컵받침", "63", "")];
  assert.deepEqual(rows.map((r) => clashes(r, products, TODAY)), [false, false]);
  assert.deepEqual(changes(rows, products, TODAY), { again: [], edits: [], counts: [], adds: [] }); // 또 넣지도 않는다
});

test("저장할 것: 그만 팔던 상품은 전에 센 수와 같아도 다시 센 재고로 넣는다", () => {
  const old = (counted_on: string) => [{ ...saved(1, "텀블러", 70, 50), status: "stopped" as const, stock: { counted: 50, counted_on } as Product["stock"] }];
  assert.equal(changes([row("텀블러", "70", "50")], old("2026-10-29"), TODAY).counts.length, 1); // 두 달 전 50개다
  assert.equal(changes([row("텀블러", "70", "50")], old(TODAY), TODAY).counts.length, 0); // 방금 센 것은 또 넣지 않는다
});

test("재고: 어제 센 수량은 채우지 않고, 오늘 같은 수를 적으면 새로 센 것으로 넣는다", () => {
  const products = [saved(1, "텀블러", 70, 50, { stock: { counted: 50, counted_on: "2026-12-28", expected: 40 } as Product["stock"] })];
  assert.equal(toRows(products, TODAY)[0].stock, ""); // 어제 50개는 오늘 40개로 계산된다
  assert.deepEqual(changes(toRows(products, TODAY), products, TODAY).counts, []); // 안 적으면 그대로 둔다
  assert.equal(changes([{ ...toRows(products, TODAY)[0], stock: "50" }], products, TODAY).counts.length, 1);
});

test("직접 적기: 판매 파일로 넣은 상품과 이름이 같으면 막아서 판매량을 지킨다", () => {
  const file = (id: number, name: string, more: Partial<Product> = {}) => saved(id, name, 0, null, { sales_qty: null, sales_days: null, ...more }); // 파일로 넣은 상품
  const products = [file(1, "행주"), file(2, "머그컵", { option_name: "흰색" }), saved(3, "텀블러", 70, 50), file(4, "접시", { status: "stopped" })];
  assert.equal(isFromFile(row(" 행주 ", "3", ""), products), true);
  assert.equal(isFromFile(row("머그컵 흰색", "3", ""), products), true); // 화면에는 같은 이름으로 보인다
  assert.equal(isFromFile(row("텀블러", "80", ""), products), false); // 직접 적은 상품은 고칠 수 있다
  assert.equal(isFromFile(row("접시", "3", ""), products), false); // 안 파는 상품은 다시 판다
  assert.equal(isFromFile(row("", "", ""), products), false); // 맨 아래 빈 줄
});
