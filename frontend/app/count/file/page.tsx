"use client"; // 고른 파일과 답을 기억해야 해서 브라우저에서 돈다

import { useRouter } from "next/navigation"; // 화면 옮기기
import { use, useEffect, useEffectEvent, useRef, useState } from "react"; // 화면이 기억하는 값
import { Button } from "../../../components/Button"; // 버튼
import { Notice } from "../../../components/Notice"; // 알림 줄
import { NowLine, NumberPad } from "../../../components/NumberPad"; // 숫자판
import { ProductSheet } from "../../../components/ProductSheet"; // 상품 고르기
import { EntryRow, Row } from "../../../components/Row"; // 한 줄, 눌러서 적는 줄
import { Heading, Loading, Screen, Section } from "../../../components/Screen"; // 화면 틀
import { Segment } from "../../../components/Segment"; // 여럿 가운데 하나
import { SetQuestion } from "../../../components/SetQuestion"; // 재고의 세는 단위
import { Sheet } from "../../../components/Sheet"; // 아래에서 올라오는 창
import c from "../../../components/stock.module.css"; // 재고 화면들의 모양
import { WhenSheet } from "../../../components/WhenSheet"; // 지난 날 고르기
import { ApiError, encode, errorText, isCode, send, upload } from "../../../lib/api.ts"; // 서버에 보내기
import { count, monthDay } from "../../../lib/format.ts"; // 문장
import { addDays } from "../../../lib/order.ts"; // 한 달 전 날짜
import { MAX_BYTES } from "../../../lib/sales.ts"; // 파일 크기의 한도
import { nameOf, uncounted } from "../../../lib/stock.ts"; // 재고의 규칙
import { begin, FIELDS, link, linkOf, putRows, setColumn, stepsOf, stockBody, toLink, unansweredSets, type Step, type StockWork } from "../../../lib/stockFile.ts"; // 재고 파일의 규칙
import type { ConflictDetails, Me, Product, StockCheck, StockColumns, StockFileRow } from "../../../lib/types.ts"; // 서버가 주는 값의 모양
import { useGet } from "../../../lib/useGet.ts"; // 서버에서 읽기

const OLDEST = 30; // 이만큼 전에 센 것까지 받는다. 서버의 값과 같다
const itemName = (r: StockFileRow) => [r.name, r.option_name].filter(Boolean).join(" "); // 파일에 적힌 이름
type WrongColumn = { field: keyof StockColumns } & Pick<StockCheck, "columns" | "picked">; // 고른 칸이 틀린 것 같다

