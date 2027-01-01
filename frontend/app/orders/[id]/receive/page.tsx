"use client"; // 세는 값을 기억해야 해서 브라우저에서 돈다

import { useParams, useRouter } from "next/navigation"; // 화면 옮기기와 주소의 값
import { useEffect, useEffectEvent, useState } from "react"; // 화면이 기억하는 값
import { Button } from "../../../../components/Button"; // 버튼
import { Notice } from "../../../../components/Notice"; // 알림 줄
import { NumberPad } from "../../../../components/NumberPad"; // 숫자판
import { CheckRow, Row } from "../../../../components/Row"; // 한 줄
import { Heading, Loading, Screen } from "../../../../components/Screen"; // 화면 틀
import { Sheet } from "../../../../components/Sheet"; // 아래에서 올라오는 창
import { WhenSheet } from "../../../../components/WhenSheet"; // 언제였는지 묻는 창
import c from "../../../../components/stock.module.css"; // 재고 화면들의 모양
import u from "../../../../components/ui.module.css"; // 띠와 간격
import { ApiError, errorText, isCode, send } from "../../../../lib/api.ts"; // 서버에 보내기
import { clearDraft, loadDraft, saveDraft } from "../../../../lib/draft.ts"; // 세던 것 보관
import { count, fullName, monthDay } from "../../../../lib/format.ts"; // 문장
import { guard } from "../../../../lib/guard.ts"; // 두 번 누름 막기
import { answer, draftName, gapText, makeSaver, openDraft, rebase, type Asked } from "../../../../lib/receive.ts"; // 도착의 규칙
import type { Product, SetUnit, ConflictDetails, Day, Me, Order, Received, Receiving, ReceivingDraft } from "../../../../lib/types.ts"; // 서버가 주는 값의 모양
import { useGet } from "../../../../lib/useGet.ts"; // 서버에서 읽기
import { ToldLine } from "../../../order/Told"; // 앞 화면에서 한 일
import { AskSheet } from "./AskSheet"; // 센 재고에 들어 있는지 묻는 창
import { ExtraForm } from "./ExtraForm"; // 주문하지 않은 상품

// 도착 확인. 주문과 세던 것을 읽은 뒤 시작한다
export default function ReceivePage() {
  const id = Number(useParams().id); // 주문 번호
  const router = useRouter(); // 화면 옮기기
  const me = useGet<Me>("/api/me"); // 누구의 내용인지, 오늘 날짜
  const read = useGet<Receiving>(`/api/orders/${id}/receiving`); // 주문과 세던 것
  const over = !!read.data && read.data.order.status !== "ordered"; // 셀 것이 없는 주문인지
  useEffect(() => {
    if (over) router.replace(`/orders/${id}`); // 이미 받았거나 아직 안 보낸 주문이다
  }, [over, router, id]);
  if (me.data && read.data && !over) return <Form me={me.data} first={read.data} />;
  return (
    <Loading
      error={me.error ?? read.error}
      onRetry={() => {
        me.reload(); // 둘 다 다시 읽는다
        read.reload();
      }}
    />
  );
}

type Edit = { id: number; arrived: string; rejected: string; field: "arrived" | "rejected" }; // 숫자판으로 고치는 줄
type Open = { kind: "when"; ending?: boolean } | { kind: "extra"; at: number } | { kind: "ask"; asked: Asked } | { kind: "took"; details: ConflictDetails["ALREADY_RECEIVED"] }; // 열려 있는 창. extra의 at은 고칠 자리, when의 ending은 끝내려다 물은 것인지

// 늦게 적는 것일 수 있는지. 예정일이 지났거나, 예정일을 모르고 주문한 날이 지났으면 온 날부터 묻는다
const maybeLate = (order: Order, today: Day) => order.lines.some((l) => l.status === "ordered" && (l.due_on ?? order.ordered_on ?? today) < today);

