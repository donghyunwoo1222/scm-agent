import assert from "node:assert/strict"; // 값이 같은지 확인하는 도구
import { mock, test } from "node:test"; // Node에 들어 있는 테스트 도구
import { upload } from "./api.ts"; // 시험할 통신
import { salesRows, soldText, sourceText } from "./format.ts"; // 시험할 문장
import { answerPair, changeRow, countRows, FIELDS, freshCount, lastText, link, merge, nextStep, pairsOf, periodText, pickColumn, putBody, readyTitle, start, stepsOf, toLink, type Work } from "./sales.ts"; // 시험할 규칙
import type { Place, Product, SalesCheck, SalesCounts } from "./types.ts"; // 서버가 주는 값의 모양

const COUNTS: SalesCounts = { new: 42, same: 18, cancelled: 3, returned: 2, exchanged: 0, unpaid: 0, unknown: 0, unreadable: 0 }; // 설계의 예시
const COLUMNS = { order: "상품주문번호", product: "상품명", option: "옵션정보", qty: "수량", date: "결제일", status: ["주문상태"] };
const place = (part: Partial<Place>): Place => ({ channel: "smartstore", basis: "measured", daily_text: "하루 10개", days: 30, last_on: "2026-12-27", days_old: 1, ...part });
const product = (id: number, places: Place[] = []) => ({ id, status: "active", places }) as unknown as Product;
const NEW = { key: 0, name: "스텐 텀블러", option_name: "검정", qty: 300, product_id: null, renamed_from: null, like_id: null }; // 처음 보는 상품

// 서버의 확인 답
function check(part: object = {}): SalesCheck {
  return {
    columns: [{ name: "상품주문번호", private: false }],
    picked: COLUMNS,
    confirmed: true,
    period: { from_on: "2026-11-28", to_on: "2026-12-27" },
    changed: true,
    counts: COUNTS,
    asks: [],
    gaps: [],
    items: [],
    goods: [],
    goods_count: 0,
    ask_places: false,
    seen: "가",
    ...part,
  } as SalesCheck;
}
// 파일 하나를 확인한 상태
const work = (part: object = {}, askColumns = false): Work => ({ ...merge(start("smartstore", { data: "", saved_on: null }, check()), check(part)), askColumns });

test("파일 보내기: 이 기기에 아무것도 적지 않고 준 번호를 쓴다", async () => {
  const wrote: string[] = []; // 보관함에 적은 것
  const box = { getItem: () => null, removeItem: () => {}, setItem: (k: string) => wrote.push(k) };
  Object.assign(globalThis, { localStorage: box, sessionStorage: box });
  const sent: RequestInit[] = []; // 보낸 요청
  mock.method(globalThis, "fetch", async (_: string, init: RequestInit) => {
    sent.push(init);
    if (sent.length === 1) throw new TypeError("끊김"); // 처음에는 끊긴다
    return Response.json({ file_id: 1 });
  });
  const told = mock.fn(); // 왼쪽 목록에 알린 횟수
  Object.assign(globalThis, { dispatchEvent: told });
  await assert.rejects(upload("/api/sales/files", { data: "홍길동" }, "번호"));
  await upload("/api/sales/files", { data: "홍길동" }, "번호");
  await upload("/api/sales/check", { data: "홍길동" });
  assert.deepEqual(wrote, []);
  assert.equal(told.mock.callCount(), 1); // 끊겼거나 확인만 했으면 알리지 않는다
  assert.deepEqual(sent.map((i) => (i.headers as Record<string, string>)["Idempotency-Key"]), ["번호", "번호", undefined]);
});

