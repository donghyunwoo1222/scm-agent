"use client"; // 적는 값을 기억해야 해서 브라우저에서 돈다

import { useRouter } from "next/navigation"; // 화면을 옮기는 도구
import { use, useEffect, useRef, useState } from "react"; // 주소의 값 읽기, 화면이 기억하는 값
import { Button } from "../../../components/Button"; // 버튼
import { Notice } from "../../../components/Notice"; // 알림 줄
import { NowLine, NumberPad } from "../../../components/NumberPad"; // 숫자판
import { Heading, Loading, Screen } from "../../../components/Screen"; // 화면 틀과 제목
import { Segment } from "../../../components/Segment"; // 여럿 가운데 하나
import { SetQuestion } from "../../../components/SetQuestion"; // 세트 재고의 단위 질문
import { errorText, get, isCode, send } from "../../../lib/api.ts"; // 서버와 주고받기
import { clearDraft, loadDraft, saveDraft } from "../../../lib/draft.ts"; // 적던 내용 보관
import { count } from "../../../lib/format.ts"; // "1,200개"
import { answered } from "../../../lib/setUnits.ts"; // 세트 답과 표시
import { changes, clashes, draftSetHint, isFromFile, isTwin, missing, nextSpot, openSpot, resumeSpot, savedFor, toRows, withBlank, type DraftRow, type Field, type Spot } from "../../../lib/start.ts"; // 적는 순서
import type { ConflictDetails, Day, Me, Product } from "../../../lib/types.ts"; // 서버가 주는 값의 모양
import { useGet } from "../../../lib/useGet.ts"; // 서버에서 읽기
import { keepTold } from "../../order/Told"; // 다음 화면에 넘길 말
import s from "./page.module.css"; // 이 화면의 모양

const UNITS = [
  { value: 1 as const, label: "하루" },
  { value: 7 as const, label: "일주일" },
  { value: 30 as const, label: "한 달" },
]; // 판매량을 말하는 기간
const unitText = (unit: number) => UNITS.find((u) => u.value === unit)!.label; // 7 → "일주일"

// 파는 상품 적기. 저장한 상품과 적던 내용을 읽은 뒤 시작한다. ?more=1이면 첫 설정 뒤에 새 상품만 더한다
export default function StartProductsPage({ searchParams }: { searchParams: Promise<{ more?: string }> }) {
  const more = !!use(searchParams).more; // 새 상품만 더하는지
  const me = useGet<Me>("/api/me"); // 누구의 내용인지
  const saved = useGet<{ products: Product[] }>("/api/products"); // 이미 저장한 상품
  if (me.data && saved.data) return <Form key={me.data.today} me={me.data} products={saved.data.products} more={more} />;
  return (
    <Loading
      error={me.error ?? saved.error}
      onRetry={() => {
        me.reload();
        saved.reload();
      }}
    />
  );
}

