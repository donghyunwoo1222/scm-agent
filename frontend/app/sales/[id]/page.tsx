"use client"; // 되돌리는 일을 다뤄서 브라우저에서 돈다

import c from "../../../components/stock.module.css"; // 파일 요약의 행 간격
import { useParams, useRouter } from "next/navigation"; // 화면 옮기기와 주소의 값
import { useState } from "react"; // 화면이 기억하는 값
import { Button } from "../../../components/Button"; // 버튼
import { Notice } from "../../../components/Notice"; // 알림 줄
import { Row } from "../../../components/Row"; // 한 줄
import { Heading, Loading, Screen, Section } from "../../../components/Screen"; // 화면 틀
import { Sheet } from "../../../components/Sheet"; // 아래에서 올라오는 창
import { errorText, isCode, send } from "../../../lib/api.ts"; // 서버에 보내기
import { count, fullName, leftText, SHOP, soldText } from "../../../lib/format.ts"; // 문장
import { changeRow, finished, isLinked, periodText, SHOPS } from "../../../lib/sales.ts"; // 판매 파일의 규칙
import { byLeft, nameOf } from "../../../lib/stock.ts"; // 재고의 규칙
import { asksOf } from "../../../lib/todo.ts"; // 파일을 넣은 뒤 확인할 것
import type { Me, Product, Sales, SalesChange, Todo } from "../../../lib/types.ts"; // 서버가 주는 값의 모양
import { useGet } from "../../../lib/useGet.ts"; // 서버에서 읽기
import s from "../../order/order.module.css"; // 주문 화면들의 모양

