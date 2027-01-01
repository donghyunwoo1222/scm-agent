"use client"; // 누르는 일을 다뤄서 브라우저에서 돈다

import { useParams, useRouter } from "next/navigation"; // 화면 옮기기와 주소의 값
import { useState } from "react"; // 화면이 기억하는 값
import { Button } from "../../../components/Button"; // 버튼
import { DateField } from "../../../components/DateField"; // 날짜 고르기
import { LateSheet } from "../../../components/LateSheet"; // 날짜를 묻는 창
import { Notice } from "../../../components/Notice"; // 알림 줄
import { Row } from "../../../components/Row"; // 한 줄
import { Band, Loading, Screen } from "../../../components/Screen"; // 화면 틀
import { Sheet } from "../../../components/Sheet"; // 아래에서 올라오는 창
import c from "../../../components/stock.module.css"; // 재고 화면들의 모양
import { errorText, isCode, send } from "../../../lib/api.ts"; // 서버에 보내기
import { saveDraft } from "../../../lib/draft.ts"; // 다시 셀 때 채워 둘 것
import { one, count, fullName, monthDay, totalText, won } from "../../../lib/format.ts"; // 문장
import { guard } from "../../../lib/guard.ts"; // 두 번 누름 막기
import { seenLines } from "../../../lib/order.ts"; // 화면에서 본 줄
import { draftName, rebase } from "../../../lib/receive.ts"; // 도착의 규칙
import { lastMonths, orderState } from "../../../lib/stock.ts"; // 주문 상태와 최근 3개월
import type { Day, Me, Order, OrderLine, OrderSummary } from "../../../lib/types.ts"; // 서버가 주는 값의 모양
import { useGet } from "../../../lib/useGet.ts"; // 서버에서 읽기
import s from "../../order/order.module.css"; // 주문 화면들의 모양
import { keepTold, ToldLine, UNLEARNED, type Told } from "../../order/Told"; // 방금 한 일
import { LineForm } from "./LineForm"; // 수량과 가격 고치기

// 줄 하나의 상태. 주문한 그대로면 빈 글자
function lineNote(l: OrderLine): string {
  if (l.status === "cancelled") return "취소했어요";
  if (l.status === "closed") return l.received_qty ? `${count(l.received_qty, l.now_unit)}만 왔어요` : "안 왔어요";
  if (!l.received_qty) return "";
  return `${count(l.received_qty, l.now_unit)} 왔어요${l.rejected_qty ? `, 불량 ${count(l.rejected_qty, l.now_unit)}` : ""}`;
}