test("화면 순서: 물을 것이 있을 때만 보여 준다", () => {
  const free = [product(1)]; // 아직 안 이은 상품
  assert.deepEqual(stepsOf(work(), free), ["pick", "ready"]); // 다음 주부터
  assert.deepEqual(stepsOf(work({ period: null }), free), ["pick", "columns"]); // 칸을 못 찾았다
  const gaps = [{ from_on: "2026-12-03", to_on: "2026-12-08" }];
  const all = work({ asks: [{ text: "특별처리", count: 3 }], items: [NEW], gaps }, true); // 모두 물어야 하는 파일
  assert.deepEqual(stepsOf(all, free), ["pick", "columns", "status", "links", "gaps", "ready"]);
  assert.deepEqual(stepsOf(work({ changed: false, items: [NEW], gaps }), free), ["pick", "ready"]); // 이미 넣은 파일
  assert.equal(nextStep(all, free, "columns"), "status");
  assert.equal(nextStep(all, free, "status"), "status"); // 답할 것이 남았다
  const answered = merge({ ...all, statuses: { 특별처리: "sold" } }, check({ items: [NEW], gaps })); // 답한 뒤
  assert.equal(nextStep(answered, free, "status"), "links");
  assert.equal(answered.asked.length, 1); // 되돌아가 고칠 수 있게 남는다
  assert.equal(nextStep(answered, free, "ready"), "gaps"); // 넣다가 다시 확인했는데 안 답한 기간이 있다
  assert.equal(nextStep({ ...answered, gaps: { "2026-12-03~2026-12-08": false } }, free, "ready"), "ready");
  assert.equal(nextStep(work({ period: null }), free, "columns"), "columns"); // 아직도 못 찾았으면 그대로
});

test("잇기: 이을 상품이 남았을 때만 묻고, 모두 취소된 상품은 묻지 않는다", () => {
  const items = [NEW, { ...NEW, key: 1, name: "머그컵", product_id: 7 }, { ...NEW, key: 2, name: "접시", qty: 0 }];
  const w = work({ items });
  assert.deepEqual(toLink(w, [product(1), product(7)]).map((i) => i.key), [0]);
  assert.deepEqual(toLink(w, [product(7)]), []); // 이름이 같아 저절로 이은 상품뿐이다
  assert.deepEqual(toLink(w, [product(1, [place({})])]), []); // 이미 이 쇼핑몰과 이었다
  assert.equal(toLink(w, [product(1, [place({ basis: "missing", last_on: null })])]).length, 1); // 판다고만 했고 파일은 없었다
  assert.equal(freshCount(w), 1);
  const linked = link(w, NEW, 1); // 텀블러에 잇는다
  assert.equal(freshCount(linked), 0);
  assert.deepEqual(putBody(linked).links, [{ key: 0, product_id: 1 }, { key: 1, product_id: 7 }, { key: 2, product_id: null }]);
  assert.equal(freshCount(link(linked, NEW, null)), 1); // 새 상품으로 되돌렸다
});

test("칸: 꼭 필요한 칸은 바꾸기만 하고, 옵션과 상태는 뺄 수 있다", () => {
  assert.equal(pickColumn(COLUMNS, "qty", "구매수").qty, "구매수");
  assert.equal(pickColumn(COLUMNS, "qty", "수량").qty, "수량");
  assert.equal(pickColumn(COLUMNS, "option", "옵션정보").option, null);
  assert.deepEqual(pickColumn(COLUMNS, "status", "클레임상태").status, ["주문상태", "클레임상태"]);
  assert.deepEqual(pickColumn(COLUMNS, "status", "주문상태").status, []);
  assert.deepEqual(FIELDS.filter((f) => f.must).map((f) => f.key), ["product", "qty", "date", "order"]);
});