// 쓰던 재고 파일로 재고 적기. 한 주소 안에서 단계만 바꾼다. ?first=1이면 첫 설정에서 왔다
export default function StockFilePage({ searchParams }: { searchParams: Promise<{ first?: string }> }) {
  const { first } = use(searchParams); // 주소의 값
  const router = useRouter(); // 화면 옮기기
  const me = useGet<Me>("/api/me"); // 오늘 날짜
  const goods = useGet<{ products: Product[] }>("/api/products"); // 우리 상품
  const [step, setStep] = useState<Step>("pick"); // 지금 단계
  const [work, setWork] = useState<StockWork | null>(null); // 고른 파일과 답. 이 화면을 떠나면 사라진다
  const [saved, setSaved] = useState<Product[]>([]); // 재고를 넣은 상품
  const [busy, setBusy] = useState(false); // 서버의 답을 기다리는 중인지
  const [failed, setFailed] = useState<unknown>(null); // 안 된 이유
  const input = useRef<HTMLInputElement>(null); // 숨겨 둔 파일 고르기 칸
  const alive = useRef(true); // 아직 이 화면에 있는지
  const products = goods.data?.products ?? []; // 우리 상품
  const home = first ? "/start/result" : "/"; // 끝나고 갈 곳

  // 화면을 떠난 뒤 온 답은 버린다
  useEffect(() => {
    alive.current = true;
    return () => void (alive.current = false);
  }, []);

  // 휴대폰의 '뒤로'는 앞 단계로 간다. 기다리는 동안에는 그대로 있는다
  const goBack = useEffectEvent(() => {
    if (step === "done") return router.replace(home); // 이미 넣었다. 파일 고르기로 돌아가지 않는다
    if (step === "pick" || !work) return; // 첫 단계면 정말로 나간다
    const steps = stepsOf(work); // 이 파일의 순서
    const to = busy ? step : steps[steps.indexOf(step) - 1]; // 갈 단계
    if (to !== "pick") history.pushState(null, ""); // 다음 '뒤로'도 이 화면에서 받는다
    if (to === step) return;
    setFailed(null);
    setStep(to);
  });
  // 듣는 일은 처음 한 번만 단다. 판매 파일 화면과 같다
  useEffect(() => {
    const back = () => goBack();
    window.addEventListener("popstate", back);
    return () => window.removeEventListener("popstate", back);
  }, []);

  // 단계가 바뀌면 화면 읽기 프로그램이 새 제목부터 읽는다
  useEffect(() => {
    const title = step === "pick" ? null : document.querySelector<HTMLElement>("main h1"); // 처음 열 때는 옮기지 않는다
    title?.setAttribute("tabindex", "-1");
    title?.focus();
  }, [step]);

  if (!me.data || !goods.data) {
    return (
      <Loading
        error={me.error ?? goods.error}
        onRetry={() => {
          me.reload(); // 둘 다 다시 읽는다
          goods.reload();
        }}
      />
    );
  }
  const today = me.data.today; // 한국의 오늘

  // 단계를 옮긴다. 첫 단계를 떠날 때 '뒤로'를 받을 자리를 하나 만든다
  function show(to: Step) {
    if (step === "pick" && to !== "pick") history.pushState(null, "");
    setFailed(null);
    setStep(to);
  }
  const next = (now: StockWork, from: Step) => show(stepsOf(now)[stepsOf(now).indexOf(from) + 1]); // from 다음 단계로

  // 파일을 읽힌다. old가 있으면 칸을 고친 것이라, 재고 칸이 그대로면 언제 셌는지 답한 것은 둔다
  async function look(data: string, old?: StockWork) {
    setFailed(null);
    setBusy(true);
    const kept = old && { askColumns: true, on: old.on, hasUnsent: old.hasUnsent }; // 남길 답
    try {
      const check = await upload<StockCheck>("/api/stock/file", { data, columns: old?.columns ?? null });
      if (!alive.current) return;
      const now = { ...begin(data, check.columns, check.picked, check), ...kept };
      setWork(now);
      next(now, old ? "columns" : "pick");
    } catch (e) {
      if (!alive.current) return;
      if (isCode(e, "WRONG_COLUMN")) {
        const { columns, picked } = e.details as WrongColumn; // 파일의 칸과 고른 칸
        setWork({ ...begin(data, columns, picked, null), ...kept });
        show("columns"); // 바로 고치게 한다
      }
      setFailed(e);
    } finally {
      setBusy(false);
    }
  }

  // 파일을 골랐다. 같은 파일을 다시 골라도 알 수 있게 칸은 비운다
  async function choose(box: HTMLInputElement) {
    const picked = box.files?.[0]; // 고른 파일
    box.value = "";
    if (!picked || busy) return;
    setFailed(null);
    try {
      if (picked.size > MAX_BYTES) throw new ApiError(413, "FILE_TOO_LARGE", "파일이 너무 커요. 상품과 재고만 남겨서 올려 주세요"); // 보내지 않고 바로 알린다
      setStep("pick"); // 다른 파일을 고르면 처음부터 본다
      await look(await encode(picked));
    } catch (e) {
      setFailed(e);
    }
  }

  // 재고를 넣는다. 너무 많아 보이는 상품이 있으면 하나도 넣지 않고 먼저 묻는다
  async function put(now: StockWork) {
    if (unansweredSets(now, products).length) return; // 모르는 단위는 저장하지 않는다
    setFailed(null);
    setBusy(true);
    try {
      const done = await send<{ products: Product[] }>("POST", "/api/stock/counts", stockBody(now, products));
      if (!alive.current) return;
      setSaved(done.products);
      goods.reload(); // 다른 기기에서 센 것까지 넣어 안 센 상품을 다시 센다
      show("done");
    } catch (e) {
      if (!alive.current) return;
      if (isCode(e, "UNUSUAL_STOCK")) {
        const odd = (e.details as ConflictDetails["UNUSUAL_STOCK"]).map((o) => ({ product_id: o.product_id!, days: o.days })); // 며칠치인지
        setWork({ ...now, odd });
        return show("unusual");
      }
      if (isCode(e, "COUNTED_LATER")) {
        const ids = (e.details as ConflictDetails["COUNTED_LATER"]).map((d) => d.product_id); // 다른 기기에서 방금 셌거나, 이름을 옮겨 다시 세야 하는 상품
        setWork({ ...now, later: [...now.later, ...ids], odd: [] });
        show("ready"); // 그 상품을 뺀 것을 보고 다시 누른다
      }
      if (isCode(e, "SET_UNIT_REQUIRED") || isCode(e, "SET_UNIT_CHANGED")) {
        setWork(null); // 달라진 단위로 파일의 숫자를 그대로 쓰지 않는다
        goods.reload(); // 다시 파일을 열 때 현재 단위를 보여 준다
        show("pick"); // 파일을 처음부터 다시 확인한다
      }
      setFailed(e);
    } finally {
      setBusy(false);
    }
  }

  const wrong = isCode(failed, "WRONG_COLUMN") ? (failed.details as WrongColumn).field : undefined; // 틀린 것 같은 칸
  const missing = work && FIELDS.find((f) => f.must && !work.columns[f.key]); // 아직 못 고른 칸
  const unread = work ? toLink(work).filter((r) => r.like_id !== null && work.links[r.key] === undefined).length : 0; // 답하지 않은 짝
  const rows = work ? putRows(work, products) : { put: [], kept: [] }; // 넣을 것과 그대로 둘 것
  const left = uncounted(products).filter((p) => !saved.some((x) => x.id === p.id)).length; // 넣은 뒤에도 안 센 상품
  const pickFile = () => input.current!.click(); // 휴대폰의 파일 고르기를 연다
  const other = (text: string) => (
    <Button busy={busy} onClick={pickFile}>
      {text}
    </Button>
  );

  // 단계마다 하나뿐인 중요한 버튼
  const buttons = {
    pick: () => other("파일 고르기"),
    columns: () => (
      <Button disabled={!!missing} onClick={() => look(work!.data, work!)}>
        {missing ? `${missing.label} 칸을 골라 주세요` : "맞아요"}
      </Button>
    ),
    links: () => (
      <>
        <Button disabled={unread > 0} onClick={() => next(work!, "links")}>
          다음
        </Button>
        {unread > 0 && (
          <Button kind="quiet" onClick={() => next(work!, "links")}>
            나머지는 넣지 않기
          </Button>
        )}
      </>
    ),
    when: () => (
      <Button disabled={!work!.on || work!.hasUnsent === null} onClick={() => next(work!, "when")}>
        다음
      </Button>
    ),
    unsent: () => null, // 숫자판과 함께 아래에서 그린다
    ready: () => (rows.put.length ? <Button disabled={unansweredSets(work!, products).length > 0} onClick={() => put(work!)}>재고 넣기</Button> : other("다른 파일 고르기")),
    unusual: () => {
      const ids = work!.odd.map((o) => o.product_id); // 물은 상품
      return (
        <>
          <Button onClick={() => put({ ...work!, sure: [...work!.sure, ...ids] })}>네, 맞아요</Button>
          <Button
            kind="quiet"
            onClick={() => {
              setWork({ ...work!, drop: [...work!.drop, ...ids], odd: [] });
              show("ready"); // 무엇이 빠졌는지 보고 넣는다
            }}
          >
            이 상품은 빼기
          </Button>
        </>
      );
    },
    done: () => (
      <>
        {left > 0 && <Button onClick={() => router.replace(first ? "/count?first=1" : "/count")}>이어서 세기</Button>}
        <Button kind={left ? "quiet" : undefined} onClick={() => router.replace(home)}>
          {first ? "첫 제안 보기" : "오늘 화면으로"}
        </Button>
      </>
    ),
  };

  return (
    <>
      {/* 모양은 버튼이 대신하는 파일 고르기 칸 */}
      <input ref={input} type="file" hidden aria-label="재고 파일" accept=".xlsx,.xls,.csv,text/csv,text/comma-separated-values" onChange={(e) => choose(e.target)} />
      {step === "unsent" ? (
        <Unsent work={work!} rows={rows.put} onBack={() => router.back()} onChange={setWork} onNext={() => next(work!, "unsent")} />
      ) : (
        <Screen
          compact
          key={step}
          title="재고 파일"
          onBack={() => (step === "done" ? router.replace(home) : step !== "pick" || history.length > 1 ? router.back() : router.replace(home))}
          right={
            step === "ready"
              ? {
                  label: "칸 보기",
                  onClick: () => {
                    if (busy) return;
                    setWork({ ...work!, askColumns: true });
                    show("columns");
                  },
                }
              : undefined
          }
          foot={
            <>
              {busy && <Notice text={step === "ready" || step === "unusual" ? "넣고 있어요" : "파일을 읽고 있어요"} />}
              {!busy && failed !== null && <Notice tone="hot" text={errorText(failed)} />}
              {buttons[step]()}
            </>
          }
        >
          {step === "pick" && (
            <>
              <Heading title={"재고를 적어 둔\n파일을 올려 주세요"} sub="상품 이름과 재고만 있으면 돼요" />
              <Row title="이름이 같은 상품은 저절로 찾아요" note="다르게 적힌 이름만 물어볼게요" />
              <Row title="넣기 전에 먼저 보여 드려요" note="엑셀이나 csv 파일의 첫 시트를 읽어요" />
            </>
          )}
          {step === "columns" && (
            <Columns
              work={work!}
              wrong={wrong}
              onChange={(now) => {
                setFailed(null); // 바꿨으면 틀렸다는 말을 지운다
                setWork(now);
              }}
            />
          )}
          {step === "links" && <Links work={work!} products={products} onChange={setWork} />}
          {step === "when" && <When work={work!} today={today} onChange={setWork} />}
          {step === "ready" && (
            <>
              <Heading title={rows.put.length ? <>상품 <em>{count(rows.put.length)}</em>의{"\n"}재고를 넣을게요</> : "넣을 재고가 없어요"} sub={work!.on === today ? "오늘 센 재고예요" : `${monthDay(work!.on!)}에 센 재고예요. 그 뒤에 팔린 것은 빼고 계산해요`} />
              <Left work={work!} kept={rows.kept.length} />
              {rows.put.length > 0 && <Section>{`파일의 '${work!.columns.stock}' 칸에서 읽었어요`}</Section>}
              {rows.put.map(({ product, qty, out }) => {
                const rule = product.set_rule; // 전에 답한 단위나 새 질문
                const answer = work!.setAnswers[product.id]; // 이 파일에서 실제로 센 단위
                const unit = rule?.unit ?? answer?.unit; // 확인한 단위를 쓴다
                const quantity = (n: number) => rule?.pending && !unit ? n.toLocaleString("ko-KR") : count(n, unit); // 답하기 전에는 숫자만 보여 준다
                return (
                  <div key={product.id}>
                    <Row title={nameOf(product)} note={product.stock ? `지금 예상은 ${count(product.stock.expected, rule?.unit)}` : undefined} right={quantity(Math.max(qty - out, 0))} rightNote={out ? `안 보낸 주문 ${quantity(out)}를 뺐어요` : undefined} />
                    {rule?.pending && <SetQuestion hint={rule.hint} value={answer} onChange={(value) => setWork({ ...work!, setAnswers: { ...work!.setAnswers, [product.id]: value } })} />}
                  </div>
                );
              })}
            </>
          )}
          {step === "unusual" && (
            <>
              <Heading title={"재고가 아주 많아요\n맞나요?"} sub="석 달 넘게 팔 수 있는 양이에요" />
              {work!.odd.map((o) => {
                const row = rows.put.find((r) => r.product.id === o.product_id); // 넣을 줄
                return row && <Row key={o.product_id} title={nameOf(row.product)} note={`${o.days.toLocaleString("ko-KR")}일치`} noteTone="hot" right={count(Math.max(row.qty - row.out, 0), row.product.set_rule?.unit ?? work!.setAnswers[o.product_id]?.unit)} />;
              })}
            </>
          )}
          {step === "done" && <Heading title={<>상품 <em>{count(saved.length)}</em>의{"\n"}재고를 넣었어요</>} sub={left ? `아직 안 센 상품이 ${count(left)} 있어요` : "모두 세었어요"} />}
        </Screen>
      )}
    </>
  );
}

