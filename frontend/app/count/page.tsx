"use client"; // 적는 값을 기억해야 해서 브라우저에서 돈다

import { useRouter } from "next/navigation"; // 화면 옮기기
import { use, useState } from "react"; // 주소의 값 읽기, 화면이 기억하는 값
import { Button } from "../../components/Button"; // 버튼
import { EntryRow } from "../../components/Row"; // 눌러서 적는 줄
import { Heading, Loading, Screen, Section } from "../../components/Screen"; // 화면 틀
import { StockForm } from "../../components/StockForm"; // 재고 숫자판
import { loadDraft, saveDraft } from "../../lib/draft.ts"; // 적던 내용 보관
import { count, fullName, soldText } from "../../lib/format.ts"; // 문장
import { BLANK, dueIn, groupAlike, uncounted, type Typed } from "../../lib/stock.ts"; // 재고의 규칙
import type { Me, Product, Today } from "../../lib/types.ts"; // 서버가 주는 값의 모양
import { useGet } from "../../lib/useGet.ts"; // 서버에서 읽기

const DRAFT = "count"; // 보관함 이름
type Target = { product_id: number; name: string; option_name: string | null; daily_text: string; group?: string }; // 셀 상품. group은 비슷한 이름의 묶음

// 재고 세기. 하루 5개씩 묻고, ?more=1이면 안 센 상품을 모두 비슷한 이름끼리 묶어 보여 준다. ?ids=1,2면 그 상품을 다시 센다
export default function CountPage({ searchParams }: { searchParams: Promise<{ more?: string; ids?: string }> }) {
  const { more, ids } = use(searchParams); // 주소의 값
  const many = !!more; // 모두 셀지
  const router = useRouter(); // 화면 옮기기
  const me = useGet<Me>("/api/me"); // 누구의 내용인지
  const today = useGet<Today>("/api/today"); // 오늘 물을 상품
  const goods = useGet<{ products: Product[] }>("/api/products"); // 안 센 상품
  if (!me.data || !today.data || !goods.data) {
    return (
      <Loading
        error={me.error ?? today.error ?? goods.error}
        onRetry={() => {
          me.reload(); // 못 읽은 것이 무엇이든 모두 다시 읽는다
          today.reload();
          goods.reload();
        }}
      />
    );
  }

  const left = uncounted(goods.data.products); // 아직 안 센 상품
  const target = (p: Product): Target => ({ product_id: p.id, name: p.display_name, option_name: p.option_name, daily_text: p.daily_text }); // 상품을 셀 줄로
  const again = ids?.split(",").flatMap((id) => goods.data!.products.filter((p) => p.id === Number(id))); // 다시 셀 상품
  const targets: Target[] = again?.map(target) ?? (many ? groupAlike(left).flatMap((g) => g.items.map((p) => ({ ...target(p), group: `${g.word} ${g.items.length}개` }))) : today.data.count.next);
  if (targets.length) return <Form key={ids ?? String(many)} me={me.data} targets={targets} />;
  return (
    // 오늘 몫을 다 셌거나 모두 셌다
    <Screen
      title="재고 세기"
      onBack={() => router.push("/")}
      foot={
        <>
          <Button onClick={() => router.replace("/")}>오늘 화면으로</Button>
          {left.length > 0 && (
            <Button kind="quiet" onClick={() => router.replace("/count?more=1")}>
              더 셀래요
            </Button>
          )}
        </>
      }
    >
      <Heading title={left.length ? "오늘 셀 것은\n다 세었어요" : "모두 세었어요"} sub={left.length ? `아직 안 센 상품이 ${left.length}개 있어요` : undefined} />
    </Screen>
  );
}

// 적는 화면. 하나 적을 때마다 저장해서, 중간에 닫아도 센 것은 남는다. 목록은 열었을 때 그대로 둔다
function Form({ me, targets }: { me: Me; targets: Target[] }) {
  const router = useRouter(); // 화면 옮기기
  const [list] = useState(targets); // 센 상품이 사라지지 않게 처음 목록을 쓴다
  const [at, setAt] = useState(0); // 지금 적는 줄
  const [typed, setTyped] = useState<Record<number, Typed>>(() => loadDraft(me.account_key, DRAFT, me.today) ?? {}); // 아직 저장하지 못한 숫자
  const [done, setDone] = useState<Record<number, Product>>({}); // 저장한 상품의 지금 모습
  const now = list[at]; // 적는 상품

  // 적은 숫자를 바꾸고 이 기기에도 남긴다
  function write(value?: Typed) {
    const next = { ...typed }; // 지금까지 적은 것
    if (value) next[now.product_id] = value;
    else delete next[now.product_id]; // 저장했으니 지운다
    setTyped(next);
    saveDraft(me.account_key, DRAFT, next, me.today); // 재고는 날마다 달라서 다음 날 버린다
  }

  // 다음에 셀 줄로 간다. 더 없으면 결과를 보여 준다
  function next(counted: Record<number, Product>) {
    const below = list.findIndex((t, i) => i > at && !counted[t.product_id]); // 아래에서 안 센 첫 줄
    const to = below >= 0 ? below : list.findIndex((t, i) => i !== at && typed[t.product_id]?.shelf); // 없으면 적어 두고 저장하지 않은 줄
    if (to >= 0) return setAt(to);
    const ids = Object.keys(counted); // 이번에 센 상품
    router.replace(ids.length ? `/count/done?ids=${ids.join(",")}` : "/");
  }

  return (
    <Screen
      title="재고 세기"
      onBack={() => router.push("/")}
      foot={
        <StockForm
          key={now.product_id}
          id={now.product_id}
          name={fullName(now)}
          typed={typed[now.product_id] ?? BLANK}
          onTyped={write}
          onSkip={() => {
            write(); // 건너뛰면 적던 것도 지운다
            next(done);
          }}
          onSaved={(product) => {
            const counted = { ...done, [product.id]: product }; // 방금 센 것까지
            setDone(counted);
            write();
            next(counted);
          }}
        />
      }
    >
      <Heading title="선반에 몇 개 있나요?" sub={now.group ? "비슷한 상품끼리 묶었어요" : `빨리 팔리는 ${list.length}개예요`} />
      {list.map((t, i) => {
        const p = done[t.product_id]; // 저장했으면 서버가 준 모습
        const text = typed[t.product_id]?.shelf; // 적는 중인 숫자
        const when = !p ? "" : p.due ? "주문할 때예요" : `${dueIn(p, me.today)} 주문할 때예요`; // 다음 주문
        return (
          <div key={t.product_id}>
            {/* 묶음이 바뀌는 자리에 작은 제목 */}
            {t.group && t.group !== list[i - 1]?.group && <Section>{t.group}</Section>}
            <EntryRow
              id={`c${t.product_id}`}
              selected={i === at}
              title={fullName(t)}
              note={text && i !== at ? "아직 저장하지 않았어요" : p ? when : soldText(t.daily_text)}
              noteTone={(text && i !== at) || p?.urgent ? "hot" : "sub"}
              right={text ? count(Number(text)) : p ? count(p.stock!.expected) : "몇 개"}
              rightTone={text || p ? "ink" : "sub"}
              onClick={() => setAt(i)}
            />
          </div>
        );
      })}
    </Screen>
  );
}