test("파일 문장: 기간, 건수, 달라진 상품", () => {
  assert.equal(periodText({ from_on: "2026-12-03", to_on: "2026-12-08" }), "12월 3일부터 8일까지");
  assert.equal(periodText({ from_on: "2026-12-30", to_on: "2027-01-03" }), "12월 30일부터 1월 3일까지");
  assert.equal(readyTitle(COUNTS, 2), "새 주문 42건\n새 상품 2개");
  assert.equal(readyTitle({ ...COUNTS, new: 0 }, 0), "새 주문은 없어요"); // 취소만 있는 파일
  assert.deepEqual(countRows(COUNTS).map((r) => `${r.title} ${r.right}`), ["이미 넣은 주문 18건", "취소한 주문 3건", "반품 2건"]); // 0건은 안 보인다
  assert.equal(lastText([{ channel: "smartstore", last_on: "2026-12-27", days_old: 1 }]), "스마트스토어 12월 27일까지");
  const before = { daily_text: "하루 7개", source: "assumed" as const, stock: 30 };
  const after = { daily_text: "하루 10개", source: "measured" as const, stock: 20 };
  const row = (b: object, a: object) => changeRow({ product_id: 1, name: "텀블러", option_name: null, before: { ...before, ...b }, after: { ...after, ...a } });
  assert.deepEqual(row({}, {}), { note: "하루 7개 → 10개, 실제 판매 기록", right: "20개", rightNote: "전에는 30개" });
  assert.equal(row({ daily_text: "판매량 모름", stock: null }, { stock: null }).note, "판매량 모름 → 하루 10개, 실제 판매 기록");
  assert.equal(row({ daily_text: "하루 10개" }, {}).note, "하루 10개, 실제 판매 기록");
});

test("판매량의 출처: 곳마다 실제 기록과 알려 주신 값을 나눈다", () => {
  const answered = place({ channel: "coupang", basis: "answered", last_on: null }); // 쿠팡은 파일이 없다
  const both = { daily_text: "하루 20개", source: "assumed" as const, places: [place({}), answered] }; // N107: 10 + 10
  assert.deepEqual(salesRows(both), [
    { label: "하루 판매량", value: "20개", note: undefined },
    { label: "스마트스토어", value: "하루 10개", note: "실제 판매 기록" },
    { label: "쿠팡", value: "하루 10개", note: "직접 알려 주신 값" },
  ]);
  const one = (part: Partial<Place>) => ({ daily_text: "하루 10개", source: "measured" as const, places: [place(part)] });
  assert.deepEqual(salesRows(one({})), [{ label: "하루 판매량", value: "10개", note: "실제 판매 기록" }]); // 한 곳이면 한 줄
  assert.equal(sourceText(one({ basis: "few_days", days: 7 })), "자료가 7일뿐이에요");
  assert.equal(sourceText(one({ basis: "before_stockout" })), "품절 전 판매량으로 계산했어요");
  const gone = place({ channel: "coupang", basis: "missing", last_on: null });
  assert.deepEqual(salesRows({ ...one({}), places: [place({}), gone] })[2], { label: "쿠팡", value: "자료 없음", note: "판 것은 빠졌어요" }); // 0으로 적지 않는다
  assert.equal(salesRows(one({ basis: "ask" })).length, 1); // 화면이 "품절 전에는 하루 몇 개 팔렸나요?"라고 묻는다
  assert.equal(salesRows({ daily_text: "판매량 모름", source: "assumed", places: [] })[0].value, "자료 없음");
  assert.equal(sourceText({ source: "recounted", places: [] }), "다시 센 재고로 어림한 값"); // 파일이 없으면 전과 같다
  assert.equal(soldText("판매량 모름"), "판매량을 몰라요");
});

test("이름이 바뀐 것 같은 상품: 상품마다 한 번 묻고 옵션을 함께 잇는다", () => {
  const olds = [1, 2].map((id) => ({ ...product(id, [place({})]), display_name: "스텐 텀블러" })); // 이미 이은 옛 옵션 두 개
  const items = [1, 2].map((id) => ({ ...NEW, key: id, name: "스텐 텀블러 신형", option_name: `옵션${id}`, renamed_from: id }));
  const w = work({ items: [...items, { ...NEW, key: 3, name: "접시" }] });
  assert.deepEqual(stepsOf(w, olds), ["pick", "renamed", "ready"]); // 이은 상품뿐이어도 묻는다
  const [row, ...more] = pairsOf(w, olds, "renamed_from");
  assert.deepEqual([row.name, row.from, row.items.length, row.same, more.length], ["스텐 텀블러 신형", "스텐 텀블러", 2, null, 0]);
  const yes = answerPair(w, row, true);
  assert.equal(pairsOf(yes, olds, "renamed_from")[0].same, true);
  assert.deepEqual(putBody(yes).links, [{ key: 1, product_id: 1 }, { key: 2, product_id: 2 }, { key: 3, product_id: null }]);
  const no = answerPair(yes, row, false); // 답을 바꿨다
  assert.equal(pairsOf(no, olds, "renamed_from")[0].same, false);
  assert.equal(freshCount(no), 3);
  assert.deepEqual(toLink(w, [product(9)]).map((i) => i.key), [3]); // 두 번 묻지 않는다
});

