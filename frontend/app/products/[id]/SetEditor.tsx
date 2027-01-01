"use client"; // 적는 답을 브라우저에서 기억한다

import { useState } from "react"; // 창이 기억하는 값
import { Button } from "../../../components/Button"; // 저장 버튼
import { DateField } from "../../../components/DateField"; // 다른 화면과 같은 달력
import { Notice } from "../../../components/Notice"; // 저장하지 못한 이유
import { Segment } from "../../../components/Segment"; // 적용 범위 고르기
import { SetQuestion } from "../../../components/SetQuestion"; // 새 단위와 한 세트의 수
import { Sheet } from "../../../components/Sheet"; // 아래에서 여는 창
import s from "../../../components/stock.module.css"; // 좁은 화면의 입력 칸
import { errorText, isCode, send } from "../../../lib/api.ts"; // 답을 보내고 오류를 읽는다
import { count, monthDay, one, won } from "../../../lib/format.ts"; // 날짜와 금액
import { answered, MAX_SET_SIZE, validSetSize } from "../../../lib/setUnits.ts"; // 세트 답 확인
import type { Day, Me, Product, SetAnswer, SetRule, SetUnit } from "../../../lib/types.ts"; // 서버의 값
import { useGet } from "../../../lib/useGet.ts"; // 한국의 오늘을 읽는다

const PERIODS = [ // 적용할 판매일을 고른다
  { value: "all", label: "지난 판매까지 모두" },
  { value: "from", label: "바뀐 날부터" },
] as const;
const PERIOD: Record<number, string> = { 1: "하루", 7: "일주일", 30: "한 달" }; // 판매량을 답한 기간
const MAX_PRICE = 1_000_000_000; // 서버가 받는 가장 큰 단가
const fits = (value: string, max: number) => /^\d+$/.test(value) && Number(value) <= max; // 빈칸과 정수가 아닌 수를 막는다

type Props = { product: Product; rule: SetRule & { unit: SetUnit }; onClose: () => void; onSaved: () => void }; // 지금 보이는 상품과 새로 읽는 일

export function SetCorrection({ product, rule, onClose, onSaved }: Props) {
  const me = useGet<Me>("/api/me"); // 적용일은 서버의 오늘까지 고른다
  const [size, setSize] = useState(String(rule.per_sale ?? "")); // 한 세트에 들어 있는 수
  const [period, setPeriod] = useState<"all" | "from">("all"); // 처음에는 지난 판매 전체를 고른다
  const [on, setOn] = useState<Day | null>(null); // 구성이 바뀐 날
  const [failure, setFailure] = useState(""); // 저장하지 못한 이유
  const valid = validSetSize(Number(size)) && (period === "all" || !!(on && me.data && on <= me.data.today)); // 수량과 적용일을 확인한다

  async function save() {
    setFailure(""); // 이전 오류를 지운다
    try {
      await send("POST", `/api/products/${product.id}/set-rule`, { per_sale: Number(size), effective_on: period === "from" ? on : null }); // 선택한 판매일에 적용한다
      onSaved(); // 예상 재고와 판매량을 다시 읽는다
    } catch (e) {
      setFailure(errorText(e)); // 고칠 점을 알려 준다
    }
  }

  return (
    <Sheet open title="한 세트에 몇 개가 들어 있나요?" onClose={onClose}>
      <div className={s.setFields}>
        <NumberField label="한 세트에 든 수 (개)" value={size} onChange={setSize} min={1} />
        <Segment label="어느 판매부터 적용할까요?" options={[...PERIODS]} value={period} onChange={setPeriod} />
        {period === "from" && me.data && <><p>구성이 바뀐 날</p><DateField kind="setChanged" label="구성이 바뀐 날" today={me.data.today} max={me.data.today} value={on} clearable={false} onChange={setOn} /></>}{/* 오늘까지의 날을 고른다 */}
        {period === "from" && !!me.error && <Notice text={errorText(me.error)} action={{ label: "다시 읽기", onClick: me.reload }} />}
        {failure && <Notice tone="hot" text={failure} />}
        <Button disabled={!valid} onClick={save}>저장하기</Button>
      </div>
    </Sheet>
  );
}

