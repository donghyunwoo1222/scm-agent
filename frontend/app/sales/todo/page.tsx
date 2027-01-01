"use client"; // 답을 기억해야 해서 브라우저에서 돈다

import { useRouter } from "next/navigation"; // 화면 옮기기
import { useEffect, useState } from "react"; // 화면이 기억하는 값
import { Button } from "../../../components/Button"; // 버튼
import { Notice } from "../../../components/Notice"; // 알림 줄
import { NowLine, NumberPad } from "../../../components/NumberPad"; // 숫자판
import { EntryRow, Row } from "../../../components/Row"; // 한 줄, 눌러서 적는 줄
import { Heading, Loading, Screen, Section } from "../../../components/Screen"; // 화면 틀
import c from "../../../components/stock.module.css"; // 재고 화면들의 모양
import { errorText, isCode, send } from "../../../lib/api.ts"; // 서버에 보내기
import { count, fullName, monthDay, SHOP, signed } from "../../../lib/format.ts"; // 문장
import { guard } from "../../../lib/guard.ts"; // 두 번 누름 막기
import { asksOf, countedText, dayBody, dayText, dayTold, returnsBody, returnsTold, type Got } from "../../../lib/todo.ts"; // 확인할 것의 규칙
import type { Answered, Todo, TodoDay, TodoItem, TodoResell, TodoReturn } from "../../../lib/types.ts"; // 서버가 주는 값의 모양
import { useGet } from "../../../lib/useGet.ts"; // 서버에서 읽기
import s from "../../order/order.module.css"; // 주문 화면들의 모양

const SHOWN = 5; // 상품은 이만큼만 보여 준다
type Save = (path: "returns" | "days" | "resell", body: unknown, told: string) => Promise<void>; // 답을 저장하는 일
type Told = { text: string; batch?: string }; // 방금 한 답과, 되돌릴 때 쓸 번호

// 확인할 것. 한 화면에 하나씩 묻고, 답할 때마다 저장해서 중간에 닫아도 답한 것은 남는다
export default function TodoPage() {
  const router = useRouter(); // 화면 옮기기
  const { data, error, reload } = useGet<Todo>("/api/sales/todo");
  const [fresh, setFresh] = useState<Todo | null>(null); // 답한 뒤 서버가 다시 준 것
  const [each, setEach] = useState(false); // 반품을 상품마다 물을지
  const [later, setLater] = useState<string[]>([]); // 나중에 하겠다고 한 것
  const [told, setTold] = useState<Told | null>(null); // 방금 한 답
  const [failed, setFailed] = useState(""); // 저장하지 못한 이유
  const todo = fresh ?? data; // 지금 물을 것
  const asks = todo ? asksOf(todo, each) : []; // 남은 질문
  const ask = asks.find((a) => !later.includes(a.key)); // 지금 물을 것

  // 질문이 바뀌면 화면 읽기 프로그램이 새 제목부터 읽는다
  useEffect(() => {
    const title = document.querySelector<HTMLElement>("main h1"); // 질문
    title?.setAttribute("tabindex", "-1");
    title?.focus();
  }, [ask?.key]);

  if (!todo) return <Loading error={error} onRetry={reload} />;

  // 답을 저장하고 다음 질문으로 간다
  const save: Save = async (path, body, text) => {
    setFailed("");
    try {
      const done = await send<Answered>("POST", `/api/sales/todo/${path}`, body);
      setFresh(done.todo);
      setTold({ text, batch: done.batch_id });
    } catch (e) {
      if (isCode(e, "TODO_CHANGED")) {
        setFresh(null); // 다른 기기에서 바뀌었다. 새로 읽은 것을 묻는다
        reload();
      }
      setFailed(errorText(e));
    }
  };

  // 방금 한 답을 되돌린다. 그 질문을 다시 묻는다
  async function undo() {
    setFailed("");
    try {
      setFresh((await send<{ todo: Todo }>("POST", `/api/sales/todo/${told!.batch}/undo`)).todo);
      setTold(null);
    } catch (e) {
      setFailed(errorText(e));
    }
  }

  const skip = () => setLater([...later, ask!.key]); // 다음에 다시 묻는다
  const notice = (told || failed) && (
    <div className={s.told}>
      {told && <Notice text={told.text} action={told.batch ? { label: "되돌리기", onClick: () => guard.run(undo) } : undefined} />}
      {failed && <Notice tone="hot" text={failed} />}
    </div>
  );
  const back = () => (history.length > 1 ? router.back() : router.replace("/products")); // 앞 화면으로

  if (!ask) {
    return (
      <Screen compact title="확인할 것" onBack={back} foot={<Button onClick={() => router.replace("/")}>오늘 화면으로</Button>}>
        {notice}
        <Heading title={asks.length ? "나머지는 나중에\n확인해 주세요" : "모두 확인했어요"} sub={asks.length ? "상품 메뉴에 남겨 둘게요" : undefined} />
      </Screen>
    );
  }
  const common = { onSave: save, onSkip: skip, onBack: back, notice }; // 질문마다 함께 쓰는 것
  if (ask.type === "all") return <All key={ask.key} rows={ask.rows} {...common} onEach={() => setEach(true)} />;
  if (ask.type === "one") return <One key={ask.key} row={ask.row} {...common} />;
  if (ask.type === "resell") return <Resell key={ask.key} row={ask.row} {...common} />;
  return <OnDay key={`${ask.key} ${ask.day.items.map((i) => i.count_id)}`} day={ask.day} {...common} />; // 다른 기기에서 다시 세면 묻는 상품이 달라지므로 처음부터 적는다
}

