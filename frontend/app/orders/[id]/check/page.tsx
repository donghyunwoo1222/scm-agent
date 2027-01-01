"use client"; // 고치는 값을 기억해야 해서 브라우저에서 돈다

import { useParams, useRouter } from "next/navigation"; // 화면 옮기기와 주소의 값
import { useEffect, useState } from "react"; // 화면이 기억하는 값
import { Button } from "../../../../components/Button"; // 버튼
import { DateField } from "../../../../components/DateField"; // 날짜 고르기
import { LearnCard } from "../../../../components/LearnCard"; // 답한 값이 맞는지 묻는 카드
import { Notice } from "../../../../components/Notice"; // 알림 줄
import { NowLine, NumberPad } from "../../../../components/NumberPad"; // 숫자판
import { EntryRow, Row } from "../../../../components/Row"; // 한 줄
import { Heading, Loading, Screen, Section } from "../../../../components/Screen"; // 화면 틀
import { errorText, get, isCode, send } from "../../../../lib/api.ts"; // 서버에 보내기
import { one, count, fullName, monthDay, won } from "../../../../lib/format.ts"; // 문장
import { addDays, nextPlace } from "../../../../lib/order.ts"; // 제안 화면의 규칙
import type { Day, Me, Order, OrderLine, Today } from "../../../../lib/types.ts"; // 서버가 주는 값의 모양
import { useGet } from "../../../../lib/useGet.ts"; // 서버에서 읽기
import s from "../../../order/order.module.css"; // 주문 화면들의 모양
import { keepTold } from "../../../order/Told"; // 다음 화면에 넘길 말

