"use client"; // 누르는 일을 다뤄서 브라우저에서 돈다

import Link from "next/link"; // 앱 안에서 화면을 옮기는 링크
import { useRouter } from "next/navigation"; // 화면 옮기기
import { use, useEffect, useRef, useState } from "react"; // 주소의 값 읽기, 화면이 그려진 뒤 할 일
import { Icon } from "../components/Icon"; // 체크 그림
import { Notice } from "../components/Notice"; // 알림 줄
import { Row } from "../components/Row"; // 한 줄
import { Band, Heading, Loading, Screen } from "../components/Screen"; // 화면 틀
import { SpeedCard } from "../components/SpeedCard"; // 판매 속도 질문과 비교
import { TabBar } from "../components/TabBar"; // 아래 메뉴
import { errorText, send, takeBack } from "../lib/api.ts"; // 서버에 보내기, 로그인 전에 보던 주소
import { clearAllDrafts } from "../lib/draft.ts"; // 적던 내용 지우기
import { count, fullName, monthDay, NO_SALES, orderBy, SHOP, soonText } from "../lib/format.ts"; // 문장
import { guard } from "../lib/guard.ts"; // 두 번 누름 막기
import { andMore, asksByOrder, daysBetween, rowTotal, waitingText } from "../lib/order.ts"; // 제안 화면의 규칙
import { askOnce, dropPush, isTimeToAsk, syncPush } from "../lib/push.ts"; // 이 기기의 알림
import { calmText } from "../lib/stock.ts"; // 주문할 것이 없는 날의 말
import { nextStep } from "../lib/start.ts"; // 첫 설정에서 갈 곳
import type { Me, Product, Today, TodayGroup } from "../lib/types.ts"; // 서버가 주는 값의 모양
import { useGet } from "../lib/useGet.ts"; // 서버에서 읽기
import { ToldLine } from "./order/Told"; // 방금 한 일
import s from "./page.module.css"; // 이 화면의 모양