type Props = { onSave: Save; onSkip: () => void; onBack: () => void; notice: React.ReactNode }; // 질문 화면이 받는 것

// 고르는 답 하나. right는 재고가 어떻게 바뀌는지. 보기만 하는 상품 줄과 달리 화살표가 있다
type Choice = { title: string; note?: string; right?: string; onClick: () => unknown };
const Choices = ({ list }: { list: Choice[] }) => list.map((o) => <Row key={o.title} {...o} rightTone={o.right?.startsWith("그") ? "sub" : "ac"} onClick={() => guard.run(o.onClick)} />);

// 어느 상품을 묻는지 몇 개만 보여 준다
function Items({ title, rows, right }: { title: string; rows: TodoItem[]; right: (row: TodoItem) => string }) {
  return (
    <>
      <Section>{title}</Section>
      {rows.slice(0, SHOWN).map((r, i) => (
        <Row key={i} title={fullName(r)} right={right(r)} />
      ))}
      {rows.length > SHOWN && <p className={c.empty}>이 밖에 {count(rows.length - SHOWN)}가 더 있어요</p>}
    </>
  );
}

const Later = ({ onSkip }: { onSkip: () => void }) => (
  <Button kind="quiet" onClick={onSkip}>
    나중에 할게요
  </Button>
); // 모르면 넘어가는 버튼

// 그만 판 상품이 그 뒤에 팔렸을 때
function Resell({ row, onSave, onSkip, onBack, notice }: Props & { row: TodoResell }) {
  const name = fullName(row); // 상품 이름
  const say = (yes: boolean, told: string) => onSave("resell", { product_id: row.product_id, yes }, told); // 답을 저장한다
  return (
    <Screen compact title="확인할 것" onBack={onBack} foot={<Later onSkip={onSkip} />}>
      {notice}
      <Heading
        title={
          <>
            {name}
            {"\n"}
            <em>{count(row.qty, row.stock_unit)}</em> 팔렸어요. 다시 파나요?
          </>
        }
        sub={`${monthDay(row.stopped_on)}에 그만 판 상품이에요`}
      />
      <Choices
        list={[
          { title: "네, 다시 팔아요", note: "주문할 때를 다시 알려 드려요", onClick: () => say(true, `${name}, 다시 팔아요`) },
          { title: "아니요, 안 팔아요", note: "또 팔려도 다시 묻지 않아요", onClick: () => say(false, `${name}, 계속 안 팔아요`) },
        ]}
      />
    </Screen>
  );
}

// 반품과 교환을 한 번에 묻기. 처음 파일에는 한 달 치가 한꺼번에 나온다
function All({ rows, onEach, onSave, onSkip, onBack, notice }: Props & { rows: TodoReturn[]; onEach: () => void }) {
  const got: Got = { good: 0, inCount: true }; // 셀 때 이미 넣었다
  const word = (r: TodoItem) => ((r as TodoReturn).kind === "return" ? "반품" : "교환"); // 무엇인지
  return (
    <Screen compact title="확인할 것" onBack={onBack} foot={<Later onSkip={onSkip} />}>
      {notice}
      <Heading title={"재고를 셀 때\n반품도 넣어 세었나요?"} sub={`반품·교환 상품 ${count(rows.length)}, ${countedText(rows)}`} />
      <Choices
        list={[
          { title: "네, 모두 넣었어요", note: "재고는 그대로 둬요", onClick: () => onSave("returns", returnsBody(rows, got), returnsTold(rows, got)) },
          { title: "상품마다 달라요", note: "하나씩 물어볼게요", onClick: onEach },
        ]}
      />
      <Items title="파일에 있던 반품과 교환" rows={rows} right={(r) => `${word(r)} ${count(r.qty, r.stock_unit)}`} />
    </Screen>
  );
}

