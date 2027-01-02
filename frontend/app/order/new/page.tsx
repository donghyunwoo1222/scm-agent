"use client"; // 적는 값을 기억해야 해서 브라우저에서 돈다

import { useRouter } from "next/navigation"; // 화면 옮기기
import { use, useEffect, useRef, useState } from "react"; // 화면이 기억하는 값
import { Button } from "../../../components/Button"; // 버튼
import { daysBody, DaysSheet, useArrival, type Days } from "../../../components/DaysSheet"; // 며칠 만에 오는지
import { Notice } from "../../../components/Notice"; // 알림 줄
import { CheckRow, Row } from "../../../components/Row"; // 한 줄
import { Band, Heading, Loading, Screen, Section } from "../../../components/Screen"; // 화면 틀
import { errorText, get, isCode, send } from "../../../lib/api.ts"; // 서버에 보내기
import { arrive, count, emptyText, fullName } from "../../../lib/format.ts"; // 문장
import { EMPTY } from "../../../lib/order.ts"; // 제안 화면의 규칙
import type { Item, Me, Plans, Supplier, Today } from "../../../lib/types.ts"; // 서버가 주는 값의 모양
import { useGet } from "../../../lib/useGet.ts"; // 서버에서 읽기
import s from "../order.module.css"; // 주문 화면들의 모양
import { keepTold, ToldLine } from "../Told"; // 방금 한 일
import { goOn } from "../useOrder.ts"; // 보낼 글 만들기

const isDue = (i: Item) => (i.basis === "due" || i.basis === "weekend_ahead") && i.order_qty > 0; // 지금 주문할 상품인지

