"use client"; // 고른 값을 기억해야 해서 브라우저에서 돈다

import { useState } from "react"; // 화면이 기억하는 값
import { monthDay } from "../lib/format.ts"; // "1월 2일"
import { guard } from "../lib/guard.ts"; // 두 번 누름 막기
import { addDays } from "../lib/order.ts"; // 며칠 뒤의 날짜
import type { Day } from "../lib/types.ts"; // 날짜의 모양
import { Button } from "./Button"; // 확인 버튼
import { DateField } from "./DateField"; // 날짜 고르기
import { Row } from "./Row"; // 고를 줄
import { Sheet } from "./Sheet"; // 아래에서 올라오는 창
import s from "./letter.module.css"; // 이 파일 부품들의 모양

// late는 늦는 물건, back은 거래처에 다시 들어올 물건을 묻는다
const ASK = {
  late: { title: "언제 온대요?", quick: [["내일", 1], ["일주일 뒤", 7]], unknown: "없다고 보고 주문할 수량을 계산해요", save: "이날 오는 것으로 계산하기" },
  back: { title: "언제 다시 들어와요?", quick: [["일주일 뒤", 7], ["한 달 뒤", 30]], unknown: "일주일 뒤 다시 물어볼게요", save: "이날부터 다시 알려 주세요" },
} as const;

// 날짜를 묻는 창. onPick에 고른 날을 주고, 모르면 null을 준다. 열 때만 그린다
export function LateSheet({ kind = "late", today, onPick, onClose }: { kind?: keyof typeof ASK; today: Day; onPick: (day: Day | null) => unknown; onClose: () => void }) {
  const [picking, setPicking] = useState(false); // 달력으로 고르는 중인지
  const [day, setDay] = useState<Day | null>(null); // 달력에서 고른 날
  const ask = ASK[kind]; // 이번에 묻는 말
  const pick = (d: Day | null) => guard.run(() => onPick(d)); // 빠르게 두 번 눌러도 한 번만 답한다
  return (
    <Sheet open title={ask.title} onClose={onClose}>
      {picking ? (
        <>
          {/* 거래처가 알려 준 날. 내일부터 1년 안에서 고른다 */}
          <div className={s.date}>
            <DateField label={ask.title} value={day} min={addDays(today, 1)} max={addDays(today, 365)} onChange={setDay} />
          </div>
          <Button disabled={!day} onClick={() => onPick(day)}>
            {day ? ask.save : "날짜를 골라 주세요"}
          </Button>
        </>
      ) : (
        <>
          {/* 자주 고르는 날 */}
          {ask.quick.map(([label, days]) => (
            <Row key={label} title={label} note={monthDay(addDays(today, days))} onClick={() => pick(addDays(today, days))} />
          ))}
          <Row title="날짜 고르기" note="거래처가 알려 준 날이 있으면" onClick={() => setPicking(true)} />
          <Row title="아직 몰라요" note={ask.unknown} onClick={() => pick(null)} />
        </>
      )}
    </Sheet>
  );
}