// 넣은 파일 하나. 방금 넣었으면 달라진 상품을 보여 주고, 언제든 파일째 되돌린다
export default function SalesFilePage() {
  const id = Number(useParams().id); // 파일 번호
  const router = useRouter(); // 화면 옮기기
  const { data, error, reload } = useGet<Sales>("/api/sales");
  const goods = useGet<{ products: Product[] }>("/api/products"); // 지금 재고. 늦게 와도 화면은 먼저 보여 준다
  const me = useGet<Me>("/api/me"); // 첫 설정 중인지
  const { data: todo } = useGet<Todo>("/api/sales/todo"); // 파일을 넣은 뒤 확인할 것
  const [undone, setUndone] = useState<SalesChange[] | null>(null); // 되돌린 뒤 달라진 상품
  const [asking, setAsking] = useState(false); // 되돌릴지 묻는 창이 열려 있는지
  const [failed, setFailed] = useState(""); // 되돌리지 못한 이유
  if (!data || !me.data) {
    return (
      <Loading
        error={error ?? me.error}
        onRetry={() => {
          reload(); // 둘 다 다시 읽는다
          me.reload();
        }}
      />
    );
  }
  const first = me.data.workspace.lead_days === null; // 첫 설정 중인지. 다음은 "며칠 만에 와요?"다

  const file = data.files.find((f) => f.id === id); // 이 파일
  const done = finished.get(id); // 방금 넣은 결과. 새로 고쳤거나 목록에서 왔으면 없다
  const gone = !!undone || !!file?.undone; // 되돌렸는지
  const rows = undone ?? (gone ? [] : (done?.changed ?? [])); // 달라진 상품
  const asks = done && !gone && !first && todo ? asksOf(todo).length : 0; // 방금 넣었으면 이어서 물을 것
  const other = !gone && file ? SHOPS.find((x) => x !== file.channel && data.sells_on?.includes(x) && !data.places.some((p) => p.channel === x && p.last_on >= file.to_on)) : undefined; // 자료가 더 오래된 다른 쇼핑몰

  const sold = file && !gone ? byLeft((goods.data?.products ?? []).filter((p) => p.stock && p.status === "active" && isLinked(p, file.channel) && !rows.some((r) => r.product_id === p.id))) : []; // 이 쇼핑몰에서 파는 나머지 상품

  // 파일째 되돌린다
  async function undo() {
    setFailed("");
    try {
      setUndone((await send<{ changed: SalesChange[] }>("POST", `/api/sales/files/${id}/undo`)).changed);
    } catch (e) {
      if (isCode(e, "CANNOT_UNDO")) reload(); // 다른 기기에서 먼저 되돌렸다
      setFailed(errorText(e));
    }
    setAsking(false);
  }

  const title = !file ? "찾을 수 없는 파일이에요" : undone ? "파일을 되돌렸어요" : gone ? "되돌린 파일이에요" : done ? "판매 파일을 넣었어요" : `${SHOP[file.channel]} 판매 파일`;
  const sub = !file ? undefined : gone ? "이 파일로 들어온 판매는 계산에서 뺐어요" : periodText(file);
  return (
    <Screen
      compact
      title="판매 파일"
      onBack={() => (history.length > 1 ? router.back() : router.replace("/sales"))}
      foot={
        <>
          {failed && <Notice tone="hot" text={failed} />}
          {asks > 0 && <Button onClick={() => router.push("/sales/todo")}>확인할 것 {asks}가지</Button>}
          <Button kind={asks ? "quiet" : "main"} onClick={() => router.replace("/")}>
            {asks ? "나중에 할게요" : first && !gone ? "다음" : "오늘 화면으로"}
          </Button>
          {other && (
            <Button kind="quiet" onClick={() => router.replace(`/sales?shop=${other}`)}>
              {SHOP[other]} 파일도 올리기
            </Button>
          )}
          {gone && (
            <Button kind="quiet" onClick={() => router.replace(`/sales?shop=${file!.channel}`)}>
              다시 올리기
            </Button>
          )}
        </>
      }
    >
      <Heading title={title} sub={sub} />
      {/* 재고를 모르면 주문을 제안할 수 없다 */}
      {!gone && !!done?.new_products && <Row className={c.fileCheck} title={`새 상품 ${count(done.new_products)}`} note={first ? "하루에 몇 개 팔리는지 계산했어요" : "재고를 세면 주문할 때를 알려 드려요"} action={first ? undefined : "세기"} onClick={first ? undefined : () => router.push("/count")} />}
      {/* 두 곳을 합친 값을 적은 상품은 한 곳 파일만으로 바뀌지 않는다. 안 들어간 것으로 보이지 않게 이유를 적는다 */}
      {!gone && !!done && !first && rows.length === 0 && <Notice text={other ? `아직 달라진 상품이 없어요. ${SHOP[other]} 파일도 올리면 실제 판매로 계산해요` : "계산이 달라진 상품은 없어요"} />}
      {rows.length > 0 && <Section>달라진 상품, 지금 예상 재고</Section>}
      {rows.map((r) => (
        <Row className={c.compactNotes} key={r.product_id} title={fullName(r)} {...changeRow(r)} />
      ))}
      {sold.length > 0 && <Section>{SHOP[file!.channel]}에서 파는 {rows.length ? "다른 " : ""}상품, 지금 예상 재고</Section>}
      {sold.slice(0, 5).map((p) => (
        <Row className={c.compactNotes} key={p.id} title={nameOf(p)} note={soldText(p.daily_text)} right={count(p.stock!.expected, p.set_rule?.unit)} rightNote={leftText(p.days_left, p.stock!.expected)} rightNoteTone={p.urgent ? "hot" : "sub"} arrow={false} onClick={() => router.push(`/products/${p.id}`)} />
      ))}
      {sold.length > 5 && <Row title={`이 밖에 ${count(sold.length - 5)}가 더 있어요`} onClick={() => router.push("/products")} />}
      {file && !gone && (
        <button type="button" className={s.leave} onClick={() => setAsking(true)}>
          이 파일 되돌리기
        </button>
      )}
      <Sheet open={asking} title="이 파일을 되돌릴까요?" sub={`이 파일로 들어온 ${done?.counts.new ? `${done.counts.new.toLocaleString("ko-KR")}건을` : "주문을"} 뺄게요. 센 재고는 그대로예요`} onClose={() => setAsking(false)}>
        <div className={s.nameRow}>
          <Button onClick={undo}>되돌리기</Button>
          <Button kind="quiet" onClick={() => setAsking(false)}>
            그대로 두기
          </Button>
        </div>
      </Sheet>
    </Screen>
  );
}
