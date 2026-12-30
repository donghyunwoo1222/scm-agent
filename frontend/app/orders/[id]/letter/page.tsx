"use client"; // 복사하고 돌아온 것을 기억해야 해서 브라우저에서 돈다

import { useParams, useRouter, useSearchParams } from "next/navigation"; // 화면 옮기기와 주소의 값
import { useEffect, useState } from "react"; // 화면이 기억하는 값
import { Button } from "../../../../components/Button"; // 버튼
import { copyText, LetterBox } from "../../../../components/LetterBox"; // 보낼 글
import { Notice } from "../../../../components/Notice"; // 알림 줄
import { Row } from "../../../../components/Row"; // 한 줄
import { Heading, Loading, Screen, Section } from "../../../../components/Screen"; // 화면 틀
import { WhenSheet } from "../../../../components/WhenSheet"; // 언제였는지 묻는 창
import { errorText, isCode, send } from "../../../../lib/api.ts"; // 서버에 보내기
import { clearDraft, loadDraft, saveDraft } from "../../../../lib/draft.ts"; // 적던 내용 남기기
import { count, fullName, monthDay, totalText } from "../../../../lib/format.ts"; // 수량과 날짜를 읽기 쉽게 표시한다
import { guard } from "../../../../lib/guard.ts"; // 두 번 누름 막기
import { seenLines } from "../../../../lib/order.ts"; // 화면에서 본 줄
import type { Day, Me, Order } from "../../../../lib/types.ts"; // 서버가 주는 값의 모양
import { useGet } from "../../../../lib/useGet.ts"; // 서버에서 읽기
import s from "../../../order/order.module.css"; // 주문 화면들의 모양
import { ToldLine } from "../../../order/Told"; // 앞 화면에서 한 일
import { forgetSent } from "../../../order/useOrder.ts"; // 제안에서 고친 수량 지우기

