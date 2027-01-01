import { isCode, send } from "./api.ts"; // 서버에 보내기
import { count, fullName, signed, soonText } from "./format.ts"; // 문장
import { addDays, daysBetween } from "./order.ts"; // 날짜 세기
import type { SetUnit, ConflictDetails, Day, OrderSummary, Product, SetAnswer, SetRule, StockRow, Total } from "./types.ts"; // 서버가 주는 값의 모양

// 재고, 상품, 기록 화면이 함께 쓰는 규칙

export type Typed = { shelf: string; unsent: string; setAnswer?: SetAnswer }; // 숫자판과 세트 질문에 답한 값
export const BLANK: Typed = { shelf: "", unsent: "" }; // 아직 안 적음

// 센 재고를 저장한다. 90일치가 넘으면 저장하지 않고 며칠치인지 돌려준다. sure면 맞다고 답한 것이다
export async function saveCount(id: number, typed: Typed, sure: boolean, rule?: SetRule | null): Promise<Product | number> {
  const item = { product_id: id, shelf_qty: Number(typed.shelf), unshipped_qty: Number(typed.unsent), confirm_unusual: sure, set_answer: rule?.pending ? typed.setAnswer : undefined, seen_unit: rule?.unit ?? undefined }; // 센 단위를 함께 보낸다
  try {
    return (await send<{ products: Product[] }>("POST", "/api/stock/counts", { items: [item] })).products[0];
  } catch (e) {
    if (isCode(e, "UNUSUAL_STOCK")) return (e.details as ConflictDetails["UNUSUAL_STOCK"])[0].days;
    throw e; // 다른 문제는 화면이 알린다
  }
}

// 전에 센 재고가 낱개였는지 세트였는지만 답한다
export const answerSet = async (id: number, answer: SetAnswer): Promise<Product> => (await send<{ products: Product[] }>("POST", `/api/products/${id}/set-answer`, answer)).products[0];

// 아직 안 센 상품. 파는 상품만 센다
export const uncounted = (products: Product[]) => products.filter((p) => p.status === "active" && (!p.stock || p.set_rule?.pending));

// 상품의 이름과 옵션
export const nameOf = (p: Product) => fullName({ name: p.display_name, option_name: p.option_name });

// 주문할 것이 없는 날의 제목과 설명. 재고나 판매량을 모르는 상품이 있으면 "주문할 것이 없어요"라고 단정하지 않는다
export function calmText(total: number, counted: number, unknown: number): { title: string; sub: string } {
  const blank = total - counted; // 아직 안 센 상품 수
  if (!total && unknown) return { title: "판매 파일을 올리면\n주문할 때를 알려 드려요", sub: "지금은 하루에 몇 개 팔리는지 몰라요" };
  if (blank) return { title: counted ? "센 상품 중에는\n주문할 것이 없어요" : "재고를 적으면\n주문할 때를 알려 드려요", sub: `아직 안 센 ${blank}개는 주문할 때를 몰라요` };
  return { title: "오늘은\n주문할 것이 없어요", sub: unknown ? `판매량을 모르는 ${unknown}개는 주문할 때를 몰라요` : "때가 되면 먼저 알려 드릴게요" };
}

// 다음에 주문할 때가 며칠 뒤인지. 예) "3일 뒤쯤"
export const dueIn = (p: Product, today: Day) => soonText(p.next_due_on === null ? null : daysBetween(today, p.next_due_on));

// 먼저 떨어지는 순서. 이미 떨어진 것이 맨 앞, 당분간 안 떨어지는 것이 맨 뒤다
export function byLeft(products: Product[]): Product[] {
  const rank = (p: Product) => (p.stock!.expected <= 0 ? -1 : (p.days_left ?? Infinity)); // 작을수록 먼저
  return [...products].sort((a, b) => (rank(a) === rank(b) ? 0 : rank(a) - rank(b)));
}

const STILL = "요즘 안 팔린 상품"; // 하루 0개 팔리거나 판매량을 모르는 상품의 묶음

