"use client"; // 누르는 일을 다뤄서 브라우저에서 돈다

import { useParams } from "next/navigation"; // 주소의 거래처 번호
import { useEffect, useState } from "react"; // 화면이 기억하는 값
import { Button } from "../../../components/Button"; // 버튼
import { Icon } from "../../../components/Icon"; // 그림
import { LateSheet } from "../../../components/LateSheet"; // 날짜를 묻는 창
import { Notice } from "../../../components/Notice"; // 알림 줄
import { Row } from "../../../components/Row"; // 한 줄
import { Band, Loading, Screen } from "../../../components/Screen"; // 화면 틀
import { Sheet } from "../../../components/Sheet"; // 아래에서 올라오는 창
import { WhySheet } from "../../../components/WhySheet"; // 계산 보기
import { send } from "../../../lib/api.ts"; // 서버에 보내기
import { count, fullName, leftText, monthDay, orderBy, totalText, won } from "../../../lib/format.ts"; // 문장
import { guard } from "../../../lib/guard.ts"; // 두 번 누름 막기
import { andMore, asksByOrder, forget, nextPlace, noteOf, priceOf, shortText, totalOf, waitingText } from "../../../lib/order.ts"; // 제안 화면의 규칙
import type { Day, HoldReason, Item, Today } from "../../../lib/types.ts"; // 서버가 주는 값의 모양
import { keepTold, ToldLine, type Told } from "../Told"; // 방금 한 일
import { useOrder } from "../useOrder.ts"; // 주문 제안 자료
import s from "../order.module.css"; // 주문 화면들의 모양
import { MoveSheet } from "./MoveSheet"; // 이번만 다른 곳에서

type Ask = Today["ask_due"][number]; // 도착을 묻는 줄
type Open = { kind: "why" | "drop" | "back" | "move"; item: Item } | { kind: "late"; lines: Ask[] }; // 열려 있는 창
const HELD: Record<HoldReason, string> = { later: "나중에 보기로 했어요", skip_once: "이번만 뺐어요", supplier_out: "거래처에 물건이 없어요" }; // 뺀 이유

