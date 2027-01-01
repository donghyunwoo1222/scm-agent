"use client"; // 고른 값을 기억해야 해서 브라우저에서 돈다

import { useEffect, useState, type ReactNode } from "react"; // 화면이 기억하는 값
import { errorText, isCode, send } from "../lib/api.ts"; // 서버에 보내기
import { clearDraft, loadDraft, saveDraft } from "../lib/draft.ts"; // 적던 내용 보관
import { count, fullName } from "../lib/format.ts"; // 문장
import { guard } from "../lib/guard.ts"; // 두 번 누름 막기
import { addDays } from "../lib/order.ts"; // 어제 날짜
import type { ConflictDetails, Day, Order, SetUnit } from "../lib/types.ts"; // 서버가 주는 값의 모양
import { Button } from "./Button"; // 버튼
import { DateField } from "./DateField"; // 날짜 고르기
import { Notice } from "./Notice"; // 알림 줄
import { NowLine, NumberPad } from "./NumberPad"; // 숫자판
import { CheckRow, Row } from "./Row"; // 고르는 줄
import { Heading, Screen } from "./Screen"; // 화면 틀
import { Segment } from "./Segment"; // 여럿 가운데 하나
import { Sheet } from "./Sheet"; // 아래에서 올라오는 창
import s from "./letter.module.css"; // 이 파일 부품들의 모양

// 고를 상품. qty는 제안한 수량이고, 제안이 없으면 null이다. hidden이면 찾거나 고른 뒤에만 보인다
export type WroteItem = { product_id: number; name: string; option_name: string | null; qty: number | null; stock_unit?: SetUnit | null; hidden?: boolean };
type Kept = { on: Record<number, boolean>; qty: Record<number, number>; asked: Record<number, number | null>; when: "today" | "yesterday" | "before" | null; date: Day | null }; // 적던 것. asked는 그때의 제안 수량이다
type Same = "same" | "separate"; // 승인해 둔 것과 같은 주문 / 따로 한 주문

