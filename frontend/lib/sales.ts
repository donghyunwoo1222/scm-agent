import { count, dotDay, fullName, monthDay, SHOP, SOURCE } from "./format.ts"; // 문장
import type { Channel, Product, Sales, SalesChange, SalesCheck, SalesColumns, SalesCounts, SalesDone, SalesGap, SalesItem, Shop } from "./types.ts"; // 서버가 주는 값의 모양

// 판매 파일 화면의 규칙. 파일과 답은 화면의 메모리에만 있고, 이 기기에 적지 않는다

export const SHOPS: Shop[] = ["smartstore", "coupang"]; // 파일을 받을 수 있는 쇼핑몰
export const MAX_BYTES = 5_000_000; // 파일 크기의 한도. 서버의 값과 같다
export const finished = new Map<number, SalesDone>(); // 방금 넣은 파일의 결과. 결과 화면에 넘기고, 새로 고치면 사라진다

export type Step = "pick" | "columns" | "status" | "renamed" | "alike" | "links" | "gaps" | "ready"; // 고르기 → 칸 확인 → 모르는 상태 → 바뀐 이름 → 같은 상품 → 잇기 → 비는 날 → 넣기 전
export type Meaning = "sold" | "cancelled"; // 처음 보는 상태의 뜻
type Read = Extract<SalesCheck, { seen: string }>; // 파일을 다 읽은 답

// 고른 파일과 지금까지의 답
export type Work = {
  shop: Shop; // 어느 쇼핑몰의 파일인지
  file: { data: string; saved_on: string | null }; // 글자로 바꾼 파일과 받은 날
  names: SalesCheck["columns"]; // 파일의 칸
  columns: SalesColumns; // 고른 칸
  askColumns: boolean; // "칸이 맞나요?"를 보여 줄지
  read: Read | null; // 읽은 결과. 꼭 필요한 칸이 없으면 null
  asked: Read["asks"]; // 지금까지 물은 상태. 답한 것도 남겨 되돌아가 고칠 수 있게 한다
  statuses: Record<string, Meaning>; // 상태의 뜻
  links: Record<string, number | null>; // 처음 보는 상품 → 우리 상품 번호. null이거나 안 고른 것은 새 상품이다
  gaps: Record<string, boolean>; // 비는 기간 → 사실은 팔렸는지(파일에 빠졌는지)
  others: Channel[]; // 이 쇼핑몰 말고 또 파는 곳
};

// ---- 답을 합치고 다음 화면 정하기 ----

// 파일을 처음 확인한 뒤의 상태
export const start = (shop: Shop, file: Work["file"], check: Pick<SalesCheck, "columns" | "picked">): Work => ({
  shop,
  file,
  names: check.columns,
  columns: check.picked,
  askColumns: true,
  read: null,
  asked: [],
  statuses: {},
  links: {},
  gaps: {},
  others: [],
});

// 서버의 답을 지금까지의 답에 합친다. 답은 이름과 날짜로 기억해서 다시 확인해도 남는다
export function merge(work: Work, check: SalesCheck): Work {
  const read = check.period ? check : null; // 다 읽었는지
  const more = read?.asks.filter((a) => !work.asked.some((x) => x.text === a.text)) ?? []; // 이번에 처음 나온 상태
  return { ...work, names: check.columns, columns: check.picked, read, asked: [...work.asked, ...more] };
}

export const itemName = (item: SalesItem) => fullName(item); // "스텐 텀블러 검정"
const itemKey = (item: SalesItem) => `${item.name}\n${item.option_name}`; // 이름과 옵션이 섞이지 않게 줄을 바꿔 잇는다
export const gapKey = (gap: SalesGap) => `${gap.from_on}~${gap.to_on}`;

// 처음 보는 상품을 무엇으로 넣을지. 고른 상품이 먼저고, 없으면 이름이 같은 상품, 그것도 없으면 새 상품(null)
export const linkOf = (work: Work, item: SalesItem) => work.links[itemKey(item)] ?? item.product_id;

// 이을 상품을 고른다. null이면 새 상품으로 되돌린다
export const link = (work: Work, item: SalesItem, productId: number | null): Work => ({ ...work, links: { ...work.links, [itemKey(item)]: productId } });

