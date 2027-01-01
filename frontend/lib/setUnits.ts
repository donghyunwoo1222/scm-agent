import type { SetAnswer, SetUnit } from "./types.ts"; // 세트 답변의 모양

export const SET_QUESTION = "재고를 낱개로 세나요, 세트로 세나요?"; // 재고 줄의 질문
export const MAX_SET_SIZE = 1_000_000; // 서버에서 받는 가장 큰 수
export const setCount = (qty: number, unit?: SetUnit | null) => `${qty.toLocaleString("ko-KR")}${unit === "set" ? "세트" : "개"}`; // 오른쪽 수량
export const validSetSize = (size?: number) => size !== undefined && Number.isInteger(size) && size > 0 && size <= MAX_SET_SIZE; // 한 세트의 개수
export const answered = (hint: number | null, answer?: SetAnswer) => !!answer && (answer.unit === "set" || validSetSize(answer.per_sale ?? hint ?? undefined)); // 저장해도 되는 답

// 새 상품은 서버에 저장하기 전에도 단위를 물을 수 있다.
export function nameSetHint(name: string): number | null | undefined {
  const match = /(?<!\d)([1-9]\d*)\s*(?:개|입|매|켤레|P(?![A-Z]))|(?<!\d)1\s*\+\s*1(?!\d)/i.exec(name); // 서버와 같은 표시
  if (!match) return name.includes("세트") ? null : undefined; // 세트가 아니면 묻지 않는다
  const size = match[1] ? Number(match[1]) : 2; // 1+1은 두 개다
  return validSetSize(size) ? size : null; // 너무 큰 표시는 다시 묻는다
}