// 거래처에 보낼 글. 앱이 보내 주지 않으므로 복사해서 직접 보내고, 보냈는지 답한다
// 가격부터 묻는 글이면 "보냈어요" 대신, 답이 온 뒤 "어떻게 됐나요?"에서 끝낸다
export default function LetterPage() {
  const id = Number(useParams().id); // 주문 번호
  const query = useSearchParams(); // 주소 뒤에 붙은 값
  const from = query.get("from"); // 방금 글을 만들고 온 제안의 거래처 번호
  const again = query.has("again"); // "어떻게 됐나요?"에서 글을 다시 보러 왔는지
  const router = useRouter(); // 화면 옮기기
  const me = useGet<Me>("/api/me"); // 계정과 오늘
  const read = useGet<Order>(`/api/orders/${id}`); // 저장된 주문
  const [newer, setNewer] = useState<Order | null>(null); // 이 화면에서 바꾼 뒤의 주문
  const [copied, setCopied] = useState<string | null>(null); // 이번에 복사한 글
  const [blocked, setBlocked] = useState(false); // 복사가 안 됐는지
  const [when, setWhen] = useState(false); // "언제 보냈어요?"가 열려 있는지
  const [failed, setFailed] = useState(""); // 저장하지 못한 이유
  const order = newer ?? read.data;
  const done = !!order && order.status !== "approved"; // 이미 보냈거나 취소한 주문
  const slot = `copied:${id}`; // 복사한 글을 남기는 자리. 카카오톡에 다녀오는 사이 화면이 새로 열려도 "보냈나요?"를 묻는다
  const saved = me.data ? loadDraft<string>(me.data.account_key, slot) : null; // 전에 복사한 글
  // 전에 물어본 주문이다. 이 기기에서 복사했거나(그 뒤 상품 이름이 바뀌어도), 한 번 정리해서 줄이 바뀌었다(2부터)
  const told = !!me.data && !!order?.asks_price && (saved !== null || order.lines.some((l) => l.status === "approved" && l.version > 1));
  const result = `/orders/${id}/result${from ? `?from=${from}` : ""}`; // "어떻게 됐나요?"
  const skip = told && !again && !copied; // 글을 건너뛰고 답부터 받을지. 방금 복사했으면 이 화면에 머문다

  useEffect(() => {
    if (done) router.replace(`/orders/${id}`); // 두 번 보내지 않게 주문 내역을 보여 준다
    else if (skip) router.replace(result);
  }, [done, skip, result, router, id]);
  if (!me.data || !order || done || skip) {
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

  const { account_key, today } = me.data;
  const asked = (copied ?? saved) === order.message; // 지금 글 그대로 복사했는지
  const name = order.supplier?.name ?? "거래처"; // 거래처 이름
  const lines = order.lines.filter((l) => l.status === "approved"); // 아직 안 보낸 상품
  const back = from ?? order.supplier?.id; // 취소하면 돌아갈 제안
  const asking = order.asks_price && lines.some((l) => l.unit_price === null); // 아직 물을 가격이 있는지

  // 서버에 보내는 일을 하고, 실패하면 이유를 보여 준다
  async function act(work: () => Promise<unknown>) {
    setFailed("");
    try {
      await work();
    } catch (e) {
      setFailed(errorText(e));
      if (!isCode(e, "CHANGED_ELSEWHERE")) return;
      const now = e.details as Order; // 다른 기기에서 바꾼 지금 모습
      if (now.id === id) setNewer(now);
      else router.replace(`/orders/${now.id}/letter`); // "아직이에요"로 다른 주문에 옮긴 상품이다
    }
  }

  // 글을 복사한다. 됐을 때만 "보냈나요?"를 묻는다
  async function copy() {
    const ok = await copyText(order!.message);
    setBlocked(!ok);
    if (!ok) return;
    setFailed(""); // 앞에서 끊겼다는 말은 이제 맞지 않는다
    setCopied(order!.message);
    saveDraft(account_key, slot, order!.message);
  }

  // 답을 들었다. 복사하지 않고 전화로 물었어도, 다음에 열면 글을 건너뛰고 답부터 받는다
  function heard() {
    saveDraft(account_key, slot, order!.message);
    router.push(result);
  }

  // "보냈어요". 여기서부터 '오는 중'이다. day는 보낸 날이다
  const report = (day: Day) =>
    act(async () => {
      setWhen(false);
      await send("POST", `/api/orders/${id}/ordered`, { ...seenLines(lines), ordered_on: day });
      forgetSent(account_key, Number(back), lines.map((l) => l.product_id), today); // 다음 제안에 섞이지 않게 지운다
      clearDraft(account_key, slot);
      router.replace(`/orders/${id}/check`); // '뒤로'를 눌러도 이 글로 돌아오지 않는다
    });

  // 글을 만든 날 누르면 오늘 보낸 것이다. 다음 날부터는 언제 보냈는지 묻는다. 늦게 누른 날로 세면 걸리는 날을 짧게 배운다
  const sent = () => (order.approved_on === today ? report(today) : setWhen(true));

  // 이 주문을 취소하고 제안으로 돌아간다. 고친 수량은 남아 있다
  const cancel = () =>
    act(async () => {
      await send("POST", `/api/orders/${id}/cancel`, seenLines(order.lines));
      router.replace(back ? `/order/${back}` : "/");
    });

  // 상품 하나를 글에서 뺀다. 마지막이면 제안으로 돌아간다
  const drop = (lineId: number) =>
    act(async () => {
      const { version } = lines.find((l) => l.id === lineId)!; // 화면에서 본 번호
      const next = await send<Order>("POST", `/api/order-lines/${lineId}/cancel`, { version });
      if (next.status === "cancelled") return router.replace(back ? `/order/${back}` : "/");
      setNewer(next); // 글이 바뀌었으니 다시 복사하게 한다
      setBlocked(false);
    });

  return (
    <Screen
      compact
      title="보낼 글"
      onBack={() => (again ? router.replace(result) : from && !asked && !blocked ? guard.run(cancel) : router.push("/"))} // 방금 만들고 복사하기 전이면 제안을 고치러 간다. 복사가 안 돼 길게 눌러 보냈을 수도 있으면 취소하지 않는다
      foot={
        <>
          {failed && <Notice tone="hot" text={failed} />}
          {asked ? (
            <>
              {/* 복사하고 돌아왔을 때 */}
              <p role="status" className={s.asked}>
                {order.asks_price ? "답이 왔나요?" : `${name}에게 보냈나요?`}
              </p>
              {order.asks_price ? <Button onClick={heard}>답이 왔어요</Button> : <Button onClick={sent}>보냈어요</Button>}
              <Button kind="quiet" onClick={copy}>
                아직이요, 다시 복사하기
              </Button>
            </>
          ) : (
            <>
              <Button onClick={copy}>글 복사하기</Button>
              <Button kind="quiet" onClick={order.asks_price ? heard : sent}>
                {order.asks_price ? "이미 답을 들었어요" : "이미 보냈어요"}
              </Button>
            </>
          )}
        </>
      }
      status={<ToldLine onUndone={read.reload} />}
    >
      <Heading title={asking ? "이 글을 보내\n가격을 물어보세요" : "이 글을 보내\n주문하세요"} sub={`${name}에게 문자나 카카오톡으로 보내면 돼요`} />
      <LetterBox text={order.message} letter={order.letter} failed={blocked} onDrop={(line) => guard.run(() => drop(line))} />
      {/* 합계는 글에 넣지 않고 여기서만 보여 준다 */}
      <div className={s.sum}>
        <span>합계(앱에서만 보여요)</span>
        <strong>{totalText(order.total)}</strong>
      </div>
      {/* 주문 글 바로 아래에서 발주서를 연다 */}
      {!asking && <Row title="발주서 PDF" action="PDF 만들기" onClick={() => router.push(`/orders/${id}/print`)} />}
      {/* 다른 주문으로 이미 오는 중인 상품. 두 번 주문하지 않게 알린다 */}
      {order.already_incoming.length > 0 && (
        <>
          <Section>이미 오는 중이에요</Section>
          {order.already_incoming.map((x) => (
            <Row key={x.product_id} title={fullName(order.lines.find((l) => l.product_id === x.product_id)!)} right={count(x.qty)} />
          ))}
        </>
      )}
      <div>
        <button type="button" className={s.cancel} onClick={() => guard.run(cancel)}>
          이 주문 안 할래요
        </button>
      </div>
      {when && <WhenSheet title="언제 보냈어요?" label="보낸 날" from={order.approved_on!} today={today} confirm={(day) => `${monthDay(day)}에 보냈어요`} onPick={(day) => report(day!)} onClose={() => setWhen(false)} />}{/* 발주서를 보낸 날짜를 확인한다 */}
    </Screen>
  );
}
