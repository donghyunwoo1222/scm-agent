"use client"; // 적는 값을 기억해야 해서 브라우저에서 돈다

import { useState } from "react"; // 화면이 기억하는 값
import { errorText } from "../lib/api.ts"; // 오류를 문장으로
import { count } from "../lib/format.ts"; // "1,200개"
import { saveCount, type Typed } from "../lib/stock.ts"; // 센 재고 저장
import type { Product } from "../lib/types.ts"; // 상품의 모양
import { Button } from "./Button"; // 버튼
import { Notice } from "./Notice"; // 알림 줄
import { NowLine, NumberPad } from "./NumberPad"; // 숫자판
import s from "./stock.module.css"; // 이 부품의 모양

// 센 재고를 적고 저장하는 숫자판. 상품이 바뀌면 key를 바꾼다. onSkip이 있으면 안 적고 넘어갈 수 있다.
// onSave가 있으면 저장은 부른 화면이 한다. startDays는 그때 다시 물을 며칠치이고, more면 셀 것이 더 있다
export function StockForm({ id, name, typed, onTyped, onSaved, onSave, startDays = 0, more, onSkip }: { id: number; name: string; typed: Typed; onTyped: (typed: Typed) => void; onSaved?: (product: Product) => unknown; onSave?: (sure: boolean) => unknown; startDays?: number; more?: boolean; onSkip?: () => void }) {
  const [field, setField] = useState<keyof Typed>("shelf"); // 지금 적는 칸: 선반 또는 안 보낸 주문
  const [days, setDays] = useState(startDays); // 너무 많아 보이면 며칠치인지. 0이면 묻지 않는다
  const [failed, setFailed] = useState(""); // 저장하지 못한 이유
  const unsent = field === "unsent"; // 안 보낸 주문을 적는 중인지
  const empty = typed.shelf === ""; // 선반 수를 아직 안 적었는지

  // 저장한다. 너무 많아 보이면 한 번 묻고, 맞다고 하면 그대로 넣는다
  async function save() {
    setFailed("");
    try {
      if (onSave) return void (await onSave(days > 0));
      const answer = await saveCount(id, typed, days > 0); // 상품 또는 며칠치인지
      if (typeof answer === "number") return setDays(answer);
      await onSaved?.(answer);
    } catch (e) {
      setFailed(errorText(e)); // 적은 수량은 그대로 둔다
    }
  }

  return (
    <>
      <NowLine name={unsent ? `${name} 안 보낸 주문` : name} text={typed[field] === "" ? "몇 개" : count(Number(typed[field]))} />
      {/* 이미 팔렸지만 아직 선반에 있는 수. 서버가 재고에서 뺀다 */}
      <button type="button" className={s.unsent} aria-pressed={unsent} onClick={() => setField(unsent ? "shelf" : "unsent")}>
        <span>{unsent ? "선반에 있는 수 적기" : "아직 안 보낸 주문이 있어요"}</span>
        <span>{Number(typed.unsent) > 0 && `−${count(Number(typed.unsent))}`}</span>
      </button>
      <NumberPad
        key={field}
        value={typed[field]}
        maxLength={5}
        onChange={(value) => {
          setDays(0); // 고쳤으면 다시 묻지 않는다
          onTyped({ ...typed, [field]: value });
        }}
      />
      {/* 50개를 500개로 잘못 적은 것을 여기서 막는다 */}
      {days > 0 && <Notice tone="hot" text={`${days}일치예요. 맞나요?`} />}
      {failed && <Notice tone="hot" text={failed} />}
      {empty && onSkip ? (
        <Button kind="weak" onClick={onSkip}>
          건너뛰기
        </Button>
      ) : (
        <Button disabled={empty} onClick={save}>
          {empty ? "선반에 몇 개 있는지 적어 주세요" : days ? "네, 맞아요" : onSkip || more ? "다음" : "저장"}
        </Button>
      )}
    </>
  );
}
