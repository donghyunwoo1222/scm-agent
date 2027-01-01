"use client"; // 고치는 값을 기억해야 해서 브라우저에서 돈다

import { useParams, useRouter, useSearchParams } from "next/navigation"; // 화면 옮기기와 주소의 값
import { useEffect, useState } from "react"; // 화면이 기억하는 값
import { Button } from "../../../../components/Button"; // 버튼
import { DateField } from "../../../../components/DateField"; // 날짜 고르기
import { Icon } from "../../../../components/Icon"; // 답마다 다른 그림
import { copyText, LetterBox } from "../../../../components/LetterBox"; // 보낼 글
import { Notice } from "../../../../components/Notice"; // 알림 줄
import { Row } from "../../../../components/Row"; // 한 줄
import { Heading, Loading, Screen } from "../../../../components/Screen"; // 화면 틀
import { Segment } from "../../../../components/Segment"; // 셋 가운데 하나
import { errorText, get, isCode, send } from "../../../../lib/api.ts"; // 서버에 보내기
import { clearDraft, loadDraft, saveDraft } from "../../../../lib/draft.ts"; // 적던 내용 남기기
import { count, fullName, monthDay, won } from "../../../../lib/format.ts"; // 문장
import { addDays, nextPlace } from "../../../../lib/order.ts"; // 다음에 갈 곳
import { ANSWERS, boughtTotal, NO_RESULT, resultBody, resultLines, type Answer, type Result, type ResultLine } from "../../../../lib/result.ts"; // 이 화면의 규칙
import type { Me, Order, Supplier, Today } from "../../../../lib/types.ts"; // 서버가 주는 값의 모양
import { useGet } from "../../../../lib/useGet.ts"; // 서버에서 읽기
import { keepTold, ToldLine } from "../../../order/Told"; // 앞뒤 화면에 넘길 말
import { forgetSent } from "../../../order/useOrder.ts"; // 제안에서 고친 수량 지우기
import { LineForm } from "../LineForm"; // 수량과 가격 고치기
import s from "./result.module.css"; // 이 화면의 모양

const MARK = { bought: "check", later: "wait", skip: "close" } as const; // 답마다 그림

// 상품 이름 아래의 설명
function noteOf(l: ResultLine, typed: boolean): string {
  if (l.answer === "later") return "오늘 화면에 남겨 둘게요";
  if (l.answer === "skip") return "이번엔 빼요";
  return l.unit_price === null ? "가격 모름" : `${won(l.unit_price)}, ${typed ? "방금 적은 가격" : "적어 둔 가격"}`; // 물어보기 전부터 알던 값과 나눈다
}

