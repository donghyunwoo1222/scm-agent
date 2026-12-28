import type { Day, Item, ReasonLine, Total } from "./types.ts"; // 서버가 주는 값의 모양

// 서버가 준 값을 화면의 문장으로 바꾼다. 수량이나 날짜를 새로 계산하지 않는다

const WEEKDAY = ["일", "월", "화", "수", "목", "금", "토"]; // 자바스크립트는 일요일이 0이다
export const SPAN_TEXT: Record<number, string> = { 7: "일주일", 14: "2주", 30: "한 달" }; // 한 번에 사는 양

const number = (n: number) => n.toLocaleString("ko-KR"); // 1200 → "1,200"
const time = (day: Day) => Date.parse(day); // 날짜를 셀 수 있는 수로. 시간대와 상관없이 늘 같다
const daysTo = (from: Day, to: Day) => Math.round((time(to) - time(from)) / 864e5); // 며칠 차이인지
const weekdayOf = (day: Day) => new Date(time(day)).getUTCDay(); // 요일 번호
const weekday = (day: Day) => `${WEEKDAY[weekdayOf(day)]}요일`; // "월요일"

// ---- 금액과 수량 ----

// 금액. 모르면 0원이 아니라 "가격 모름"
export const won = (amount: number | null) => (amount === null ? "가격 모름" : `${number(amount)}원`);

// 합계. "510,000원 + 가격 모름 1개"
export function totalText({ amount, unknown_count }: Total): string {
  if (!unknown_count) return won(amount); // 모두 아는 금액이다
  return amount ? `${won(amount)} + 가격 모름 ${unknown_count}개` : "가격 모름"; // 아는 금액이 없으면 0원이라 쓰지 않는다
}

export const count = (qty: number) => `${number(qty)}개`; // "1,200개"

export const signed = (qty: number) => `${qty > 0 ? "+" : qty < 0 ? "−" : ""}${count(Math.abs(qty))}`; // "−50개", "+50개"

// 다시 계산한 수량이 달라졌을 때(409 PLAN_CHANGED)
export const changeText = (before: number, now: number) => (now ? `${count(before)} → ${count(now)}` : "주문하지 않아도 돼요");

// ---- 날짜 ----

const parts = (day: Day) => day.split("-").map(Number); // ["2027", "01", "02"] → [2027, 1, 2]

export const monthDay = (day: Day) => `${parts(day)[1]}월 ${parts(day)[2]}일`; // "1월 2일"

export const dotDay = (day: Day) => `${parts(day)[1]}.${parts(day)[2]}`; // "12.28"

// 언제까지 주문하는지. 지난 날이면 "오늘까지"
export function orderBy(day: Day, today: Day): string {
  const days = daysTo(today, day); // 며칠 남았는지
  if (days <= 0) return "오늘까지";
  if (days === 1) return "내일까지";
  return days < 7 ? `${weekday(day)}까지` : `${monthDay(day)}까지`; // 7일 이상이면 요일만으로는 헷갈린다
}

// 언제 오는지. 달력의 주(월요일 시작)로 말한다
export function whenText(day: Day, today: Day): string {
  const days = daysTo(today, day); // 며칠 뒤인지
  if (days === 0) return "오늘";
  if (days === 1) return "내일";
  const sinceMonday = (weekdayOf(today) + 6) % 7; // 이번 주 월요일부터 며칠 지났는지
  const weeks = Math.floor((sinceMonday + days) / 7); // 몇 주 뒤인지
  if (days < 0 || weeks > 1) return `${monthDay(day)} ${weekday(day)}에`; // 멀면 날짜까지
  return `${weeks ? "다음 주 " : ""}${weekday(day)}에`; // "토요일에", "다음 주 월요일에"
}

export const arrive = (day: Day, today: Day) => `오늘 주문하면 ${whenText(day, today)} 와요`; // "오늘 주문하면 다음 주 월요일에 와요"

// 시각을 둘로 나눈 말. 9 → ["아침", "9시"]
export function hourText(hour: number): [string, string] {
  const part = hour < 11 ? "아침" : hour < 12 ? "오전" : hour < 13 ? "낮" : hour < 18 ? "오후" : "저녁"; // 하루의 어느 때인지
  return [part, `${hour > 12 ? hour - 12 : hour}시`];
}

