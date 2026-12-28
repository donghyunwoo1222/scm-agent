import { count, leftText, won } from "./format.ts"; // 문장
import type { Day, Item, Today, TodayGroup, Total } from "./types.ts"; // 서버가 주는 값의 모양

// 주문 제안 화면의 규칙. 주문할 수량은 서버가 계산하고, 여기서는 사용자가 고친 것만 합친다

// 거래처마다 이 기기에 남겨 두는 것. 날짜가 바뀌면 버린다
export type OrderDraft = {
  qty: Record<number, number>; // 고친 수량 (상품 번호 → 수량)
  added: number[]; // 이번 주문에 넣은 '곧 주문할 상품'
  price: Record<number, number | null>; // 적은 단가. 건너뛰었으면 null
  changed: { name: string; text: string }[]; // 승인 직전에 달라진 수량
};
export const EMPTY: OrderDraft = { qty: {}, added: [], price: {}, changed: [] }; // 아직 아무것도 안 고침
export const draftName = (supplierId: number) => `order:${supplierId}`; // 보관함 이름

// 이번에 주문할 상품 하나
export type Pick = { item: Item; qty: number; price: number | null };

// 상품에 적어 둔 단가가 먼저다. 이 화면에서 적은 것은 그것이 없을 때만 쓴다. 상품에서 고친 단가를 옛것이 덮지 않게 한다
export const priceOf = (item: Item, draft: OrderDraft): number | null => item.unit_price ?? draft.price[item.product_id] ?? null;

// 주문할 상품과, 직접 넣은 곧 주문할 상품. 0개로 고친 것은 뺀다
export function picksOf(group: TodayGroup | undefined, draft: OrderDraft): Pick[] {
  if (!group) return []; // 이 거래처에는 주문할 것이 없다
  return [...group.items, ...group.soon.filter((i) => draft.added.includes(i.product_id))]
    .map((item) => ({ item, qty: draft.qty[item.product_id] ?? item.order_qty, price: priceOf(item, draft) }))
    .filter((p) => p.qty > 0);
}

// 고른 수량대로 산 합계. 가격을 모르는 상품은 0원으로 치지 않고 따로 센다
export const totalOf = (picks: Pick[]): Total => ({
  amount: picks.reduce((sum, p) => sum + p.qty * (p.price ?? 0), 0), // 아는 금액만 더한다
  unknown_count: picks.filter((p) => p.price === null).length, // 가격을 모르는 상품 수
});

// 최소 주문 금액에 모자란지. 넘었거나 적어 둔 금액이 없으면 null
export function shortText(minimum: TodayGroup["minimum"], total: Total): string | null {
  if (!minimum || total.amount >= minimum.amount) return null; // 이미 넘었다
  if (total.unknown_count) return "가격을 모르는 상품이 있어 최소 주문 금액은 확실하지 않아요"; // 모르면 모른다고 한다
  return `최소 주문 금액까지 ${(minimum.amount - total.amount).toLocaleString("ko-KR")}원 모자라요`;
}

// 글을 만들기 전에 더 물을 것. 없으면 null
// named는 이름을 방금 물었다는 뜻이다. 다시 묻지 않는다
export function nextStep(shopName: string | null, picks: Pick[], draft: OrderDraft, named = false): "names" | "prices" | null {
  if (!named && (!shopName || picks.some((p) => p.item.needs_short_name))) return "names"; // 가게 이름이나 짧은 이름을 모른다
  return askPrice(picks, draft).length ? "prices" : null; // 가격을 모르는 상품이 있다
}

// 고친 수량을 지운다. sent는 주문까지 끝난 상품이라 '넣었어요'도 함께 지운다
export const forget = (draft: OrderDraft, ids: number[], sent = false): OrderDraft => ({
  ...draft,
  qty: Object.fromEntries(Object.entries(draft.qty).filter(([id]) => !ids.includes(Number(id)))), // 이 상품들만 뺀다
  added: sent ? draft.added.filter((id) => !ids.includes(id)) : draft.added,
  changed: [], // 앞에서 알린 말도 지운다
});

// 가격을 물을 상품. 한 번 적었거나 건너뛴 것은 다시 묻지 않는다
export const askPrice = (picks: Pick[], draft: OrderDraft) => picks.filter((p) => p.item.unit_price === null && !(p.item.product_id in draft.price));

// 승인할 때 서버에 보낼 내용. 서버는 화면에 보인 수량(seen_qty)이 지금도 맞는지 다시 계산한다
export const approveBody = (supplierId: number, picks: Pick[]) => ({
  supplier_id: supplierId,
  items: picks.map(({ item, qty, price }) => ({
    product_id: item.product_id,
    seen_qty: item.order_qty, // 화면에 보인 제안
    seen_basis: item.basis, // 왜 보였는지
    qty, // 사용자가 정한 수량
    ...(price !== item.unit_price ? { unit_price: price } : {}), // 새로 적은 가격만 보낸다
  })),
});

