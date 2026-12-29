"use client"; // 답한 것을 기억해야 해서 브라우저에서 돈다

import { useRouter } from "next/navigation"; // 화면 옮기기
import { useState } from "react"; // 화면이 기억하는 값
import { errorText, isCode, send } from "../lib/api.ts"; // 서버에 보내기
import { guard } from "../lib/guard.ts"; // 두 번 누름 막기
import { cardText } from "../lib/learn.ts"; // 묻는 말
import type { Question } from "../lib/types.ts"; // 질문의 모양
import { useGet } from "../lib/useGet.ts"; // 서버에서 읽기
import { Button } from "./Button"; // 버튼
import { Notice } from "./Notice"; // 알림 줄
import s from "./ui.module.css"; // 부품의 모양

type Target = { order_id: number } | { product_id: number }; // 무엇을 보고 묻는지

// 답한 값이 실제와 다르면 한 번 묻는 카드. 물을 것이 없으면 아무것도 그리지 않고, 답하지 않아도 된다
export function LearnCard({ target, onChanged }: { target: Target; onChanged?: () => void }) {
  const router = useRouter(); // 화면 옮기기
  const path = "order_id" in target ? `/api/orders/${target.order_id}/question` : `/api/products/${target.product_id}/question`; // 물을 것을 읽는 주소
  const { data } = useGet<{ question: Question | null }>(path); // 못 읽으면 묻지 않는다
  const [done, setDone] = useState<{ text: string; id?: number } | null>(null); // 답한 뒤에 보여 줄 말과, 되돌릴 수 있으면 답의 번호
  const [failed, setFailed] = useState(""); // 저장하지 못한 이유
  const q = data?.question; // 지금 물을 것

  // 답을 보낸다. 그 사이 값이 바뀌었으면 카드를 닫는다
  async function answer(yes: boolean, text: string) {
    setFailed("");
    try {
      const { id } = await send<{ id: number }>("POST", "/api/questions/answer", { ...target, kind: q!.kind, evidence: q!.evidence, to: q!.to, yes });
      setDone(yes ? { text, id } : { text: "지금대로 둘게요" });
      if (yes) onChanged?.();
    } catch (e) {
      if (isCode(e, "QUESTION_CHANGED")) setDone({ text: errorText(e) });
      else setFailed(errorText(e));
    }
  }

  // 방금 한 "네"를 되돌린다
  async function undo(id: number) {
    try {
      await send("POST", `/api/questions/${id}/undo`);
      setDone({ text: "전으로 되돌렸어요" });
      onChanged?.();
    } catch (e) {
      setDone({ text: errorText(e) });
    }
  }

  if (done) {
    const { text, id } = done;
    return (
      <div className={s.told}>
        <Notice text={text} action={id ? { label: "되돌리기", onClick: () => guard.run(() => undo(id)) } : undefined} />
      </div>
    );
  }
  if (!q) return null;
  if (q.kind === "missing") {
    // 팔렸을 텐데 재고가 줄지 않았다. 값을 바꾸지 않고 기록만 보게 한다
    return (
      <div className={s.told}>
        <Notice text="재고가 줄지 않았어요. 도착을 안 적은 것이 있나요?" action={{ label: "기록 보기", onClick: () => router.push("/history") }} />
      </div>
    );
  }
  const { text, note, no, done: after } = cardText(q);
  return (
    <section className={s.learn} aria-label="계산에 쓰는 값 확인">
      <p>{text}</p>
      {note && <small>{note}</small>}
      {failed && <Notice tone="hot" text={failed} />}
      {/* 아래의 파란 버튼이 이 화면의 할 일이라 카드 버튼은 옅게 둔다 */}
      <div>
        <Button kind="quiet" onClick={() => answer(false, after)}>
          {no}
        </Button>
        <Button kind="weak" onClick={() => answer(true, after)}>
          네
        </Button>
      </div>
    </section>
  );
}
