"use client"; // 열린 창을 기억해야 해서 브라우저에서 돈다

import { useState } from "react"; // 화면이 기억하는 값
import { Row } from "../../components/Row"; // 한 줄
import { Heading } from "../../components/Screen"; // 화면 제목
import { Search } from "../../components/Search"; // 상품 찾기
import { Segment } from "../../components/Segment"; // 여럿 가운데 하나
import { Sheet } from "../../components/Sheet"; // 아래에서 올라오는 창
import c from "../../components/stock.module.css"; // 재고 화면들의 모양
import s from "../order/order.module.css"; // 주문 화면들의 모양
import { count, fullName, SHOP } from "../../lib/format.ts"; // 문장
import { answerRenamed, chosen, FIELDS, gapKey, isLinked, itemName, link, linkOf, periodText, pickColumn, renamedOf, toLink, type Meaning, type Work } from "../../lib/sales.ts"; // 판매 파일의 규칙
import { nameOf } from "../../lib/stock.ts"; // 이름과 옵션
import type { Product, SalesColumns, SalesItem } from "../../lib/types.ts"; // 서버가 주는 값의 모양

type Props = { work: Work; onChange: (work: Work) => void }; // 지금까지의 답과, 답을 바꾸는 일

// 칸 확인. wrong은 서버가 틀린 것 같다고 한 칸이다
export function Columns({ work, wrong, onChange }: Props & { wrong?: keyof SalesColumns }) {
  const [open, setOpen] = useState<(typeof FIELDS)[number] | null>(null); // 고르는 중인 칸
  const buyer = work.names.filter((n) => n.private); // 구매자 칸
  const now = open ? chosen(work.columns, open.key) : []; // 그 칸에 지금 고른 이름

  // 칸을 바꾸면 상태 글자도 달라질 수 있어 답한 것을 비운다
  function pick(name: string) {
    onChange({ ...work, columns: pickColumn(work.columns, open!.key, name), asked: [], statuses: {} });
    setOpen(null);
  }

  return (
    <>
      <Heading title="칸이 맞나요?" sub={`${SHOP[work.shop]} 파일을 이렇게 읽을게요`} />
      {FIELDS.map((f) => {
        const names = chosen(work.columns, f.key); // 고른 이름
        const none = !names.length; // 못 찾았는지
        const note = wrong === f.key ? "맞는지 봐 주세요" : none && f.key === "status" ? "없으면 취소한 주문을 뺄 수 없어요" : undefined;
        return <Row key={f.key} title={f.label} note={note} noteTone="hot" right={none ? (f.must ? "골라 주세요" : "없어요") : names.join(", ")} rightTone={!none ? "ink" : f.must ? "hot" : "sub"} onClick={() => setOpen(f)} />;
      })}
      {/* 이름만 알려 주고 값은 읽지 않는다 */}
      {buyer.length > 0 && <Row title={`구매자 칸 ${count(buyer.length)}`} note={buyer.slice(0, 3).map((n) => n.name).join(", ")} right="안 읽어요" rightTone="sub" />}
      <Sheet open={!!open} over={open?.label} title="어느 칸이에요?" sub={open?.key === "status" ? "여러 칸이면 하나씩 골라 주세요" : undefined} onClose={() => setOpen(null)}>
        {/* 고른 칸을 맨 위에 두어 바로 빼거나 확인한다 */}
        {work.names
          .filter((n) => !n.private)
          .sort((a, b) => Number(now.includes(b.name)) - Number(now.includes(a.name)))
          .map((n) => (
            <Row key={n.name} title={n.name} action={now.includes(n.name) ? (open!.must ? "고른 칸" : "빼기") : undefined} onClick={() => pick(n.name)} />
          ))}
      </Sheet>
    </>
  );
}

const MEANINGS: { value: Meaning; label: string }[] = [
  { value: "sold", label: "팔렸어요" },
  { value: "cancelled", label: "취소됐어요" },
]; // 처음 보는 상태의 답

// 모르는 상태 묻기. 미리 골라 두지 않는다
export function Statuses({ work, onChange }: Props) {
  return (
    <>
      <Heading title={"처음 보는 상태예요\n팔린 주문인가요?"} />
      {work.asked.map((a) => (
        <div key={a.text}>
          <Row title={a.text} right={`${a.count.toLocaleString("ko-KR")}건`} />
          <Segment label={a.text} options={MEANINGS} value={work.statuses[a.text] ?? null} onChange={(v) => onChange({ ...work, statuses: { ...work.statuses, [a.text]: v } })} />
        </div>
      ))}
      <p className={c.empty}>모르겠으면 &lsquo;팔렸어요&rsquo;를 골라 주세요</p>
    </>
  );
}