// 앱이 우리 상품과 짝지은 처음 보는 상품. 한 상품의 옵션은 한 번에 묻는다. same이 null이면 아직 답하지 않았다
type Guess = "renamed_from" | "like_id"; // 이름이 바뀐 것 같은지, 다른 쇼핑몰의 같은 상품 같은지
export type Pair = { by: Guess; name: string; from: string; items: SalesItem[]; same: boolean | null };
export function pairsOf(work: Work, products: Product[], by: Guess): Pair[] {
  const found = new Map<string, Pair>(); // 처음 보는 이름과 우리 이름마다 하나
  for (const item of work.read?.items ?? []) {
    const old = products.find((p) => p.id === item[by]); // 짝지은 우리 상품
    if (!old) continue;
    const chosenId = work.links[itemKey(item)]; // 답한 것. "아니요"면 null이거나 다음 화면에서 고른 다른 상품이다
    const key = `${item.name}\n${old.display_name}`;
    const row = found.get(key) ?? { by, name: item.name, from: old.display_name, items: [], same: chosenId === undefined ? null : chosenId === item[by] };
    row.items.push(item);
    found.set(key, row);
  }
  return [...found.values()];
}

// 짝의 답. 같은 상품이면 옵션마다 우리 상품에 잇고, 아니면 앱이 정한 대로(대개 새 상품) 둔다
export const answerPair = (work: Work, row: Pair, same: boolean): Work => row.items.reduce((w, item) => link(w, item, same ? item[row.by] : item.product_id), work);

// 이 쇼핑몰의 파일과 이미 이어진 상품인지
export const isLinked = (p: Product, shop: Shop) => p.places.some((x) => x.channel === shop && x.last_on !== null);

// 물어볼 처음 보는 상품. 모두 취소된 상품은 만들지 않으므로 묻지 않는다. 이을 상품이 남아 있지 않으면 물을 것이 없다
export function toLink({ read, shop, links }: Work, products: Product[]): SalesItem[] {
  if (!read) return [];
  const free = products.some((p) => p.status === "active" && !isLinked(p, shop) && !read.items.some((i) => i.product_id === p.id)); // 아직 안 이은 상품이 있는지
  const stopped = (i: SalesItem) => products.some((p) => p.id === i.product_id && p.status === "stopped"); // 이름이 같지만 이제 안 파는 상품. 합쳐서 뺀 것일 수 있어 묻는다
  const guess = (i: SalesItem) => i.renamed_from ?? i.like_id; // 앱이 지은 짝
  const asked = (i: SalesItem) => guess(i) !== null && (links[itemKey(i)] === undefined || links[itemKey(i)] === guess(i)); // 앞에서 묻는 상품. "새 상품"이라고 했으면 짐작이 틀렸을 수 있어 여기서 고른다
  return free ? read.items.filter((i) => (i.product_id === null || stopped(i)) && !asked(i) && i.qty > 0) : [];
}

// 이 파일에 필요한 화면의 순서
export function stepsOf(work: Work, products: Product[]): Step[] {
  const { read } = work;
  if (!read) return ["pick", "columns"]; // 칸부터 골라야 한다
  const steps: [Step, boolean][] = [
    ["pick", true],
    ["columns", work.askColumns],
    ["status", work.asked.length > 0],
    ["renamed", read.changed && pairsOf(work, products, "renamed_from").length > 0],
    ["alike", read.changed && pairsOf(work, products, "like_id").length > 0],
    ["links", read.changed && toLink(work, products).length > 0], // 바뀔 것이 없으면 묻지 않는다
    ["gaps", read.changed && read.gaps.length > 0],
    ["ready", true],
  ];
  return steps.filter(([, need]) => need).map(([step]) => step);
}

export const gapsLeft = ({ read, gaps }: Work) => !!read?.gaps.some((g) => gaps[gapKey(g)] === undefined); // 답하지 않은 기간이 있는지

// from 다음에 보여 줄 화면. 답할 상태가 또 나왔으면 그것부터 묻는다
export function nextStep(work: Work, products: Product[], from: Step): Step {
  const steps = stepsOf(work, products);
  if (work.read?.asks.length && from !== "pick" && from !== "columns") return "status";
  if (from === "ready") return steps.includes("gaps") && gapsLeft(work) ? "gaps" : "ready"; // 넣다가 다시 확인했다
  return steps[steps.indexOf(from) + 1] ?? from; // 칸을 아직 못 찾았으면 그대로 있는다
}

// ---- 칸 ----

// 고를 칸. must가 아니면 없어도 된다
export const FIELDS: { key: keyof SalesColumns; label: string; must: boolean }[] = [
  { key: "product", label: "상품 이름", must: true },
  { key: "option", label: "옵션", must: false },
  { key: "qty", label: "수량", must: true },
  { key: "date", label: "주문한 날", must: true },
  { key: "order", label: "주문번호", must: true },
  { key: "status", label: "주문 상태", must: false },
];

