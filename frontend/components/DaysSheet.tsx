"use client"; // 바꾸는 값을 기억해야 해서 브라우저에서 돈다

import { useState } from "react"; // 화면이 기억하는 값
import { arrive, whenText } from "../lib/format.ts"; // 문장
import type { Arrival } from "../lib/types.ts"; // 도착일의 모양
import { useGet } from "../lib/useGet.ts"; // 서버에서 읽기
import { Button } from "./Button"; // 확인 버튼
import { Icon } from "./Icon"; // 줄이기, 늘리기
import { Row } from "./Row"; // 주말 줄
import { Sheet } from "./Sheet"; // 아래에서 올라오는 창
import s from "./ui.module.css"; // 부품의 모양

const LONG = 10; // 이보다 길면 주말을 넣어 셌는지 보여 준다. 세는 일은 서버가 한다

// 며칠 만에 오는지의 답. null인 칸은 사용자가 고르지 않은 것이라 서버가 정한다
export type Days = { lead_days: number; count_weekends: boolean | null; delivers_weekend: boolean | null };

// 서버에 보낼 칸만 남긴다. 고르지 않은 칸은 보내지 않는다
export const daysBody = (days: Days) => Object.fromEntries(Object.entries(days).filter(([, v]) => v !== null));

// 저장하지 않고 도착일만 미리 본다. 날수를 아직 안 적었으면 묻지 않는다
export function useArrival(days: Days, supplierId?: number) { // 기존 거래처는 쉬는 날도 반영한다
  const query = new URLSearchParams(Object.entries(daysBody(days)).map(([k, v]) => [k, String(v)])); // 주소 뒤에 붙일 값
  if (supplierId !== undefined) query.set("supplier_id", String(supplierId)); // 거래처 번호만 보낸다
  return useGet<Arrival>(days.lead_days > 0 ? `/api/arrival?${query}` : null);
}

// 주말 줄. 묻지 않고 채워 두고, 다르면 한 번 눌러 바꾼다
export function WeekendRow({ days, arrival, onChange }: { days: Days; arrival?: Arrival; onChange: (days: Days) => void }) {
  if (days.lead_days > LONG && !days.delivers_weekend) {
    const counted = days.count_weekends ?? arrival?.count_weekends ?? true; // 고른 값, 없으면 서버가 정한 값
    return (
      // 10일이 넘으면 주말이 든 날수로 셌다고 알리고, 빼고 셀 수 있게 한다
      <Row
        title={counted ? `주말까지 넣은 ${days.lead_days}일로 셌어요` : `주말은 빼고 ${days.lead_days}일로 셌어요`}
        note={arrival ? `${whenText(arrival.arrival_on, arrival.ordered_on)} 와요` : " "}
        action={counted ? "주말은 빼고 세기" : "주말도 넣어 세기"}
        onClick={() => onChange({ ...days, count_weekends: !counted })}
      />
    );
  }
  return (
    // 10일까지는 주말에 오는지를 보여 준다
    <Row
      title={days.delivers_weekend ? "주말에도 와요" : "주말에는 안 와요"}
      note={days.delivers_weekend ? "토요일과 일요일도 넣어 계산했어요" : "토요일과 일요일은 빼고 계산했어요"}
      action="바꾸기"
      onClick={() => onChange({ ...days, count_weekends: null, delivers_weekend: !days.delivers_weekend })}
    />
  );
}

// 걸리는 날을 하루씩 바꾸는 창. 열 때마다 새로 그려야 하므로 닫을 때는 아예 그리지 않는다
export function DaysSheet({ leadDays, countWeekends, deliversWeekend, supplierId, onSave, onClose }: { leadDays: number; countWeekends: boolean | null; deliversWeekend: boolean | null; supplierId?: number; onSave: (days: Days) => unknown; onClose: () => void }) { // 저장한 거래처라면 미리 보기에도 쉬는 날을 넣는다
  const [days, setDays] = useState<Days>({ lead_days: leadDays, count_weekends: countWeekends, delivers_weekend: deliversWeekend }); // 창 안에서만 바뀐다
  const { data: arrival } = useArrival(days, supplierId); // 바꾼 날수의 도착일
  const step = (by: number) => setDays({ ...days, lead_days: days.lead_days + by, count_weekends: null }); // 날수가 바뀌면 주말을 세는 방법은 다시 서버가 정한다
  return (
    <Sheet open title="며칠 만에 와요?" sub={arrival ? arrive(arrival.arrival_on, arrival.ordered_on) : " "} onClose={onClose}>
      {/* 하루 줄이기, 지금 날수, 하루 늘리기 */}
      <div className={s.stepper}>
        <button type="button" aria-label="하루 줄이기" disabled={days.lead_days <= 1} onClick={() => step(-1)}>
          <Icon name="minus" />
        </button>
        <span aria-live="polite">{days.lead_days}일</span>
        <button type="button" aria-label="하루 늘리기" disabled={days.lead_days >= 99} onClick={() => step(1)}>
          <Icon name="plus" />
        </button>
      </div>
      <WeekendRow days={days} arrival={arrival} onChange={setDays} />
      <div className={s.sheetGap} />
      <Button onClick={() => onSave(days)}>확인</Button>
    </Sheet>
  );
}
