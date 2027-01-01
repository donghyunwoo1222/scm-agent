import { count } from "./format.ts"; // "1,200개"
import type { SetUnit, Item, Question } from "./types.ts"; // 서버가 주는 값의 모양

// 답한 값이 실제와 다를 때 묻는 말. 무엇을 물을지는 서버가 정하고, 여기서는 문장만 만든다

const DAY = ["일", "월", "화", "수", "목", "금", "토"]; // 자바스크립트는 일요일이 0이다

type Card = { text: string; note?: string; no: string; done: string }; // 묻는 말, 덧붙이는 말, 거절하는 말, "네" 뒤에 보여 줄 말

// 카드에 적을 말
export function cardText(q: Exclude<Question, { kind: "missing" }>): Card {
  switch (q.kind) {
    case "late": // 주말을 빼고 센 날수는 그렇다고 말한다. 15일 만에 왔는데 "11일"만 보이면 틀린 줄 안다
      return { text: `이번에는 ${q.skips_weekends ? "주말 빼고 " : ""}${q.to}일 걸렸어요. 앞으로 ${q.to}일로 계산할까요?`, no: "이번만 늦었어요", done: `앞으로 ${q.to}일로 계산할게요` };
    case "early":
      return { text: `두 번 모두 일찍 왔어요. 앞으로 ${q.skips_weekends ? "주말 빼고 " : ""}${q.to}일로 계산할까요?`, no: "아니요", done: `앞으로 ${q.to}일로 계산할게요` };
    case "weekend":
      return {
        text: `${DAY[new Date(q.arrived_on).getUTCDay()]}요일에 왔네요. 주말에도 와요?`,
        note: q.to === q.from ? undefined : `토·일도 넣어 ${q.to}일로 셀게요`, // 날수까지 바뀔 때만
        no: "이번만",
        done: "앞으로 주말에도 오는 것으로 계산할게요",
      };
    case "span":
      return { text: "두 번 모두 한 달치쯤 주문했어요. 앞으로 한 달치로 제안할까요?", no: "아니요", done: "앞으로 한 달치로 제안할게요" };
    case "sales": {
      const to = q.from_text.startsWith("하루 ") ? q.to_text.replace("하루 ", "") : q.to_text; // "하루"를 두 번 쓰지 않는다
      return { text: `다시 세어 보니 ${q.to_text}쯤 팔렸어요(어림값). ${q.from_text}를 ${to}로 바꿀까요?`, no: "아니요", done: `앞으로 ${q.to_text}로 계산할게요` };
    }
  }
}

const WHAT = { late: "걸리는 날", early: "걸리는 날", weekend: "주말에 오는지", span: "며칠치", sales: "파는 양" }; // 바뀐 값의 이름

// 계산 보기의 한 줄. 전 값이면 몇 개였는지
export function learnedText({ kind, before_qty }: NonNullable<Item["learned"]>, now: number, unit?: SetUnit): string {
  const before = before_qty === null ? "전에는 아직 주문할 때가 아니었어요" : `전에${before_qty === now ? "도" : "는"} ${count(before_qty, unit)}였어요`; // now는 지금 제안한 수량이다
  return `${WHAT[kind]}, 답한 대로 바꿔 계산했어요. ${before}`;
}