// 상품 줄의 설명. hot이면 급한 것이라 주황으로 쓴다
export function noteOf(item: Item, qty = item.order_qty): { note: string; hot: boolean } {
  if (qty === 0) return { note: "0개라서 주문하지 않아요", hot: false };
  if (qty >= item.order_qty * 10) return { note: `제안은 ${count(item.order_qty)}였어요. 10배가 넘는데 맞나요?`, hot: true }; // 0을 하나 더 누른 것을 알아채게 한다
  if (qty !== item.order_qty) return { note: `제안은 ${count(item.order_qty)}였어요`, hot: false };
  if (item.shortage) return { note: `오는 물건 전에 ${item.shortage.empty_days}일쯤 비어요`, hot: true }; // 늦게 오는 물건을 기다리다 빈다
  if (item.unconfirmed_qty) return { note: `늦는 ${count(item.unconfirmed_qty)}가 오면 남을 수 있어요`, hot: true };
  if (item.incoming_qty) return { note: `오는 중 ${count(item.incoming_qty)}로는 모자라요`, hot: item.urgent };
  return { note: leftText(item.days_left, item.stock_expected), hot: item.urgent };
}

// 다음에 주문할 곳의 주소. 없으면 오늘 화면
export function nextPlace(today: Today, doneId?: number): string {
  const group = today.groups.find((g) => !g.supplier || g.supplier.id !== doneId); // 방금 끝낸 곳은 뺀다
  if (!group) return "/";
  return group.supplier ? `/order/${group.supplier.id}` : "/order/new";
}

// 목록 한 줄의 금액과 설명. 좁은 줄이라 가격을 모르는 상품은 설명 쪽에 적는다
export const rowTotal = (total: Total, note: string) => ({
  right: total.unknown_count && !total.amount ? "가격 모름" : `${total.amount.toLocaleString("ko-KR")}원`, // 아는 금액만 더한 값
  note: total.unknown_count && total.amount ? `${note}, ${total.unknown_count}가지는 가격 모름` : note,
});

// 도착했는지 물어야 하는 물건을 주문마다 묶는다
export function asksByOrder(today: Today) {
  return today.arriving
    .map((order) => ({ order, lines: today.ask_due.filter((a) => a.order_id === order.order_id) }))
    .filter((a) => a.lines.length); // 물을 것이 있는 주문만
}

// "텀블러 검정 외 3가지"
export const andMore = (first: string, total: number) => (total > 1 ? `${first} 외 ${total - 1}가지` : first);

// 며칠 뒤(앞이면 음수)의 날짜
export const addDays = (day: Day, days: number): Day => new Date(Date.parse(day) + days * 864e5).toISOString().slice(0, 10);

// 두 날짜가 며칠 차이인지
export const daysBetween = (from: Day, to: Day) => Math.round((Date.parse(to) - Date.parse(from)) / 864e5);

// 화면에서 본 줄과 그 번호. 다른 기기에서 바뀌었으면 서버가 막는다
export const seenLines = (lines: { id: number; version: number }[]) => ({ lines: lines.map(({ id, version }) => ({ id, version })) });

// 보낸 뒤 수량이나 가격을 고칠 때 서버에 보낼 칸, 버튼 글, 저장한 뒤 알릴 말. body가 null이면 저장할 수 없다
// 적은 글자가 null이면 손대지 않은 칸이라 보내지 않는다. 그 사이 다른 기기에서 바꾼 값을 덮어쓰지 않게 한다
export function editOf(line: { qty: number; unit_price: number | null; received_qty: number }, typed: { qty: string | null; price: string | null }): { body: { qty?: number; unit_price?: number } | null; label: string; done: string } {
  const no = (label: string) => ({ body: null, label, done: "" }); // 저장할 수 없는 이유를 버튼에 쓴다
  const qty = typed.qty === null ? line.qty : Number(typed.qty); // 고친 뒤의 수량
  const price = typed.price === null ? line.unit_price : Number(typed.price); // 고친 뒤의 가격
  if (!qty) return no("몇 개인지 적어 주세요"); // 안 오는 것은 수량 0개가 아니라 창의 다른 줄에서 고른다
  if (qty < line.received_qty) return no(`이미 ${count(line.received_qty)}를 받아서 그보다 줄일 수 없어요`);
  if (typed.price !== null && !price) return no("한 개에 얼마인지 적어 주세요");
  const body = { ...(qty === line.qty ? {} : { qty }), ...(price === null || price === line.unit_price ? {} : { unit_price: price }) }; // 바뀐 칸만
  if (!Object.keys(body).length) return no("저장"); // 달라진 것이 없다
  const from = line.unit_price === null ? "가격 모름" : `한 개 ${won(line.unit_price)}`; // 전 가격
  const parts = ["qty" in body && `${count(line.qty)}에서 ${count(qty)}로`, "unit_price" in body && `${from}에서 ${won(price)}으로`]; // 전 숫자를 남겨야 다시 적을 수 있다
  return { body, label: qty === line.received_qty ? `${count(qty)}로 끝내기` : "저장", done: `${parts.filter(Boolean).join(", ")} 고쳤어요` }; // 받은 만큼으로 줄이면 더 올 것이 없다
}
