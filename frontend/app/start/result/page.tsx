"use client"; // 바꾸는 값을 기억해야 해서 브라우저에서 돈다

import { useRouter } from "next/navigation"; // 화면을 옮기는 도구
import { useState } from "react"; // 화면이 기억하는 값
import { Button } from "../../../components/Button"; // 버튼
import { Notice } from "../../../components/Notice"; // 알림 줄
import { Row } from "../../../components/Row"; // 목록의 한 줄
import { Band, Heading, Loading, Screen, Section } from "../../../components/Screen"; // 화면 틀
import { Segment } from "../../../components/Segment"; // 여럿 가운데 하나
import { WhySheet } from "../../../components/WhySheet"; // 계산 보기
import { Icon } from "../../../components/Icon"; // 화살표
import { errorText, get, send } from "../../../lib/api.ts"; // 서버와 주고받기
import { arrive, count, emptyText, fullName, leftText, monthDay, soonText, SPAN_TEXT, won } from "../../../lib/format.ts"; // 문장
import { setCount } from "../../../lib/setUnits.ts"; // 주문 수량의 단위
import type { Item, Me, Product, Today } from "../../../lib/types.ts"; // 서버가 주는 값의 모양
import { useGet } from "../../../lib/useGet.ts"; // 서버에서 읽기
import s from "./page.module.css"; // 이 화면의 모양

const SPANS = [7, 14, 30].map((value) => ({ value, label: SPAN_TEXT[value] })); // 일주일 / 2주 / 한 달

// 첫 제안. 계산은 모두 서버가 하고 여기서는 보여 주기만 한다
export default function StartResultPage() {
  const me = useGet<Me>("/api/me"); // 직접 알려 주신 값
  const today = useGet<Today>("/api/today"); // 오늘 계산한 제안
  const list = useGet<{ products: Product[] }>("/api/products"); // 세었는지 볼 상품 목록
  // 셋 다 다시 읽는다
  const reload = () => {
    me.reload();
    today.reload();
    list.reload();
  };
  if (!me.data || !today.data || !list.data) return <Loading error={me.error ?? today.error ?? list.error} onRetry={reload} />;
  // 켜 둔 채 날이 바뀌면 key가 달라져 새 제안으로 다시 그린다
  return <Result key={today.data.today} me={me.data} opened={today.data} products={list.data.products.filter((p) => p.status === "active")} />;
}