// 상품 하나의 반품이나 교환
function One({ row, onSave, onSkip, onBack, notice }: Props & { row: TodoReturn }) {
  const [typing, setTyping] = useState(false); // 수를 직접 적는 중인지
  const { qty, kind } = row; // 물은 수, 반품인지 교환인지
  const all = count(qty); // "3개"
  const say = (got: Got) => onSave("returns", returnsBody([row], got), returnsTold([row], got)); // 답을 저장한다
  if (typing) return <Typing row={row} onBack={() => setTyping(false)} onSay={say} notice={notice} />;

  const wrote = { title: kind === "return" ? "일부만 팔 수 있어요" : "수가 달라요", note: "몇 개인지 적을게요", onClick: () => setTyping(true) };
  const same = "그대로"; // 재고가 안 바뀐다
  const list: Choice[] =
    kind === "return"
      ? [
          { title: qty > 1 ? `${all} 모두 팔 수 있어요` : "네, 팔 수 있어요", right: signed(qty), onClick: () => say({ good: qty }) },
          ...(qty > 1 ? [wrote] : []), // 1개면 일부가 없다
          { title: "못 팔아요", right: same, onClick: () => say({ good: 0 }) },
          { title: "재고 셀 때 이미 넣었어요", right: same, onClick: () => say({ good: 0, inCount: true }) },
        ]
      : [
          { title: "돌아온 것도 팔 수 있어요", note: `${all} 보내고 ${all} 돌아왔어요`, right: same, onClick: () => say({ good: qty, sent: qty }) },
          { title: "돌아온 것은 못 팔아요", note: `새로 보낸 ${all}만 빼요`, right: signed(-qty), onClick: () => say({ good: 0, sent: qty }) },
          wrote,
          { title: "재고 셀 때 이미 넣고 뺐어요", right: same, onClick: () => say({ good: 0, sent: 0, inCount: true }) },
        ];
  return (
    <Screen compact title="확인할 것" onBack={onBack}>
      {notice}
      <Heading
        title={
          <>
            {fullName(row)}
            {"\n"}
            {kind === "return" ? "돌아온 " : "교환한 "}
            <em>{all}</em>, 다시 팔 수 있나요?
          </>
        }
        sub={`${countedText([row])}에 더하거나 빼요`}
      />
      <Choices list={[...list, { title: "아직 안 왔어요", note: "나중에 다시 물어볼게요", onClick: onSkip }]} />
    </Screen>
  );
}

// 몇 개인지 직접 적기. 교환은 새로 보낸 수와 다시 팔 수 있는 수를 함께 적는다
function Typing({ row, onBack, onSay, notice }: { row: TodoReturn; onBack: () => void; onSay: (got: Got) => Promise<void>; notice: React.ReactNode }) {
  const swap = row.kind === "exchange"; // 교환인지
  const [typed, setTyped] = useState({ sent: swap ? String(row.qty) : "0", good: "" }); // 누른 글자
  const [field, setField] = useState<"sent" | "good">("good"); // 적는 칸
  const name = { sent: "새로 보낸 수", good: "다시 팔 수 있는 수" }; // 칸의 이름
  const over = Number(typed.sent) > row.qty || Number(typed.good) > row.qty; // 물은 수보다 많은지
  const empty = typed.good === "" || typed.sent === ""; // 덜 적었는지
  return (
    <Screen
      compact
      title="확인할 것"
      onBack={onBack}
      foot={
        <>
          <NowLine name={name[field]} text={typed[field] === "" ? "몇 개" : count(Number(typed[field]), row.stock_unit)} />
          <NumberPad key={field} value={typed[field]} maxLength={5} onChange={(v) => setTyped({ ...typed, [field]: v })} />
          <Button disabled={over || empty} onClick={() => onSay({ good: Number(typed.good), ...(swap && { sent: Number(typed.sent) }) })}>
            {over ? `${count(row.qty, row.stock_unit)}까지 적을 수 있어요` : empty ? "몇 개인지 적어 주세요" : "저장"}
          </Button>
        </>
      }
    >
      {notice}
      <Heading className={c.listHeading} title={`${fullName(row)}\n${swap ? "교환" : "반품"} ${count(row.qty, row.stock_unit)}`} sub={swap ? "다른 옵션으로 보냈으면 보낸 수에 0을 적고, 보낸 상품을 다시 세어 주세요" : "셀 때 이미 넣은 것은 빼고 적어 주세요"} />
      {(swap ? (["sent", "good"] as const) : (["good"] as const)).map((f) => (
        <EntryRow key={f} id={f} selected={f === field} title={name[f]} right={typed[f] === "" ? "몇 개" : count(Number(typed[f]), row.stock_unit)} rightTone={typed[f] === "" ? "sub" : "ink"} onClick={() => setField(f)} />
      ))}
    </Screen>
  );
}

