"use client"; // 적는 값을 기억해야 해서 브라우저에서 돈다

import c from "../../components/stock.module.css"; // 목록 간격
import { useRouter } from "next/navigation"; // 화면 옮기기
import { use, useRef, useState } from "react"; // 주소의 값 읽기, 화면이 기억하는 값
import { Button } from "../../components/Button"; // 버튼
import { EntryRow, Row } from "../../components/Row"; // 눌러서 적는 줄, 한 줄
import { Heading, Loading, Screen, Section } from "../../components/Screen"; // 화면 틀
import { StockForm } from "../../components/StockForm"; // 재고 숫자판
import { loadDraft, saveDraft } from "../../lib/draft.ts"; // 적던 내용 보관
import { count, fullName, soldText } from "../../lib/format.ts"; // 문장
import { BLANK, dueIn, groupAlike, uncounted, type Typed } from "../../lib/stock.ts"; // 재고의 규칙
import type { Me, Product } from "../../lib/types.ts"; // 서버가 주는 값의 모양
import { useGet } from "../../lib/useGet.ts"; // 서버에서 읽기

const DRAFT = "count"; // 보관함 이름
type Target = { product_id: number; name: string; option_name: string | null; daily_text: string; group?: string; rule: Product["set_rule"] }; // 셀 상품과 단위

// 재고 세기. ?all=1이면 파는 상품을 모두 다시 센다. ?ids=1,2면 그 상품을 다시 센다. ?first=1이면 첫 설정에서 왔다
export default function CountPage({ searchParams }: { searchParams: Promise<{ ids?: string; first?: string; all?: string }> }) {
  const { ids, first, all } = use(searchParams); // 주소의 값
  const router = useRouter(); // 화면 옮기기
  const me = useGet<Me>("/api/me"); // 누구의 내용인지
  const goods = useGet<{ products: Product[] }>("/api/products"); // 안 센 상품
  if (!me.data || !goods.data) {
    return (
      <Loading
        error={me.error ?? goods.error}
        onRetry={() => {
          me.reload(); // 못 읽은 것이 무엇이든 모두 다시 읽는다
          goods.reload();
        }}
      />
    );
  }

  const target = (p: Product): Target => ({ product_id: p.id, name: p.display_name, option_name: p.option_name, daily_text: p.daily_text, rule: p.set_rule }); // 상품을 셀 줄로
  const again = ids?.split(",").flatMap((id) => goods.data!.products.filter((p) => p.id === Number(id))); // 다시 셀 상품
  const products = all === "1" ? goods.data.products.filter((p) => p.status === "active") : uncounted(goods.data.products); // 복구 뒤에는 이미 센 상품도 보여 준다
  const targets: Target[] = again?.map(target) ?? groupAlike(products).flatMap((g) => g.items.map((p) => ({ ...target(p), group: `${g.word} ${g.items.length}개` }))); // 비슷한 이름끼리 묶는다
  if (targets.length) return <Form key={ids} me={me.data} targets={targets} first={!!first} file={!again} />;
  return (
    <Screen compact title="재고 세기" onBack={() => router.push("/")} foot={<Button onClick={() => router.replace("/")}>오늘 화면으로</Button>}>
      <Heading title="모두 세었어요" />
    </Screen>
  );
}

// 적는 화면. 하나 적을 때마다 저장해서, 중간에 닫아도 센 것은 남는다. 목록은 열었을 때 그대로 둔다
function Form({ me, targets, first, file }: { me: Me; targets: Target[]; first: boolean; file: boolean }) {
  const router = useRouter(); // 화면 옮기기
  const [list] = useState(targets); // 센 상품이 사라지지 않게 처음 목록을 쓴다
  const [at, setAt] = useState(0); // 지금 적는 줄
  const [typed, setTyped] = useState<Record<number, Typed>>(() => loadDraft(me.account_key, DRAFT, me.today) ?? {}); // 아직 저장하지 못한 숫자
  const [done, setDone] = useState<Record<number, Product>>({}); // 저장한 상품의 지금 모습
  const now = list[at]; // 적는 상품
  const live = useRef({ at, typed }); // 지금 줄과 적은 숫자. 저장이 늦게 끝나도 그 사이 적은 것을 본다

  // 적는 줄을 옮긴다
  function go(to: number) {
    live.current.at = to;
    setAt(to);
  }

  // 이 상품에 적은 숫자를 바꾸고 이 기기에도 남긴다. 다른 상품에 적은 것은 그대로 둔다
  function write(value?: Typed) {
    const next = { ...live.current.typed }; // 지금까지 적은 것
    if (value) next[now.product_id] = value;
    else delete next[now.product_id]; // 저장했으니 지운다
    live.current.typed = next;
    setTyped(next);
    saveDraft(me.account_key, DRAFT, next, me.today); // 재고는 날마다 달라서 다음 날 버린다
  }

  // 다음에 셀 줄로 간다. 더 없으면 결과를 보여 준다
  function next(counted: Record<number, Product>) {
    const below = list.findIndex((t, i) => i > at && !counted[t.product_id]); // 아래에서 안 센 첫 줄
    const to = below >= 0 ? below : list.findIndex((t, i) => i !== at && live.current.typed[t.product_id]?.shelf); // 없으면 적어 두고 저장하지 않은 줄
    if (to >= 0) return go(to);
    finish(counted);
  }

  // 첫 제안으로 돌아간다. 새로 옮기면 '뒤로'를 눌러도 같은 화면이 한 번 더 나온다
  function goResult() {
    live.current.at = -1; // 저장이 늦게 끝나도 또 옮기지 않는다
    if (history.length > 1) router.back();
    else router.replace("/start/result");
  }

  // 그만 센다. 첫 설정이면 첫 제안으로, 아니면 이번에 센 결과로 간다
  function finish(counted: Record<number, Product>) {
    if (first) return goResult();
    const ids = Object.keys(counted); // 이번에 센 상품
    router.replace(ids.length ? `/count/done?ids=${ids.join(",")}` : "/");
  }

  return (
    <Screen
      compact
      title="재고 세기"
      onBack={() => (first ? goResult() : router.push("/"))}
      right={{ label: "그만 세기", onClick: () => finish(done) }}
      foot={
        <StockForm
          key={now.product_id}
          id={now.product_id}
          name={fullName(now)}
          rule={(done[now.product_id] ?? undefined)?.set_rule ?? now.rule}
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
            if (live.current.at === at) next(counted); // 기다리는 동안 다른 줄로 갔으면 옮기지 않는다
          }}
        />
      }
    >
      <Heading className={c.listHeading} title="선반에 몇 개 있나요?" sub="멈춰도 센 것은 남아요" />
      {file && <Row title="재고를 적어 둔 파일이 있어요" note="엑셀로 한 번에 넣어요" onClick={() => router.push(first ? "/count/file?first=1" : "/count/file")} />}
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
              note={text && i !== at ? "아직 저장하지 않았어요" : p ? when : t.rule?.pending ? "낱개인지 세트인지 답해 주세요" : soldText(t.daily_text)}
              noteTone={(text && i !== at) || p?.urgent ? "hot" : "sub"}
              right={text ? count(Number(text), typed[t.product_id]?.setAnswer?.unit ?? t.rule?.unit) : p ? count(p.stock!.expected, p.set_rule?.unit) : t.rule?.unit === "set" ? "몇 세트" : "몇 개"}
              rightTone={text || p ? "ink" : "sub"}
              onClick={() => go(i)}
            />
          </div>
        );
      })}
    </Screen>
  );
}
