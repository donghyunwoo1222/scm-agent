"use client"; // 되돌리지 못한 이유를 기억해야 해서 브라우저에서 돈다

import { useState } from "react"; // 화면이 기억하는 값
import { errorText, send } from "../lib/api.ts"; // 서버에 보내기
import { count, fullName, hasWeekend, monthDay, reasonLine, salesRows, warnText } from "../lib/format.ts"; // 문장
import { Facts } from "./Facts"; // 계산 근거 줄
import { guard } from "../lib/guard.ts"; // 두 번 누름 막기
import { learnedText } from "../lib/learn.ts"; // 배운 값의 문장
import type { SetUnit, Item } from "../lib/types.ts"; // 제안의 모양
import { Button } from "./Button"; // 확인 버튼
import { Notice } from "./Notice"; // 알림 줄
import { Sheet } from "./Sheet"; // 아래에서 올라오는 창
import s from "./ui.module.css"; // 부품의 모양

// 계산 보기. 줄을 모두 더하면 주문 수량이 된다. item이 null이면 닫혀 있다. onUnlearned는 배운 값을 되돌린 뒤에 할 일이다
export function WhySheet({ item, onClose, onFixStock, onUnlearned }: { item: Item | null; onClose: () => void; onFixStock?: () => void; onUnlearned?: () => void }) {
  if (!item) return null;
  const warn = warnText(item); // 먼저 알려야 하는 말
  return (
    <Sheet open over={fullName(item)} title={`왜 ${count(item.order_qty, item.stock_unit)}예요?`} onClose={onClose}>
      {warn && <p className={s.warn}>{warn}</p>}
      {/* 이유를 차례로 보여 준다 */}
      <dl className={s.lines}>
        {item.lines.map((line) => (
          <div key={line.kind}>
            <dt>{reasonLine(line, hasWeekend(item.arrival_on, item.wait_today))}</dt>
            {/* 빼는 줄에만 부호를 붙인다 */}
            <dd>{line.qty < 0 ? "−" : ""}{count(Math.abs(line.qty), item.stock_unit)}</dd>
          </div>
        ))}
        <div className={s.sum}>
          <dt>주문할 수량</dt>
          <dd>{count(item.order_qty, item.stock_unit)}</dd>
        </div>
      </dl>
      {/* 자료 기준일과, 직접 알려 주신 값인지 */}
      <Facts rows={[{ label: "자료 기준일", value: monthDay(item.data_as_of), note: "이날 기준 예상이에요" }, ...salesRows(item)]} />
      {item.learned && <Learned learned={item.learned} unit={item.stock_unit} now={item.order_qty} onUnlearned={onUnlearned} />}
      <Button onClick={onClose}>확인</Button>
      {onFixStock && (
        <Button kind="quiet" onClick={onFixStock}>
          재고 고치기
        </Button>
      )}
    </Sheet>
  );
}

// 배운 값으로 계산했다는 줄. 전 값의 수량을 보여 주고 되돌릴 수 있게 한다
function Learned({ learned, now, unit, onUnlearned }: { learned: NonNullable<Item["learned"]>; now: number; unit?: SetUnit; onUnlearned?: () => void }) {
  const [failed, setFailed] = useState(""); // 되돌리지 못한 이유
  // 전 값으로 돌리고 새로 계산하게 한다
  async function undo() {
    try {
      await send("POST", `/api/questions/${learned.answer_id}/undo`);
      onUnlearned!();
    } catch (e) {
      setFailed(errorText(e)); // 그 사이 직접 고쳤으면 되돌릴 수 없다
    }
  }
  return <div className={s.learned}>{failed ? <Notice tone="hot" text={failed} /> : <Notice text={learnedText(learned, now, unit)} action={onUnlearned && { label: "되돌리기", onClick: () => guard.run(undo) }} />}</div>;
}