// 재고를 센 날, 센 뒤에 더 팔렸는지. 파일에 주문 시각이 없을 때만 묻는다
function OnDay({ day, onSave, onSkip, onBack, notice }: Props & { day: TodoDay }) {
  const router = useRouter(); // 화면 옮기기
  const [mode, setMode] = useState<"ask" | "type" | "unsure">("ask"); // 묻기, 적기, 모르겠다고 했을 때
  const [sold, setSold] = useState<Record<number, string>>({}); // 상품마다 더 팔린 수
  const [at, setAt] = useState(day.items[0].product_id); // 적는 상품
  const say = (more: typeof sold) => onSave("days", dayBody(day, more), dayTold(more)); // 답을 저장한다
  const now = day.items.find((i) => i.product_id === at)!; // 적는 상품의 줄

  if (mode === "unsure") {
    const top = day.items.slice(0, SHOWN); // 그날 많이 팔린 것부터
    return (
      <Screen
        compact
        title="확인할 것"
        onBack={() => setMode("ask")}
        foot={
          <>
            <Button onClick={() => router.push(`/count?ids=${top.map((i) => i.product_id).join(",")}`)}>지금 세기</Button>
            <Later onSkip={onSkip} />
          </>
        }
      >
        <Heading title={top.length > 1 ? `많이 팔린 ${count(top.length)}만\n다시 셀까요?` : "다시 한번\n셀까요?"} sub="다시 세면 가장 정확해요" />
        {top.map((i) => (
          <Row key={i.product_id} title={fullName(i)} right={`그날 ${count(i.qty, i.stock_unit)}`} rightTone="sub" />
        ))}
      </Screen>
    );
  }

  if (mode === "type") {
    const over = day.items.some((i) => Number(sold[i.product_id] ?? 0) > i.qty); // 그날 판 것보다 많은지
    const none = !Object.values(sold).some(Number); // 하나도 안 적었는지
    return (
      <Screen
        compact
        title="확인할 것"
        onBack={() => setMode("ask")}
        foot={
          <>
            <NowLine name={fullName(now)} text={sold[at] ? count(Number(sold[at]), now.stock_unit) : "몇 개"} />
            <NumberPad key={at} value={sold[at] ?? ""} maxLength={5} onChange={(v) => setSold({ ...sold, [at]: v })} />
            <Button disabled={over || none} onClick={() => say(sold)}>
              {over ? "그날 팔린 수까지 적을 수 있어요" : none ? "더 팔린 수를 적어 주세요" : "저장"}
            </Button>
          </>
        }
      >
        {notice}
        <Heading title={"센 뒤에 몇 개 더\n팔렸나요?"} sub="더 팔린 상품만 적어 주세요" />
        {day.items.map((i) => {
          const text = sold[i.product_id]; // 적은 수
          const more = Number(text ?? 0) > i.qty; // 너무 많은지
          return <EntryRow key={i.product_id} id={`d${i.product_id}`} selected={i.product_id === at} title={fullName(i)} note={`그날 모두 ${count(i.qty, i.stock_unit)} 팔렸어요`} noteTone={more ? "hot" : "sub"} right={text ? count(Number(text)) : "0개"} rightTone={text ? "ink" : "sub"} onClick={() => setAt(i.product_id)} />;
        })}
      </Screen>
    );
  }

  return (
    <Screen compact title="확인할 것" onBack={onBack} foot={<Later onSkip={onSkip} />}>
      {notice}
      <Heading title={"재고를 센 뒤에\n그날 더 팔렸나요?"} sub={dayText(day)} />
      <Choices
        list={[
          { title: "아니요, 더 안 팔렸어요", onClick: () => say({}) },
          { title: "더 팔린 상품이 있어요", note: "몇 개인지 적을게요", onClick: () => setMode("type") },
          { title: "모르겠어요", onClick: () => setMode("unsure") },
        ]}
      />
      <Items title={`그날 ${SHOP[day.channel]}에서 팔린 상품`} rows={day.items} right={(i) => count(i.qty, i.stock_unit)} />
    </Screen>
  );
}
