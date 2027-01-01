"use client"; // 누른 날짜와 키보드 초점을 브라우저에서 기억한다

import { useId, useLayoutEffect, useRef, useState, type KeyboardEvent } from "react"; // 달력 상태와 키보드 입력
import { calendarWeeks, dayOfWeek, firstOfMonth, limitDay, moveMonth, periodHasDays } from "../lib/calendar.ts"; // 시간대에 밀리지 않는 날짜 계산
import { monthDay } from "../lib/format.ts"; // "2월 8일" 모양으로 표시
import { addDays } from "../lib/order.ts"; // 날짜 더하기
import type { Day } from "../lib/types.ts"; // 연-월-일 문자열
import { Button } from "./Button"; // 확인 중에 두 번 눌리는 일을 막는다
import { Icon } from "./Icon"; // 달을 넘기는 화살표
import { Sheet } from "./Sheet"; // 초점을 관리하는 아래쪽 창
import s from "./ui.module.css"; // 공통 버튼과 달력 모양

type Range = { today: Day; min?: Day; max?: Day }; // 서버 기준 오늘과 고를 수 있는 날짜 범위
const FIELD_COPY = { // 날짜 입력의 용도별 질문과 확인 문구
  expected: { title: "언제 온대요?", confirm: (day: Day) => `${monthDay(day)}로 계산하기` }, // 앞으로 올 날로 다시 계산한다
  ordered: { title: "언제 주문했어요?", confirm: (day: Day) => `${monthDay(day)}에 주문했어요` }, // 실제 주문한 날을 기록한다
  closureStart: { title: "언제부터 쉬어요?", confirm: (day: Day) => `${monthDay(day)}부터 쉬어요` }, // 첫날을 고른다
  setChanged: { title: "언제부터 바뀌었어요?", confirm: (day: Day) => `${monthDay(day)}부터 적용하기` }, // 세트 구성이 바뀐 날을 고른다
  closureEnd: { title: "언제까지 쉬어요?", confirm: (day: Day) => `${monthDay(day)}까지 쉬어요` }, // 마지막 날을 고른다
}; // 같은 용도의 화면에서 같은 문구를 쓴다
type FieldProps = Range & { kind: keyof typeof FIELD_COPY; label: string; value: Day | null; action?: string; clearable?: boolean; onChange: (day: Day | null) => unknown }; // 날짜 입력의 용도와 이름과 값
type CalendarProps = Range & { title: string; value?: Day | null; confirm: (day: Day) => string; onPick: (day: Day) => unknown; onClear?: () => void; onClose: () => void }; // 달력에서 쓸 문구와 행동

const WEEKDAYS = ["일", "월", "화", "수", "목", "금", "토"]; // 시안처럼 일요일부터 표시한다
const fullDate = (day: Day) => `${Number(day.slice(0, 4))}년 ${monthDay(day)}`; // 화면 읽기용 날짜에 연도도 넣는다
const DAY_STEPS: Record<string, number> = { ArrowLeft: -1, ArrowRight: 1, ArrowUp: -7, ArrowDown: 7 }; // 좌우는 하루, 위아래는 한 주
const MONTH_ROWS = [[1, 2, 3], [4, 5, 6], [7, 8, 9], [10, 11, 12]]; // 세 달씩 네 줄로 표시한다
const MONTH_STEPS: Record<string, number> = { ArrowLeft: -1, ArrowRight: 1, ArrowUp: -3, ArrowDown: 3 }; // 좌우는 한 달, 위아래는 한 줄

export function DateField({ kind, label, value, action, clearable = true, onChange, ...range }: FieldProps) { // 날짜 입력의 용도에 맞는 공통 달력을 연다
  const [open, setOpen] = useState(false); // 달력 창을 열었는지
  const close = () => setOpen(false); // 달력을 닫고 기존 값은 둔다
  const text = action ?? (value ? monthDay(value) : "날짜 고르기"); // 화면에 표시할 글자
  const name = [text, label !== text && label, value && fullDate(value)].filter(Boolean).join(", "); // 보이는 글자와 날짜의 뜻을 함께 읽는다
  function apply(day: Day | null) { // 확인한 값만 바깥 화면에 전달한다
    close(); // 다시 열면 새 값에서 시작한다
    if (day !== value) return onChange(day); // 기존 날짜를 다시 확인하면 저장 요청을 보내지 않는다
  }
  return (
    <>
      {/* 보이는 동작과 현재 날짜를 화면 읽기 프로그램에도 알려 준다 */}
      <button type="button" className={action ? s.dateAction : s.dateField} aria-haspopup="dialog" aria-label={name} onClick={() => setOpen(true)}>
        {text}
      </button>
      {/* 값이 있는 입력은 비우기도 할 수 있다 */}
      {open && <DateCalendar {...range} {...FIELD_COPY[kind]} value={value} onPick={apply} onClear={value && clearable ? () => apply(null) : undefined} onClose={close} />}{/* 용도에 맞는 질문과 확인 문구를 쓴다 */}
    </>
  );
}