type Props = { work: StockWork; onChange: (work: StockWork) => void }; // 지금까지의 답과, 답을 바꾸는 일

// 칸 확인. wrong은 서버가 틀린 것 같다고 한 칸이다
function Columns({ work, wrong, onChange }: Props & { wrong?: keyof StockColumns }) {
  const [open, setOpen] = useState<(typeof FIELDS)[number] | null>(null); // 고르는 중인 칸

  // 칸을 고른다. 꼭 있어야 하는 칸이 아니면 다시 눌러 뺀다
  function pick(name: string) {
    const now = work.columns[open!.key]; // 전에 고른 칸
    onChange(setColumn(work, open!.key, name === now && !open!.must ? null : name));
    setOpen(null);
  }

  return (
    <>
      <Heading title="칸이 맞나요?" sub="파일을 이렇게 읽을게요" />
      {FIELDS.map((f) => {
        const name = work.columns[f.key]; // 고른 칸
        return <Row key={f.key} title={f.label} note={wrong === f.key ? "맞는지 봐 주세요" : undefined} noteTone="hot" right={name ?? (f.must ? "골라 주세요" : "없어요")} rightTone={name ? "ink" : f.must ? "hot" : "sub"} onClick={() => setOpen(f)} />;
      })}
      <Sheet open={!!open} over={open?.label} title="어느 칸이에요?" onClose={() => setOpen(null)}>
        {work.names
          .filter((n) => !n.private)
          .map((n) => (
            <Row key={n.name} title={n.name} action={n.name !== work.columns[open?.key ?? "stock"] ? undefined : open?.must ? "고른 칸" : "빼기"} onClick={() => pick(n.name)} />
          ))}
      </Sheet>
    </>
  );
}