// 거래처 한 곳의 주문 제안
export default function OrderPage() {
  const id = Number(useParams().supplierId); // 거래처 번호
  const { router, me, today, group, draft, picks, failed, error, change, act, go, reload } = useOrder(id);
  const [openId, setOpenId] = useState<number | null>(null); // 펼친 상품
  const [sheet, setSheet] = useState<Open | null>(null); // 열려 있는 창
  const [told, setTold] = useState<Told | null>(null); // 이 화면에서 방금 한 일

  const asks = today ? asksByOrder(today).filter((a) => a.order.supplier?.id === id) : []; // 도착했는지 물을 물건
  const waiting = today?.waiting.find((w) => w.supplier?.id === id); // 아직 안 보낸 글
  const over = !!today && !group && !asks.length && !waiting && !told && !draft.changed.length; // 볼 것이 없다. 승인 직전에 달라졌다는 말이 있으면 먼저 보여 준다. 보낸 뒤 '뒤로'로 돌아온 경우다
  useEffect(() => {
    if (over) router.replace("/"); // 이미 끝난 제안을 다시 보여 주지 않는다
  }, [over, router]);
  if (!me || !today || over) return <Loading error={error} onRetry={reload} />;

  const name = group?.supplier?.name ?? waiting?.supplier?.name ?? asks[0]?.order.supplier?.name ?? ""; // 거래처 이름
  const total = totalOf(picks); // 고친 수량까지 넣은 합계
  const short = group && picks.length ? shortText(group.minimum, total) : null; // 최소 주문 금액
  const done = new Set(today.arriving.filter((a) => a.ordered_on === today.today && a.supplier && !today.groups.some((g) => g.supplier?.id === a.supplier?.id)).map((a) => a.supplier!.id)).size; // 오늘 끝낸 거래처 수
  const all = done + today.groups.length; // 오늘 주문할 거래처 수

  // 상품을 뺀다. until은 거래처에 물건이 다시 들어오는 날이다
  const hold = (item: Item, reason: HoldReason, until: Day | null = null) =>
    act(async () => {
      setSheet(null);
      await send("POST", "/api/holds", { product_ids: [item.product_id], reason, until_on: until });
      setTold({ text: "이번 주문에서 1가지를 뺐어요", path: "/api/holds/end", body: { product_ids: [item.product_id] } });
      reload();
    });

  // 이제 안 파는 상품이다. 제안과 알림을 멈춘다
  const stop = (item: Item) =>
    act(async () => {
      setSheet(null);
      await send("POST", `/api/products/${item.product_id}/stop`);
      setTold({ text: "1가지를 안 파는 상품으로 옮겼어요", path: `/api/products/${item.product_id}/restart` });
      reload();
    });

  // 뺀 상품을 다시 넣는다
  const again = (productId: number) =>
    act(async () => {
      await send("POST", "/api/holds/end", { product_ids: [productId] });
      change(forget(draft, [productId])); // 0개로 고쳐서 뺀 것이면 제안한 수량으로 돌아온다
      setTold(null);
      reload();
    });

  // "아직이요": 새 예정일을 줄마다 저장한다. 모르면 없다고 보고 계산한다
  const late = (lines: Ask[], day: Day | null) =>
    act(async () => {
      setSheet(null);
      for (const line of lines) await send("PATCH", `/api/order-lines/${line.line_id}`, { version: line.version, ...(day ? { due_on: day } : { due_state: "unknown" }) });
      reload();
    });

  // 센 지 오래된 재고가 맞다고 답한다. 오늘 센 것으로 남는다
  const stockOk = (item: Item) =>
    act(async () => {
      await send("POST", "/api/stock/counts", { items: [{ product_id: item.product_id, shelf_qty: item.recount!.expected, unshipped_qty: 0, seen_unit: item.stock_unit }] }); // 화면에서 본 단위로 저장해요
      reload();
    });

  // 나중에: 이 거래처의 상품을 모두 미루고 다음 거래처로 간다
  const later = () =>
    act(async () => {
      const ids = group!.items.map((i) => i.product_id); // 오늘 제안한 상품
      await send("POST", "/api/holds", { product_ids: ids, reason: "later", until_on: null });
      keepTold({ text: "나중에 보기로 했어요. 더 급해지면 다시 알려 드려요", path: "/api/holds/end", body: { product_ids: ids }, back: `/order/${id}` });
      router.replace(nextPlace(today, id));
    });

  const setQty = (item: Item, qty: number) => change({ qty: { ...draft.qty, [item.product_id]: Math.max(0, qty) }, changed: [] }); // 수량을 고친다
  const recounts = group?.items.filter((i) => i.recount) ?? []; // 센 지 14일이 넘었거나 재고가 안 맞는 상품

  return (
    <Screen
      raised
      title={group && all > 1 ? `주문 제안 ${Math.min(done + 1, all)}/${all}` : "주문 제안"}
      onBack={() => router.push("/")}
      foot={
        group ? (
          <>
            {failed && <Notice tone="hot" text={failed} />}
            <Button disabled={!picks.length} onClick={() => go({ from: "detail" })}>
              보낼 글 만들기
            </Button>
            <div className={s.half}>
              {/* 이미 주문했거나, 오늘은 안 할 때 */}
              <Button kind="quiet" disabled={!picks.length} onClick={() => router.push(`/order/${id}/wrote`)}>
                이미 주문했어요
              </Button>
              <Button kind="quiet" onClick={later}>
                나중에
              </Button>
            </div>
          </>
        ) : (
          <Button onClick={() => router.push("/")}>오늘 화면으로</Button>
        )
      }
      status={
        <ToldLine
          key={JSON.stringify(told)}
          told={told}
          onUndone={() => {
            setTold({ text: "되돌렸어요" }); // 새로 읽는 동안에도 이 화면에 머문다
            reload();
          }}
        />
      }
    >
      {/* 거래처 이름을 누르면 걸리는 날과 최소 주문 금액을 고친다. 상품을 모두 빼면 이름도 오지 않는다 */}
      {name && (
        <h1 className={s.who}>
          <button type="button" aria-label={`${name}, 걸리는 날과 최소 주문 금액 고치기`} onClick={() => router.push(`/suppliers/${id}`)}>
            {name}
            <Icon name="next" size={16} />
          </button>
        </h1>
      )}
      <p className={s.big}>{group ? total.amount ? <em>{totalText(total)}</em> : totalText(total) : asks.length ? "도착 확인" : "주문할 상품이 없어요"}</p>
      {short && <p className={s.short}>{short}</p>}
      {/* 승인 직전에 달라진 수량 */}
      {draft.changed.length > 0 && (
        <div className={s.changed} role="alert">
          <strong>수량이 달라졌어요. 다시 확인해 주세요</strong>
          {draft.changed.map((c) => (
            <span key={c.name}>
              <span>{c.name}</span>
              <b>{c.text}</b>
            </span>
          ))}
        </div>
      )}
      {waiting && <Row {...waitingText([waiting])} onClick={() => router.push(`/orders/${waiting.order_id}/letter`)} />}
      {/* 언제까지 주문하면 언제 오는지 */}
      {group && (
        <dl className={s.pairs}>
          <div>
            <dt>주문할 때</dt>
            <dd className={group.urgent ? s.hot : undefined}>{group.order_by ? orderBy(group.order_by, today.today) : "급하지 않아요"}</dd>
          </div>
          <div>
            <dt>도착까지</dt>
            <dd>
              {group.wait_today}일, {monthDay(group.arrival_on)}에 와요
            </dd>
          </div>
          <div>
            <dt>재고</dt>
            <dd>{monthDay(group.items.map((i) => i.data_as_of).sort()[0])} 기준 예상</dd>
          </div>
        </dl>
      )}
      {/* 예정일이 지난 물건. 답하기 전에는 그 상품을 제안하지 않는다 */}
      {asks.length > 0 && (
        <>
          <Band />
          <h2 className={s.h2}>이 물건은 왔나요?</h2>
          <p className={s.h2sub}>두 번 주문하지 않게 먼저 확인해요</p>
          {asks.map(({ order, lines }) => {
            const first = andMore(fullName({ name: lines[0].product_name, option_name: lines[0].option_name }), lines.length); // "텀블러 검정 외 1가지"
            return (
              <div key={order.order_id} className={s.askRow}>
                <Row title={first} note={lines[0].due_on ? `${monthDay(lines[0].due_on)} 도착 예정` : "언제 올지 몰라요"} />
                <button type="button" className={s.gray} aria-label={`${first} 아직이요`} onClick={() => setSheet({ kind: "late", lines })}>
                  아직이요
                </button>
                <button type="button" className={s.blue} aria-label={`${first} 왔어요`} onClick={() => router.push(`/orders/${order.order_id}/receive`)}>
                  왔어요
                </button>
              </div>
            );
          })}
        </>
      )}
      {/* 센 지 14일이 넘었거나 안 맞는 재고. 답하지 않아도 주문할 수 있다 */}
      {recounts.length > 0 && (
        <>
          <Band />
          <h2 className={s.h2}>지금 재고가 맞나요?</h2>
          <p className={s.h2sub}>{recounts.some((i) => i.recount!.mismatch) ? "실제와 다를 수 있어요" : "센 지 오래돼서 다를 수 있어요"}</p>
          {recounts.map((item) => (
            <div key={item.product_id} className={s.askRow}>
              <Row title={fullName(item)} note={`${item.recount!.mismatch ? "재고가 안 맞아요" : `${item.recount!.days_since}일 전에 셌어요`}. 지금 ${count(item.recount!.expected, item.stock_unit)}`} />
              <button type="button" className={s.gray} aria-label={`${fullName(item)} 재고 고치기`} onClick={() => router.push(`/products/${item.product_id}?fix=stock`)}>
                달라요
              </button>
              <button type="button" className={s.blue} aria-label={`${fullName(item)} 재고 맞아요`} onClick={() => guard.run(() => stockOk(item))}>
                맞아요
              </button>
            </div>
          ))}
        </>
      )}
      {/* 주문할 상품. 누르면 이유와 수량 고치기가 펼쳐진다 */}
      {group && (
        <>
          <Band />
          <h2 className={s.h2}>상품 {group.items.length}가지</h2>
          {group.items.map((item) => {
            const qty = draft.qty[item.product_id] ?? item.order_qty; // 고친 수량, 없으면 제안
            const { note, hot } = noteOf(item, qty); // 이름 아래 설명
            const open = openId === item.product_id; // 펼쳤는지
            const step = item.box_size ?? 10; // 한 번에 늘리고 줄이는 수. 박스를 알면 박스만큼
            const price = priceOf(item, draft); // 아는 단가
            return (
              <div key={item.product_id}>
                <button type="button" className={s.item} aria-expanded={open} onClick={() => setOpenId(open ? null : item.product_id)}>
                  <Row title={fullName(item)} note={note} noteTone={hot ? "hot" : "sub"} right={count(qty, item.stock_unit)} rightNote={won(price === null ? null : price * qty)} />
                </button>
                {open && (
                  <div className={s.panel}>
                    <span className={s.reason}>
                      {item.daily_text}씩 팔려요. {count(item.stock_expected, item.stock_unit)} 남아서 {leftText(item.days_left, item.stock_expected)}.
                    </span>
                    {/* 줄이기, 직접 적기, 늘리기 */}
                    <div className={s.stepper}>
                      <button type="button" aria-label={`${fullName(item)} ${count(step, item.stock_unit)} 줄이기`} onClick={() => setQty(item, qty - step)}>
                        <Icon name="minus" size={20} />
                      </button>
                      <label>
                        <input aria-label={`${fullName(item)} 주문 수량`} inputMode="numeric" autoComplete="off" value={qty} onChange={(e) => setQty(item, Number(e.target.value.replace(/\D/g, "").slice(0, 5)))} />개
                      </label>
                      <button type="button" aria-label={`${fullName(item)} ${count(step, item.stock_unit)} 늘리기`} onClick={() => setQty(item, qty + step)}>
                        <Icon name="plus" size={20} />
                      </button>
                    </div>
                    {/* 이유, 이번만 다른 곳에서, 빼기 */}
                    <div className={s.tools}>
                      <button type="button" onClick={() => setSheet({ kind: "why", item })}>
                        왜 {count(item.order_qty, item.stock_unit)}예요?
                      </button>
                      <button type="button" onClick={() => setSheet({ kind: "move", item })}>
                        다른 곳에서
                      </button>
                      <button type="button" aria-label={`${fullName(item)} 빼기`} onClick={() => setSheet({ kind: "drop", item })}>
                        빼기
                      </button>
                    </div>
                  </div>
                )}
              </div>
            );
          })}
          {/* 미룬 상품. 누르면 다시 넣는다 */}
          {group.held.map((h) => (
            <div key={h.product_id} className={s.askRow}>
              <Row title={fullName(h)} note={h.reason === "supplier_out" && h.until_on ? `${monthDay(h.until_on)}에 다시 알려 드려요` : HELD[h.reason]} />
              <button type="button" className={s.plainButton} aria-label={`${fullName(h)} 다시 넣기`} onClick={() => guard.run(() => again(h.product_id))}>
                다시 넣기
              </button>
            </div>
          ))}
        </>
      )}
      {/* 곧 주문할 상품. 처음에는 넣지 않은 채로 보여 준다 */}
      {!!group?.soon.length && (
        <>
          <Band />
          <h2 className={s.h2}>곧 주문할 상품 {group.soon.length}가지</h2>
          <p className={s.h2sub}>며칠 안에 때가 돼요. 함께 사면 덜 자주 주문해요</p>
          {group.soon.map((item) => {
            const added = draft.added.includes(item.product_id); // 이번 주문에 넣었는지
            return (
              <div key={item.product_id} className={s.askRow}>
                <Row title={fullName(item)} note={noteOf(item).note} right={count(item.order_qty, item.stock_unit)} rightNote={won(item.amount)} />
                <button type="button" className={added ? s.added : s.blue} aria-pressed={added} aria-label={`${fullName(item)} 이번 주문에 넣기`} onClick={() => change({ added: added ? draft.added.filter((x) => x !== item.product_id) : [...draft.added, item.product_id] })}>
                  {added ? "넣었어요" : "넣기"}
                </button>
              </div>
            );
          })}
        </>
      )}

      {/* ---- 창 ---- */}
      <WhySheet
        item={sheet?.kind === "why" ? sheet.item : null}
        onClose={() => setSheet(null)}
        onFixStock={() => sheet?.kind === "why" && router.push(`/products/${sheet.item.product_id}?fix=stock`)}
        onUnlearned={() => {
          setSheet(null);
          setTold({ text: "전 값으로 다시 계산했어요" });
          reload(); // 주문할 때가 아니게 되었으면 목록에서 빠진다
        }}
      />
      {sheet?.kind === "drop" && (
        // 뺄 때는 이유를 고른다. 닫으면 빼지 않는다
        <Sheet open over={fullName(sheet.item)} title="왜 빼요?" onClose={() => setSheet(null)}>
          <Row title="이번만 뺄게요" note="더 급해지면 다시 알려 드려요" onClick={() => guard.run(() => hold(sheet.item, "skip_once"))} />
          <Row title="거래처에 물건이 없어요" note="들어오는 날부터 다시 알려 드려요" onClick={() => setSheet({ kind: "back", item: sheet.item })} />
          <Row title="이제 안 팔아요" note="이 상품은 더 알려 드리지 않아요" onClick={() => guard.run(() => stop(sheet.item))} />
        </Sheet>
      )}
      {sheet?.kind === "back" && <LateSheet kind="back" today={today.today} onPick={(day) => hold(sheet.item, "supplier_out", day)} onClose={() => setSheet(null)} />}
      {sheet?.kind === "late" && <LateSheet today={today.today} onPick={(day) => late(sheet.lines, day)} onClose={() => setSheet(null)} />}
      {sheet?.kind === "move" && <MoveSheet item={sheet.item} edited={draft.qty[sheet.item.product_id]} supplierId={id} onClose={() => setSheet(null)} />}
    </Screen>
  );
}
