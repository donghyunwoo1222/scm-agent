"use client"; // 달력에서 고른 날과 저장 상태를 기억한다

import { useRef, useState } from "react"; // 바꾸는 중인지와 달력 값을 기억한다
import { Button } from "../../../components/Button"; // 공통 저장 버튼
import { DateField } from "../../../components/DateField"; // 두 날짜를 고르는 공통 달력
import { Notice } from "../../../components/Notice"; // 읽기와 저장 오류를 알린다
import { Row } from "../../../components/Row"; // 거래처의 쉬는 날을 한 줄씩 보여 준다
import { Section } from "../../../components/Screen"; // 고르는 날짜의 뜻을 화면에 쓴다
import { Sheet } from "../../../components/Sheet"; // 거래처 안에서 날짜를 고르는 창
import ui from "../../../components/ui.module.css"; // 창 안의 간격
import { errorText, send } from "../../../lib/api.ts"; // 같은 저장 요청을 한 번 처리한다
import { fullName, monthDay } from "../../../lib/format.ts"; // 상품 이름과 날짜를 읽기 쉽게 쓴다
import { addDays } from "../../../lib/order.ts"; // 고를 수 있는 마지막 날을 계산한다
import type { Day } from "../../../lib/types.ts"; // 서버가 주는 날짜의 모양
import { useGet } from "../../../lib/useGet.ts"; // 쉬는 날과 서버 기준 오늘을 읽는다

type Closure = { id: number; start_on: Day; end_on: Day }; // 보이는 쉬는 날 한 줄
type Closures = { today: Day; closures: Closure[] }; // 서버의 오늘과 현재 쉬는 날
type ClosureChange = { advance: { product_id: number; name: string; option_name: string | null }[] }; // 휴무 전에 받을 상품
const lastDay = "9996-12-31"; // 서버가 받는 마지막 날짜
const periodEnd = (start: Day) => [addDays(start, 364), lastDay].sort()[0]; // 첫날부터 최대 365일이다
const namedDay = (day: Day) => `${Number(day.slice(0, 4))}년 ${monthDay(day)}`; // 해가 달라도 구분해서 읽는다

export function SupplierClosures({ supplierId, onChange }: { supplierId: number; onChange: () => void }) { // 저장한 거래처의 쉬는 날을 관리한다
  const path = `/api/suppliers/${supplierId}/closures`; // 서버는 로그인한 사업장 안에서 거래처를 찾는다
  const list = useGet<Closures>(path); // 이력 중 현재 쉬는 날만 읽는다
  const changing = useRef(false); // 요청이 끝나기 전에는 같은 버튼을 다시 처리하지 않는다
  const [open, setOpen] = useState(false); // 날짜를 고르는 창을 열었는지 기억한다
  const [start, setStart] = useState<Day | null>(null); // 쉬는 첫날
  const [end, setEnd] = useState<Day | null>(null); // 쉬는 마지막 날
  const [failed, setFailed] = useState(""); // 저장할 수 없었던 이유
  const [advance, setAdvance] = useState<ClosureChange["advance"]>([]); // 저장 직후 미리 주문할 상품
  const data = list.data; // 서버 기준 오늘이 오면 달력을 열 수 있다

  function openDates() { // 더할 날짜를 새로 고른다
    setStart(null); // 전에 고른 첫날을 비운다
    setEnd(null); // 전에 고른 마지막 날을 비운다
    setFailed(""); // 전에 본 오류를 비운다
    setOpen(true); // 날짜를 고르는 창을 연다
  }

  async function change(method: "POST" | "PATCH", url: string, body: { start_on: Day; end_on: Day } | { deleted: true }) { // 추가와 삭제가 같은 저장 규칙을 쓴다
    if (changing.current) return; // 저장 중에는 새 요청을 보내지 않는다
    changing.current = true; // 서버가 답할 때까지 기다린다
    setFailed(""); // 이번 요청의 오류만 보여 준다
    try { // 저장에 성공하면 현재 목록을 다시 읽는다
      const saved = await send<ClosureChange>(method, url, body); // 중복 방지 키와 고른 값만 보낸다
      setAdvance(saved.advance); // 서버가 알려 준 상품을 바로 보여 준다
      setOpen(false); // 날짜 창을 닫는다
      list.reload(); // 현재 쉬는 날을 다시 읽는다
      onChange(); // 거래처의 바뀐 도착일도 다시 읽는다
    } catch (error) { // 날짜를 다시 고르지 않고 재시도할 수 있다
      setFailed(errorText(error)); // 서버가 준 오류를 읽을 수 있게 보여 준다
    } finally { // 성공과 실패 모두 다음 요청을 받을 수 있다
      changing.current = false; // 버튼을 다시 쓸 수 있다
    }
  }

  return ( // 거래처 화면에 목록과 날짜 창을 넣는다
    <>
      <Row title="쉬는 날 · 더하기" label="쉬는 날 더하기" onClick={data ? openDates : undefined} />{/* 서버의 오늘을 받은 뒤 달력을 연다 */}
      {list.error != null && <Row title={errorText(list.error)} action="다시 읽기" onClick={list.reload} />}{/* 읽기 오류를 바로 다시 시도한다 */}
      {!open && failed && <Notice tone="hot" text={failed} />}{/* 지우지 못한 이유를 목록에 남긴다 */}
      {advance.length > 0 && <Notice text={`쉬기 전에 주문해요. ${advance.map(fullName).join(", ")}`} />}{/* 영향을 받는 상품을 읽어 준다 */}
      {data?.closures.map((row) => { // 쉬는 날마다 한 줄을 만들고 지우는 이름을 붙인다
        const range = row.start_on === row.end_on ? namedDay(row.start_on) : `${namedDay(row.start_on)} ~ ${namedDay(row.end_on)}`; // 하루면 날짜를 한 번만 쓴다
        return <Row key={row.id} title={range} action="지우기" label={`${range} 쉬는 날 지우기`} onClick={() => void change("PATCH", `${path}/${row.id}`, { deleted: true })} />; // 지운 날도 서버에는 이력을 남긴다
      })}
      {data && <Sheet open={open} title="쉬는 날 더하기" onClose={() => { if (!changing.current) setOpen(false); }}> {/* 거래처 안에서 날짜를 고른다 */}
        <Section>쉬는 첫날</Section>{/* 두 날짜를 화면에서도 구분한다 */}
        <DateField kind="closureStart" label="쉬는 첫날" today={data.today} min="0003-01-01" max={lastDay} value={start} clearable={false} onChange={(day) => { // 첫날을 고르면 마지막 날 범위를 다시 맞춘다
          setStart(day); // 새 첫날을 기록한다
          if (day && end && (end < day || end > periodEnd(day))) setEnd(null); // 새 범위를 벗어난 마지막 날은 다시 고른다
        }} />
        {start && <><Section>쉬는 마지막 날</Section><DateField kind="closureEnd" label="쉬는 마지막 날" today={data.today} min={start} max={periodEnd(start)} value={end} clearable={false} onChange={setEnd} /></>}{/* 첫날과 같은 날도 고를 수 있다 */}
        {failed && <Notice tone="hot" text={failed} />}{/* 저장하지 못해도 고른 날짜를 남긴다 */}
        <div className={ui.sheetGap} />{/* 날짜 칸과 저장 버튼이 붙지 않게 띄운다 */}
        <Button disabled={!start || !end} onClick={() => start && end ? change("POST", path, { start_on: start, end_on: end }) : undefined}>저장</Button>{/* 두 날짜를 골랐을 때 저장한다 */}
      </Sheet>}
    </>
  );
}