// 거래처를 모르는 상품의 거래처를 정한다. 걸리는 날을 고치면 수량이 바로 바뀐다
export default function NewOrderPage({ searchParams }: { searchParams: Promise<{ first?: string }> }) {
  const first = !!use(searchParams).first; // 첫 설정에서 왔는지
  const router = useRouter(); // 화면 옮기기
  const me = useGet<Me>("/api/me"); // 평소 걸리는 날
  const today = useGet<Today>("/api/today"); // 거래처를 모르는 상품
  const list = useGet<{ suppliers: Supplier[] }>("/api/suppliers"); // 전에 적은 거래처
  const field = useRef<HTMLInputElement>(null); // 거래처 이름 칸
  const [name, setName] = useState(""); // 적은 이름
  const [typing, setTyping] = useState(false); // 이름을 적는 중인지
  const [days, setDays] = useState<Days | null>(null); // 이 거래처만 다르게 고친 날수. null이면 평소와 같다
  const [open, setOpen] = useState(false); // 날수를 고치는 창
  const [off, setOff] = useState<Record<number, boolean>>({}); // 여기서 사지 않는 상품
  const [failed, setFailed] = useState(""); // 저장하지 못한 이유

  const items = today.data?.groups.find((g) => !g.supplier)?.items; // 거래처를 모르는 상품
  const shop = name.trim(); // 앞뒤 빈칸을 뺀 이름
  const known = list.data?.suppliers.find((x) => x.name === shop); // 전에 적은 거래처와 같은 이름인지
  const usual = me.data?.workspace; // 사업장 기본값
  const lead: Days = days ?? { lead_days: usual?.lead_days ?? 0, count_weekends: usual?.count_weekends ?? null, delivers_weekend: usual?.delivers_weekend ?? null }; // 지금 보여 줄 날수
  const arrival = useArrival(lead); // 오늘 주문하면 오는 날
  const terms = known ? `&supplier_id=${known.id}` : days ? `&${new URLSearchParams(Object.entries(daysBody(days)).map(([k, v]) => [k, String(v)]))}` : ""; // 미리 볼 조건
  const plans = useGet<Plans>(items ? `/api/plans?product_ids=${items.map((i) => i.product_id).join(",")}${terms}` : null); // 이 거래처에서 살 때의 수량

  const gone = !!today.data && !items; // 거래처를 정할 상품이 없다
  useEffect(() => {
    if (gone) router.replace("/"); // 이미 다 정했다
  }, [gone, router]);
  if (!me.data || !today.data || !list.data || !items) {
    return (
      <Loading
        error={me.error ?? today.error ?? list.error}
        onRetry={() => {
          me.reload(); // 못 읽은 것이 무엇이든 모두 다시 읽는다
          today.reload();
          list.reload();
        }}
      />
    );
  }

  const planOf = (i: Item) => plans.data?.items.find((p) => p.product_id === i.product_id); // 다시 계산한 제안
  const taken = items.filter((i) => !off[i.product_id]); // 여기서 사는 상품
  const buys = taken.filter((i) => isDue(planOf(i) ?? i)); // 그 가운데 지금 주문할 상품
  const recount = buys.some((i) => (planOf(i) ?? i).recount); // 재고부터 물을 상품이 있는지

  // 거래처를 저장하고 상품을 묶은 뒤 다음 화면으로 간다. 중간에 끊겨도 저장된 데서 이어진다
  async function save(wrote: boolean) {
    setFailed("");
    try {
      const supplier = known ?? (await send<Supplier>("POST", "/api/suppliers", { name: shop, ...(days ? daysBody(days) : {}) })); // 안 고쳤으면 평소 날수를 쓴다
      if (!known) list.reload(); // 다음 일이 실패해도 다시 만들지 않게 한다
      await send("POST", "/api/products/assign", { supplier_id: supplier.id, product_ids: taken.map((i) => i.product_id) });
      const now = await get<Today>("/api/today"); // 새 거래처로 묶인 오늘
      const group = now.groups.find((g) => g.supplier?.id === supplier.id); // 이 거래처의 제안
      if (!group) {
        keepTold({ text: "거래처를 적었어요. 때가 되면 먼저 알려 드릴게요" }); // 지금 주문할 상품은 없다
        return router.replace("/");
      }
      if (wrote) return router.replace(`/order/${supplier.id}/wrote`);
      if (known || first || group.items.some((i) => i.recount)) return router.replace(`/order/${supplier.id}`); // 제안을 먼저 본다. 처음 쓰거나 재고부터 물을 때는 글부터 만들지 않는다
      await goOn({ router, me: me.data!, today: now, supplierId: supplier.id, draft: EMPTY, from: "step" }); // 수량이 달라졌으면 제안 화면이 알린다
    } catch (e) {
      if (isCode(e, "DUPLICATE_SUPPLIER")) list.reload(); // 다른 기기에서 먼저 적었다. 그 거래처의 날수로 다시 보여 준다
      setFailed(errorText(e));
    }
  }

  return (
    <Screen
      title="거래처"
      onBack={() => router.push("/")}
      foot={
        typing ? (
          // 자판이 열려 있는 동안. 상품을 보기 전에 저장되지 않게 이름만 확인한다
          <Button
            disabled={!shop}
            onClick={() => {
              field.current?.blur(); // 자판을 내린다
              setTyping(false);
            }}
          >
            {shop ? "확인" : "거래처 이름을 적어 주세요"}
          </Button>
        ) : (
          <>
            {failed && <Notice tone="hot" text={failed} />}
            <p className={s.hint}>{taken.length > 0 && !buys.length ? "이 거래처에는 지금 주문할 상품이 없어요" : "고른 상품은 다음에도 여기로 묶어 드려요"}</p>
            <Button disabled={!shop || !taken.length || !plans.data} onClick={() => save(false)}>
              {!shop ? "거래처 이름을 적어 주세요" : !taken.length ? "상품을 골라 주세요" : !plans.data ? "계산하고 있어요" : !buys.length ? "다음으로" : first ? "주문 수량 확인하기" : known || recount ? `상품 ${buys.length}개 묶고 제안 보기` : `상품 ${buys.length}개 보낼 글 만들기`}
            </Button>
            {!!shop && buys.length > 0 && (
              <Button kind="quiet" onClick={() => save(true)}>
                이미 주문했어요
              </Button>
            )}
          </>
        )
      }
      status={<ToldLine onUndone={today.reload} />}
    >
      <Heading title={list.data.suppliers.length ? "나머지는\n어디에 주문하세요?" : "어디에 주문하세요?"} />
      <input
        ref={field}
        className={s.bigField}
        aria-label="거래처 이름"
        placeholder="예: 2층 그릇집"
        autoComplete="off"
        maxLength={20}
        enterKeyHint="done"
        value={name}
        onFocus={() => setTyping(true)}
        onChange={(e) => setName(e.target.value)}
        onKeyDown={(e) => {
          if (e.key !== "Enter" || e.nativeEvent.isComposing || !shop) return; // 한글을 조합하는 중의 Enter는 넘긴다
          e.currentTarget.blur(); // 자판의 '완료'도 확인과 같다
          setTyping(false);
        }}
      />
      {/* 전에 적은 거래처는 눌러서 고른다 */}
      {!shop &&
        list.data.suppliers.map((x) => (
          <Row
            key={x.id}
            title={x.name}
            action="고르기"
            onClick={() => {
              setName(x.name);
              setTyping(false);
            }}
          />
        ))}
      {/* 며칠 만에 오는지. 전에 적은 거래처면 그 값을 보여 주기만 한다 */}
      {known ? (
        <Row title={`${known.wait_days}일 뒤에 와요`} note={arrive(known.arrival_on, today.data.today)} />
      ) : (
        <Row title={`${lead.lead_days}일 만에 와요${lead.delivers_weekend ? ", 주말에도 와요" : ""}`} note={arrival.data ? arrive(arrival.data.arrival_on, today.data.today) : " "} action="바꾸기" onClick={() => setOpen(true)} />
      )}
      <Band />
      {/* 처음에는 모두 여기서 사는 것으로 두고, 아닌 것만 뺀다 */}
      <div className={s.listTop}>
        <Section>여기서 사는 상품만 남겨 주세요</Section>
        <button type="button" className={s.plainButton} onClick={() => setOff(taken.length ? Object.fromEntries(items.map((i) => [i.product_id, true])) : {})}>
          {taken.length ? "모두 빼기" : "모두 고르기"}
        </button>
      </div>
      {plans.error !== undefined && <Notice tone="hot" text={errorText(plans.error)} action={{ label: "다시 계산하기", onClick: plans.reload }} />}
      {items.map((item) => {
        const on = !off[item.product_id]; // 여기서 사는지
        const now = planOf(item) ?? item; // 이 거래처에서 살 때의 제안
        const due = isDue(now); // 지금 주문할 때인지
        const same = now.order_qty === item.order_qty; // 수량이 그대로인지
        const note = !on ? "다른 곳에서 사요" : !due ? "아직 주문하지 않아도 돼요" : now.empty_days ? `${emptyText(now.empty_days)} 팔 물건이 없어요` : same ? "수량은 그대로예요" : `${count(item.order_qty)}에서 바뀌었어요`;
        return (
          // 줄을 누르면 넣거나 뺀다
          <CheckRow
            key={item.product_id}
            checked={on}
            title={fullName(item)}
            note={note}
            noteTone={on && due && now.empty_days ? "hot" : on && !same ? "ac" : "sub"}
            right={on && !due ? "" : count(on ? now.order_qty : item.order_qty, item.stock_unit)}
            rightTone={on ? "ink" : "sub"}
            onToggle={() => setOff({ ...off, [item.product_id]: on })}
          />
        );
      })}
      {open && (
        // 걸리는 날을 고치는 창. 확인하면 아래 수량이 바뀐다
        <DaysSheet
          leadDays={lead.lead_days}
          countWeekends={lead.count_weekends}
          deliversWeekend={lead.delivers_weekend}
          onClose={() => setOpen(false)}
          onSave={(next) => {
            setDays(next);
            setOpen(false);
          }}
        />
      )}
    </Screen>
  );
}
