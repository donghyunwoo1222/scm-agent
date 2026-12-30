"use client"; // 창을 열고 닫아서 브라우저에서 돈다

import { useState } from "react"; // 화면이 기억하는 값
import { dotDay } from "../lib/format.ts"; // 날짜 문장
import type { Day } from "../lib/types.ts"; // 날짜의 모양
import { Icon } from "./Icon"; // 화살표와 체크
import { Row, type RowProps } from "./Row"; // 한 줄
import { Sheet } from "./Sheet"; // 아래에서 올라오는 창
import s from "./stock.module.css"; // 이 부품의 모양

// 통장 내역처럼 보이는 한 줄. before는 윗줄의 날짜다. 같은 날이면 날짜를 다시 쓰지 않는다
export function LedgerRow({ on, before, tall, ...row }: RowProps & { on: Day; before?: Day; tall?: boolean }) {
  return (
    <div className={tall ? `${s.ledger} ${s.ledgerTall}` : s.ledger}>
      <span className={s.day}>{on !== before && dotDay(on)}</span>
      <Row {...row} arrow={false} />
    </div>
  );
}

// 보고 싶은 내역을 고르는 글자 버튼과 창
export function Filter<T extends string>({ title, options, value, onChange }: { title: string; options: readonly T[]; value: T; onChange: (value: T) => void }) {
  const [open, setOpen] = useState(false); // 창이 열려 있는지
  return (
    <>
      <button type="button" className={s.filter} aria-haspopup="dialog" onClick={() => setOpen(true)}>
        {value}
        <Icon name="next" size={16} />
      </button>
      <Sheet open={open} title={title} onClose={() => setOpen(false)}>
        {options.map((o) => (
          // 지금 보고 있는 것에 체크를 붙인다
          <Row
            key={o}
            className={s.filterOption}
            title={o}
            right={o === value ? <Icon name="check" /> : undefined}
            rightTone="ac"
            arrow={false}
            pressed={o === value}
            onClick={() => {
              onChange(o);
              setOpen(false);
            }}
          />
        ))}
      </Sheet>
    </>
  );
}