export function SetUnitChange({ product, rule, onClose, onSaved }: Props) {
  const [answer, setAnswer] = useState<SetAnswer>(); // 바꿀 단위
  const [shelf, setShelf] = useState(""); // 새 단위로 센 선반 수량
  const [unshipped, setUnshipped] = useState(""); // 새 단위로 센 안 보낸 주문
  const [incoming, setIncoming] = useState<Record<number, string>>({}); // 주문 줄마다 아직 올 수량
  const [sales, setSales] = useState(""); // 새 단위로 확인한 판매량
  const [price, setPrice] = useState(""); // 새 단위의 단가
  const [unknown, setUnknown] = useState(false); // 아직 단가를 모른다고 확인했다
  const [failure, setFailure] = useState(""); // 저장하지 못한 이유
  const [stale, setStale] = useState(false); // 창을 연 뒤 오는 중인 수량이 달라졌다
  const unit = answer?.unit === "set" ? "세트" : "개"; // 새 입력 칸의 단위
  const picking = answer && answer.unit !== rule.unit; // 지금과 다른 단위를 골랐다
  const okay = picking && answered(rule.hint, answer) && fits(shelf, MAX_SET_SIZE) && fits(unshipped, MAX_SET_SIZE)
    && rule.incoming.every(({ id }) => fits(incoming[id] ?? "", MAX_SET_SIZE)) && (unknown || fits(price, MAX_PRICE)) && (product.sales_qty === null || fits(sales, MAX_SET_SIZE)); // 다시 확인할 값

  async function save() {
    if (!okay) return; // 비어 있는 수량은 0으로 저장하지 않는다
    setFailure(""); // 이전 오류를 지운다
    try {
      await send("POST", `/api/products/${product.id}/set-unit`, {
        ...answer, // 바꿀 단위와 구성
        shelf_qty: Number(shelf), // 새 단위로 센 선반 수량
        unshipped_qty: Number(unshipped), // 새 단위로 센 안 보낸 주문
        sales_qty: product.sales_qty === null ? null : Number(sales), // 직접 답한 판매량이 있을 때만
        unit_price: unknown ? null : Number(price), // 확인한 단가
        incoming: rule.incoming.map(({ id, quantity }) => ({ id, seen_quantity: quantity, quantity: Number(incoming[id]) })), // 확인한 주문 줄과 수량
      });
      onSaved(); // 새 단위로 계산한 결과를 다시 읽는다
    } catch (e) {
      setFailure(errorText(e)); // 다시 확인할 일을 알려 준다
      if (isCode(e, "SET_INCOMING_CHANGED")) setStale(true); // 같은 수량을 다시 보내지 않는다
    }
  }

  return (
    <Sheet open title="재고를 세는 단위를 바꿀까요?" sub="바꿀 단위로 재고와 오는 중인 수량, 가격을 다시 적어 주세요" onClose={onClose}>
      <SetQuestion hint={rule.hint} value={answer} onChange={setAnswer} />
      {picking && (
        <div className={s.setFields}>
          <NumberField label={`선반에서 센 수량 (${unit})`} note={`지금 예상 ${product.stock ? count(product.stock.expected, rule.unit) : "자료 없음"}`} value={shelf} onChange={setShelf} />
          <NumberField label={`팔고 아직 안 보낸 수량 (${unit})`} value={unshipped} onChange={setUnshipped} />
          {rule.incoming.map(({ id, quantity, due_on }) => (
            <NumberField key={id} label={`오는 중인 수량 (${unit})`} note={`지금 ${count(quantity, rule.unit)}, ${due_on ? `${monthDay(due_on)} 도착` : "오는 날 모름"}`} value={incoming[id] ?? ""} onChange={(value) => setIncoming({ ...incoming, [id]: value })} />
          ))}
          {product.sales_qty !== null && (
            <NumberField label={`${PERIOD[product.sales_days!] ?? `${product.sales_days}일`}에 팔리는 양 (${unit})`} note={`지금 ${count(product.sales_qty, rule.unit)}`} value={sales} onChange={setSales} />
          )}
          <NumberField label={`${one(answer.unit)} 가격 (원)`} note={`지금 ${product.unit_price === null ? "가격 모름" : `${one(rule.unit)} ${won(product.unit_price)}`}`} value={price} onChange={setPrice} max={MAX_PRICE} disabled={unknown} />
          <label>가격을 아직 몰라요<input type="checkbox" checked={unknown} onChange={(e) => setUnknown(e.target.checked)} /></label>
          {failure && <Notice tone="hot" text={failure} />}
          {stale ? <Button onClick={onSaved}>현재 수량 다시 읽기</Button> : <Button disabled={!okay} onClick={save}>단위 바꾸기</Button>}
        </div>
      )}
    </Sheet>
  );
}

function NumberField({ label, note, value, onChange, min = 0, max = MAX_SET_SIZE, disabled }: { label: string; note?: string; value: string; onChange: (value: string) => void; min?: number; max?: number; disabled?: boolean }) {
  return <label><span>{label}{note && <small>{note}</small>}</span><input type="number" inputMode="numeric" min={min} max={max} value={value} disabled={disabled} onChange={(e) => onChange(e.target.value)} /></label>; // 이름 왼쪽, 숫자 오른쪽
}