export function DateCalendar({ title, today, value, min, max, confirm, onPick, onClear, onClose }: CalendarProps) { // 날짜 입력과 빠른 선택 화면이 함께 쓰는 달력
  const allowed = (day: Day) => (!min || day >= min) && (!max || day <= max); // 양쪽 끝 날짜도 고를 수 있다
  const [selected, setSelected] = useState(value ?? null); // 파란색으로 표시할 날짜
  const [cursor, setCursor] = useState(value && allowed(value) ? value : today); // 값이 없으면 서버 기준 오늘에서 시작한다
  const active = limitDay(cursor, min, max); // 오늘이 범위 밖이면 가장 가까운 날짜에서 시작한다
  const [monthCursor, setMonthCursor] = useState<Day | null>(null); // 월 화면의 초점을 따로 기억하고 닫혀 있으면 비운다
  const monthGridId = useId(); // 제목 버튼과 월 표를 연결한다
  const focusCell = useRef<HTMLButtonElement>(null); // 탭으로 들어갈 날짜 또는 월 버튼
  const restoreFocus = useRef(false); // 표 안에서 이동하거나 표를 바꿀 때 초점을 옮긴다
  const month = firstOfMonth(active); // 화면에 보이는 달
  const weeks = calendarWeeks(month); // 일요일부터 토요일까지 주별로 그린다
  const monthLabel = `${Number(month.slice(0, 4))}년 ${Number(month.slice(5, 7))}월`; // 달력 위에 읽어 줄 연도와 월
  const canConfirm = selected !== null && allowed(selected); // 범위를 벗어난 기존 값은 다시 저장할 수 없다
  const year = (monthCursor ?? active).slice(0, 4); // 월 화면에서 보고 있는 연도
  const yearLabel = `${Number(year)}년`; // 앞자리의 0을 빼고 연도를 읽는다
  const monthStart = (number: number): Day => `${year}-${String(number).padStart(2, "0")}-01`; // 월 칸을 그달 첫날로 바꾼다
  const enabledMonths = monthCursor ? MONTH_ROWS.flat().filter((number) => periodHasDays(monthStart(number).slice(0, 7), min, max)) : []; // 고를 날이 있는 월만 이동에 쓴다
  const focusedMonth = Number(monthCursor?.slice(5, 7)); // 표에서 초점을 둘 월 번호
  const periodLength = monthCursor ? 4 : 7; // 월 화면에서는 연도까지, 날짜 화면에서는 월까지 비교한다
  const currentPeriod = (monthCursor ?? active).slice(0, periodLength); // 현재 보고 있는 해 또는 달
  const navStep = monthCursor ? 12 : 1; // 월 화면의 좌우 버튼은 한 해씩 옮긴다
  const prev = moveMonth(monthCursor ?? active, -navStep); // 앞 해 또는 달에서 같은 위치를 찾는다
  const next = moveMonth(monthCursor ?? active, navStep); // 다음 해 또는 달에서 같은 위치를 찾는다
  const prevPeriod = prev.slice(0, periodLength); // 앞 해 또는 달의 범위를 확인한다
  const nextPeriod = next.slice(0, periodLength); // 다음 해 또는 달의 범위를 확인한다
  const canGoBack = prevPeriod < currentPeriod && periodHasDays(prevPeriod, min, max); // 앞에 고를 날이 있을 때만 간다
  const canGoNext = nextPeriod > currentPeriod && periodHasDays(nextPeriod, min, max); // 뒤에 고를 날이 있을 때만 간다
  const navUnit = monthCursor ? "해" : "달"; // 화살표가 옮기는 단위를 읽어 준다

  useLayoutEffect(() => { // 새 날짜나 월 버튼이 그려진 뒤 초점을 옮긴다
    if (!restoreFocus.current) return; // 제목이나 넘김 버튼에 있는 초점은 유지한다
    restoreFocus.current = false; // 다음 화면 갱신에는 초점을 건드리지 않는다
    focusCell.current?.focus(); // 실제 날짜나 월 버튼에 초점을 준다
  }, [active, monthCursor]);

  function moveTo(day: Day, focus = false) { // 달 넘김과 키보드 이동에 같은 범위 제한을 쓴다
    const next = limitDay(day, min, max); // 범위를 벗어나면 끝 날짜에 멈춘다
    if (next === active || !allowed(next)) return; // 갈 수 있는 다른 날짜가 없으면 그대로 둔다
    restoreFocus.current = focus; // 키보드 이동으로 새 칸을 읽어야 하는지 적어 둔다
    setCursor(next); // 이동만 하고 선택은 유지한다
  }

  function onDayKey(event: KeyboardEvent<HTMLButtonElement>, day: Day) { // 날짜 버튼에서 키보드로 이동한다
    const step = DAY_STEPS[event.key]; // 방향키로 옮길 날짜 수
    let next: Day; // 이동할 날짜
    if (step) next = addDays(day, step); // 하루나 한 주 이동
    else if (event.key === "Home") next = addDays(day, -dayOfWeek(day)); // 이번 주의 첫날
    else if (event.key === "End") next = addDays(day, 6 - dayOfWeek(day)); // 이번 주의 마지막 날
    else if (event.key === "PageUp") next = moveMonth(day, -1); // 지난달의 같은 날
    else if (event.key === "PageDown") next = moveMonth(day, 1); // 다음 달의 같은 날
    else return; // 탭, 엔터, 스페이스는 버튼의 기본 동작을 쓴다
    event.preventDefault(); // 날짜를 옮길 때 화면도 함께 스크롤되는 일을 막는다
    moveTo(next, true); // 이동한 날짜를 화면 읽기 프로그램이 읽게 한다
  }

  function navigate(day: Day) { // 제목 양옆 버튼으로 보고 있는 범위를 옮긴다
    if (monthCursor) setMonthCursor(firstOfMonth(limitDay(day, min, max))); // 갈 해에서 가장 가까운 가능한 월을 탭 위치로 둔다
    else moveTo(day); // 날짜 화면의 기존 월 이동을 쓴다
  }

  function onMonthKey(event: KeyboardEvent<HTMLButtonElement>, number: number) { // 월 표 안에서 키보드로 이동한다
    const step = MONTH_STEPS[event.key]; // 방향키가 옮길 월 수를 찾는다
    let target: number | undefined; // 초점을 옮길 월 번호
    if (step) target = number + step; // 왼쪽과 오른쪽은 옆 칸, 위와 아래는 같은 열로 간다
    else if (event.key === "Home") target = enabledMonths[0]; // 고를 수 있는 첫 월로 간다
    else if (event.key === "End") target = enabledMonths.at(-1); // 고를 수 있는 마지막 월로 간다
    else return; // 탭, 엔터, 스페이스는 버튼의 기본 동작을 쓴다
    event.preventDefault(); // 방향키로 이동할 때 화면이 스크롤되지 않게 한다
    if (target === undefined || target === number || !enabledMonths.includes(target)) return; // 범위 밖의 월에는 초점을 주지 않는다
    restoreFocus.current = true; // 그려진 월 버튼으로 초점을 옮긴다
    setMonthCursor(monthStart(target)); // 둘러보는 위치만 바꾼다
  }

  function showDays(number: number) { // 월을 고르면 그달의 날짜 표를 연다
    setCursor(limitDay(monthStart(number), min, max)); // 그달에서 고를 수 있는 첫날로 이동한다
    restoreFocus.current = true; // 다시 나타나는 날짜 표로 초점을 옮긴다
    setMonthCursor(null); // 월 화면을 닫고 선택한 날짜는 유지한다
  }

  return (
    <Sheet open title={title} onClose={onClose}>
      <div className={s.calendarNav}>
        {/* 범위 끝에 닿아도 넘김 버튼에서 키보드 초점을 유지한다 */}
        <button type="button" aria-label={`이전 ${navUnit}`} aria-disabled={!canGoBack} onClick={() => canGoBack && navigate(prev)}>
          <Icon name="back" size={20} />{/* 시안 크기의 지난달 화살표 */}
        </button>
        <button
          type="button" // 제목으로 월 표를 열고 닫는다
          className={s.calendarToggle} // 작은 화살표와 제목을 한 버튼에 둔다
          aria-label={monthCursor ? `${yearLabel}, 날짜 보기` : `${monthLabel}, 월 고르기`} // 보이는 제목과 눌렀을 때 할 일을 읽어 준다
          aria-expanded={monthCursor !== null} // 월 표를 열었는지 읽어 준다
          aria-controls={monthCursor ? monthGridId : undefined} // 월 표가 열리면 연결한다
          onClick={(event) => { // 제목을 누르면 보고 있던 두 화면을 오간다
            if (monthCursor) { // 이미 월 표가 열려 있다
              setMonthCursor(null); // 원래 보고 있던 날짜 표로 돌아간다
              event.currentTarget.focus(); // 사라지는 월 버튼 대신 제목에 초점을 둔다
            } else { // 날짜 표에서 월 표를 연다
              restoreFocus.current = true; // 지금 보고 있는 월로 초점을 옮긴다
              setMonthCursor(month); // 지금 보고 있는 해와 월부터 표시한다
            }
          }}
        >
          {/* 제목이 바뀌면 연도나 연월을 읽어 준다 */}
          <span aria-live="polite">{monthCursor ? yearLabel : monthLabel}</span>
          {/* 작은 화살표는 버튼 이름에 포함하지 않는다 */}
          <Icon name="down" size={16} />
        </button>
        <button type="button" aria-label={`다음 ${navUnit}`} aria-disabled={!canGoNext} onClick={() => canGoNext && navigate(next)}>
          <Icon name="next" size={20} />{/* 시안 크기의 다음 달 화살표 */}
        </button>
      </div>
      {/* 월 표와 날짜 표는 같은 자리를 쓰고 각 표에 탭으로 들어갈 칸을 하나만 둔다 */}
      {monthCursor ? (
        <table id={monthGridId} className={`${s.calendarGrid} ${s.calendarMonths}`} role="grid" aria-label={`${yearLabel} 월 고르기`}>
          <tbody>
            {MONTH_ROWS.map((row) => ( // 한 줄에 세 달을 그린다
              <tr key={row[0]}>
                {row.map((number) => { // 각 월의 사용 여부와 초점 위치를 정한다
                  const enabled = enabledMonths.includes(number); // 고를 날이 있는 월만 누를 수 있다
                  const focused = enabled && number === focusedMonth; // 한 월만 탭으로 들어간다
                  return (
                    <td key={number} aria-selected={enabled ? monthStart(number) === month : undefined}>
                      <button
                        ref={focused ? focusCell : undefined} // 키보드로 이동한 월에 초점을 준다
                        type="button" // 이 월의 날짜 표를 연다
                        aria-label={`${yearLabel} ${number}월`} // 월과 함께 연도를 읽어 준다
                        disabled={!enabled} // 고를 날이 없는 월은 막는다
                        tabIndex={focused ? 0 : -1} // 탭 한 번으로 월 표에 들어간다
                        onKeyDown={(event) => onMonthKey(event, number)} // 방향키로 월을 옮긴다
                        onClick={() => showDays(number)} // 누르면 그달의 날짜 표로 간다
                      >
                        {number}월
                      </button>
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      ) : <table className={s.calendarGrid} role="grid" aria-label={`${monthLabel} 날짜`}>
        <thead>
          <tr>
            {WEEKDAYS.map((day) => <th key={day} scope="col" aria-label={`${day}요일`}>{day}</th>)}
          </tr>
        </thead>
        <tbody>
          {weeks.map((week) => (
            <tr key={week.find(Boolean)}>
              {week.map((day, index) => (
                <td key={index} aria-selected={day && allowed(day) ? day === selected : undefined}>
                  {day && (
                    <button
                      ref={day === active ? focusCell : undefined} // 키보드로 이동하면 이 날짜에 초점을 준다
                      type="button" // 날짜를 고르는 일과 저장을 구분한다
                      aria-label={fullDate(day)} // 같은 숫자라도 어느 달인지 읽어 준다
                      aria-current={day === today ? "date" : undefined} // 서버가 알려 준 오늘을 표시한다
                      disabled={!allowed(day)} // 범위 밖 날짜는 읽되 고를 수 없게 한다
                      tabIndex={day === active ? 0 : -1} // 날짜 칸을 한 번의 탭으로 들어간다
                      onKeyDown={(event) => onDayKey(event, day)} // 방향키로 날짜 사이를 옮긴다
                      onClick={() => { // 날짜를 누르면 선택만 한다
                        setCursor(day); // 마지막으로 누른 날짜에서 키보드 이동을 이어 간다
                        setSelected(day); // 파란 동그라미와 확인 버튼 문구를 바꾼다
                      }}
                    >
                      {Number(day.slice(8))}
                    </button>
                  )}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>}
      {/* 고른 날짜와 화면에서 할 일을 확인 버튼에 보여 준다 */}
      <Button disabled={!canConfirm} onClick={() => canConfirm && onPick(selected)}>
        {canConfirm ? confirm(selected) : "날짜를 골라 주세요"}{/* 날짜를 고른 뒤에는 화면에 맞는 동작을 보여 준다 */}
      </Button>
      {onClear && <button type="button" className={s.quiet} onClick={onClear}>날짜 비우기</button>}
    </Sheet>
  );
}
