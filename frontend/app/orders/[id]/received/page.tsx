"use client"; // 누르는 일을 다뤄서 브라우저에서 돈다

import { useParams, useRouter } from "next/navigation"; // 화면 옮기기와 주소의 값
import { useEffect, useState } from "react"; // 화면이 기억하는 값
import { Button } from "../../../../components/Button"; // 버튼
import { LateSheet } from "../../../../components/LateSheet"; // 날짜를 묻는 창
import { LearnCard } from "../../../../components/LearnCard"; // 답한 값이 맞는지 묻는 카드
import { copyText, LetterBox } from "../../../../components/LetterBox"; // 보낼 글
import { Notice } from "../../../../components/Notice"; // 알림 줄
import { Row } from "../../../../components/Row"; // 한 줄
import { Band, Heading, Loading, Screen } from "../../../../components/Screen"; // 화면 틀
import { Segment } from "../../../../components/Segment"; // 여럿 가운데 하나
import c from "./received.module.css"; // 도착한 상품과 선택 줄의 모양
import { errorText, isCode, send } from "../../../../lib/api.ts"; // 서버에 보내기
import { saveDraft } from "../../../../lib/draft.ts"; // 다시 고칠 때 채워 둘 것
import { count, fullName, monthDay, signed } from "../../../../lib/format.ts"; // 문장
import { guard } from "../../../../lib/guard.ts"; // 두 번 누름 막기
import { draftName, gapText, rebase } from "../../../../lib/receive.ts"; // 도착의 규칙
import type { Day, Me, Order } from "../../../../lib/types.ts"; // 서버가 주는 값의 모양
import { useGet } from "../../../../lib/useGet.ts"; // 서버에서 읽기
import s from "../../../order/order.module.css"; // 주문 화면들의 모양
import { keepTold, UNLEARNED } from "../../../order/Told"; // 다음 화면에 넘길 말

type Rest = "soon" | "gone" | "unknown"; // 덜 온 물건: 곧 와요, 안 와요, 모르겠어요