// 읽은 값을 보여 준다. opened는 화면을 열 때의 제안, products는 파는 상품이다
function Result({ me, opened, products }: { me: Me; opened: Today; products: Product[] }) {
  const router = useRouter();
  const [today, setToday] = useState(opened); // 며칠치를 바꾸면 새 제안으로 바뀐다
  const [why, setWhy] = useState<Item | null>(null); // 계산을 보는 상품
  const [span, setSpan] = useState<number>(); // 방금 고른 며칠치. 저장이 끝나면 서버 값을 쓴다
  const [notice, setNotice] = useState(""); // 버튼 위에 보일 말

  const counted = products.filter((p) => p.stock).length; // 센 상품 수
  const blank = today.count.total - today.count.counted; // 아직 안 센 상품 수. 요즘 안 팔린 상품은 넣지 않는다
  const typed = products.some((p) => p.sales_qty !== null && !p.option_name); // 직접 적은 상품이 있는지. 파일로 넣었으면 없다
  const goCount = () => router.push("/count?first=1"); // 안 센 상품을 이어서 센다
  const items = today.groups.flatMap((g) => g.items); // 급한 순서의 주문할 상품
  const [first, ...rest] = items; // 가장 급한 하나를 크게 보여 준다
  const soonest = today.upcoming[0]; // 가장 먼저 주문할 때가 되는 상품
  const place = me.workspace; // 사업장 기본값

  // 한 번에 사는 양을 바꾼다. 저장한 뒤 서버가 다시 계산한 수량을 읽는다
  async function pickSpan(value: number) {
    if (span) return; // 앞에서 고른 것을 저장하는 중이다
    setSpan(value); // 누른 것이 바로 보이게 한다
    setNotice("");
    try {
      await send("PATCH", "/api/workspace", { span_days: value });
      setToday(await get<Today>("/api/today")); // 서버가 다시 계산한 수량
    } catch (e) {
      setNotice(errorText(e)); // 못 바꿨으면 전에 고른 것으로 돌아간다
    }
    setSpan(undefined);
  }

  // 화면 위쪽: 주문할 것이 있을 때, 없을 때, 센 상품이 없을 때
  function top() {
    if (!counted) return <Heading title={"이제 재고를\n모두 적어 주세요"} sub="재고를 알아야 떨어지기 전에 알려 드릴 수 있어요" />;
    if (!first) {
      return (
        <>
          <Heading title={soonest ? <>{`${fullName(soonest)}\n`}<em>{soonText(soonest.days)}</em> 주문할 때예요</> : "세어 본 상품은\n모두 넉넉해요"} sub="그때가 되면 먼저 알려 드릴게요" />
          {/* 다음에 주문할 상품 3개 */}
          <div className={s.gap}>
            {today.upcoming.map((p) => (
              <Row key={p.product_id} title={fullName(p)} note={`지금 ${count(p.stock_expected)}`} right={soonText(p.days)} />
            ))}
          </div>
        </>
      );
    }
    return (
      <>
        <Heading title={`오늘 주문할 상품이\n${count(items.length)} 있어요`} />
        {/* 가장 급한 상품 하나를 크게 */}
        <section className={s.hero} aria-label={fullName(first)}>
          <div className={s.line}>
            <strong>{fullName(first)}</strong>
            <button type="button" className={s.why} aria-label={`${fullName(first)} 계산 보기`} onClick={() => setWhy(first)}>
              계산 보기
              <Icon name="next" size={18} />
            </button>
          </div>
          {/* 수량과 금액. 가격은 첫 주문 때 묻는다 */}
          <div className={s.line} aria-live="polite">
            <span className={s.qty}>{setCount(first.order_qty, first.stock_unit)}</span>
            <span className={s.price}>{won(first.amount)}</span>
          </div>
          <p className={s.left}>
            <strong className={first.urgent ? s.hot : undefined}>{leftText(first.days_left, first.stock_expected)}</strong>
            {/* 지금 주문해도 늦으면 비는 날을, 아니면 오는 날을 알린다 */}. {first.empty_days ? `오늘 주문해도 ${emptyText(first.empty_days)} 팔 물건이 없어요` : arrive(first.arrival_on, today.today)}
          </p>
          <Section>한 번에 얼마나 사세요?</Section>
          <Segment label="한 번에 사는 양" options={SPANS} value={span ?? first.span_days} onChange={pickSpan} />
        </section>
        {rest.length > 0 && <Band />}
        {/* 나머지 상품. 누르면 계산을 본다 */}
        {rest.map((p) => (
          <Row key={p.product_id} title={fullName(p)} note={leftText(p.days_left, p.stock_expected)} noteTone={p.urgent ? "hot" : "sub"} right={setCount(p.order_qty, p.stock_unit)} onClick={() => setWhy(p)} />
        ))}
      </>
    );
  }

  const foot = (
    <>
      {notice && <Notice tone="hot" text={notice} />}
      {/* 센 상품이 없으면 세러, 주문할 것이 있으면 주문하러, 없으면 오늘 화면으로 */}
      {!counted ? (
        <>
          <Button onClick={goCount}>지금 셀게요</Button>
          <Button kind="quiet" onClick={() => router.push("/")}>
            나중에 셀게요
          </Button>
        </>
      ) : first ? <Button onClick={() => router.push("/order/new")}>주문하러 가기</Button> : <Button onClick={() => router.push("/")}>오늘 화면으로</Button>}
    </>
  );

  return (
    <Screen onBack={() => (history.length > 1 ? router.back() : router.replace("/start/lead"))} foot={foot}>
      {top()}
      {/* 아직 안 센 상품. "넉넉해요"라고 하지 않는다 */}
      {blank > 0 && (
        <>
          {counted > 0 && <Band />}
          <Row title={`아직 안 센 상품 ${count(blank)}`} note={counted ? "재고를 몰라서 계산하지 못했어요" : "비슷한 이름끼리 묶어서 보여 드려요"} action={counted ? "이어서 세기" : undefined} onClick={counted ? goCount : undefined} />
          {!counted && <Row title="재고를 적어 둔 파일이 있어요" note="엑셀로 한 번에 넣어요" onClick={() => router.push("/count/file?first=1")} />}
          {!counted && <Row title="한 번에 다 못 세도 괜찮아요" note="센 것은 남아요. 나머지는 오늘 화면에서 이어서 세요" />}
        </>
      )}
      <Band />
      {/* 가정값의 출처를 나눠 보여 준다 */}
      <Section>직접 알려 주신 값</Section>
      <Row title={`${place.lead_days}일 만에 와요`} note={place.delivers_weekend ? "주말에도 와요" : "도착까지 걸리는 날"} action="고치기" onClick={() => router.push("/start/lead")} />
      {counted > 0 && <Row title={`재고를 적은 상품 ${count(counted)}`} note={typed ? "파는 양과 재고" : "상품을 누르면 재고를 고칠 수 있어요"} action="고치기" onClick={() => router.push(typed ? "/start/products" : "/products")} />}
      {/* 묻지 않고 채운 값 */}
      {place.delivers_weekend === null && (
        <>
          <Section>앱이 채워 둔 값</Section>
          <Row title="주말에는 안 와요" note="아니면 눌러서 바꿔 주세요" action="바꾸기" onClick={() => router.push("/start/lead")} />
        </>
      )}
      {/* 센 상품이 하나도 없으면 기준일도 없다 */}
      {today.data_as_of && <p className={s.basis}>{monthDay(today.data_as_of)} 기준 예상이에요</p>}
      <WhySheet item={why} onClose={() => setWhy(null)} onFixStock={() => why && router.push(`/products/${why.product_id}?fix=stock`)} />
    </Screen>
  );
}
