import type { Day, OrderLine, Total } from "./types.ts"; // 서버가 주는 값의 모양

// "어떻게 됐나요?" 화면의 규칙. 서버가 준 상품 줄에 사용자가 고친 것만 합친다

export type Answer = "bought" | "later" | "skip"; // 샀어요 / 아직이에요 / 안 샀어요
export const ANSWERS: { value: Answer; label: string }[] = [
  { value: "bought", label: "샀어요" },
  { value: "later", label: "아직이에요" },
  { value: "skip", label: "안 샀어요" },
];

type Changed = { answer?: Answer; qty?: number; unit_price?: number }; // 상품 하나에서 고친 것
export type Result = { lines: Record<number, Changed>; on: Day | null; due: Day | null }; // 줄 번호마다 고친 것, 주문한 날, 들은 도착일
export const NO_RESULT: Result = { lines: {}, on: null, due: null }; // 아직 아무것도 안 고침

export type ResultLine = OrderLine & { answer: Answer }; // 답까지 합친 줄

// 아직 주문 전인 상품에 고친 것을 합친다. 손대지 않은 상품은 "샀어요"다
export const resultLines = (lines: OrderLine[], result: Result): ResultLine[] =>
  lines.filter((l) => l.status === "approved").map((l) => ({ ...l, answer: "bought", ...result.lines[l.id] }));

// 산 상품의 합계. 가격을 모르면 0원으로 치지 않고 따로 센다
export function boughtTotal(lines: ResultLine[]): Total {
  const bought = lines.filter((l) => l.answer === "bought"); // 산 상품만
  return {
    amount: bought.reduce((sum, l) => sum + l.qty * (l.unit_price ?? 0), 0),
    unknown_count: bought.filter((l) => l.unit_price === null).length,
  };
}

// 서버에 보낼 내용. 수량과 가격은 고친 것만 들어간다
export const resultBody = (lines: ResultLine[], result: Result) => ({
  lines: lines.map(({ id, version, answer }) => ({ ...result.lines[id], id, version, answer })),
  ordered_on: result.on,
  due_on: result.due,
});
