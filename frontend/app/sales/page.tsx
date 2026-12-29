"use client"; // 고른 파일과 답을 기억해야 해서 브라우저에서 돈다

import { useRouter } from "next/navigation"; // 화면 옮기기
import { use, useEffect, useEffectEvent, useRef, useState } from "react"; // 화면이 기억하는 값
import { Button } from "../../components/Button"; // 버튼
import { Notice } from "../../components/Notice"; // 알림 줄
import { CheckRow, Row } from "../../components/Row"; // 한 줄
import { Heading, Loading, Screen, Section } from "../../components/Screen"; // 화면 틀
import { Segment } from "../../components/Segment"; // 여럿 가운데 하나
import { ApiError, errorText, isCode, seoulDay, upload } from "../../lib/api.ts"; // 서버에 보내기
import { monthDay, SHOP } from "../../lib/format.ts"; // 문장
import { guard } from "../../lib/guard.ts"; // 두 번 누름 막기
import { checkBody, chosen, countRows, FIELDS, finished, freshCount, gapsLeft, MAX_BYTES, merge, nextStep, periodText, putBody, pairsOf, readyTitle, SHOPS, spanText, start, stepsOf, type Step, type Work } from "../../lib/sales.ts"; // 판매 파일의 규칙
import type { Channel, ConflictDetails, Product, Sales, SalesCheck, SalesDone, Shop } from "../../lib/types.ts"; // 서버가 주는 값의 모양
import { useGet } from "../../lib/useGet.ts"; // 서버에서 읽기
import s from "../order/order.module.css"; // 주문 화면들의 모양
import { bright, Columns, Gaps, Goods, Links, Pairs, Statuses } from "./Steps"; // 단계마다의 내용

// 고른 파일을 보낼 수 있는 글자(base64)로 바꾼다
function encode(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader(); // 브라우저의 파일 읽기 도구
    reader.onload = () => resolve((reader.result as string).split(",")[1] ?? ""); // "data:종류;base64,내용"에서 내용만
    reader.onerror = () => reject(new ApiError(422, "FILE_UNREADABLE", "파일을 읽지 못했어요. 이 기기에 내려받은 뒤 골라 주세요")); // 클라우드에만 있는 파일
    reader.readAsDataURL(file);
  });
}