// 적는 화면. 줄은 제자리에 두고 적는 칸만 이름 → 파는 양 → 재고 → 다음 줄로 옮긴다
function Form({ me, products, more }: { me: Me; products: Product[]; more: boolean }) {
  const router = useRouter();
  const box = more ? "more-products" : "start-products"; // 보관함 이름. 첫 설정과 섞이지 않게 나눈다
  const [rows, setRows] = useState(() => {
    const kept = loadDraft<{ day: Day; rows: DraftRow[] }>(me.account_key, box); // 적던 것이 있으면 그것부터
    if (!kept?.rows) return toRows(more ? [] : products, me.today);
    return kept.day === me.today ? kept.rows : kept.rows.map((r) => ({ ...r, stock: "" })); // 재고는 날마다 달라서 전에 센 것은 비운다
  });
  const [spot, setSpot] = useState(() => resumeSpot(rows)); // 지금 적는 칸
  const [odd, setOdd] = useState<{ at: number; days: number }>(); // 재고가 너무 많아 보이는 줄
  const [notice, setNotice] = useState(""); // 버튼 위에 보일 말
  const list = useRef<HTMLDivElement>(null); // 상품 줄 묶음

  const { at, f } = spot; // 적는 줄과 칸
  const row = rows[at]; // 적는 줄
  const name = row.name.trim() || `${at + 1}번째 상품`; // 부를 이름
  const twin = isTwin(rows, at); // 앞에 같은 이름이 있는지
  const taken = more ? clashes(row, products, me.today) : isFromFile(row, products); // 이미 파는 상품인지
  const asking = f === "stock" && odd?.at === at; // "100일치예요. 맞나요?"를 묻는 중인지
  const done = rows.filter((r, i) => r.name.trim() && !missing(rows, i)).length; // 다 적은 상품 수
  const over = f === "name" && !row.name.trim() && !missing(rows, at); // 맨 아래 빈 줄에 있는지
  const rest = rows.some((_, i) => missing(rows, i)); // 덜 적은 줄이 있는지

  const old = savedFor(row, products); // 화면을 열었을 때의 상품
  const stockUnit = old?.set_rule?.unit ?? row.setAnswer?.unit; // 지금 적는 재고의 단위
  const needsAnswer = (draft: DraftRow, saved = savedFor(draft, products)) => { // 센 재고에 아직 답이 필요한지
    const hint = draftSetHint(draft, saved); // 이름에 적힌 한 세트의 개수
    return draft.stock !== "" && hint !== undefined && !answered(hint, draft.setAnswer); // 비운 재고는 나중에 센다
  };
  const focusName = (i: number) => list.current?.querySelectorAll<HTMLInputElement>(`input.${s.name}`)[i]?.focus(); // 이름 칸으로 옮겨 자판을 연다

  // 처음 온 사람은 바로 이름을 적게 한다. 자판이 뜨는지는 휴대폰마다 다르다
  useEffect(() => {
    if (spot.at === 0 && spot.f === "name") focusName(0);
    // eslint-disable-next-line react-hooks/exhaustive-deps -- 화면이 열릴 때 한 번만 한다
  }, []);

  // 적는 줄이 숫자판이나 자판에 가리지 않게 한다
  useEffect(() => {
    list.current?.children[at]?.scrollIntoView({ block: "nearest" });
  }, [at, f]);

  // 적은 내용을 바꾸고 이 기기에도 남긴다
  function change(next: DraftRow[]) {
    setRows(next);
    saveDraft(me.account_key, box, { day: me.today, rows: next });
    setNotice("");
  }

  // 지금 줄의 칸을 바꾼다
  function write(part: Partial<DraftRow>, i = at) {
    if (odd?.at === i) setOdd(undefined); // 고쳤으면 다시 묻지 않는다
    change(withBlank(rows.map((r, j) => (j === i ? { ...r, ...part } : r))));
  }

  // 적는 칸을 옮긴다
  function go(to: Spot) {
    setSpot(to);
    if (to.f === "name") focusName(to.at); // 자판을 연다
    else (document.activeElement as HTMLElement | null)?.blur(); // 자판을 닫는다
  }

  // 판매량을 말하는 기간을 바꾼다. 아직 이름이 없는 줄도 함께 바꿔 다음 상품에서 다시 고르지 않게 한다
  function pickUnit(unit: DraftRow["unit"]) {
    change(rows.map((r, i) => (i === at || !r.name.trim() ? { ...r, unit } : r)));
  }

  // 이 줄을 지운다. 이미 저장한 상품은 서버에서도 그만 팔기로 한다
  async function erase() {
    try {
      if (row.id) await send("POST", `/api/products/${row.id}/stop`);
      const next = withBlank(rows.filter((_, i) => i !== at)); // 남은 줄
      change(next);
      setOdd(undefined);
      go(openSpot(next));
    } catch (e) {
      setNotice(errorText(e)); // 못 지웠으면 줄을 그대로 둔다
    }
  }

  // '다음'. 다 적었으면 저장한다
  function next() {
    if (asking) {
      const sure = rows.map((r, i) => (i === at ? { ...r, sure: r.stock } : r)); // 맞다고 답했다
      change(sure);
      setOdd(undefined);
      return save(sure); // 저장하다가 물은 것이라 이어서 저장한다
    }
    if (over && !rest) return save(rows);
    go(nextSpot(rows, spot));
  }

  // 달라진 것만 서버에 보내고 다음 화면으로 간다
  async function save(list: DraftRow[]) {
    setNotice("");
    try {
      const unanswered = list.findIndex((r) => needsAnswer(r)); // 아직 답하지 않은 재고
      if (unanswered >= 0) return go({ at: unanswered, f: "stock" }); // 그 줄에서 같이 적는다
      const { products: now } = await get<{ products: Product[] }>("/api/products"); // 지금 저장된 것과 견준다
      const fresh = list.map((r) => { // 예전 단위로 적은 값은 지운다
        const previous = savedFor(r, products); // 적기 시작할 때 본 상품
        const latest = savedFor(r, now); // 방금 다시 읽은 상품
        const changed = r.stock !== "" && previous && previous.set_rule?.unit !== latest?.set_rule?.unit; // 다시 세어야 하는 줄
        return changed ? { ...r, stock: "", sure: undefined, setAnswer: undefined } : r; // 다른 칸은 그대로 둔다
      });
      if (fresh.some((r, i) => r !== list[i])) { // 바뀐 단위의 기록을 서버에서 다시 읽는다
        change(fresh); // 화면을 다시 열어도 예전 숫자가 남지 않는다
        return setNotice("재고 단위가 바뀌었어요. 화면을 다시 열고 새 단위로 세어 주세요."); // 새 단위를 안내한다
      }
      const same = list.findIndex((r) => (more ? clashes(r, now, me.today) : isFromFile(r, now))); // 그 사이 다른 기기에서 넣었을 수도 있어 한 번 더 본다
      if (same >= 0) {
        go({ at: same, f: "name" });
        return setNotice(`${list[same].name.trim()}, 이미 있는 상품이에요. 다른 이름으로 적어 주세요`);
      }
      const { again, edits, counts, adds } = changes(list, now, me.today);
      try {
        for (const e of edits) await send("PATCH", `/api/products/${e.id}`, e.body); // 이름과 판매량
        if (counts.length) await send("POST", "/api/stock/counts", { items: counts }); // 재고
        for (const id of again) await send("POST", `/api/products/${id}/restart`); // 지웠던 상품을 다시 적었다. 다 고친 뒤에 켜야 중간에 끊겨도 다시 누를 수 있다
        if (adds.length) await send("POST", "/api/products", { items: adds }); // 새 상품
      } catch (e) {
        if (!isCode(e, "UNUSUAL_STOCK")) throw e; // 다른 문제는 아래에서 알린다
        const [bad] = e.details as ConflictDetails["UNUSUAL_STOCK"]; // 너무 많아 보이는 첫 줄
        const label = bad.product_id ? now.find((p) => p.id === bad.product_id)?.name : adds[bad.index ?? 0].name; // 그 상품의 이름
        const i = list.findIndex((r) => (r.id !== undefined && r.id === bad.product_id) || r.name.trim() === label); // 몇 번째 줄인지
        setOdd({ at: i, days: bad.days });
        return go({ at: i, f: "stock" }); // 그 줄에서 바로 묻는다
      }
      clearDraft(me.account_key, box); // 서버에 저장했으니 지운다
      if (more) {
        keepTold({ text: `새 상품 ${count(list.filter((r) => r.name.trim()).length)}를 더했어요` });
        return router.replace("/products"); // '뒤로'를 눌러도 다 적은 화면으로 돌아오지 않는다
      }
      router.push(me.workspace.lead_days === null ? "/start/lead" : "/start/result"); // 이미 답한 것은 다시 묻지 않는다
    } catch (e) {
      setNotice(errorText(e));
    }
  }

  // 버튼에 무엇을 적어야 하는지 보여 준다. [글자, 누를 수 있는지]
  function cta(): [string, boolean] {
    if (asking) return [`맞아요, ${count(Number(row.stock), stockUnit)}예요`, true];
    if (twin) return ["이미 적은 상품이에요", false];
    if (taken) return ["이미 있는 상품이에요", false];
    if (over && !rest) return done ? [more ? `${count(done)} 더하기` : `${count(done)}로 계산하기`, true] : ["상품 이름을 적어 주세요", false];
    if (f === "name") return row.name.trim() || over ? ["다음", true] : ["상품 이름을 적어 주세요", false];
    if (f === "sold") return Number(row.sold) > 0 ? ["다음", true] : ["몇 개 팔리는지 적어 주세요", false];
    if (needsAnswer(row, old)) return ["재고를 세는 단위를 골라 주세요", false];
    return row.stock === "" ? [old?.stock ? "다음" : "재고는 나중에 셀게요", true] : ["다음", true];
  }
  const [label, ready] = cta();

  const foot = (
    <>
      {/* 파는 양을 적을 때만 기간을 고른다 */}
      {f === "sold" && (
        <>
          <p className={s.hint}>여러 곳에서 팔면 합쳐서 적어 주세요</p>
          <Segment label="판매 기간" options={UNITS} value={row.unit} onChange={pickUnit} />
        </>
      )}
      {/* 숫자를 적을 때만 숫자판을 연다. 이름은 휴대폰 자판으로 적는다 */}
      {f !== "name" && (
        <div>
          <NowLine name={`${name} ${f === "sold" ? "판매" : "재고"}`} text={row[f] === "" ? "자료 없음" : count(Number(row[f]), stockUnit)} />
          <NumberPad key={`${at}${f}`} value={row[f]} maxLength={5} onChange={(v) => write({ [f]: v })} />
        </div>
      )}
      {notice && <Notice tone="hot" text={notice} />}
      <Button disabled={!ready} onClick={next}>
        {label}
      </Button>
    </>
  );

  return (
    <Screen progress={more ? undefined : 40} onBack={more ? () => router.replace("/products") : products.some((p) => p.status === "active") ? undefined : () => router.replace("/start")} right={row.name.trim() ? { label: "지우기", onClick: erase } : undefined} foot={foot}>
      <Heading title={more ? "새 상품을 적어 주세요" : "파는 상품을 적어 주세요"} sub="재고는 아직 안 보낸 주문을 빼고 적어 주세요" />
      <div ref={list} className={s.list}>
        {rows.map((r, i) => {
          const on = i === at; // 지금 적는 줄인지
          const showExample = on && !done; // 완성한 상품이 없을 때 지금 적는 줄에만 예시를 보여 준다
          const who = r.name.trim() || `${i + 1}번째 상품`; // 이름표에 쓸 이름
          const is = (field: Field) => on && f === field; // 지금 적는 칸인지
          const saved = savedFor(r, products); // 이전에 적은 상품
          const kept = saved?.stock; // 칸을 비우면 전에 센 재고로 계산한다
          const hint = draftSetHint(r, saved); // 답을 새로 받아야 하는지
          const unit = saved?.set_rule?.unit ?? r.setAnswer?.unit; // 재고를 세는 단위
          const sold = r.sold ? count(Number(r.sold), unit) : ""; // 적은 판매량. 재고와 같은 단위다
          const stock = r.stock ? count(Number(r.stock), unit) : kept ? count(kept.expected, unit) : ""; // 화면에 보일 재고
          return (
            <div key={i}>
              <div className={on ? `${s.item} ${s.on}` : s.item}>
              <div className={s.left}>
                {/* 상품 이름. 엔터를 눌러도 '다음'과 같다 */}
                {/* 이름 예시는 빈 칸에서만 보이고 이름표와 입력값은 그대로 둔다 */}
                <input
                  className={is("name") ? `${s.name} ${s.now}` : s.name}
                  aria-label={`${i + 1}번째 상품 이름`}
                  autoComplete="off"
                  enterKeyHint="next"
                  maxLength={100}
                  placeholder={showExample ? "예: 텀블러 검정" : "상품 이름"}
                  value={r.name}
                  onFocus={() => setSpot({ at: i, f: "name" })}
                  onChange={(e) => write({ name: e.target.value, setAnswer: undefined }, i)}
                  onKeyDown={(e) => e.key === "Enter" && !e.nativeEvent.isComposing && ready && next()}
                />
                {/* 파는 양 */}
                {(on || r.name.trim()) && (
                  <button type="button" className={is("sold") ? `${s.sold} ${s.now}` : s.sold} aria-pressed={is("sold")} aria-label={`${who} 파는 양, ${sold ? `${unitText(r.unit)}에 ${sold}` : "아직 안 적음"}`} onClick={() => go({ at: i, f: "sold" })}>
                    {/* 재고가 너무 많아 보이면 이 자리에서 묻는다 */}
                    {/* 빈 판매량 칸의 예시는 화면 읽기 이름표에서 뺀다 */}
                    {odd?.at === i ? <span className={s.odd}>{odd.days}일치예요. 맞나요?</span> : showExample && !sold ? <span className={s.example}>예: 일주일에 70개 팔려요</span> : `${unitText(r.unit)}에 ${sold || "몇 개"} ${sold ? "팔려요" : "팔려요?"}`}
                  </button>
                )}
              </div>
              {/* 재고 */}
              {(on || r.name.trim()) && (
                <button type="button" className={is("stock") ? `${s.stock} ${s.now}` : s.stock} aria-pressed={is("stock")} aria-label={`${who} 재고, ${stock || "아직 안 셌어요"}`} onClick={() => go({ at: i, f: "stock" })}>
                  {/* 재고를 적었거나 전에 센 값이 있으면 그 값을 보여 준다 */}
                  {stock || (showExample ? <span className={s.none}>예: 재고 50개</span> : <span className={is("stock") ? undefined : s.none}>{on || !sold ? "재고 몇 개" : "아직 안 셌어요"}</span>)}
                </button>
              )}
              </div>
              {is("stock") && hint !== undefined && <SetQuestion hint={hint} value={r.setAnswer} onChange={(setAnswer) => write({ setAnswer }, i)} />}
            </div>
          );
        })}
      </div>
    </Screen>
  );
}
