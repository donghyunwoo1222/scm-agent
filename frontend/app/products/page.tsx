"use client"; // 찾는 글자를 기억해야 해서 브라우저에서 돈다

import { useRouter } from "next/navigation"; // 화면 옮기기
import c from "../../components/stock.module.css"; // 상품 화면의 목록 간격
import { useState } from "react"; // 화면이 기억하는 값
import { Notice } from "../../components/Notice"; // 알림 줄
import { Row } from "../../components/Row"; // 한 줄
import { Band, Heading, Loading, Screen } from "../../components/Screen"; // 화면 틀
import { Search } from "../../components/Search"; // 상품 찾기
import { TabBar } from "../../components/TabBar"; // 아래 메뉴
import { errorText, send } from "../../lib/api.ts"; // 서버에 보내기
import { count, leftText, soldText } from "../../lib/format.ts"; // 문장
import { guard } from "../../lib/guard.ts"; // 두 번 누름 막기
import { lastText } from "../../lib/sales.ts"; // 판매 파일이 언제까지인지
import { byLeft, nameOf, uncounted } from "../../lib/stock.ts"; // 재고의 규칙
import { asksOf } from "../../lib/todo.ts"; // 파일을 넣은 뒤 확인할 것
import type { Product, Sales, Todo } from "../../lib/types.ts"; // 서버가 주는 값의 모양
import { useGet } from "../../lib/useGet.ts"; // 서버에서 읽기
import { ToldLine } from "../order/Told"; // 방금 한 일

// 상품 목록. 먼저 떨어지는 순서로 지금 예상 재고를 보여 준다
export default function ProductsPage() {
  const router = useRouter(); // 화면 옮기기
  const { data, error, reload } = useGet<{ products: Product[] }>("/api/products");
  const { data: sales } = useGet<Sales>("/api/sales"); // 넣은 판매 파일. 못 읽어도 상품은 보여 준다
  const { data: todo } = useGet<Todo>("/api/sales/todo"); // 파일을 넣은 뒤 확인할 것
  const [find, setFind] = useState(""); // 찾는 이름
  const [failed, setFailed] = useState(""); // 다시 팔기를 못 한 이유
  if (!data) return <Loading error={error} onRetry={reload} />;

  const wanted = data.products.filter((p) => nameOf(p).includes(find.trim())); // 찾는 상품만
  const left = uncounted(wanted); // 아직 안 센 상품
  const stocked = byLeft(wanted.filter((p) => p.status === "active" && p.stock)); // 재고를 아는 상품
  const stopped = wanted.filter((p) => p.status === "stopped"); // 안 파는 상품
  const open = (p: Product) => router.push(`/products/${p.id}`); // 상품 화면으로

  // 다시 판다. 제안과 알림도 다시 켜진다
  async function restart(p: Product) {
    setFailed("");
    try {
      await send("POST", `/api/products/${p.id}/restart`);
      reload();
    } catch (e) {
      setFailed(errorText(e));
    }
  }

  return (
    // 새로 팔 상품은 오른쪽 위에서 더한다
    <Screen foot={<TabBar />} status={<ToldLine onUndone={reload} />}>
      <Heading title="상품" right={{ label: "상품 더하기", onClick: () => router.push("/start/products?more=1") }} />
      <Search products value={find} onChange={setFind} />
      <Row className={c.productShortcut} at="/sales" title="판매 파일 올리기" note={sales && lastText(sales.places)} onClick={() => router.push("/sales")} />
      <Row className={c.productShortcut} at="/count/file" title="재고 파일 올리기" note="엑셀에 적어 둔 재고를 한 번에 넣어요" onClick={() => router.push("/count/file")} />
      {!!todo && asksOf(todo).length > 0 && <Row className={c.productShortcut} at="/sales/todo" title={`확인할 것 ${asksOf(todo).length}가지`} note="답하면 재고가 더 잘 맞아요" onClick={() => router.push("/sales/todo")} />}
      <h2 className={c.productSummary}>{find.trim() ? `찾은 상품 ${wanted.length}개` : "먼저 떨어지는 순서, 지금 예상 재고"}</h2>
      {failed && <Notice tone="hot" text={failed} />}
      {stocked.map((p) => (
        <Row key={p.id} at={`/products/${p.id}`} title={nameOf(p)} note={p.incoming_qty ? `${count(p.incoming_qty, p.set_rule?.unit)}가 오고 있어요` : soldText(p.daily_text)} right={count(p.stock!.expected, p.set_rule?.unit)} rightNote={leftText(p.days_left, p.stock!.expected)} rightNoteTone={p.urgent ? "hot" : "sub"} arrow={false} onClick={() => open(p)} />
      ))}
      {/* 찾을 때는 안 센 상품도 하나씩, 아니면 한 줄로 모아 보여 준다 */}
      {find.trim()
        ? left.map((p) => <Row key={p.id} at={`/products/${p.id}`} title={nameOf(p)} note={p.set_rule?.pending ? "재고를 세는 단위를 골라 주세요" : soldText(p.daily_text)} right={p.set_rule?.pending ? "자료 없음" : "아직 안 셌어요"} rightTone="sub" arrow={false} onClick={() => open(p)} />)
        : left.length > 0 && <Row className={c.productShortcut} at="/count" title={`아직 안 센 상품 ${left.length}개`} note="재고를 몰라서 계산하지 못했어요" action="세기" onClick={() => router.push("/count")} />}
      {/* 그만 팔기로 한 상품 */}
      {stopped.length > 0 && (
        <>
          <Band />
          <h2 className={c.stopped}>안 파는 상품</h2>
          {stopped.map((p) => (
            <Row key={p.id} title={nameOf(p)} className={c.productShortcut} note="제안과 알림을 멈췄어요" action="다시 팔기" label={`${nameOf(p)} 다시 팔기`} onClick={() => guard.run(() => restart(p))} />
          ))}
        </>
      )}
    </Screen>
  );
}