// 이미 한 주문을 적는 화면. 상품과 날짜는 아무것도 고르지 않은 채로 시작한다
// head는 제목 아래에 둘 것(거래처 줄, 상품 찾기), find는 찾는 이름. 숨은 상품도 고른 것은 그대로다
// account와 slot은 적던 것을 이 기기에 남겨 두는 자리다. 다시 로그인하거나 새로 고쳐도 이어서 적는다
export function WroteForm({ title, items, supplierId, fromSuggestion, account, slot, today, head, find = "", onBack, onDone }: { title: string; items: WroteItem[]; supplierId: number | null; fromSuggestion: boolean; account: string; slot: string; today: Day; head?: ReactNode; find?: string; onBack: () => void; onDone: (order: Order) => unknown }) {
  const [kept] = useState(() => loadDraft<Kept>(account, slot, today)); // 적던 것. 날짜가 바뀌면 버린다
  const [on, setOn] = useState(kept?.on ?? {}); // 주문했다고 고른 상품
  const [qty, setQty] = useState(() => Object.fromEntries(items.flatMap((i) => (kept?.qty[i.product_id] !== undefined && kept.asked?.[i.product_id] === i.qty ? [[i.product_id, kept.qty[i.product_id]]] : []))) as Record<number, number>); // 고친 수량. 그 뒤 제안 화면에서 수량을 바꿨으면 나중 것을 쓴다
  const [edit, setEdit] = useState<{ item: WroteItem; text: string } | null>(null); // 숫자판으로 적는 중인 것
  const [when, setWhen] = useState<Kept["when"]>(kept?.when ?? null); // 언제 주문했는지
  const [date, setDate] = useState<Day | null>(kept?.date ?? null); // '더 전'에서 고른 날
  const [ask, setAsk] = useState<ConflictDetails["APPROVED_EXISTS"]>([]); // "승인해 둔 170개, 이 주문인가요?"
  const [same, setSame] = useState<Record<number, Same>>({}); // 그 답
  const [error, setError] = useState(""); // 저장하지 못한 이유

  // 고칠 때마다 이 기기에 남긴다
  useEffect(() => saveDraft(account, slot, { on, qty, asked: Object.fromEntries(items.map((i) => [i.product_id, i.qty])), when, date }, today), [account, slot, on, qty, when, date, today, items]);

  const qtyOf = (i: WroteItem) => qty[i.product_id] ?? i.qty; // 고친 수량, 없으면 제안한 수량
  const picked = items.filter((i) => on[i.product_id]); // 고른 상품
  const shown = items.filter((i) => (find.trim() ? fullName(i).includes(find.trim()) : !i.hidden || on[i.product_id])); // 찾는 상품만
  const day = when === "today" ? today : when === "yesterday" ? addDays(today, -1) : when === "before" ? date : null; // 주문한 날
  const stuck = !supplierId ? "거래처를 골라 주세요" : !picked.length ? "주문한 상품을 눌러 주세요" : !day ? "주문한 날을 골라 주세요" : ""; // 아직 못 적는 이유
  const open = (item: WroteItem) => setEdit({ item, text: String(qtyOf(item) ?? "") }); // 숫자판을 연다

  // 숫자판으로 적은 수량을 넣는다. 수량을 적었으면 주문한 것이다
  function saveQty() {
    const id = edit!.item.product_id; // 적던 상품
    setQty({ ...qty, [id]: Number(edit!.text) });
    setOn({ ...on, [id]: true });
    setEdit(null);
  }

  // 서버에 저장한다. 승인해 둔 것이 있으면 같은 주문인지 묻고 다시 보낸다
  async function save(answers: Record<number, Same>) {
    setError("");
    const lines = picked.map((i) => ({ product_id: i.product_id, qty: qtyOf(i), approved: answers[i.product_id] ?? null, from_suggestion: fromSuggestion, seen_unit: i.stock_unit ?? null }));
    try {
      const order = await send<Order>("POST", "/api/orders/direct", { supplier_id: supplierId, ordered_on: day, due_on: null, lines });
      clearDraft(account, slot); // 적었으니 지운다
      await onDone(order);
    } catch (e) {
      if (isCode(e, "APPROVED_EXISTS")) return setAsk(e.details as ConflictDetails["APPROVED_EXISTS"]);
      setError(errorText(e)); // 적은 것은 그대로 둔다
    }
  }

  // 물어본 상품 하나에 답한다. 모두 답하면 다시 저장한다
  function answer(value: Same) {
    return guard.run(() => {
      const next = { ...same, [ask[0].product_id]: value }; // 지금까지의 답
      setSame(next);
      setAsk(ask.slice(1)); // 다음 상품을 묻는다
      if (ask.length === 1) return save(next); // 마지막이었다
    });
  }

  return (
    <Screen
      compact
      title={title}
      onBack={edit ? () => setEdit(null) : onBack} // 숫자판이 열려 있으면 숫자판만 닫는다
      foot={
        edit ? (
          <>
            {/* 수량을 고치는 동안에는 숫자판을 보여 준다 */}
            <NowLine name={fullName(edit.item)} text={edit.text ? count(Number(edit.text), edit.item.stock_unit) : "몇 개"} />
            <NumberPad key={edit.item.product_id} value={edit.text} maxLength={5} onChange={(text) => setEdit({ ...edit, text })} />
            <Button disabled={!Number(edit.text)} onClick={saveQty}>
              확인
            </Button>
          </>
        ) : (
          <>
            {error && <Notice tone="hot" text={error} />}
            {/* 주문한 날. 어제 주문했으면 도착일도 하루 당겨진다 */}
            <div className={s.when}>
              <span>언제 주문했어요?</span>
              <Segment label="주문한 날" value={when} onChange={setWhen} options={[{ value: "today", label: "오늘" }, { value: "yesterday", label: "어제" }, { value: "before", label: "더 전" }]} />
              {when === "before" && (
                <div className={s.date}>
                  {/* 오늘과 어제보다 전인 주문 날짜를 고른다 */}
                  <DateField kind="ordered" label="주문한 날짜" today={today} value={date} max={addDays(today, -2)} onChange={setDate} />{/* 실제 주문한 날을 고른다 */}
                </div>
              )}
            </div>
            <Button disabled={!!stuck} onClick={() => save(same)}>
              {stuck || `${picked.length}가지 주문 적기`}
            </Button>
          </>
        )
      }
    >
      <Heading title="무엇을 주문했나요?" sub={fromSuggestion ? "주문한 상품만 눌러 주세요. 수량이 다르면 숫자를 눌러요" : "상품을 누르고 수량을 적어 주세요"} />
      {head}
      {/* 상품 수와 한 번에 고르기. 제안이 없는 상품은 수량을 몰라서 한 번에 고르지 않는다 */}
      <div className={s.listTop}>
        <span>{shown.length > 0 ? `상품 ${shown.length}가지` : find.trim() ? "찾는 상품이 없어요" : ""}</span>
        {picked.length < items.length && items.every((i) => i.qty !== null) && (
          <button type="button" onClick={() => setOn(Object.fromEntries(items.map((i) => [i.product_id, true])))}>
            모두 고르기
          </button>
        )}
      </div>
      {shown.map((item) => {
        const now = qtyOf(item); // 지금 적힌 수량
        const changed = item.qty !== null && now !== item.qty; // 제안과 다르게 적었는지
        return (
          // 줄을 누르면 고르고, 숫자를 누르면 고친다
          <CheckRow
            key={item.product_id}
            checked={!!on[item.product_id]}
            title={fullName(item)}
            note={item.qty === null ? undefined : changed ? `제안은 ${count(item.qty, item.stock_unit)}였어요` : "제안한 수량이에요"}
            right={now === null ? "몇 개" : count(now, item.stock_unit)}
            rightTone={now === null ? "sub" : "ink"}
            label={`${fullName(item)} 주문했어요`}
            editLabel={`${fullName(item)} 주문한 수량 고치기`}
            onToggle={() => (now === null ? open(item) : setOn({ ...on, [item.product_id]: !on[item.product_id] }))}
            onEdit={() => open(item)}
          />
        );
      })}
      {/* 승인해 둔 글이 남아 있으면 두 번 주문하지 않게 묻는다 */}
      {ask.length > 0 && (
        <Sheet open over={fullName(items.find((i) => i.product_id === ask[0].product_id)!)} title={`승인해 둔 ${count(ask[0].qty, items.find((i) => i.product_id === ask[0].product_id)!.stock_unit)},\n이 주문인가요?`} onClose={() => setAsk([])}>
          <Row title="네, 이 주문이에요" note="아직 안 보낸 글에서 이 상품을 빼요" onClick={() => answer("same")} />
          <Row title="아니요, 따로 주문했어요" note="아직 안 보낸 글도 그대로 둬요" onClick={() => answer("separate")} />
        </Sheet>
      )}
    </Screen>
  );
}