// 보낸 뒤 확인. 도착일과 합계를 채워 두고 한 번만 묻는다
export default function CheckPage() {
  const id = Number(useParams().id); // 주문 번호
  const router = useRouter(); // 화면 옮기기
  const me = useGet<Me>("/api/me"); // 오늘 날짜
  const read = useGet<Order>(`/api/orders/${id}`); // 저장된 주문
  const [newer, setNewer] = useState<Order | null>(null); // 다른 기기에서 바꾼 뒤의 주문
  const [date, setDate] = useState<Day | null>(null); // 고친 도착일
  const [price, setPrice] = useState<Record<number, number>>({}); // 고친 단가 (줄 번호 → 원)
  const [edit, setEdit] = useState<{ line: OrderLine; text: string } | null>(null); // 숫자판으로 적는 중인 것
  const [failed, setFailed] = useState(""); // 저장하지 못한 이유
  const order = newer ?? read.data;
  const lost = !!order && order.status !== "ordered"; // 확인할 주문이 아니다

  useEffect(() => {
    if (lost) router.replace(order!.status === "approved" ? `/orders/${id}/letter` : `/orders/${id}`); // 아직 안 보냈거나 이미 받았다
  }, [lost, order, router, id]);
  if (!me.data || !order || lost) {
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

  const today = me.data.today;
  const lines = order.lines.filter((l) => l.status === "ordered"); // 오는 중인 상품
  const due = date ?? lines[0].due_on; // 고친 날, 없으면 채워 둔 날
  const past = !!due && due < today; // 며칠 전에 보냈다고 적어서 예정일이 이미 지났는지
  const priceOf = (l: OrderLine) => price[l.id] ?? l.unit_price; // 고친 단가, 없으면 알던 단가
  const known = lines.every((l) => priceOf(l) !== null); // 가격을 모두 아는지
  const sum = lines.reduce((total, l) => total + (priceOf(l) ?? 0) * l.qty, 0); // 상품 값의 합계

  // 방금 한 주문을 알리고 화면을 옮긴다. '뒤로'를 눌러도 이 화면으로 돌아오지 않는다
  function leave(next: string) {
    const name = order!.supplier?.name ?? "거래처"; // 거래처 이름
    keepTold({ text: due && !past ? `${name} 주문, ${monthDay(due)}쯤 와요` : `${name} 주문을 적었어요`, path: `/api/orders/${id}/undo-ordered`, back: `/orders/${id}/letter` });
    router.replace(next);
  }

  // 확인한 것을 저장하고 next로 간다. 없으면 다음 거래처나 오늘 화면이다
  async function save(state: "confirmed" | "estimated", next?: string) {
    setFailed("");
    try {
      const seen = lines.map((l) => ({ id: l.id, version: l.version, unit_price: price[l.id] })); // 고친 가격만 들어간다
      await send("POST", `/api/orders/${id}/confirm`, { due_on: date, due_state: state, lines: seen }); // 날짜를 안 고쳤으면 비워서 채워 둔 날을 그대로 쓴다
    } catch (e) {
      setFailed(errorText(e));
      if (isCode(e, "CHANGED_ELSEWHERE")) setNewer(e.details as Order); // 지금 모습으로 바꿔 보여 준다
      return;
    }
    leave(next ?? (await get<Today>("/api/today").then(nextPlace, () => "/"))); // 저장은 끝났으니 못 읽어도 오늘 화면으로 간다
  }

  // 숫자판으로 적은 가격을 넣는다
  function savePrice() {
    setPrice({ ...price, [edit!.line.id]: Number(edit!.text) });
    setEdit(null);
  }

  return (
    <Screen
      compact
      title="보낸 뒤 확인"
      onBack={() => (edit ? setEdit(null) : leave("/"))} // 확인하지 않아도 보낸 것은 그대로다
      foot={
        edit ? (
          <>
            {/* 가격을 고치는 동안 */}
            <NowLine name={`${fullName(edit.line)} 한 개`} text={edit.text ? won(Number(edit.text)) : "얼마"} />
            <NumberPad key={edit.line.id} value={edit.text} maxLength={7} onChange={(text) => setEdit({ ...edit, text })} />
            <Button disabled={!Number(edit.text)} onClick={savePrice}>
              확인
            </Button>
          </>
        ) : (
          <>
            {failed && <Notice tone="hot" text={failed} />}
            {past ? (
              // 예정일이 지났으면 이미 왔는지부터 정한다. 거래처가 답한 날이 아니라 계산한 날로 남긴다
              <Button onClick={() => save("estimated", `/orders/${id}/receive`)}>도착 적기</Button>
            ) : (
              <Button disabled={!due} onClick={() => save("confirmed")}>
                {!due ? "도착하는 날을 골라 주세요" : known ? "둘 다 맞아요" : "날짜는 맞아요"}
              </Button>
            )}
            <Button kind="quiet" onClick={() => save("estimated")}>
              {past ? "아직 안 왔어요" : "아직 답을 못 받았어요"}
            </Button>
          </>
        )
      }
    >
      <Heading title={"도착일과 합계만\n확인해 주세요"} sub="거래처 답장과 맞는지 봐 주세요" />
      {/* 채워 둔 날짜와 합계 */}
      <div className={s.sure}>
        <div>
          <Row title={!due ? "언제 오나요?" : past ? `${monthDay(due)}이 예정일이었어요` : `${monthDay(due)}쯤 오나요?`} note={date ? "고친 날짜예요" : "평소 걸리는 날로 계산했어요"} noteTone="body" />
          {/* 서버가 알려 준 오늘부터 앞으로 1년 안에서 도착일을 고른다 */}
          <DateField kind="expected" label="도착하는 날 고치기" action="고치기" today={today} value={due} min={today} max={addDays(today, 365)} onChange={setDate} />{/* 앞으로 올 날을 골라 다시 계산한다 */}
        </div>
        <Row title={known ? `배송비 빼고 ${won(sum)} 맞나요?` : "합계는 아직 몰라요"} note={known ? "다르면 아래에서 상품 가격을 고쳐요" : "가격을 적으면 다음부터 채워 둬요"} noteTone="body" />
      </div>
      <LearnCard target={{ order_id: id }} />
      <Section>상품 가격</Section>
      {lines.map((l) => {
        const each = priceOf(l); // 한 개 값
        return (
          // 누르면 숫자판으로 가격을 고친다
          <EntryRow
            key={l.id}
            id={`l${l.id}`}
            selected={edit?.line.id === l.id}
            title={fullName(l)}
            note={each === null ? count(l.qty, l.stock_unit) : `${count(l.qty, l.stock_unit)}, ${one(l.stock_unit)} ${won(each)}`}
            right={each === null ? "가격 모름" : won(each * l.qty)}
            rightTone={each === null ? "sub" : "ink"}
            label={`${fullName(l)} 가격 고치기, ${won(each)}`}
            onClick={() => setEdit({ line: l, text: String(each ?? "") })}
          />
        );
      })}
    </Screen>
  );
}
