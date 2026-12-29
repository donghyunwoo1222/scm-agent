"use client"; // 적는 값을 기억해야 해서 브라우저에서 돈다

import { useRouter } from "next/navigation"; // 화면을 옮기는 도구
import { useState } from "react"; // 화면이 기억하는 값
import { Button } from "../../../components/Button"; // 버튼
import { daysBody, useArrival, WeekendRow, type Days } from "../../../components/DaysSheet"; // 걸리는 날 부품
import { Notice } from "../../../components/Notice"; // 알림 줄
import { NumberPad } from "../../../components/NumberPad"; // 숫자판
import { Heading, Loading, Screen } from "../../../components/Screen"; // 화면 틀
import { errorText, send } from "../../../lib/api.ts"; // 서버와 주고받기
import { clearDraft, loadDraft, saveDraft } from "../../../lib/draft.ts"; // 적던 내용 보관
import { arrive } from "../../../lib/format.ts"; // "오늘 주문하면 ..."
import type { Me } from "../../../lib/types.ts"; // 서버가 주는 값의 모양
import { useGet } from "../../../lib/useGet.ts"; // 서버에서 읽기
import s from "./page.module.css"; // 이 화면의 모양

const DRAFT = "start-lead"; // 보관함 이름

// 며칠 만에 와요. 저장한 답을 읽은 뒤 시작한다
export default function StartLeadPage() {
  const { data, error, reload } = useGet<Me>("/api/me"); // 저장한 답
  return data ? <Form me={data} /> : <Loading error={error} onRetry={reload} />;
}

// 적는 화면. 도착일은 서버가 세고 여기서는 보여 주기만 한다
function Form({ me }: { me: Me }) {
  const router = useRouter();
  const { lead_days, count_weekends, delivers_weekend } = me.workspace; // 저장한 답
  // 적던 것이 있으면 그것부터. 0일은 아직 안 적은 것이다
  const [days, setDays] = useState<Days>(() => loadDraft<Days>(me.account_key, DRAFT) ?? { lead_days: lead_days ?? 0, count_weekends, delivers_weekend });
  const [notice, setNotice] = useState(""); // 버튼 위에 보일 말
  const { data: arrival, error } = useArrival(days); // 오늘 주문하면 오는 날

  // 답을 바꾸고 이 기기에도 남긴다
  function change(next: Days) {
    setDays(next);
    saveDraft(me.account_key, DRAFT, next);
    setNotice("");
  }

  // 저장하고 첫 제안으로 간다
  async function next() {
    try {
      await send("PATCH", "/api/workspace", daysBody(days)); // 고르지 않은 것은 보내지 않아 "앱이 채운 값"으로 남는다
      clearDraft(me.account_key, DRAFT);
      router.push("/start/result");
    } catch (e) {
      setNotice(errorText(e));
    }
  }

  // 큰 숫자 아래에 보일 말
  const caption = !days.lead_days ? "숫자만 눌러 주세요" : arrival ? arrive(arrival.arrival_on, arrival.ordered_on) : error ? errorText(error) : " ";

  const foot = (
    <>
      {/* 날수가 바뀌면 주말을 세는 방법은 서버가 다시 정한다 */}
      <NumberPad value={days.lead_days ? String(days.lead_days) : ""} maxLength={2} onChange={(v) => change({ ...days, lead_days: Number(v), count_weekends: null })} />
      {notice && <Notice tone="hot" text={notice} />}
      <Button disabled={!days.lead_days} onClick={next}>
        {days.lead_days ? "다음" : "며칠 걸리는지 적어 주세요"}
      </Button>
    </>
  );

  return (
    <Screen progress={52} onBack={history.length > 1 ? () => router.back() : undefined} foot={foot}>
      <Heading title={"주문하면 보통\n며칠 만에 와요?"} sub="거래처마다 다르면 가장 늦는 곳으로 적어 주세요" />
      {/* 화면에 하나뿐인 큰 숫자 */}
      <div className={s.big} aria-live="polite">
        <span className={days.lead_days ? s.days : `${s.days} ${s.none}`}>{days.lead_days ? `${days.lead_days}일` : "며칠"}</span>
        <span className={s.caption}>{caption}</span>
      </div>
      <WeekendRow days={days} arrival={arrival} onChange={change} />
    </Screen>
  );
}