// 고른 칸의 이름들. 상태만 여러 칸일 수 있다
export const chosen = (columns: SalesColumns, key: keyof SalesColumns): string[] => [columns[key] ?? []].flat();

// 칸을 고른다. 없어도 되는 칸은 고른 것을 다시 누르면 빠진다
export function pickColumn(columns: SalesColumns, key: keyof SalesColumns, name: string): SalesColumns {
  const has = chosen(columns, key).includes(name); // 이미 고른 칸인지
  if (key === "status") return { ...columns, status: has ? columns.status.filter((x) => x !== name) : [...columns.status, name].slice(-3) }; // 서버는 3칸까지 본다
  return { ...columns, [key]: has && key === "option" ? null : name };
}

// ---- 보낼 내용 ----

// 확인할 때 보내는 내용
export const checkBody = (shop: Shop, file: Work["file"], columns: SalesColumns | null, statuses: Work["statuses"]) => ({ channel: shop, ...file, columns, statuses });

// 넣을 때 보내는 내용
export function putBody(work: Work) {
  const read = work.read!; // 다 읽은 뒤에만 부른다
  return {
    ...checkBody(work.shop, work.file, work.columns, work.statuses),
    links: read.items.map((i) => ({ key: i.key, product_id: linkOf(work, i) })),
    gaps: read.gaps.map((g) => ({ ...g, sold: work.gaps[gapKey(g)] })),
    sells_on: read.ask_places ? [work.shop, ...work.others] : null,
    seen: read.seen,
  };
}

// ---- 문장 ----

const cases = (n: number) => `${n.toLocaleString("ko-KR")}건`; // "1,200건"

// "12월 3일부터 8일까지". 달이 바뀌면 달도 쓴다
export function periodText({ from_on, to_on }: SalesGap): string {
  const end = monthDay(to_on); // "12월 8일"
  return `${monthDay(from_on)}부터 ${from_on.slice(0, 7) === to_on.slice(0, 7) ? end.split(" ")[1] : end}까지`;
}

export const spanText = ({ from_on, to_on }: SalesGap) => `${dotDay(from_on)} ~ ${dotDay(to_on)}`; // "11.28 ~ 12.27"

// 상품 화면의 '판매 파일 올리기' 아래 말
export const lastText = (places: Sales["places"]) => places.map((p) => `${SHOP[p.channel]} ${monthDay(p.last_on)}까지`).join(", ") || "실제 판매로 더 잘 맞게 계산해요";

// 처음 보는 상품 가운데 새로 만들 수
export const freshCount = (work: Work) => work.read!.items.filter((i) => i.qty > 0 && linkOf(work, i) === null).length;

// 넣기 전 화면의 제목. "새 주문 42건\n새 상품 2개"
export const readyTitle = (counts: SalesCounts, fresh: number) => [counts.new ? `새 주문 ${cases(counts.new)}` : "새 주문은 없어요", fresh && `새 상품 ${count(fresh)}`].filter(Boolean).join("\n");

// 넣기 전 화면의 줄. 0건인 줄은 뺀다
export const countRows = (counts: SalesCounts): { title: string; note?: string; right: string }[] =>
  [
    { title: "이미 넣은 주문", n: counts.same },
    { title: "취소한 주문", n: counts.cancelled, note: "팔린 것에서 빼요" },
    { title: "반품", n: counts.returned },
    { title: "교환", n: counts.exchanged },
    { title: "아직 결제 안 한 주문", n: counts.unpaid, note: "이번에는 넣지 않아요" },
    { title: "모르는 상태", n: counts.unknown, note: "팔린 것으로 셌어요" },
    { title: "못 읽은 줄", n: counts.unreadable, note: "이번에는 넣지 않아요" },
  ]
    .filter((r) => r.n > 0)
    .map(({ n, ...row }) => ({ ...row, right: cases(n) }));

// 결과 화면의 한 줄. "하루 7개 → 10개", 오른쪽에 재고
export function changeRow({ before, after, stock_unit }: SalesChange) {
  const same = before.daily_text === after.daily_text; // 판매량은 그대로인지
  const stock = (n: number | null) => (n === null ? "아직 안 셌어요" : count(n, stock_unit));
  return {
    note: `${same ? "" : `${before.daily_text} → `}${same ? after.daily_text : after.daily_text.replace(/^하루 /, before.daily_text.startsWith("하루 ") ? "" : "하루 ")}, ${SOURCE[after.source]}`,
    right: stock(after.stock),
    rightNote: before.stock === after.stock ? undefined : `전에는 ${stock(before.stock)}`,
  };
}