test("이름 짐작이 틀렸으면 다른 상품에 이을 수 있다", () => {
  const old = { ...product(1, [place({})]), display_name: "접시" }; // 앱이 짐작한 상품
  const mug = { ...product(2), display_name: "머그" }; // 진짜 같은 상품. 아직 안 이었다
  const item = { ...NEW, name: "도자기 컵", renamed_from: 1 };
  const w = work({ items: [item] });
  const no = answerPair(w, pairsOf(w, [old, mug], "renamed_from")[0], false); // "새 상품이에요"
  assert.deepEqual(stepsOf(no, [old, mug]), ["pick", "renamed", "links", "ready"]);
  const picked = link(no, item, 2); // 머그에 이었다
  assert.deepEqual(toLink(picked, [old, mug]), [item]); // 고른 뒤에도 목록에 남는다
  assert.equal(pairsOf(picked, [old, mug], "renamed_from")[0].same, false); // 앞 화면에서 "같은 상품"으로 보이지 않는다
  const yes = answerPair(w, pairsOf(w, [old, mug], "renamed_from")[0], true);
  assert.deepEqual(toLink(yes, [old, mug]), []); // 두 번 묻지 않는다
});

test("같은 것 같은 상품: 이름마다 한 번 묻고, 안 답한 것은 새 상품이 된다", () => {
  const mine = [1, 2, 3].map((id) => ({ ...product(id), display_name: id < 3 ? "스텐 텀블러" : "접시" })); // 스마트스토어 상품
  const items = [1, 2, 3].map((id) => ({ ...NEW, key: id, name: id < 3 ? "보온 텀블러" : "도자기 접시", option_name: `옵션${id}`, like_id: id }));
  const w = work({ items });
  assert.deepEqual(stepsOf(w, mine), ["pick", "alike", "ready"]); // 같은 것을 두 화면에서 묻지 않는다
  const [cup, plate] = pairsOf(w, mine, "like_id");
  assert.deepEqual([cup.items.length, cup.same, plate.same], [2, null, null]);
  const yes = answerPair(w, cup, true);
  assert.deepEqual(putBody(yes).links.map((l) => l.product_id), [1, 2, null]); // 확인하기 전에는 합치지 않는다
  assert.deepEqual(stepsOf(answerPair(yes, plate, false), mine), ["pick", "alike", "links", "ready"]); // 짐작이 틀렸으면 직접 고를 수 있다
});

test("합쳐서 뺀 상품과 이름이 같으면 몰래 잇지 않고 묻는다", () => {
  const gone = { ...product(1), status: "stopped", display_name: "보온 텀블러" } as Product; // 합쳐서 목록에서 뺀 상품
  const mine = { ...product(2), display_name: "스텐 텀블러" };
  const item = { ...NEW, name: "보온 텀블러", product_id: 1 };
  assert.deepEqual(toLink(work({ items: [item] }), [gone, mine]), [item]);
  const w = work({ items: [{ ...item, like_id: 2 }] });
  assert.deepEqual(stepsOf(w, [gone, mine]), ["pick", "alike", "ready"]);
  assert.equal(putBody(answerPair(w, pairsOf(w, [gone, mine], "like_id")[0], true)).links[0].product_id, 2);
});