// 못 찾은 이름 잇기. 비슷한 상품은 권하기만 하고, 답해야 넣는다
function Links({ work, products, onChange }: Props & { products: Product[] }) {
  const [open, setOpen] = useState<StockFileRow | null>(null); // 고르는 중인 줄
  const label = (id: number) => nameOf(products.find((p) => p.id === id)!); // 우리 상품의 이름
  const all = toLink(work); // 못 찾은 줄
  const plain = all.filter((r) => r.like_id === null); // 권할 상품이 없는 줄
  const auto = new Set(work.check!.rows!.map((r) => r.product_id)); // 이름이 같아 이미 이은 상품

  // 고른 상품을 보여 주고, 누르면 고르는 창을 연다
  const choice = (r: StockFileRow, title: string, note?: string) => {
    const id = linkOf(work, r); // 고른 상품
    return <Row key={r.key} title={title} note={note} right={id === null ? "넣지 않아요" : label(id)} rightTone={id === null ? "sub" : "ac"} onClick={() => setOpen(r)} />;
  };

  return (
    <>
      <Heading title={"이름이 다른\n상품이 있어요"} sub="같은 상품이면 재고를 넣을게요" />
      {all
        .filter((r) => r.like_id !== null)
        .map((r) => {
          const id = work.links[r.key]; // 고른 상품. 아직 안 골랐으면 undefined
          return (
            <div key={r.key} className={c.pair}>
              {/* 두 이름을 같은 크기로 위아래에 놓아 바로 견준다 */}
              <dl className={c.names}>
                <dt>파일</dt>
                <dd>{itemName(r)}</dd>
                <dt>내 상품</dt>
                <dd>{label(r.like_id!)}</dd>
              </dl>
              <Segment
                label={`${itemName(r)}, 내 상품 ${label(r.like_id!)}`}
                options={[
                  { value: "same", label: "같아요" },
                  { value: "new", label: "달라요" },
                ]}
                value={id === undefined ? null : id === r.like_id ? "same" : "new"}
                onChange={(v) => onChange(link(work, r.key, v === "same" ? r.like_id : null))}
              />
              {/* 다르다고 하면 직접 고를 수 있다 */}
              {id !== undefined && id !== r.like_id && choice(r, "다른 상품 고르기")}
            </div>
          );
        })}
      {plain.length > 0 && <Section>{`비슷한 상품을 못 찾은 이름 ${plain.length}개`}</Section>}
      {plain.map((r) => choice(r, itemName(r), count(r.qty)))}
      {open && (
        <ProductSheet
          over={itemName(open)}
          products={products.filter((p) => !auto.has(p.id))}
          used={(p) => {
            const other = all.find((r) => r !== open && linkOf(work, r) === p.id); // 이 상품을 고른 다른 줄
            return other && `${itemName(other)}에 골랐어요`;
          }}
          newText="넣지 않을래요"
          onNew={() => {
            onChange(link(work, open.key, null));
            setOpen(null);
          }}
          onPick={(p) => {
            onChange(link(work, open.key, p.id));
            setOpen(null);
          }}
          onClose={() => setOpen(null)}
        />
      )}
    </>
  );
}

