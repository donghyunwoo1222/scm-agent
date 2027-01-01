"use client"; // 고른 줄을 보이게 옮겨야 해서 브라우저에서 돈다

import { useContext, useEffect, useRef, type ReactNode } from "react"; // 화면이 바뀐 뒤 할 일
import { ListPane } from "../lib/pane.ts"; // 왼쪽 목록에서 보는 지금 주소
import { isAt } from "../lib/screen.ts"; // 이 줄의 내용이 열려 있는지
import { Icon } from "./Icon"; // 화살표와 체크
import s from "./ui.module.css"; // 부품의 모양

const TONE = { ink: s.ink, sub: s.sub, body: s.bodyTone, ac: s.ac, hot: s.hot }; // 글자 색 이름
type Tone = keyof typeof TONE;

// 한 줄에 넣는 값
export type RowProps = {
  title: string; // 이름
  note?: string; // 이름 아래 설명
  noteTone?: Tone; // 설명 색
  right?: ReactNode; // 오른쪽 수량이나 금액
  rightTone?: Tone; // 그 색
  rightNote?: string; // 오른쪽 아래 설명
  rightNoteTone?: Tone; // 그 색
  action?: string; // 화살표 대신 쓰는 말 (예: 바꾸기)
  onClick?: () => void; // 있으면 줄 전체가 버튼이다
  at?: string; // 이 줄이 여는 내용의 주소. PC 왼쪽 목록에서 고른 줄을 표시한다
  label?: string; // 화면 읽기 프로그램이 읽을 말. 없으면 보이는 글자를 읽는다
};

// 왼쪽 두 줄: 이름과 설명
const Two = ({ title, note, noteTone = "sub" }: Pick<RowProps, "title" | "note" | "noteTone">) => (
  <span className={s.two}>
    <span className={s.title}>{title}</span>
    {note && <span className={`${s.note} ${TONE[noteTone]}`}>{note}</span>}
  </span>
);

// 오른쪽 두 줄: 수량과 설명
const End = ({ right, rightTone = "ink", rightNote, rightNoteTone = "sub" }: RowProps) => (
  <span className={s.endTwo}>
    <span className={`${s.right} ${TONE[rightTone]}`}>{right}</span>
    {rightNote && <span className={`${s.note} ${TONE[rightNoteTone]}`}>{rightNote}</span>}
  </span>
);

// 목록의 한 줄: 이름은 왼쪽, 수량은 오른쪽. arrow를 끄면 화살표를 그리지 않는다
export function Row({ arrow = true, pressed, plain, className, ...row }: RowProps & { arrow?: boolean; pressed?: boolean; plain?: boolean; className?: string }) {
  const { action, onClick, label, at } = row; // 누르는 일에 쓰는 값
  const here = useContext(ListPane); // PC 왼쪽 목록이 아니면 null
  const current = !!at && !!here && isAt(here, at); // 오른쪽에 열려 있는 줄인지
  const button = useRef<HTMLButtonElement>(null); // 누르는 줄
  useEffect(() => {
    if (current) button.current?.scrollIntoView({ block: "nearest" }); // 주소로 바로 열어도 고른 줄이 보이게 한다
  }, [current]);
  const inside = (
    <>
      <Two {...row} />
      <span className={s.end}>
        {row.right !== undefined && <End {...row} />}
        {action && <span className={s.action}>{action}</span>}
        {/* 누르면 다른 곳으로 가는 줄에만 화살표를 둔다 */}
        {onClick && arrow && !action && (
          <span className={s.chevron}>
            <Icon name="next" size={20} width={1.8} />
          </span>
        )}
      </span>
    </>
  );
  const style = [s.row, plain && s.plain, className].filter(Boolean).join(" "); // plain은 이름과 값 한 줄짜리 얇은 줄
  if (!onClick) return <div className={style}>{inside}</div>; // 보기만 하는 줄
  return (
    <button ref={button} type="button" className={style} aria-current={current || undefined} aria-label={label} aria-pressed={pressed} onClick={onClick}>
      {inside}
    </button>
  );
}

// 눌러서 숫자판으로 적는 줄. 고르면 테두리가 생기고 화면 안으로 들어온다
export function EntryRow({ id, selected, ...row }: RowProps & { id: string; selected: boolean; onClick: () => void }) {
  const box = useRef<HTMLDivElement>(null); // 이 줄
  useEffect(() => {
    if (selected) box.current?.scrollIntoView({ block: "nearest" }); // 숫자판에 가리지 않게 한다
  }, [selected]);
  return (
    <div id={id} ref={box} className={selected ? s.entryOn : s.entry}>
      {/* 적는 중이면 오른쪽 숫자도 파랗게 */}
      <Row {...row} arrow={false} pressed={selected} rightTone={selected ? "ac" : row.rightTone} />
    </div>
  );
}

// 고르는 동그라미가 있는 줄. onEdit이 있으면 오른쪽 숫자를 따로 누를 수 있다
export function CheckRow({ checked, onToggle, onEdit, editLabel, quantityButton, ...row }: Omit<RowProps, "onClick" | "action"> & { checked: boolean; onToggle: () => void; onEdit?: () => void; editLabel?: string; quantityButton?: boolean }) {
  return (
    <div className={s.checkRow}>
      {/* 줄을 누르면 고르거나 뺀다 */}
      <button type="button" role="checkbox" aria-checked={checked} aria-label={row.label} className={s.check} onClick={onToggle}>
        <span className={s.tick} aria-hidden="true">
          <Icon name="check" size={16} width={3} />
        </span>
        <Two {...row} />
      </button>
      {/* 오른쪽 숫자 */}
      {onEdit ? (
        <button type="button" aria-label={editLabel} className={quantityButton ? s.quantityButton : s.edit} onClick={onEdit}>
          <End {...row} />
        </button>
      ) : (
        row.right !== undefined && <End {...row} />
      )}
    </div>
  );
}
