import { count, fullName, hourText, monthDay, SHOP } from "./format.ts"; // 문장
import type { Todo, TodoDay, TodoItem, TodoResell, TodoReturn } from "./types.ts"; // 서버가 주는 값의 모양

// 판매 파일을 넣은 뒤 "확인할 것" 화면의 규칙. 한 화면에 하나씩 묻는다

const MANY = 3; // 반품한 상품이 이만큼이면 한 번에 먼저 묻는다

// 물을 것 하나. all은 반품과 교환을 한 번에, one은 상품 하나, resell은 그만 판 상품, day는 재고를 센 날 하나
export type Ask = { key: string } & ({ type: "all"; rows: TodoReturn[] } | { type: "one"; row: TodoReturn } | { type: "resell"; row: TodoResell } | { type: "day"; day: TodoDay });

// 물을 것을 순서대로 만든다. each면 반품을 상품마다 묻는다
export function asksOf({ resell, returns, days }: Todo, each = false): Ask[] {
  const many = !each && returns.length >= MANY; // 한 번에 물을지
  return [
    ...resell.map((row) => ({ key: `resell ${row.product_id}`, type: "resell" as const, row })), // 다시 팔면 물을 것이 늘 수 있어 먼저 묻는다
    ...(many ? [{ key: "all", type: "all" as const, rows: returns }] : returns.map((row) => ({ key: `${row.kind} ${row.product_id}`, type: "one" as const, row }))),
    ...days.map((day) => ({ key: `${day.on} ${day.channel}`, type: "day" as const, day })),
  ];
}

// ---- 보낼 내용 ----

export type Got = { good: number; sent?: number; inCount?: boolean }; // 다시 팔 수 있는 수, 새로 보낸 수, 셀 때 이미 넣었는지

// 반품과 교환의 답
export const returnsBody = (rows: TodoReturn[], got: Got) => ({
  items: rows.map((r) => ({ product_id: r.product_id, kind: r.kind, seen_qty: r.qty, count_id: r.count_id, good_qty: got.good, sent_qty: got.sent ?? 0, in_count: !!got.inCount })),
});

// 센 날의 답. 적지 않은 상품은 더 안 팔린 것이다
export const dayBody = ({ on, channel, items }: TodoDay, sold: Record<number, string>) => ({
  on,
  channel,
  items: items.map((i) => ({ product_id: i.product_id, count_id: i.count_id, seen_qty: i.qty, qty: Number(sold[i.product_id] ?? 0) })),
});

// ---- 문장 ----

const hourOf = (at: string) => new Date(Date.parse(at) + 9 * 36e5).getUTCHours(); // 한국 시간으로 몇 시인지

// 언제 센 재고인지. 상품마다 다르면 날짜를 쓰지 않는다
export function countedText(rows: TodoItem[]): string {
  const days = new Set(rows.map((r) => r.counted_on)); // 센 날들
  return days.size === 1 ? `${monthDay([...days][0])}에 센 재고` : "마지막으로 센 재고";
}

// "스마트스토어, 12월 28일 저녁 9시쯤 센 상품 25개". 센 시각이 여럿이거나 모르면 시각은 쓰지 않는다
export function dayText({ on, channel, items }: TodoDay): string {
  const hours = [...new Set(items.map((i) => (i.counted_at ? hourOf(i.counted_at) : null)))]; // 센 시각들
  const when = hours.length === 1 && hours[0] !== null ? `${monthDay(on)} ${hourText(hours[0]).join(" ")}쯤` : `${monthDay(on)}에`;
  return `${SHOP[channel]}, ${when} 센 상품 ${count(items.length)}`;
}

// 방금 답한 말. "머그컵 화이트에 2개를 더했어요"
export function returnsTold(rows: TodoReturn[], got: Got): string {
  const who = rows.length > 1 ? `상품 ${count(rows.length)}` : fullName(rows[0]); // 어느 상품인지
  const parts = got.inCount ? [] : [got.sent && `${count(got.sent)}를 빼고`, got.good && `${count(got.good)}를 더했어요`].filter(Boolean); // 바뀐 수량
  if (!parts.length) return `${who}, 재고는 그대로예요`;
  return `${who}, ${parts.join(" ").replace(/빼고$/, "뺐어요")}`;
}
export function dayTold(sold: Record<number, string>): string {
  const sum = Object.values(sold).reduce((n, text) => n + Number(text), 0); // 모두 몇 개인지
  return sum ? `더 팔린 ${count(sum)}를 재고에서 뺐어요` : "재고는 그대로예요";
}