// 판매 파일 올리기. 한 주소 안에서 단계만 바꾼다. 주소를 옮기면 메모리에 있는 파일이 사라진다
export default function SalesPage({ searchParams }: { searchParams: Promise<{ shop?: string }> }) {
  const asked = use(searchParams).shop; // 결과 화면의 '쿠팡 파일도 올리기'로 왔는지
  const router = useRouter(); // 화면 옮기기
  const sales = useGet<Sales>("/api/sales"); // 넣은 파일
  const goods = useGet<{ products: Product[] }>("/api/products"); // 이을 우리 상품
  const [shop, setShop] = useState<Shop>(asked === "coupang" ? "coupang" : "smartstore"); // 고른 쇼핑몰
  const [step, setStep] = useState<Step>("pick"); // 지금 단계
  const [work, setWork] = useState<Work | null>(null); // 고른 파일과 답. 이 화면을 떠나면 사라진다
  const [last, setLast] = useState<Work["file"] | null>(null); // 마지막으로 고른 파일. 확인하다 끊기면 다시 보낸다
  const [busy, setBusy] = useState(false); // 서버의 답을 기다리는 중인지
  const [failed, setFailed] = useState<unknown>(null); // 안 된 이유
  const input = useRef<HTMLInputElement>(null); // 숨겨 둔 파일 고르기 칸
  const key = useRef<{ text: string; id: string }>(null); // 넣기의 요청 번호. 화면의 메모리에만 둔다
  const alive = useRef(true); // 아직 이 화면에 있는지
  const products = goods.data?.products ?? []; // 우리 상품

  // 화면을 떠난 뒤 온 답은 버린다
  useEffect(() => {
    alive.current = true;
    return () => void (alive.current = false);
  }, []);

  // 휴대폰의 '뒤로'는 앞 단계로 간다. 기다리는 동안에는 그대로 있는다
  const goBack = useEffectEvent(() => {
    if (step === "pick" || !work) return; // 첫 단계면 정말로 나간다
    const steps = stepsOf(work, products); // 이 파일의 순서
    const to = busy ? step : steps[steps.indexOf(step) - 1]; // 갈 단계
    if (to !== "pick") history.pushState(null, ""); // 다음 '뒤로'도 이 화면에서 받는다
    if (to === step) return;
    setFailed(null);
    setStep(to);
  });
  // 듣는 일은 처음 한 번만 단다. 다시 그릴 때마다 바꿔 달면, Next.js가 '뒤로'에 화면을 다시 그리는 사이에 빠져 못 듣는다
  useEffect(() => {
    const back = () => goBack();
    window.addEventListener("popstate", back);
    return () => window.removeEventListener("popstate", back);
  }, []);

  // 단계가 바뀌면 화면 읽기 프로그램이 새 제목부터 읽는다
  useEffect(() => {
    const title = step === "pick" ? null : document.querySelector("h1"); // 처음 열 때는 옮기지 않는다
    title?.setAttribute("tabindex", "-1");
    title?.focus();
  }, [step]);

  if (!sales.data || !goods.data) {
    return (
      <Loading
        error={sales.error ?? goods.error}
        onRetry={() => {
          sales.reload(); // 둘 다 다시 읽는다
          goods.reload();
        }}
      />
    );
  }

  // 단계를 옮긴다. 첫 단계를 떠날 때 '뒤로'를 받을 자리를 하나 만든다
  function show(to: Step) {
    if (step === "pick" && to !== "pick") history.pushState(null, "");
    setFailed(null);
    setStep(to);
  }

  // 서버에 확인을 맡기고 from 다음 단계로 간다. old가 없으면 새로 고른 파일이다
  async function look(from: Step, file: Work["file"], old?: Work) {
    setFailed(null);
    setBusy(true);
    try {
      const check = await upload<SalesCheck>("/api/sales/check", checkBody(shop, file, old?.columns ?? null, old?.statuses ?? {}));
      if (!alive.current) return;
      const next = merge(old ?? { ...start(shop, file, check), askColumns: !check.confirmed || !check.period }, check); // 답을 합친 것
      setWork(next);
      show(nextStep(next, products, from));
    } catch (e) {
      if (!alive.current) return;
      const wrong = isCode(e, "WRONG_COLUMN") && (e.details as ConflictDetails["WRONG_COLUMN"]); // 고른 칸이 틀렸다
      if (wrong && (old || wrong.columns)) {
        setWork({ ...(old ?? start(shop, file, wrong)), askColumns: true });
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
      if (picked.size > MAX_BYTES) throw new ApiError(413, "FILE_TOO_LARGE", "파일이 너무 커요. 한 달 치만 받아서 올려 주세요"); // 보내지 않고 바로 알린다
      const file = { data: await encode(picked), saved_on: picked.lastModified ? seoulDay(picked.lastModified) : null }; // 파일 이름에는 사람 이름이 들 수 있어 보내지 않는다
      setLast(file);
      key.current = null; // 새 파일은 새 요청이다
      await look("pick", file);
    } catch (e) {
      setFailed(e);
    }
  }

  // 넣는다. 끊겼으면 같은 번호로 다시 보내 한 번만 들어가게 한다
  async function put(now: Work) {
    const { data, ...answers } = putBody(now); // 파일과 답을 나눈다
    const text = JSON.stringify(answers); // 답이 달라졌는지 견줄 글자
    if (key.current?.text !== text) key.current = { text, id: crypto.randomUUID() };
    setFailed(null);
    setBusy(true);
    try {
      const done = await upload<SalesDone>("/api/sales/files", { data, ...answers }, key.current.id);
      if (!alive.current) return;
      if (done.file_id === null) return setWork({ ...now, read: { ...now.read!, changed: false } }); // 새로 바뀔 것이 없었다
      finished.set(done.file_id, done); // 결과 화면에 넘긴다
      router.replace(`/sales/${done.file_id}`); // '뒤로'를 눌러도 다 넣은 화면으로 돌아오지 않는다
    } catch (e) {
      if (!alive.current) return;
      if (isCode(e, "FILE_CHANGED") || isCode(e, "STATUS_UNANSWERED")) {
        goods.reload(); // 다른 기기에서 상품이 바뀌었을 수 있다
        await look("ready", now.file, now); // 답한 것은 두고 다시 확인한다
      }
      setFailed(e);
    } finally {
      setBusy(false);
    }
  }

  const pickFile = () => input.current!.click(); // 휴대폰의 파일 고르기를 연다
  const answered = !!work && work.asked.every((a) => work.statuses[a.text]); // 상태에 다 답했는지
  const missing = work && FIELDS.find((f) => f.must && !chosen(work.columns, f.key).length); // 아직 못 고른 칸
  const read = work?.read; // 읽은 결과
  const cut = failed instanceof ApiError && (failed.status === 0 || failed.status >= 500); // 끊겼는지
  const wrong = isCode(failed, "WRONG_COLUMN") ? (failed.details as ConflictDetails["WRONG_COLUMN"]).field : undefined; // 틀린 것 같은 칸
  const next = (from: Step) => show(nextStep(work!, products, from)); // 서버에 묻지 않고 넘어간다

  // 단계마다 하나뿐인 중요한 버튼
  const button = {
    pick: (
      <Button busy={busy} onClick={pickFile}>
        파일 고르기
      </Button>
    ),
    columns: (
      <Button disabled={!!missing} onClick={() => look("columns", work!.file, work!)}>
        {missing ? `${missing.label} 칸을 골라 주세요` : "맞아요"}
      </Button>
    ),
    status: (
      <Button disabled={!answered} onClick={() => look("status", work!.file, work!)}>
        다음
      </Button>
    ),
    renamed: (
      <Button disabled={!work || pairsOf(work, products, "renamed_from").some((r) => r.same === null)} onClick={() => next("renamed")}>
        다음
      </Button>
    ),
    // 안 답한 상품은 새 상품이 된다. 많으면 많이 팔린 것만 답하고 넘어갈 수 있다
    alike: (
      <>
        <Button disabled={!work || pairsOf(work, products, "like_id").some((r) => r.same === null)} onClick={() => next("alike")}>
          다음
        </Button>
        {!!work && pairsOf(work, products, "like_id").some((r) => r.same === null) && (
          <Button kind="quiet" onClick={() => next("alike")}>
            나머지는 새 상품으로 넣기
          </Button>
        )}
      </>
    ),
    links: <Button onClick={() => next("links")}>다음</Button>,
    gaps: (
      <Button disabled={!work || gapsLeft(work)} onClick={() => next("gaps")}>
        다음
      </Button>
    ),
    ready: read?.changed ? (
      <Button onClick={() => put(work!)}>넣기</Button>
    ) : (
      <Button busy={busy} onClick={pickFile}>
        다른 파일 고르기
      </Button>
    ),
  }[step];

  // 칸을 바꿨으면 틀렸다는 말을 지운다
  const fix = (changed: Work) => {
    setFailed(null);
    setWork(changed);
  };
  // 칸을 처음부터 다시 본다
  const seeColumns = () => {
    setWork({ ...work!, askColumns: true });
    show("columns");
  };
  // 또 파는 곳을 고르거나 뺀다
  const toggle = (place: Channel) => setWork({ ...work!, others: work!.others.includes(place) ? work!.others.filter((x) => x !== place) : [...work!.others, place] });

  return (
    <>
      {/* 모양은 버튼이 대신하는 파일 고르기 칸. 안드로이드는 csv를 다른 이름으로 알기도 해서 함께 적는다 */}
      <input ref={input} type="file" hidden aria-label="판매 파일" accept=".xlsx,.xls,.csv,text/csv,text/comma-separated-values" onChange={(e) => choose(e.target)} />
      <Screen
        key={step}
        title={step === "pick" ? "판매 파일" : `${SHOP[shop]} 파일`}
        onBack={() => (step !== "pick" || history.length > 1 ? router.back() : router.replace("/products"))}
        right={step === "ready" ? { label: "칸 보기", onClick: () => busy || seeColumns() } : undefined}
        foot={
          <>
            {busy && <Notice text={step === "ready" && read?.changed ? "넣고 있어요" : "파일을 읽고 있어요"} />}
            {!busy && failed !== null && <Notice tone="hot" text={errorText(failed)} action={cut && last && step === "pick" ? { label: "다시 하기", onClick: () => guard.run(() => look("pick", last)) } : undefined} />}
            {button}
          </>
        }
      >
        {step === "pick" && (
          <>
            <Heading title="주문 파일을 올려 주세요" sub="최근 한 달 파일이면 가장 잘 맞아요" />
            <Section>어디에서 받은 파일이에요?</Section>
            <Segment label="쇼핑몰" options={SHOPS.map((value) => ({ value, label: SHOP[value] }))} value={shop} onChange={(v) => busy || setShop(v)} />
            <Section>구매자 이름과 주소는 저장하지 않아요</Section>
            {sales.data.files.length > 0 && (
              <>
                <h2 className={s.h2}>넣은 파일</h2>
                {sales.data.files.map((f) => (
                  // 되돌린 파일은 볼 것이 없다
                  <Row key={f.id} title={`${SHOP[f.channel]} ${spanText(f)}`} note={`${monthDay(f.uploaded_on)}에 올렸어요`} right={f.undone ? "되돌렸어요" : undefined} rightTone="sub" onClick={f.undone ? undefined : () => busy || router.push(`/sales/${f.id}`)} />
                ))}
              </>
            )}
          </>
        )}
        {step === "columns" && <Columns work={work!} wrong={wrong} onChange={fix} />}
        {step === "status" && <Statuses work={work!} onChange={setWork} />}
        {step === "renamed" && <Pairs by="renamed_from" work={work!} products={products} onChange={setWork} />}
        {step === "alike" && <Pairs by="like_id" work={work!} products={products} onChange={setWork} />}
        {step === "links" && <Links work={work!} products={products} onChange={setWork} />}
        {step === "gaps" && <Gaps work={work!} onChange={setWork} />}
        {step === "ready" && !read!.changed && (
          <>
            <Heading title="이미 넣은 파일이에요" sub={`${periodText(read!.period)}, 재고는 바뀌지 않아요`} />
            <Goods read={read!} />
          </>
        )}
        {step === "ready" && read!.changed && (
          <>
            <Heading title={bright(readyTitle(read!.counts, freshCount(work!)))} sub={periodText(read!.period)} />
            {countRows(read!.counts).map((r) => (
              <Row key={r.title} {...r} />
            ))}
            {/* 상태 칸을 잘못 골랐을 수 있다 */}
            {read!.counts.unknown * 2 > read!.counts.new + read!.counts.same && <Notice text="모르는 상태가 많아요. 칸이 맞나요?" action={{ label: "칸 보기", onClick: seeColumns }} />}
            {/* 처음 한 번만 묻는다. 파일이 없는 곳에서 파는 양을 빠뜨리지 않으려는 것이다 */}
            {read!.ask_places && (
              <>
                <h2 className={s.h2}>또 어디서 파세요?</h2>
                <p className={s.h2sub}>없으면 그대로 두세요</p>
                {([...SHOPS, "other"] as Channel[])
                  .filter((p) => p !== shop)
                  .map((p) => (
                    <CheckRow key={p} title={SHOP[p]} note={p === "other" ? "매장이나 다른 쇼핑몰" : undefined} checked={work!.others.includes(p)} onToggle={() => toggle(p)} />
                  ))}
              </>
            )}
            {/* 물어볼 것이 화면 밖으로 밀리지 않게 맨 아래에 둔다 */}
            <Goods read={read!} />
          </>
        )}
      </Screen>
    </>
  );
}
