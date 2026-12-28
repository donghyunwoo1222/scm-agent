import { monthDay } from "../lib/format.ts"; // "1월 2일"
import { guard } from "../lib/guard.ts"; // 두 번 누름 막기
import { addDays } from "../lib/order.ts"; // 어제 날짜
import type { Day } from "../lib/types.ts"; // 날짜의 모양
import { DateField } from "./DateField"; // 날짜 고르기
import { Row } from "./Row"; // 고를 줄
import { Sheet } from "./Sheet"; // 아래에서 올라오는 창
import s from "./ui.module.css"; // 부품의 모양

// 지난 일이 언제였는지 묻는 창. from부터 오늘까지만 고를 수 있다. unknown을 주면 "모르겠어요"도 있고 null을 준다
export function WhenSheet({ title, label, from, today, unknown, onPick, onClose }: { title: string; label: string; from: Day; today: Day; unknown?: string; onPick: (day: Day | null) => unknown; onClose: () => void }) {
  const yesterday = addDays(today, -1); // 어제
  const pick = (day: Day | null) => guard.run(() => onPick(day)); // 빠르게 두 번 눌러도 한 번만 답한다
  return (
    <Sheet open title={title} onClose={onClose}>
      <Row title="오늘" note={monthDay(today)} onClick={() => pick(today)} />
      {from < today && <Row title="어제" note={monthDay(yesterday)} onClick={() => pick(yesterday)} />}
      {from < yesterday && (
        <div className={s.earlier}>
          <Row title="더 전" note="달력에서 골라요" />
          <DateField label={label} action="날짜 고르기" value={null} min={from || undefined} max={today} onChange={(day) => day && pick(day)} />
        </div>
      )}
      {unknown && <Row title="모르겠어요" note={unknown} onClick={() => pick(null)} />}
    </Sheet>
  );
}