// 언제 센 숫자인지와, 안 보낸 주문도 들어 있는지. 둘 다 미리 골라 두지 않는다
function When({ work, today, onChange }: Props & { today: string }) {
  const [open, setOpen] = useState(false); // 날짜를 고르는 중인지
  const { on } = work; // 고른 날
  return (
    <>
      <Heading title={"언제 센\n재고예요?"} sub="그 뒤에 팔린 것을 빼고 계산해요" />
      <Row title="센 날" note="그날 온 물건도 센 것으로 봐요" right={!on ? "골라 주세요" : on === today ? "오늘" : monthDay(on)} rightTone={on ? "ink" : "hot"} onClick={() => setOpen(true)} />
      <h2 className={c.ask}>아직 안 보낸 주문도 들어 있나요?</h2>
      <p className={c.askSub}>팔렸지만 셀 때 선반에 남아 있던 물건이에요</p>
      <Segment
        label="안 보낸 주문도 들어 있나요?"
        options={[
          { value: "yes", label: "네" },
          { value: "no", label: "아니요" },
        ]}
        value={work.hasUnsent === null ? null : work.hasUnsent ? "yes" : "no"}
        onChange={(v) => onChange({ ...work, hasUnsent: v === "yes" })}
      />
      {open && (
        <WhenSheet
          title="언제 센 재고예요?"
          label="센 날"
          from={addDays(today, -OLDEST)}
          today={today}
          confirm={(day) => `${monthDay(day)}에 셌어요`} // 재고를 센 날짜를 동작과 함께 확인한다
          onPick={(day) => {
            onChange({ ...work, on: day, later: [] }); // 날이 바뀌면 다시 견준다
            setOpen(false);
          }}
          onClose={() => setOpen(false)}
        />
      )}
    </>
  );
}

