import { monthDay } from "../lib/format.ts"; // "1월 2일"
import type { Day } from "../lib/types.ts"; // 날짜의 모양
import s from "./ui.module.css"; // 부품의 모양

// 날짜 고르기. 누르면 휴대폰의 달력이 열린다. action을 주면 날짜 대신 "고치기" 같은 말을 보여 준다
export function DateField({ label, value, min, max, action, onChange }: { label: string; value: Day | null; min?: Day; max?: Day; action?: string; onChange: (day: Day | null) => void }) {
  return (
    <label className={action ? s.dateAction : s.dateField}>
      {/* 보이는 글자. 화면 읽기 프로그램은 아래 칸을 읽는다 */}
      <span aria-hidden="true">{action ?? (value ? monthDay(value) : "날짜 고르기")}</span>
      <input type="date" aria-label={label} value={value ?? ""} min={min} max={max} onChange={(e) => onChange(e.target.value || null)} />
    </label>
  );
}