// 비슷한 이름끼리 묶는다. 여러 상품에 나오는 낱말이 묶음의 이름이다. 예) 텀블러 6개, 머그컵 4개. 요즘 안 팔린 상품은 따로 모은다
export function groupAlike(products: Product[]): { word: string; items: Product[] }[] {
  const words = (p: Product) => [...new Set(p.display_name.split(/\s+/))].filter((w) => w.length > 1); // 한 글자는 뜻이 약하다
  const times = new Map<string, number>(); // 낱말마다 몇 상품에 나오는지
  for (const word of products.filter((p) => p.reorder_point).flatMap(words)) times.set(word, (times.get(word) ?? 0) + 1);
  const groups = new Map<string, Product[]>(); // 묶음
  for (const p of products) {
    const [best] = words(p).sort((a, b) => times.get(b)! - times.get(a)!); // 가장 많이 나오는 낱말
    const key = !p.reorder_point && !p.set_rule?.pending ? STILL : best && times.get(best)! > 1 ? best : "그 밖"; // 안 팔리면 주문할 때가 되는 수가 0이다. 낱개인지 세트인지 몰라 비어 있는 상품은 안 팔린 것이 아니다. 혼자인 상품은 한데 모은다
    groups.set(key, [...(groups.get(key) ?? []), p]);
  }
  const size = (g: { word: string; items: Product[] }) => (g.word === STILL ? -1 : g.word === "그 밖" ? 0 : g.items.length); // 그 밖은 뒤, 안 팔린 것은 맨 뒤
  return [...groups].map(([word, items]) => ({ word, items })).sort((a, b) => size(b) - size(a));
}

// ---- 재고 내역 ----

// 보고 싶은 내역. 정정은 바로잡은 줄과 함께 본다
export const STOCK_FILTERS = [
  { label: "전체", kinds: null },
  { label: "판매", kinds: ["sale_estimate", "sale"] },
  { label: "주문한 물건 도착", kinds: ["receipt", "void"] },
  { label: "반품과 교환", kinds: ["return", "exchange", "return_void"] },
  { label: "직접 센 재고", kinds: ["count", "count_void"] },
] as const;

const TITLE = { sale_estimate: "예상 판매", sale: "판매", receipt: "도착", return: "반품", exchange: "교환", count: "재고 셌어요", void: "도착 되돌림", return_void: "반품·교환 되돌림", count_void: "쇼핑몰 상품을 옮겼어요" }; // 무엇인지

// 센 재고가 계산과 얼마나 달랐는지
const countNote = (change: number | null, unit?: SetUnit) => (change === null ? "이 숫자부터 계산해요" : !change ? "계산과 같았어요" : `계산보다 ${count(Math.abs(change), unit)} ${change > 0 ? "많았어요" : "적었어요"}`);

// 내역 한 줄. 예상 판매는 실제 기록과 헷갈리지 않게 흐린 글자로 쓴다
export function stockLine(row: StockRow) {
  const { kind, change, stock_after: after } = row; // 종류, 바뀐 수량, 남은 재고
  const note = { sale_estimate: "실제 기록이 아니라 계산이에요", sale: "실제 판매 기록", receipt: "주문한 물건", return: "다시 팔 수 있는 물건", exchange: "", count: countNote(change, row.stock_unit), void: "", return_void: "", count_void: "전에 센 재고는 쓰지 않아요" }[kind]; // 덧붙인 말이 없을 때
  return {
    title: TITLE[kind],
    note: row.note ?? note,
    right: change === null ? "" : change ? signed(change, row.stock_unit) : "그대로",
    rightTone: kind === "sale_estimate" ? ("sub" as const) : (change ?? 0) > 0 ? ("ac" as const) : ("ink" as const),
    rightNote: after === null ? "아직 안 셌어요" : count(after, row.stock_unit),
  };
}

// ---- 주문 기록 ----

export const ORDER_FILTERS = ["전체", "아직 안 보냈어요", "오는 중", "도착했어요"] as const; // 보고 싶은 주문
export type OrderFilter = (typeof ORDER_FILTERS)[number];

// 주문의 상태를 부르는 말. filter는 어느 묶음에서 보이는지
export function orderState(o: Pick<OrderSummary, "status" | "partly_received">): { text: string; tone: "ink" | "ac" | "sub"; filter?: OrderFilter } {
  if (o.status === "approved") return { text: "아직 안 보냈어요", tone: "ink", filter: "아직 안 보냈어요" };
  if (o.status === "ordered") return { text: o.partly_received ? "일부 도착했어요" : "오는 중", tone: "ac", filter: "오는 중" };
  if (o.status === "received") return { text: "도착했어요", tone: "sub", filter: "도착했어요" };
  return o.status === "closed" ? { text: "덜 온 채로 끝났어요", tone: "sub", filter: "도착했어요" } : { text: "취소했어요", tone: "sub" };
}

// 이 거래처와 최근 3개월(90일) 동안 한 주문의 수와 금액. 안 보냈거나 취소한 것은 뺀다
export function lastMonths(orders: OrderSummary[], supplierId: number, today: Day): { times: number; total: Total } {
  const from = addDays(today, -90); // 이날부터 센다
  const mine = orders.filter((o) => o.supplier?.id === supplierId && o.on >= from && !["approved", "cancelled"].includes(o.status));
  const add = (key: keyof Total) => mine.reduce((sum, o) => sum + o.total[key], 0); // 금액과, 가격을 모르는 상품 수를 따로 더한다
  return { times: mine.length, total: { amount: add("amount"), unknown_count: add("unknown_count") } };
}