// 안 보낸 주문이 있는 상품만 골라 적는다
function Unsent({ work, rows, onChange, onNext, onBack }: Props & { rows: ReturnType<typeof putRows>["put"]; onNext: () => void; onBack: () => void }) {
  const [at, setAt] = useState<number | null>(null); // 적는 상품
  const now = rows.find((r) => r.product.id === at); // 그 줄
  const typed = (id: number) => work.out[id] ?? ""; // 누른 글자
  const none = !rows.some((r) => r.out); // 하나도 안 적었는지
  return (
    <Screen
      compact
      title="재고 파일"
      onBack={onBack}
      foot={
        <>
          {now && (
            <>
              <NowLine name={`${nameOf(now.product)} 안 보낸 주문`} text={typed(at!) ? count(Number(typed(at!))) : "몇 개"} />
              <NumberPad key={at} value={typed(at!)} maxLength={5} onChange={(v) => onChange({ ...work, out: { ...work.out, [at!]: v } })} />
            </>
          )}
          <Button disabled={none} onClick={onNext}>
            {none ? "안 보낸 상품을 골라 주세요" : "다음"}
          </Button>
        </>
      }
    >
      <Heading title={"안 보낸 주문이 있는\n상품만 골라 주세요"} sub="적은 만큼 재고에서 뺄게요" />
      {rows.map(({ product, qty, out }) => (
        <EntryRow key={product.id} id={`u${product.id}`} selected={product.id === at} title={nameOf(product)} note={out > qty ? `파일에는 ${count(qty)}뿐이에요` : `파일 ${count(qty)}`} noteTone={out > qty ? "hot" : "sub"} right={out ? `−${count(out)}` : "없어요"} rightTone={out ? "ink" : "sub"} onClick={() => setAt(product.id)} />
      ))}
    </Screen>
  );
}

// 파일에 있지만 넣지 않는 것. 이유와 함께 알려 준다
function Left({ work, kept }: { work: StockWork; kept: number }) {
  const { skipped, twice, stopped } = work.check!; // 서버가 뺀 것
  const unlinked = toLink(work).filter((r) => linkOf(work, r) === null).length; // 잇지 않은 이름
  const reasons = [
    { title: "그 뒤에 세었거나 옮긴 상품", note: "이 파일로는 바꾸지 않아요", n: kept },
    { title: "너무 많아서 뺀 상품", note: "직접 세어 주세요", n: work.drop.length },
    { title: "여러 번 적힌 상품", note: "어느 숫자인지 몰라요. 직접 세어 주세요", n: twice },
    { title: "재고를 못 읽은 줄", note: "비었거나 숫자가 아니에요", n: skipped },
    { title: "내 상품에 없는 이름", note: "상품을 고르지 않았어요", n: unlinked },
    { title: "이제 안 파는 상품", note: "세지 않아도 돼요", n: stopped },
  ].filter((r) => r.n); // 있는 것만
  if (!reasons.length) return null;
  return (
    <>
      <Section>넣지 않는 것</Section>
      {reasons.map((r) => (
        <Row key={r.title} title={r.title} note={r.note} right={count(r.n)} rightTone="sub" />
      ))}
    </>
  );
}