// 세는 화면. 맞으면 줄을 누르고, 다르면 숫자만 고친다. 재고는 '끝내기'를 눌러야 바뀐다
function Form({ me, first }: { me: Me; first: Receiving }) {
  const router = useRouter(); // 화면 옮기기
  const id = first.order.id; // 주문 번호
  const slot = draftName(id); // 보관함 이름
  const [order, setOrder] = useState(first.order); // 지금 주문. 다른 기기에서 바꾸면 새것으로 바뀐다
  const [kept] = useState(() => loadDraft<ReceivingDraft>(me.account_key, slot)); // 이 휴대폰에 남은 것. 서버에 못 보냈을 때만 있다
  const [draft, setDraft] = useState(() => openDraft(first.order, me.today, kept, first.draft)); // 세는 중인 것
  const [saved, setSaved] = useState(draft === first.draft); // 마지막 것까지 서버에 저장했는지
  const [offline, setOffline] = useState(false); // 서버에 저장하지 못해 휴대폰에만 있는지
  const [failed, setFailed] = useState(""); // 끝내지 못한 이유
  const [edit, setEdit] = useState<Edit | null>(null); // 숫자판으로 고치는 줄
  const [dayless, setDayless] = useState(() => !kept && !first.draft && maybeLate(first.order, me.today)); // 온 날을 물어야 하는데 아직 답이 없는지. 세던 것이 있으면 이미 물었다
  const [open, setOpen] = useState<Open | null>(dayless ? { kind: "when" } : null); // 열려 있는 창
  const [recounted, setRecounted] = useState<number[]>([]); // 이 화면에서 다시 센 상품
  const [saver] = useState(() => makeSaver((d: ReceivingDraft) => send("PUT", `/api/orders/${id}/receiving`, { draft: d }))); // 임시 저장을 차례로 보낸다

  // 세던 것을 서버에 임시로 저장한다. 재고는 그대로다
  async function push(d: ReceivingDraft) {
    setSaved(false);
    try {
      if (!(await saver(d))) return; // 먼저 보내던 쪽이 이어서 저장한다
      clearDraft(me.account_key, slot); // 서버에 있으니 휴대폰에는 남기지 않는다
      setSaved(true);
      setOffline(false);
    } catch (e) {
      if (conflict(e, d)) return;
      setOffline(true); // 끊겼으면 휴대폰에 남은 채로 기다린다
      if (e instanceof ApiError && e.status >= 400 && e.status < 500) setFailed(errorText(e)); // 다시 보내도 안 되는 것이면 이유를 알린다
    }
  }

  // 센 것을 바꾼다. 휴대폰에 먼저 남기고 서버에 보낸다
  function change(d: ReceivingDraft) {
    setDraft(d);
    setFailed("");
    saveDraft(me.account_key, slot, d);
    return push(d);
  }

  // 다른 기기에서 먼저 바꿨으면 지금 모습으로 바꾼다. 처리했으면 true
  function conflict(e: unknown, d: ReceivingDraft): boolean {
    if (isCode(e, "ALREADY_RECEIVED")) {
      setOpen({ kind: "took", details: e.details as ConflictDetails["ALREADY_RECEIVED"] });
      return true;
    }
    if (!isCode(e, "CHANGED_ELSEWHERE")) return false;
    const now = e.details as Order; // 지금 주문
    if (now.status !== "ordered") router.replace(`/orders/${id}`); // 셀 것이 없어졌다
    else {
      setOrder(now);
      void change(rebase(d, now)); // 내가 센 수량은 남긴다
      setFailed(errorText(e));
    }
    return true;
  }

  // 휴대폰에만 남은 것이 있으면 열자마자, 끊겼다가 연결되면 그때 저장한다
  const resend = useEffectEvent(() => {
    if (kept === draft || offline) void push(draft);
  });
  useEffect(() => {
    const again = () => resend(); // 다시 연결됐을 때
    again();
    window.addEventListener("online", again);
    return () => window.removeEventListener("online", again); // 화면을 떠나면 그만 듣는다
  }, []);

  // 끝내기. 여기에서만 재고가 바뀐다. again은 방금 다시 센 상품이다
  async function finish(d: ReceivingDraft, again = recounted): Promise<void> {
    setFailed("");
    try {
      await send<Received>("POST", `/api/orders/${id}/receive`, d);
      clearDraft(me.account_key, slot);
      router.replace(`/orders/${id}/received`); // '뒤로'를 눌러도 다시 적지 않는다
    } catch (e) {
      if (isCode(e, "ASK_IN_COUNT")) {
        const asked = e.details as Asked; // 센 재고에 들어 있는지 물을 상품
        const sure = asked.filter((a) => again.includes(a.product_id)); // 방금 온 것까지 넣어 다시 세었다
        const next = answer(d, sure, true);
        setDraft(next);
        if (sure.length === asked.length) return finish(next, []);
        return setOpen({ kind: "ask", asked: asked.filter((a) => !sure.includes(a)) });
      }
      if (!conflict(e, d)) setFailed(errorText(e)); // 센 것은 그대로 둔다
    }
  }

  // 물은 것에 답한다. 남은 것이 있으면 이어서 묻고, 없으면 끝낸다
  function reply(next: ReceivingDraft, rest: Asked, again = recounted) {
    setDraft(next);
    if (rest.length) return setOpen({ kind: "ask", asked: rest });
    setOpen(null);
    return finish(next, again);
  }

  // 먼저 적은 도착을 되돌리고 내가 센 수량으로 다시 적는다
  async function redo(batch: string) {
    try {
      const { order: now } = await send<{ order: Order }>("POST", `/api/receipts/${batch}/undo`);
      setOrder(now);
      setOpen(null);
      await change(rebase(draft, now));
    } catch (e) {
      setOpen(null);
      setFailed(errorText(e));
    }
  }

  const from = order.ordered_on ?? ""; // 주문한 날. 이보다 먼저 올 수는 없다
  const lineOf = (lineId: number) => order.lines.find((l) => l.id === lineId)!; // 주문의 줄
  const goods = useGet<{ products: Product[] }>(draft.extras.length ? "/api/products" : null); // 주문에 없던 상품을 세는 단위
  const left = draft.lines.filter((l) => !l.checked).length; // 아직 안 센 상품 수
  const n = (text: string) => Number(text); // 숫자판의 글자를 수로

  // 줄 하나를 고친다. 수량이 달라졌을 수 있으니 전에 한 답은 지운다
  const put = (lineId: number, part: Partial<ReceivingDraft["lines"][number]>) => change({ ...draft, lines: draft.lines.map((l) => (l.id === lineId ? { ...l, ...part } : l)) });

  // 숫자판으로 적은 수량을 넣는다
  function saveEdit(arrived: number, rejected: number) {
    setEdit(null);
    void put(edit!.id, { arrived_qty: arrived, rejected_qty: rejected, checked: true });
  }

  // 온 날을 고친다
  function setDay(day: Day | null, ending?: boolean) {
    const next = { ...draft, arrived_on: day };
    setDayless(false);
    setOpen(null);
    if (!ending) return void change(next);
    setDraft(next); // 끝내려다 물었으면 이어서 끝낸다
    return finish(next);
  }

  // 온 날을 고르지 않고 닫았으면 끝내기 전에 한 번만 더 묻는다. 또 닫으면 다음에는 화면에 보이는 날로 끝낸다
  function end() {
    if (!dayless) return finish(draft);
    setDayless(false);
    setOpen({ kind: "when", ending: true });
  }

  if (open?.kind === "extra") {
    const old = draft.extras[open.at]; // 고치는 중인 것. 새로 적으면 없다
    const others = draft.extras.filter((_, i) => i !== open.at); // 나머지
    // 목록을 바꾸고 세는 화면으로 돌아간다
    const back = (extras: ReceivingDraft["extras"]) => {
      setOpen(null);
      void change({ ...draft, extras });
    };
    return (
      <ExtraForm
        old={old}
        taken={[...order.lines.map((l) => l.product_id), ...others.flatMap((e) => e.product_id ?? [])]}
        supplierId={order.supplier?.id}
        onSave={(extra) => back([...others, extra])}
        onDrop={old && (() => back(others))}
        onBack={() => setOpen(null)}
      />
    );
  }

  const bad = edit && (edit.arrived === "" ? "몇 개 왔는지 적어 주세요" : n(edit.rejected) > n(edit.arrived) ? "불량이 온 수량보다 많아요" : ""); // 아직 못 넣는 이유
  const foot = edit ? (
    <>
      {/* 온 수량이 다를 때 */}
      <div className={c.nameLine}>
        <span>{fullName(lineOf(edit.id))}</span>
        <button type="button" onClick={() => saveEdit(0, 0)}>
          안 왔어요
        </button>
      </div>
      <div className={c.cells} role="group" aria-label="적을 칸">
        {(["arrived", "rejected"] as const).map((field) => (
          <button key={field} type="button" aria-pressed={edit.field === field} onClick={() => setEdit({ ...edit, field })}>
            {field === "arrived" ? "온 수량" : "그중 불량"}
            <strong>{edit[field] === "" ? "몇 개" : count(n(edit[field]), lineOf(edit.id).now_unit)}</strong>
          </button>
        ))}
      </div>
      <NumberPad className={c.receivePad} key={edit.id + edit.field} value={edit[edit.field]} maxLength={5} onChange={(text) => setEdit({ ...edit, [edit.field]: text })} />
      <Button disabled={!!bad} onClick={() => saveEdit(n(edit.arrived), n(edit.rejected))}>
        {bad || "확인"}
      </Button>
    </>
  ) : (
    <>
      {/* 끊긴 동안에는 끝낼 수 없다. 센 것은 이 휴대폰에 있다 */}
      {offline && <Notice tone="hot" text="저장하지 못했어요. 센 수량은 이 휴대폰에 남겨 뒀어요" action={{ label: "다시 저장", onClick: () => guard.run(() => push(draft)) }} />}
      {failed && <Notice tone="hot" text={failed} />}
      <Button disabled={left > 0 || !saved} onClick={end}>
        {left ? `${left}가지 더 세어 주세요` : offline ? "저장한 뒤에 끝낼 수 있어요" : "끝내고 재고에 넣기"}
      </Button>
      {left ? (
        <Button kind="quiet" onClick={() => void change({ ...draft, lines: draft.lines.map((l) => ({ ...l, checked: true })) })}>
          나머지도 세어 보니 맞아요
        </Button>
      ) : (
        <p className={c.allDone} role="status">
          {draft.lines.length}가지를 다 확인했어요
        </p>
      )}
    </>
  );

  return (
    <Screen raised title="도착 확인" onBack={edit ? () => setEdit(null) : () => (history.length > 1 ? router.back() : router.replace("/"))} foot={foot} status={<ToldLine onUndone={() => {}} />}>
      <Heading title={"세면서 하나씩\n눌러 주세요"} sub="맞으면 줄을, 다르면 숫자를 눌러요" />
      <div className={u.gap} />
      {draft.lines.map((l) => {
        const line = lineOf(l.id); // 주문의 줄
        const gap = l.checked ? gapText(line.remaining_qty, l.arrived_qty, l.rejected_qty, line.now_unit) : ""; // 주문과 다른 점
        return (
          <CheckRow
            key={l.id}
            quantityButton
            checked={l.checked}
            title={fullName(line)}
            note={gap || `${line.received_qty ? "더 올 것" : "주문"} ${count(line.remaining_qty, line.now_unit)}`}
            noteTone={gap ? "hot" : "sub"}
            right={count(l.arrived_qty, line.now_unit)}
            rightTone={edit?.id === l.id ? "ac" : "ink"}
            label={`${fullName(line)} ${count(l.arrived_qty, line.now_unit)} 확인`}
            editLabel={`${fullName(line)} 온 수량 고치기, ${count(l.arrived_qty, line.now_unit)}`}
            onToggle={() => {
              setEdit(null);
              void put(l.id, { checked: !l.checked });
            }}
            onEdit={() => setEdit({ id: l.id, arrived: String(l.arrived_qty), rejected: String(l.rejected_qty), field: "arrived" })}
          />
        );
      })}
      {/* 주문하지 않은 상품 */}
      {draft.extras.map((e, i) => (
        <Row key={i} title={e.name!} note={e.keep ? "주문하지 않은 상품, 팔게요" : "주문하지 않은 상품, 돌려보낼게요"} right={count(e.qty, goods.data?.products.find((p) => p.id === e.product_id)?.set_rule?.unit)} onClick={() => setOpen({ kind: "extra", at: i })} />
      ))}
      {/* 세는 상품과 가끔 바꾸는 값을 띠로 나눈다 */}
      <div className={u.band} />
      {/* 온 날에 따라 센 재고에 들어 있는지가 달라진다 */}
      <Row plain title="온 날" right={draft.arrived_on === null ? "몰라요" : draft.arrived_on === me.today ? "오늘" : monthDay(draft.arrived_on)} onClick={() => setOpen({ kind: "when" })} />
      <Row plain title="주문에 없는 상품" right="더하기" onClick={() => setOpen({ kind: "extra", at: draft.extras.length })} />

      {/* ---- 창 ---- */}
      {open?.kind === "when" && (
        // 주문한 날부터 오늘까지만 고를 수 있다
        <WhenSheet title="언제 왔어요?" label="온 날" from={from} today={me.today} unknown="헷갈리면 센 재고에 들어 있는지 물어볼게요" confirm={(day) => `${monthDay(day)}에 왔어요`} onPick={(day) => setDay(day, open.ending)} onClose={() => setOpen(null)} />
      )}
      {open?.kind === "ask" && (
        <AskSheet
          asked={open.asked}
          nameOf={(a) => (a.line_id === null ? draft.extras.find((e) => e.product_id === a.product_id)!.name! : fullName(lineOf(a.line_id)))}
          onAnswer={(list, inCount) => reply(answer(draft, list, inCount), open.asked.filter((a) => !list.includes(a)))}
          onCounted={(a) => {
            const again = [...recounted, a.product_id]; // 방금 다시 센 상품
            setRecounted(again);
            return reply(draft, open.asked.filter((x) => x !== a), again);
          }}
          onClose={() => setOpen(null)}
        />
      )}
      {open?.kind === "took" && <Took details={open.details} draft={draft} onOk={() => leave()} onRedo={redo} onClose={() => {
        setOpen(null); // 바깥을 눌러 닫았으면 아무것도 고르지 않은 것이다. 센 수량은 남는다
        setOffline(true); // "다시 저장"을 누르면 또 묻는다
      }} />}
    </Screen>
  );

  // 먼저 적은 것이 맞으면 그 결과를 본다
  function leave() {
    clearDraft(me.account_key, slot);
    router.replace(`/orders/${id}/received`);
  }
}