// 이름이 바뀐 것 같은 상품 묻기. 이으면 판매와 재고를 하나로 세므로 미리 골라 두지 않는다
export function RenamedItems({ work, products, onChange }: Props & { products: Product[] }) {
  return (
    <>
      <Heading title="이름이 바뀌었나요?" sub="같은 상품이면 재고와 판매를 이어서 계산해요" />
      {renamedOf(work, products).map((r) => (
        <div key={`${r.name}\n${r.from}`}>
          <Row title={r.name} note={`전에는 ${r.from}${r.items.length > 1 ? `, 옵션 ${count(r.items.length)}` : ""}`} right="새 이름" rightTone="sub" />
          <Segment
            label={`${r.name}, 전에는 ${r.from}`}
            options={[
              { value: "same", label: "같은 상품이에요" },
              { value: "new", label: "새 상품이에요" },
            ]}
            value={r.same === null ? null : r.same ? "same" : "new"}
            onChange={(v) => onChange(answerRenamed(work, r, v === "same"))}
          />
        </div>
      ))}
    </>
  );
}

// 처음 보는 상품을 이미 적은 상품과 잇기. 안 고르면 새 상품이 된다
export function Links({ work, products, onChange }: Props & { products: Product[] }) {
  const [open, setOpen] = useState<SalesItem | null>(null); // 고르는 중인 상품
  const [find, setFind] = useState(""); // 찾는 이름
  const items = work.read!.items; // 처음 보는 상품
  const same = items.filter((i) => i.product_id !== null).length; // 이름이 같아 저절로 이은 수
  const label = (id: number) => nameOf(products.find((p) => p.id === id)!); // 우리 상품의 이름

  // 우리 상품이 이미 이어졌는지. 이어졌어도 이름만 바뀐 것일 수 있어 고를 수는 있다
  function used(p: Product): string | undefined {
    if (isLinked(p, work.shop)) return `${SHOP[work.shop]}에 이미 이었어요`;
    const other = items.find((i) => i !== open && linkOf(work, i) === p.id); // 이 파일의 다른 상품
    return other && `${itemName(other)}에 골랐어요`;
  }

  // 고른 상품에 잇는다. null이면 새 상품이다
  function pick(id: number | null) {
    onChange(link(work, open!, id));
    setOpen(null);
    setFind("");
  }

  return (
    <>
      <Heading title="처음 보는 상품이에요" sub="이미 적은 상품이면 골라 주세요" />
      {toLink(work, products).map((i) => {
        const id = linkOf(work, i); // 고른 상품
        return <Row key={i.key} title={itemName(i)} note={`${count(i.qty)} 팔렸어요`} right={id === null ? "새 상품" : label(id)} rightTone={id === null ? "sub" : "ac"} onClick={() => setOpen(i)} />;
      })}
      {same > 0 && <p className={c.empty}>이름이 같은 {count(same)}는 이미 적은 상품에 이었어요</p>}
      <Sheet open={!!open} over={open ? itemName(open) : undefined} title="어느 상품이에요?" onClose={() => setOpen(null)}>
        <Search value={find} onChange={setFind} />
        {!find.trim() && <Row title="새 상품이에요" onClick={() => pick(null)} />}
        {/* 아직 안 이은 상품을 먼저 보여 준다 */}
        {products
          .filter((p) => p.status === "active" && nameOf(p).includes(find.trim()))
          .sort((a, b) => Number(!!used(a)) - Number(!!used(b)))
          .map((p) => (
            <Row key={p.id} title={nameOf(p)} note={used(p)} onClick={() => pick(p.id)} />
          ))}
      </Sheet>
    </>
  );
}

// "새 주문 90건"에서 숫자만 파랑으로 보여 준다
export const bright = (text: string) => text.split(/([\d,]+[건개])/).map((part, i) => (i % 2 ? <em key={i}>{part}</em> : part));

// 파일에서 많이 팔린 상품. 맞는 파일인지 넣기 전에 알아보게 한다
export function Goods({ read }: { read: NonNullable<Work["read"]> }) {
  const more = read.goods_count - read.goods.length; // 안 보여 준 상품의 수
  if (!read.goods.length) return null;
  return (
    <>
      <h2 className={s.h2}>이 파일에서 팔린 상품</h2>
      {read.goods.map((g) => (
        <Row key={`${g.name}\n${g.option_name}`} title={fullName(g)} right={count(g.qty)} />
      ))}
      {more > 0 && <p className={c.empty}>이 밖에 {count(more)}가 더 있어요</p>}
    </>
  );
}

// 비는 날 묻기. 파일에 빠진 날을 0개 팔린 날로 세지 않게 한다
export function Gaps({ work, onChange }: Props) {
  return (
    <>
      <Heading title={"주문이 없는 날이 있어요\n정말 안 팔렸나요?"} />
      {work.read!.gaps.map((g) => {
        const lost = work.gaps[gapKey(g)]; // 파일에 빠졌다고 했는지
        return (
          <div key={gapKey(g)}>
            <Row title={periodText(g)} />
            <Segment
              label={periodText(g)}
              options={[
                { value: "none", label: "안 팔렸어요" },
                { value: "lost", label: "파일에 빠졌어요" },
              ]}
              value={lost === undefined ? null : lost ? "lost" : "none"}
              onChange={(v) => onChange({ ...work, gaps: { ...work.gaps, [gapKey(g)]: v === "lost" } })}
            />
          </div>
        );
      })}
    </>
  );
}
