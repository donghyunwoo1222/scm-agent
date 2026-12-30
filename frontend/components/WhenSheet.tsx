import { useState } from "react"; // 고른 날
import { monthDay } from "../lib/format.ts"; // "1월 2일"
import { guard } from "../lib/guard.ts"; // 두 번 누름 막기
import { addDays } from "../lib/order.ts"; // 어제 날짜
import type { Day } from "../lib/types.ts"; // 날짜의 모양
import { DateCalendar } from "./DateField"; // 날짜 고르기
import { Row } from "./Row"; // 고를 줄
import { Sheet } from "./Sheet"; // 아래에서 올라오는 창

// 지난 일이 언제였는지 묻는 창. from부터 오늘까지만 고를 수 있다. unknown을 주면 "모르겠어요"도 있고 null을 준다
export function WhenSheet({ title, label, from, today, unknown, confirm, onPick, onClose }: { title: string; label: string; from: Day; today: Day; unknown?: string; confirm?: (day: Day) => string; onPick: (day: Day | null) => unknown; onClose: () => void }) { // 화면에 맞는 제목과 확인 문구를 받는다
  const yesterday = addDays(today, -1); // 어제
  const [picking, setPicking] = useState(false); // 더 전 날짜를 달력에서 고르는 중인지
  const pick = (day: Day | null) => guard.run(() => onPick(day)); // 빠르게 두 번 눌러도 한 번만 답한다
  return (
    <Sheet open title={title} onClose={onClose}>
      <Row title="오늘" note={monthDay(today)} onClick={() => pick(today)} />
      {from < today && <Row title="어제" note={monthDay(yesterday)} onClick={() => pick(yesterday)} />}
      {/* 오늘과 어제는 바로 답하고 더 전 날짜는 달력에서 확인한다 */}
      {from < yesterday && <Row title="더 전" note="달력에서 골라요" label={`더 전: ${label} 고르기`} onClick={() => setPicking(true)} />}
      {unknown && <Row title="모르겠어요" note={unknown} onClick={() => pick(null)} />}
      {/* 달력을 닫으면 빠른 선택으로 돌아간다 */}
      {picking && <DateCalendar title={title} today={today} min={from || undefined} max={today} confirm={confirm} onPick={onPick} onClose={() => setPicking(false)} />}
    </Sheet>
  );
}