const withBad = (qty: number, bad: number, unit?: SetUnit) => count(qty, unit) + (bad ? ` (불량 ${count(bad, unit)})` : ""); // 불량이 있으면 함께 적는다

// "이미 적었어요". 다른 기기에서 먼저 적은 수량과 내가 센 수량을 견준다
function Took({ details, draft, onOk, onRedo, onClose }: { details: ConflictDetails["ALREADY_RECEIVED"]; draft: ReceivingDraft; onOk: () => void; onRedo: (batch: string) => unknown; onClose: () => void }) {
  const { order } = details; // 먼저 적은 뒤의 주문
  const rows = details.lines.map((l) => ({ ...l, line: order.lines.find((x) => x.id === l.id)!, mine: draft.lines.find((x) => x.id === l.id) })).filter((l) => l.mine !== undefined); // 내가 세던 상품만
  const same = (l: (typeof rows)[number]) => !l.mine!.checked || (l.mine!.arrived_qty === l.just_received_qty && l.mine!.rejected_qty === l.just_rejected_qty); // 여기서 센 것과 같은지. 아직 안 센 줄은 다르다고 하지 않는다
  const differ = !rows.every(same); // 하나라도 다른지
  return (
    <Sheet open title="이미 적었어요" sub="다른 기기에서 먼저 적은 수량이에요" onClose={onClose}>
      {rows.map((l) => (
        <Row key={l.id} title={fullName(l.line)} note={!l.mine!.checked ? "여기서는 아직 안 세었어요" : same(l) ? "여기서 센 것과 같아요" : `여기서는 ${withBad(l.mine!.arrived_qty, l.mine!.rejected_qty, l.line.now_unit)} 세었어요`} noteTone={same(l) ? "sub" : "hot"} right={withBad(l.just_received_qty, l.just_rejected_qty, l.line.now_unit)} />
      ))}
      <Button onClick={onOk}>먼저 적은 수량이 맞아요</Button>
      {/* 먼저 적은 것을 되돌려야 고칠 수 있다 */}
      {differ && order.last_receipt?.can_undo && (
        <Button kind="quiet" onClick={() => onRedo(order.last_receipt!.batch_id)}>
          여기서 센 수량으로 고칠게요
        </Button>
      )}
    </Sheet>
  );
}