// 주문 내역. 상태에 맞는 다음 일 하나를 아래에 둔다
export default function OrderPage() {
  const id = Number(useParams().id); // 주문 번호
  const router = useRouter(); // 화면 옮기기
  const me = useGet<Me>("/api/me"); // 오늘 날짜
  const read = useGet<Order>(`/api/orders/${id}`); // 이 주문
  const all = useGet<{ orders: OrderSummary[] }>("/api/orders"); // 이 거래처와 한 다른 주문
  const [newer, setNewer] = useState<Order | null>(null); // 바꾼 뒤의 주문
  const [line, setLine] = useState<OrderLine | null>(null); // 누른 상품
  const [edit, setEdit] = useState(0); // 수량이나 가격을 고치는 줄의 번호. 0이면 없다
  const [back, setBack] = useState(false); // "언제 다시 들어와요?"를 묻는 중인지
  const [told, setTold] = useState<Told | null>(null); // 방금 한 일
  const [failed, setFailed] = useState(""); // 바꾸지 못한 이유
  const reload = () => {
    me.reload(); // 모두 다시 읽는다
    read.reload();
    all.reload();
  };
  const order = newer ?? read.data;
  if (!me.data || !order || !all.data) return <Loading error={me.error ?? read.error ?? all.error} onRetry={reload} />;

  const part = order.status === "ordered" && order.lines.some((l) => l.received_qty > 0); // 일부만 왔는지
  const some = order.lines.some((l) => l.received_qty > 0); // 하나라도 받았는지
  const summary = orderState({ status: order.status, partly_received: part }); // 상태를 부르는 말
  const state = order.status === "closed" && !some ? "안 왔어요" : summary.text; // 하나도 못 받고 끝났는지
  const lines = order.lines.filter((l) => l.status !== "cancelled"); // 취소하지 않은 상품
  const waiting = order.lines.filter((l) => l.status === "ordered"); // 오는 중인 상품
  const closed = order.lines.filter((l) => l.status === "closed"); // "안 와요"라고 한 상품
  const editing = waiting.find((l) => l.id === edit); // 고치는 줄의 지금 모습. 다른 기기에서 끝낸 줄이면 없다
  const next = waiting.find((l) => l.due_on); // 오는 날을 아는 상품
  const mine = order.supplier && lastMonths(all.data.orders, order.supplier.id, me.data.today); // 최근 3개월
  const due = order.status === "approved" ? "보내면 알려 드려요" : next ? `${monthDay(next.due_on!)}쯤${next.due_state === "estimated" ? ", 거래처 확인 전" : ""}` : "아직 몰라요"; // 도착 예정

  // 서버에 보내고 바뀐 주문을 보여 준다
  async function act(work: () => Promise<Order>, done?: (order: Order) => void) {
    setFailed("");
    setTold(null); // 전에 한 일은 더 되돌릴 수 없다
    try {
      const now = await work(); // 바뀐 주문
      setNewer(now);
      all.reload();
      if (now.unlearned) setTold({ text: UNLEARNED }); // 배운 값도 함께 돌아갔다
      done?.(now);
    } catch (e) {
      if (isCode(e, "CHANGED_ELSEWHERE")) {
        const now = e.details as Order; // 다른 기기에서 바꾼 모습
        setNewer(now);
        if (!now.lines.some((l) => l.id === edit && l.status === "ordered")) setEdit(0); // 고치던 줄이 끝났으면 숫자판을 닫는다. 두면 되돌렸을 때 저절로 열린다
      } else read.reload();
      setFailed(errorText(e));
    }
  }

  // 달라진 수량이나 가격을 저장한다. 못 하면 적은 것을 그대로 둔다
  const save = (l: OrderLine, body: object, text: string) =>
    act(
      () => send<Order>("PATCH", `/api/order-lines/${l.id}`, { version: l.version, ...body }),
      () => {
        setEdit(0);
        setTold({ text: `${fullName(l)}, ${text}` });
      },
    );

  // 거래처가 알려 준 도착일을 적는다. 오는 중인 상품 모두에 하나씩 넣는다
  const setDue = (day: Day) =>
    act(
      async () => {
        let now = order!; // 마지막으로 받은 주문
        for (const l of waiting) now = await send<Order>("PATCH", `/api/order-lines/${l.id}`, { version: l.version, due_on: day });
        return now;
      },
      () => setTold({ text: `${monthDay(day)}에 오는 것으로 계산해요` }),
    );

  // 상품 하나를 빼고, 되돌릴 수 있게 알린다
  function drop(path: string, text: string, body: object = {}) {
    const l = line!; // 누른 상품
    setLine(null);
    setBack(false);
    return act(
      () => send<Order>("POST", `/api/order-lines/${l.id}/${path}`, { version: l.version, ...body }),
      (now) => setTold({ text: now.unlearned ? `${text}. ${UNLEARNED}` : text, path: `/api/order-lines/${l.id}/undo`, body: { version: now.lines.find((x) => x.id === l.id)!.version } }),
    );
  }

  // 도착을 되돌린다. 온 날, 센 재고에 들어 있는지, 돌려보낼 상품까지 적었던 그대로 다시 열리게 남긴다
  const unreceive = () =>
    act(async () => {
      const receipt = order!.last_receipt!; // 마지막 도착
      const { order: now, unlearned } = await send<{ order: Order; unlearned: boolean }>("POST", `/api/receipts/${receipt.batch_id}/undo`);
      if (receipt.arrival) saveDraft(me.data!.account_key, draftName(id), rebase(receipt.arrival, now));
      return { ...now, unlearned };
    });

  // "나머지 안 와요"를 되돌린다. 상품마다 하나씩 되돌린다
  const reopen = () =>
    act(async () => {
      let now = order!; // 마지막으로 받은 주문
      for (const l of closed) now = await send<Order>("POST", `/api/order-lines/${l.id}/undo`, { version: l.version });
      return now;
    });

  // 아직 하나도 안 받았을 때 주문을 되돌린다
  const unsend = () =>
    act(
      () => send<Order>("POST", `/api/orders/${id}/${order.is_direct ? "cancel" : "undo-ordered"}`, order.is_direct ? seenLines(order.lines) : undefined),
      (now) => {
        if (order.is_direct) return;
        if (now.unlearned) keepTold({ text: UNLEARNED });
        router.replace(`/orders/${id}/letter`); // 다시 보낼 글로 간다
      },
    );

  return (
    <Screen
      raised
      title="주문 내역"
      onBack={() => {
        setFailed("");
        if (editing) return setEdit(0); // 고치던 것만 그만둔다
        return history.length > 1 ? router.back() : router.replace("/history");
      }}
      foot={
        editing ? (
          <>
            {failed && <Notice tone="hot" text={failed} />}
            <LineForm key={edit} line={editing} supplierId={order.supplier?.id} onSave={(body, text) => save(editing, body, text)} />
          </>
        ) : (
          <>
            {failed && <Notice tone="hot" text={failed} />}
            {/* 지금 할 일 하나 */}
            {order.status === "ordered" && <Button onClick={() => router.push(`/orders/${id}/receive`)}>{part ? "나머지도 왔어요" : "도착했어요"}</Button>}
            {order.status === "approved" && <Button onClick={() => router.push(`/orders/${id}/letter`)}>{order.asks_price ? "이어서 하기" : "보낼 글 보기"}</Button>}
            {/* 잘못 적은 것은 마지막에 한 일부터 되돌린다 */}
            {closed.length > 0 ? (
              <Button kind="quiet" onClick={reopen}>
                나머지 안 와요 되돌리기
              </Button>
            ) : order.last_receipt?.can_undo ? (
              <Button kind="quiet" onClick={unreceive}>
                도착 기록 되돌리기
              </Button>
            ) : (
              order.status === "ordered" &&
              !some && (
                <Button kind="quiet" onClick={unsend}>
                  {order.is_direct ? "잘못 적었어요" : "아직 안 보냈어요"}
                </Button>
              )
            )}
          </>
        )
      }
      status={
        <ToldLine
          key={JSON.stringify(told)}
          told={told}
          onUndone={() => {
            setTold(null); // 되돌렸으니 새로 읽는다
            setNewer(null);
            reload();
          }}
        />
      }
    >
      {/* 거래처와 금액 */}
      <h1 className={s.who}>{order.supplier?.name ?? "거래처 모름"}</h1>
      <p className={s.big}>{order.status === "cancelled" ? "취소한 주문" : order.total.amount ? <em>{totalText(order.total)}</em> : totalText(order.total)}</p>
      <dl className={s.pairs}>
        <div>
          <dt>상태</dt>
          <dd>{state}</dd>
        </div>
        <div>
          <dt>주문한 날</dt>
          <dd>{order.ordered_on ? monthDay(order.ordered_on) : "아직 주문 전이에요"}</dd>
        </div>
        {/* 다 끝난 주문은 온 날을, 아니면 올 날을 보여 준다. 취소했으면 둘 다 없다 */}
        {order.status !== "cancelled" && (
          <div>
            <dt>{order.status === "received" || order.status === "closed" ? "도착한 날" : "도착 예정"}</dt>
            <dd>{order.status === "received" || order.status === "closed" ? (order.received_on ? monthDay(order.received_on) : "안 왔어요") : due}</dd>
          </div>
        )}
      </dl>
      {/* 덜 왔거나 돌려보낼 때 저장한 글을 다시 연다 */}
      {order.receipt_letters.length > 0 && (
        <div className={s.receiptLetters}>
          {order.receipt_letters.map((letter) => (
            <Row
              key={letter.batch_id}
              title="거래처에 보낼 글"
              note={letter.arrived_on ? `${monthDay(letter.arrived_on)}에 받은 물건이에요` : "받은 날 자료 없음"}
              onClick={() => router.push(`/orders/${id}/received/${letter.batch_id}`)}
            />
          ))}
        </div>
      )}
      {/* 보낸 날 답을 못 받았거나 날짜가 바뀌었을 때 */}
      {waiting.length > 0 && (
        <div className={s.askRow}>
          <Row title={next?.due_state === "confirmed" ? "오는 날이 바뀌었어요" : "거래처가 날짜를 알려 줬어요"} note="오는 날을 고치면 다시 계산해요" />
          {/* 서버 기준 오늘 이후의 날짜를 골라 다시 계산한다 */}
          <DateField kind="expected" label="도착 예정일" action="날짜 고르기" today={me.data.today} value={next?.due_on ?? null} min={me.data.today} clearable={false} onChange={(day) => day && setDue(day)} />{/* 앞으로 올 날을 골라 다시 계산한다 */}
        </div>
      )}
      <Band />
      <h2 className={s.listHeading}>상품 {(lines.length ? lines : order.lines).length}가지</h2>
      {order.lines.map((l) => (
        // 오는 중인 상품을 누르면 거래처 사정을 적는다
        <Row
          key={l.id}
          className={c.orderLine}
          title={fullName(l)}
          note={lineNote(l) || (l.unit_price === null ? "가격 모름" : `${one(l.stock_unit)} ${won(l.unit_price)}`)}
          right={count(l.qty, l.stock_unit)}
          rightTone={l.status === "cancelled" ? "sub" : "ink"}
          rightNote={l.status === "cancelled" ? "" : won(l.amount)}
          onClick={l.status === "ordered" ? () => setLine(l) : undefined}
        />
      ))}
      {/* 이 거래처와의 거래 */}
      {mine && (
        <>
          <Band />
          <h2 className={s.h2}>이 거래처와 최근 3개월</h2>
          <dl className={c.stats}>
            <div>
              <dt>주문 횟수</dt>
              <dd>{mine.times}번</dd>
            </div>
            <div>
              <dt>총 금액</dt>
              <dd>{mine.times ? totalText(mine.total) : "0원"}</dd>
            </div>
          </dl>
        </>
      )}

      {/* ---- 창 ---- */}
      {line && !back && (
        <Sheet open over={fullName(line)} title="거래처가 뭐라고 했나요?" onClose={() => setLine(null)}>
          <Row
            title="수량이나 가격이 달라졌대요"
            note={`지금 ${count(line.qty, line.stock_unit)}, ${line.unit_price === null ? "가격 모름" : `${one(line.stock_unit)} ${won(line.unit_price)}`}`}
            onClick={() => {
              setLine(null);
              setFailed("");
              setEdit(line.id);
            }}
          />
          <Row title="거래처에 물건이 없대요" note="들어오는 날부터 다시 알려 드려요" onClick={() => setBack(true)} />
          {/* 받은 것이 있으면 취소할 수 없고 마감한다 */}
          <Row title={line.received_qty ? "나머지는 안 온대요" : "이 상품은 주문하지 않을래요"} note={`${count(line.remaining_qty, line.now_unit)}를 오는 물건에서 빼요`} onClick={() => guard.run(() => drop(line.received_qty ? "close" : "cancel", `${fullName(line)}, 오는 물건에서 뺐어요`))} />
        </Sheet>
      )}
      {line && back && (
        <LateSheet
          kind="back"
          today={me.data.today}
          onPick={(day) => drop("supplier-out", `${fullName(line)}, ${day ? `${monthDay(day)}에` : "일주일 뒤"} 다시 알려 드려요`, { until_on: day })}
          onClose={() => {
            setLine(null);
            setBack(false);
          }}
        />
      )}
    </Screen>
  );
}
