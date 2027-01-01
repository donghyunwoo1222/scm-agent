import type { Fact } from "../lib/format.ts"; // 설명 한 줄의 모양
import s from "./ui.module.css"; // 부품의 모양

// 계산 근거처럼 짧은 값 여러 개. 통장 내역처럼 이름은 왼쪽, 값은 오른쪽
export function Facts({ rows }: { rows: Fact[] }) {
  return (
    <dl className={s.facts}>
      {rows.map((row) => (
        <div key={row.label}>
          <dt>
            {row.label}
            {row.note && <small>{row.note}</small>}
          </dt>
          <dd>{row.value}</dd>
        </div>
      ))}
    </dl>
  );
}