// ---- 재고와 제안 ----

// 언제 떨어지는지. days는 서버의 days_left, stock은 예상 재고
export function leftText(days: number | null, stock: number): string {
  if (stock <= 0) return "다 떨어졌어요";
  if (days === null) return "당분간 안 떨어져요"; // 1년 안에는 떨어지지 않는다
  return days <= 0 ? "오늘 떨어져요" : days === 1 ? "내일 떨어져요" : `${days}일 뒤 떨어져요`;
}

// 다음에 주문할 때
export const soonText = (days: number | null) => (days === null ? "한참 뒤" : days <= 0 ? "오늘" : days === 1 ? "내일쯤" : `${days}일 뒤쯤`);

export const emptyText = (days: number) => (days === 1 ? "하루쯤은" : `${days}일쯤은`); // "4일쯤은 팔 물건이 없어요"

// 상품 이름과 옵션을 이어 부르는 말
export const fullName = (p: { name: string; option_name: string | null }) => [p.name, p.option_name].filter(Boolean).join(" ");

// 계산 보기의 한 줄 이름. weekend는 기다리는 날에 주말이 끼었는지
export function reasonLine(line: ReasonLine, weekend = false): string {
  const span = SPAN_TEXT[line.days ?? 0] ?? `${line.days}일`; // "2주"
  switch (line.kind) {
    case "until_arrival":
      return `물건이 오는 ${line.days}일${weekend ? "(주말 포함)" : ""} 동안 팔 것`;
    case "after_arrival":
      return `온 뒤 ${span} 동안 팔 것`;
    case "until_next":
      return `먼저 주문한 물건이 올 때까지 ${line.days}일 동안 팔 것`;
    case "safety":
      return `늦게 올 때를 위한 ${line.days}일치`;
    case "stock":
      return "지금 있는 재고";
    case "stock_on_arrival":
      return "새 주문이 오는 날 남을 재고";
    case "incoming":
      return "이미 주문해서 오는 것";
    case "box":
      return "박스에 맞춰 더한 것";
  }
}

// 오늘부터 오는 날까지 토요일이나 일요일이 끼었는지
export function hasWeekend(arrivalOn: Day, wait: number): boolean {
  return Array.from({ length: Math.min(wait, 7) }, (_, i) => (weekdayOf(arrivalOn) - i + 7) % 7).some((d) => d === 0 || d === 6);
}

// 제안에서 먼저 알려야 하는 말. 없으면 빈 글자
export function warnText(item: Item): string {
  const early = !!item.stockout_on && item.stockout_on < item.arrival_on; // 새 물건이 오기 전에 떨어지는지
  const s = item.shortage; // 오는 물건을 기다리다 비는 경우
  return [
    s && `${count(s.qty)}가 ${s.days}일 뒤에 와서 그 전에 ${s.empty_days}일쯤 비어요`,
    !s && early && item.stock_expected > 0 && `지금 있는 ${count(item.stock_expected)}는 오기 전에 다 팔려요`,
    item.empty_days > 0 ? `오늘 주문해도 ${emptyText(item.empty_days)} 팔 물건이 없어요` : !s && early && "물건이 오기 전에 떨어져요",
    item.unconfirmed_qty > 0 && `언제 올지 모르는 ${count(item.unconfirmed_qty)}는 빼고 계산했어요`,
  ]
    .filter(Boolean) // 해당하는 말만 남긴다
    .join(". ");
}

// 무엇으로 계산했는지. 가정값과 실제 기록을 구분한다
export function basisText(item: Pick<Item, "data_as_of" | "daily_text" | "source"> & Partial<Pick<Item, "learned">>): string {
  const from = item.learned?.kind === "sales" ? "다시 센 재고로 어림한 값" : item.source === "assumed" ? "직접 알려 주신 값" : "실제 판매 기록"; // 판매량이 어디서 왔는지
  return `${monthDay(item.data_as_of)} 기준 예상이에요. ${item.daily_text} 팔려요(${from})`;
}