// 재고에 넣은 결과. 덜 온 물건이 있으면 언제 오는지 묻고, 다르면 거래처에 보낼 글을 준다
export default function ReceivedPage() {
  const id = Number(useParams().id); // 주문 번호
  const router = useRouter(); // 화면 옮기기
  const me = useGet<Me>("/api/me"); // 오늘 날짜
  const read = useGet<Order>(`/api/orders/${id}`); // 도착을 적은 뒤의 주문
  const [newer, setNewer] = useState<Order | null>(null); // 덜 온 물건에 답한 뒤의 주문
  const [unknown, setUnknown] = useState(false); // "모르겠어요"를 눌렀는지. 서버에는 처음부터 모름으로 있다
  const [learned, setLearned] = useState<string | null>(null); // 묻는 카드에 "네"라고 했을 때의 주문 상태
  const [asking, setAsking] = useState(false); // "언제 온대요?"가 열려 있는지
  const [copied, setCopied] = useState<boolean | null>(null); // 글을 복사했는지. 아직 안 눌렀으면 null
  const [failed, setFailed] = useState(""); // 저장하지 못한 이유
  const order = newer ?? read.data;
  const receipt = order?.last_receipt; // 방금 적은 도착
  const none = !!order && !receipt; // 적은 도착이 없는 주문인지
  useEffect(() => {
    if (none) router.replace(`/orders/${id}`); // 되돌렸거나 주소로 바로 열었다
  }, [none, router, id]);
  if (!me.data || !order || !receipt) {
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

  // 상품마다 재고에 들어간 수량과 주문과 다른 점
  const rows = receipt.lines.map((r) => {
    const line = order.lines.find((l) => l.id === r.line_id)!; // 주문의 줄
    const want = line.stock_unit === line.now_unit ? line.qty - line.received_qty + r.arrived_qty : line.remaining_qty + r.arrived_qty; // 이번에 와야 했던 수량. 주문한 뒤 단위를 바꿨으면 남은 수량으로 구한다
    const gap = r.stock_unit === line.now_unit ? gapText(want, r.arrived_qty, r.rejected_qty, r.stock_unit) : "재고 단위를 바꾸기 전에 왔어요"; // 다른 단위의 수량과는 견주지 않는다
    return { id: r.line_id, name: fullName(line), good: r.in_count ? 0 : r.arrived_qty - r.rejected_qty, inCount: r.in_count, gap, unit: r.stock_unit };
  });
  const extras = receipt.extras.map((e) => ({ id: -e.product_id, name: fullName(e), good: e.in_count ? 0 : e.qty, inCount: e.in_count, gap: "주문하지 않은 상품이에요", unit: e.stock_unit }));
  const list = [...rows, ...extras].sort((a, b) => Number(!a.gap) - Number(!b.gap)); // 다른 것을 먼저 보여 준다
  const added = list.filter((r) => r.good > 0).length; // 재고가 늘어난 상품 수
  const came = receipt.lines.some((r) => r.arrived_qty > 0) || extras.length > 0; // 하나라도 왔는지
  const short = order.lines.filter((l) => receipt.lines.some((r) => r.line_id === l.id) && (l.stock_unit === l.now_unit ? l.received_qty < l.qty : l.status === "closed" || l.remaining_qty > 0)); // 덜 온 상품
  const sameUnit = short.every((l) => l.now_unit === short[0].now_unit); // 세트와 낱개는 더하지 않는다
  const left = sameUnit ? count(short.reduce((sum, l) => sum + l.remaining_qty, 0), short[0]?.now_unit) : `${short.length}가지`; // 아직 안 온 수량
  const closed = short.filter((l) => l.status === "closed"); // "안 와요"라고 한 상품
  const day = short.find((l) => l.due_on)?.due_on; // 나머지가 오는 날
  const rest: Rest | null = closed.length ? "gone" : day ? "soon" : unknown ? "unknown" : null; // 지금 답

  // 덜 온 상품마다 차례로 보내고 바뀐 주문을 보여 준다
  async function each(work: { path: string; method?: "PATCH"; body?: object }[]) {
    setFailed("");
    let now = order!; // 마지막으로 받은 주문
    try {
      for (const w of work) {
        for (const { id: lineId } of short) {
          const { version, status } = now.lines.find((l) => l.id === lineId)!; // 지금 번호
          if ((w.path === "/undo") !== (status === "closed")) continue; // 마감한 줄만 되돌리고, 나머지는 오는 중인 줄에만 한다
          now = await send<Order>(w.method ?? "POST", `/api/order-lines/${lineId}${w.path}`, { version, ...w.body });
          setNewer(now); // 중간에 끊겨도 된 것까지 보여 준다
        }
      }
    } catch (e) {
      if (isCode(e, "CHANGED_ELSEWHERE")) setNewer(e.details as Order); // 다른 기기에서 바꾼 모습
      setFailed(errorText(e));
    }
  }

  // 덜 온 물건이 어떻게 되는지 답한다. '안 와요'였으면 먼저 되돌린다
  const later = (due: Day | null) => each([{ path: "/undo" }, { path: "", method: "PATCH", body: due ? { due_on: due, due_state: "confirmed" } : { due_state: "unknown" } }]);
  const pick = (v: Rest) =>
    guard.run(async () => {
      if (v === "soon") return setAsking(true); // 날짜를 고른 뒤에 저장한다
      setUnknown(v === "unknown");
      await (v === "gone" ? each([{ path: "/close" }]) : later(null));
    });

  // 잘못 넣었어요. 도착을 되돌리고, 적었던 수량을 채워 세는 화면으로 돌아간다
  async function undo() {
    setFailed("");
    try {
      const { order: now, unlearned } = await send<{ order: Order; unlearned: boolean }>("POST", `/api/receipts/${receipt!.batch_id}/undo`);
      if (receipt!.arrival) saveDraft(me.data!.account_key, draftName(id), rebase(receipt!.arrival, now)); // 온 날과 돌려보낼 상품까지 그대로
      if (unlearned) keepTold({ text: UNLEARNED }); // 배운 값도 함께 돌아갔다
      router.replace(`/orders/${id}/receive`);
    } catch (e) {
      setFailed(errorText(e));
    }
  }

  const home = () => router.replace("/"); // 오늘 화면으로
  return (
    <Screen
      raised
      title="도착 확인"
      foot={
        <>
          {failed && <Notice tone="hot" text={failed} />}
          {receipt.message ? (
            <>
              {/* 거래처에 알릴 것이 있으면 복사가 먼저다 */}
              <Button onClick={async () => setCopied(await copyText(receipt.message!))}>{copied ? "복사했어요" : "글 복사하기"}</Button>
              <Button kind="quiet" onClick={home}>
                오늘 화면으로
              </Button>
            </>
          ) : (
            <Button onClick={home}>오늘 화면으로</Button>
          )}
        </>
      }
    >
      <Heading title={added ? "재고에 넣었어요" : came ? "도착을 적었어요" : "들어온 물건이 없어요"} sub={`${order.supplier?.name ?? "거래처 모름"}, ${added ? `${added}가지가 들어왔어요` : "재고는 그대로예요"}`} />
      <div className={c.beforeList} aria-hidden="true" />
      {list.map((r) => (
        <Row key={r.id} title={r.name} note={[r.gap, r.inCount && "센 재고에 이미 들어 있어요"].filter(Boolean).join(", ") || "주문한 만큼 왔어요"} noteTone={r.gap && r.id > 0 ? "hot" : "sub"} right={r.good ? signed(r.good, r.unit) : "그대로"} rightTone={r.good ? "ac" : "sub"} />
      ))}
      {/* "안 와요"로 끝내면 물을 것이 생길 수 있어 다시 읽는다. "네" 뒤에는 '되돌리기'가 남게 그대로 둔다 */}
      <LearnCard key={learned ?? order.status} target={{ order_id: id }} onChanged={() => setLearned(learned ?? order.status)} />
      {/* 덜 온 물건을 오는 중으로 둘지 뺄지. 답하지 않으면 내일 다시 묻는다 */}
      {short.length > 0 && (
        <>
          <Band />
          <h2 className={s.h2}>덜 온 물건은요?</h2>
          <p className={s.h2sub}>
            {rest === "soon" ? `${monthDay(day!)}에 오는 것으로 계산해요` : rest === "gone" ? "오는 물건에서 뺐어요. 모자라면 다시 알려 드려요" : rest === "unknown" ? "내일 다시 물어볼게요" : `${left}가 아직 안 왔어요`}
          </p>
          <div className={c.choose}>
            <Segment
              separated
              label="덜 온 물건은요?"
              value={rest}
              onChange={pick}
              options={[
                { value: "soon", label: "곧 와요" },
                { value: "gone", label: "안 와요" },
                { value: "unknown", label: "모르겠어요" },
              ]}
            />
          </div>
        </>
      )}
      {/* 덜 왔거나 불량이거나 돌려보낼 것이 있을 때만 */}
      {receipt.message && (
        <>
          <Band />
          <h2 className={s.h2}>거래처에 보낼 글</h2>
          <LetterBox receipt text={receipt.message} failed={copied === false} />
        </>
      )}
      {/* 마지막에 한 일부터 되돌린다 */}
      <button type="button" className={s.leave} onClick={() => guard.run(() => (closed.length ? each([{ path: "/undo" }]) : undo()))}>
        {closed.length ? "안 와요 되돌리기" : "잘못 넣었어요"}
      </button>
      {asking && (
        <LateSheet
          today={me.data.today}
          onPick={async (due) => {
            setAsking(false);
            setUnknown(!due); // "아직 몰라요"를 골랐다
            await later(due);
          }}
          onClose={() => setAsking(false)}
        />
      )}
    </Screen>
  );
}