// 어떻게 됐나요? 가격을 물은 뒤 산 것, 아직인 것, 안 산 것을 한 번에 정리한다
export default function ResultPage() {
  const id = Number(useParams().id); // 주문 번호
  const from = useSearchParams().get("from"); // 이 주문을 만든 제안의 거래처 번호
  const router = useRouter(); // 화면 옮기기
  const me = useGet<Me>("/api/me"); // 계정과 오늘
  const read = useGet<Order>(`/api/orders/${id}`); // 저장된 주문
  const all = useGet<{ suppliers: Supplier[] }>("/api/suppliers"); // 며칠 걸리는 곳인지
  const [newer, setNewer] = useState<Order | null>(null); // 다른 기기에서 바꾼 뒤의 주문
  const [typed, setTyped] = useState<Result | null>(null); // 이 화면에서 고친 것
  const [open, setOpen] = useState(0); // 답을 펼친 줄의 번호. 0이면 없다
  const [edit, setEdit] = useState<{ id: number; field: "qty" | "price" } | null>(null); // 숫자판으로 고치는 줄
  const [letter, setLetter] = useState<{ key: string; message: string } | null>(null); // 지금 값으로 만든 주문 글
  const [copied, setCopied] = useState<string | null>(null); // 복사한 글
  const [blocked, setBlocked] = useState(false); // 복사가 안 됐는지
  const [failed, setFailed] = useState(""); // 저장하지 못한 이유
  const order = newer ?? read.data;
  const slot = `result:${id}`; // 고친 것을 남기는 자리. 카카오톡에서 답장을 보고 와도 그대로다
  const result = typed ?? (me.data ? loadDraft<Result>(me.data.account_key, slot) : null) ?? NO_RESULT;
  const lines = order ? resultLines(order.lines, result) : []; // 고친 것까지 합친 상품
  const bought = lines.filter((l) => l.answer === "bought"); // 산 상품
  const key = JSON.stringify({ lines: bought.map(({ id, qty, unit_price }) => ({ id, qty, unit_price })) }); // 글에 들어갈 값
  const elsewhere = !!order && (order.status !== "approved" || !order.asks_price); // 여기서 정리할 주문이 아니다

  useEffect(() => {
    if (elsewhere) router.replace(order!.status === "approved" ? `/orders/${id}/letter` : `/orders/${id}`); // 보통 주문이거나 이미 끝냈다
  }, [elsewhere, order, router, id]);

  // 주문 글을 미리 받아 둔다. 누른 뒤에 받으면 아이폰이 복사를 막는다
  useEffect(() => {
    if (elsewhere || !JSON.parse(key).lines.length) return; // 산 것이 없으면 보낼 글도 없다
    let live = true; // 그 사이 또 고쳤으면 늦게 온 글은 버린다
    send<{ message: string }>("POST", `/api/orders/${id}/letter`, JSON.parse(key)).then(
      ({ message }) => live && setLetter({ key, message }),
      () => {}, // 못 받아도 정리는 할 수 있다. 복사 버튼만 잠긴다
    );
    return () => {
      live = false;
    };
  }, [id, key, elsewhere]);

  if (!me.data || !order || !all.data || elsewhere) {
    return (
      <Loading
        error={me.error ?? read.error ?? all.error}
        onRetry={() => {
          me.reload(); // 모두 다시 읽는다
          read.reload();
          all.reload();
        }}
      />
    );
  }

  const { account_key, today } = me.data;
  const name = order.supplier?.name ?? "거래처"; // 거래처 이름
  const supplier = all.data.suppliers.find((x) => x.id === order.supplier?.id); // 걸리는 날을 아는 거래처
  const on = result.on ?? today; // 주문한 날
  const due = result.due && result.due >= today ? result.due : null; // 들은 도착일. 적어 두고 날이 지났으면 버린다
  const usual = on === today ? supplier?.arrival_on : undefined; // 평소대로면 오는 날. 지난 날에 주문했으면 서버가 센다
  const total = boughtTotal(lines); // 산 상품의 합계
  const editing = lines.find((l) => l.id === edit?.id); // 숫자판으로 고치는 상품
  const message = letter?.key === key ? letter.message : null; // 지금 값과 맞는 글

  // 고친 것을 이 기기에도 남긴다
  function change(patch: Partial<Result>) {
    const next = { ...result, ...patch };
    setTyped(next);
    setBlocked(false); // 글이 바뀌었으니 전에 보여 준 글은 감춘다
    saveDraft(account_key, slot, next);
  }

  // 상품 하나의 답이나 수량, 가격을 고친다
  const changeLine = (line: number, patch: Result["lines"][number]) => change({ lines: { ...result.lines, [line]: { ...result.lines[line], ...patch } } });

  // 산 상품만 담은 주문 글을 복사한다
  async function copy() {
    const ok = await copyText(message!);
    setBlocked(!ok);
    if (ok) setCopied(message);
  }

  // 한 번에 저장한다. 산 상품만 여기서부터 '오는 중'이다
  async function save() {
    setFailed("");
    let done: Order; // 저장한 뒤의 주문
    try {
      done = await send<Order>("POST", `/api/orders/${id}/ordered`, resultBody(lines, { ...result, due }));
    } catch (e) {
      setFailed(errorText(e));
      if (isCode(e, "CHANGED_ELSEWHERE")) setNewer(e.details as Order); // 다른 기기에서 바꾼 지금 모습
      return;
    }
    forgetSent(account_key, Number(from ?? order!.supplier?.id), lines.map((l) => l.product_id), today); // 다음 제안에 섞이지 않게 지운다
    clearDraft(account_key, slot);
    if (bought.length) clearDraft(account_key, `copied:${id}`); // 모두 아직이면 다음에도 글을 건너뛰고 이 화면을 연다
    const came = done.lines.find((l) => l.status === "ordered")?.due_on; // 산 상품이 오는 날
    if (bought.length) keepTold({ text: came && came >= today ? `${name} 주문, ${monthDay(came)}쯤 와요` : `${name} 주문을 적었어요`, path: `/api/orders/${id}/undo-ordered`, back: `/orders/${id}/letter` });
    else keepTold({ text: "알려 주신 대로 적었어요" }); // 산 것이 없으면 되돌릴 주문도 없다
    router.replace(bought.length ? await get<Today>("/api/today").then(nextPlace, () => "/") : "/"); // 저장은 끝났으니 못 읽어도 오늘 화면으로 간다
  }

  return (
    <Screen
      raised
      title={name}
      onBack={() => (editing ? setEdit(null) : router.push("/"))}
      right={editing ? undefined : { label: "보낸 글", onClick: () => router.push(`/orders/${id}/letter?again=1`) }}
      foot={
        editing ? (
          <LineForm
            key={editing.id}
            line={editing}
            supplierId={order.supplier?.id}
            start={edit!.field}
            onSave={async (body) => {
              changeLine(editing.id, body); // 아직 서버에는 보내지 않는다
              setEdit(null);
            }}
          />
        ) : (
          <>
            {failed && <Notice tone="hot" text={failed} />}
            {copied && copied === message && <Notice text="주문 글을 복사했어요" />}
            <Button onClick={save}>{bought.length ? "주문했어요" : "저장하기"}</Button>
            {bought.length > 0 && (
              <Button kind="quiet" disabled={!message} onClick={copy}>
                주문 글 복사하기
              </Button>
            )}
          </>
        )
      }
      status={<ToldLine onUndone={read.reload} />}
    >
      <Heading title={<><em>{lines.length}가지</em>{",\n어떻게 됐나요?"}</>} sub="다른 상품만 눌러 고쳐 주세요" />
      {/* 복사가 막혔을 때만 글을 그대로 보여 준다 */}
      {blocked && message && <LetterBox text={message} failed />}
      {/* 한 줄에 상품 하나 */}
      {lines.map((l) => {
        const mine = l.answer === "bought"; // 산 상품인지
        const label = ANSWERS.find((a) => a.value === l.answer)!.label; // "샀어요"
        return (
          <div key={l.id}>
            <div className={mine ? s.line : s.off}>
              <span className={s.mark}>
                <Icon name={MARK[l.answer]} size={16} width={mine ? 3 : 2.4} />
              </span>
              <Row
                title={fullName(l)}
                note={noteOf(l, result.lines[l.id]?.unit_price !== undefined)}
                right={count(l.qty, l.stock_unit)}
                rightNote={mine && l.unit_price !== null ? won(l.qty * l.unit_price) : ""}
                arrow={false}
                pressed={open === l.id}
                label={`${fullName(l)} ${count(l.qty, l.stock_unit)}, ${won(l.unit_price)}, ${label}. 고치기`}
                onClick={() => setOpen(open === l.id ? 0 : l.id)}
              />
              {mine && l.unit_price === null && (
                <button type="button" className={s.addPrice} aria-label={`${fullName(l)} 가격 적기`} onClick={() => setEdit({ id: l.id, field: "price" })}>
                  가격 적기
                </button>
              )}
            </div>
            {/* 누른 상품만 답을 펼친다 */}
            {open === l.id && (
              <div className={s.open}>
                <Segment<Answer> label={`${fullName(l)}, 어떻게 됐나요?`} options={ANSWERS} value={l.answer} onChange={(answer) => changeLine(l.id, { answer })} />
                {l.answer !== "skip" && (
                  <Button kind="quiet" onClick={() => setEdit({ id: l.id, field: "qty" })}>
                    수량이나 가격 고치기
                  </Button>
                )}
              </div>
            )}
          </div>
        );
      })}
      {/* 산 상품의 도착일과 합계 */}
      {bought.length > 0 && (
        <div className={s.box}>
          {/* 글을 만든 날이 지났을 때만 언제 주문했는지 고칠 수 있다 */}
          {order.approved_on! < today && (
            <div>
              <Row title="주문한 날" right={on === today ? "오늘" : monthDay(on)} />
              {/* 승인일부터 서버 기준 오늘까지 주문한 날을 고른다 */}
              <DateField kind="ordered" label="주문한 날 고치기" action="고치기" today={today} value={on} min={order.approved_on!} max={today} onChange={(day) => change({ on: day })} />{/* 실제 주문한 날을 고친다 */}
            </div>
          )}
          <div>
            <Row title="도착" note={due ? "고친 날짜예요" : usual ? `보통 ${supplier!.wait_days}일 걸려서` : "비워 두면 평소대로 계산해요"} right={due ? monthDay(due) : usual ? `${monthDay(usual)}쯤` : undefined} />
            {/* 서버 기준 오늘 이후의 도착일을 고르고, 비우면 평소대로 계산한다 */}
            <DateField kind="expected" label="도착하는 날 고치기" action="고치기" today={today} value={due ?? usual ?? null} min={today} max={addDays(today, 365)} onChange={(day) => change({ due: day })} />{/* 앞으로 올 날을 골라 다시 계산한다 */}
          </div>
          <Row title="합계" right={total.unknown_count && !total.amount ? "가격 모름" : won(total.amount)} rightNote={total.unknown_count && total.amount ? `+ 가격 모름 ${total.unknown_count}개` : ""} />
        </div>
      )}
    </Screen>
  );
}