// 오늘 화면. 급한 순서의 거래처, 오는 물건, 주문할 것이 없는 날을 보여 준다
export default function Home({ searchParams }: { searchParams: Promise<{ login?: string }> }) {
  const { login } = use(searchParams); // 카카오 로그인이 안 됐으면 서버가 이유를 붙여 보낸다
  const router = useRouter(); // 화면 옮기기
  const me = useGet<Me>(login ? null : "/api/me"); // 첫 설정을 했는지. 로그인이 안 됐으면 /login으로 간다
  const goods = useGet<{ products: Product[] }>(login ? null : "/api/products"); // 적은 상품이 있는지
  const day = useGet<Today>(login ? null : "/api/today"); // 오늘의 제안
  const [failed, setFailed] = useState(""); // 로그아웃하지 못한 이유
  const step = me.data && goods.data ? nextStep(me.data.workspace.lead_days, goods.data.products) : undefined; // 갈 곳. null이면 첫 설정을 마쳤다

  const away = useRef(false); // 다른 화면으로 옮기는 중인지
  const [looked, setLooked] = useState(false); // 알림을 물을 기기인지 다 봤는지
  const { data: info, reload: reloadMe } = me; // 알림 설정이 든 답
  const mayAsk = !looked && step === null && !!info && !!day.data && isTimeToAsk(info.notify, day.data); // 알림을 물을 때인지

  useEffect(() => {
    if (login) return router.replace(`/login?login=${encodeURIComponent(login)}`); // 이유를 그대로 넘긴다
    if (step === undefined) return; // 아직 읽는 중
    const to = step ?? takeBack(); // 첫 설정이 먼저, 그다음은 로그인 전에 보던 주소
    if (!to) return;
    away.current = true;
    router.replace(to);
  }, [login, step, router]);

  // 물을 때면 알림 화면으로 한 번 옮긴다. 그 전에 이 화면을 그리면 '되돌리기'가 여기서 사라지므로 기다린다
  useEffect(() => {
    if (!mayAsk || away.current) return;
    askOnce(info.account_key).then((yes) => (yes ? router.replace("/notify") : setLooked(true)));
  }, [mayAsk, info, router]);

  // 이 기기의 구독을 지금 로그인에 맞춘다. 실패하면 다음에 열 때 다시 한다
  useEffect(() => {
    if (info) syncPush(info).then((sent) => sent && reloadMe(), () => {});
  }, [info, reloadMe]);

  if (step !== null || !info || !day.data || mayAsk) {
    return (
      <Loading
        error={me.error ?? goods.error ?? day.error}
        onRetry={() => {
          me.reload(); // 못 읽은 것이 무엇이든 모두 다시 읽는다
          goods.reload();
          day.reload();
        }}
      />
    );
  }

  const { today, groups, waiting, arriving, count: counts, upcoming, calm_count, data_as_of, old_sales, speeds } = day.data; // 오늘 보여 줄 자료
  const who = (a: Today["arriving"][number]) => a.supplier?.id ?? `o${a.order_id}`; // 거래처마다 묶는 값. 거래처를 모르면 주문마다 따로다
  const asks = asksByOrder(day.data).filter((a) => !groups.some((g) => g.supplier && g.supplier.id === a.order.supplier?.id)); // 도착했는지만 물으면 되는 곳
  const askOnly = asks.filter((a, i) => asks.findIndex((b) => who(b.order) === who(a.order)) === i); // 거래처마다 한 줄
  const left = groups.length + askOnly.length; // 오늘 볼 곳
  const sent = arriving.filter((a) => a.ordered_on === today); // 오늘 주문한 것
  const road = arriving.filter((a) => a.ordered_on < today); // 그 전에 주문해 오는 중인 것
  const coming = road.filter((a, i) => road.findIndex((b) => who(b) === who(a)) === i); // 거래처마다 먼저 올 주문 하나
  const blank = counts.total - counts.counted; // 아직 안 센 상품 수
  const unknown = goods.data!.products.filter((p) => p.status === "active" && p.daily_text === NO_SALES).length; // 판매량을 모르는 상품 수
  const calm = calmText(counts.total, counts.counted, unknown); // 주문할 것이 없는 날의 말
  const loose = groups.some((g) => !g.supplier); // 거래처를 모르는 상품이 있는지
  const due = groups.reduce((sum, g) => sum + g.due_count, 0); // 주문할 상품 수
  const title = loose
    ? <>{"오늘 주문할 상품이\n"}<em>{due}개</em> 있어요</> // 거래처를 모르면 몇 곳인지 셀 수 없다
    : left
      ? <>{"주문할 때가 된 곳이\n"}<em>{left}곳</em> 있어요</>
      : waiting.length
        ? waiting.some((w) => w.asks_price) ? "끝낼 주문만\n남아 있어요" : "보낼 글만\n남아 있어요"
        : sent.length
          ? "오늘 주문은\n다 끝냈어요"
          : calm.title;

  // 로그아웃. 이 기기에 남은 적던 내용도 모두 지운다
  async function logOut() {
    try {
      await send("POST", "/api/auth/logout");
      clearAllDrafts();
      await dropPush().catch(() => {}); // 서버에서는 이미 끊었으므로 실패해도 알림은 오지 않는다
      router.replace("/login");
    } catch (e) {
      setFailed(errorText(e)); // 끊겼으면 아직 로그인된 채다
    }
  }

  // 오는 물건의 오른쪽 말
  function whenOf(a: Today["arriving"][number]): string {
    if (!a.due_on || a.due_state === "unknown") return "언제 올지 몰라요";
    const late = daysBetween(a.due_on, today); // 며칠 지났는지
    return late > 0 ? `${late}일 늦었어요` : late ? `${monthDay(a.due_on)}쯤` : "오늘 와요";
  }

  // 주문할 거래처 한 줄
  const groupRow = (g: TodayGroup) => (
    <Row
      key={g.supplier?.id ?? "new"}
      title={g.supplier?.name ?? "거래처를 정해 주세요"}
      {...rowTotal(g.total, andMore(fullName(g.items[0]), g.due_count))}
      rightNote={g.order_by ? orderBy(g.order_by, today) : ""}
      rightNoteTone={g.urgent ? "hot" : "sub"}
      onClick={() => router.push(g.supplier ? `/order/${g.supplier.id}` : "/order/new")}
    />
  );

  return (
    <Screen foot={<TabBar />}>
      <ToldLine onUndone={day.reload} />
      {/* 재고를 다 넣을 때까지 남긴다 */}
      {blank > 0 && <Notice text={`${counts.total}개 중 ${counts.counted}개 세었어요`} action={{ label: "이어서 세기", onClick: () => router.push("/count") }} />}
      {/* 받기로 했는데 받을 기기가 없으면 다시 켜게 한다 */}
      {info.notify.public_key && info.notify.on && !info.notify.devices && <Notice text="알림이 꺼져 있어요" action={{ label: "켜기", onClick: () => router.push("/notify") }} />}
      {/* 판매 파일이 묵으면 어림이 늘어 재고가 틀어진다 */}
      {old_sales && <Notice text={`${SHOP[old_sales.channel]} 판매 자료가 ${old_sales.days_old}일 지났어요`} action={{ label: "새로 올리기", onClick: () => router.push(`/sales?shop=${old_sales.channel}`) }} />}
      <div className={s.top}>
        <Heading title={title} sub={!left ? calm.sub : calm_count ? `다른 상품 ${calm_count}개는 아직 넉넉해요` : undefined} />
      </div>
      {/* 판매량을 하나도 모르면 파일부터 올리게 한다 */}
      {!left && !counts.total && unknown > 0 && <Row title="판매 파일 올리기" note="스마트스토어나 쿠팡에서 받은 주문 파일" onClick={() => router.push("/sales")} />}
      {/* 글만 만들고 아직 안 보낸 주문 */}
      {waiting.length > 0 && (
        <div className={s.waiting}>
          <Row
            {...waitingText(waiting)}
            noteTone="body"
            onClick={() => router.push(waiting.length === 1 ? `/orders/${waiting[0].order_id}/letter` : "/orders/waiting")}
          />
        </div>
      )}
      {/* 급한 순서의 거래처. 순서는 서버가 정한다 */}
      {groups.map(groupRow)}
      {askOnly.map(({ order }) => (
        <Row key={order.order_id} title={order.supplier?.name ?? order.first_item} note="물건이 왔는지 알려 주세요" right="도착 확인" onClick={() => router.push(order.supplier ? `/order/${order.supplier.id}` : `/orders/${order.order_id}/receive`)} />
      ))}
      {/* 오늘 주문한 곳 */}
      {sent.map((a) => (
        <div key={a.order_id} className={s.sent}>
          <span className={s.tick}>
            <Icon name="check" size={16} width={3} />
          </span>
          <Row
            title={a.supplier?.name ?? "거래처 모름"}
            note={!a.due_on || a.due_state === "unknown" ? "언제 올지 아직 몰라요" : `${monthDay(a.due_on)}쯤 와요${a.due_state === "estimated" ? ", 거래처 확인 전" : ""}`}
            label={`${a.supplier?.name ?? "거래처 모름"} 주문했어요`}
            onClick={() => router.push(`/orders/${a.order_id}`)}
          />
        </div>
      ))}
      {/* 주문할 것이 없는 날에는 다음에 주문할 상품을 보여 준다 */}
      {!left && !waiting.length && upcoming.length > 0 && (
        <>
          <h2 className={s.h2}>곧 주문할 상품</h2>
          {data_as_of && <p className={s.sub}>{monthDay(data_as_of)} 기준 예상이에요</p>}
          {upcoming.map((x) => (
            <Row key={x.product_id} title={fullName(x)} note={`지금 ${count(x.stock_expected)}`} right={soonText(x.days)} onClick={() => router.push(`/products/${x.product_id}`)} />
          ))}
        </>
      )}
      {/* 상품마다 원래 계산과 새 계산을 나란히 보여 준다 */}
      {speeds.length > 0 && (
        <section aria-labelledby="speed-heading">
          <h2 id="speed-heading" className={s.h2}>판매 속도</h2>
          {speeds.map((item) => <SpeedCard key={item.id} item={item} onAnswered={day.reload} />)}
        </section>
      )}
      {/* 오는 물건. 누르면 바로 도착을 적는다 */}
      {coming.length > 0 && (
        <>
          <Band />
          <h2 className={s.h2}>오는 물건</h2>
          {coming.map((a) => {
            const more = road.filter((b) => who(b) === who(a)).length - 1; // 같은 거래처의 다른 주문
            return (
              <Row
                key={a.order_id}
                title={a.supplier?.name ?? "거래처 모름"}
                note={andMore(a.first_item, a.line_count) + (more ? `, 다른 주문 ${more}건` : "")}
                right={whenOf(a)}
                rightTone={a.overdue && a.due_state !== "unknown" ? "hot" : "ink"}
                onClick={() => router.push(`/orders/${a.order_id}/receive`)}
              />
            );
          })}
        </>
      )}
      {/* 설정 화면(15번)을 만들면 둘 다 그리로 옮긴다 */}
      <div className={s.small}>
        {info.notify.public_key && <Link href="/notify">알림</Link>}
        <button type="button" onClick={() => guard.run(logOut)}>
          로그아웃
        </button>
      </div>
      {failed && <Notice tone="hot" text={failed} />}
    </Screen>
  );
}
