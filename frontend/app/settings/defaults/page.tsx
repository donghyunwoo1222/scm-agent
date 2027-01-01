"use client"; // 직접 고른 계산값을 기억한다

import { useRouter } from "next/navigation"; // 화면 옮기기
import { useState } from "react"; // 화면이 기억하는 값
import { Button } from "../../../components/Button"; // 저장 버튼
import { DaysSheet, daysBody, type Days } from "../../../components/DaysSheet"; // 걸리는 날 고르기
import { Notice } from "../../../components/Notice"; // 오류 안내
import { Row } from "../../../components/Row"; // 계산값 한 줄
import { Heading, Loading, Screen, Section } from "../../../components/Screen"; // 화면 틀
import { Segment } from "../../../components/Segment"; // 몇 가지에서 한 값 고르기
import { errorText, send } from "../../../lib/api.ts"; // 서버에 보내기
import { SPAN_TEXT } from "../../../lib/format.ts"; // 며칠치인지 읽기
import type { AccountSummary, Me } from "../../../lib/types.ts"; // 서버 답의 모양
import { useGet } from "../../../lib/useGet.ts"; // 서버에서 읽기
import { WithdrawalChoice } from "../Withdrawal"; // 로그인 뒤 복구를 먼저 묻는다

const LEAD_START = 1; // [임시] 걸리는 날이 비어 있으면 창에서 1일부터 고른다
const SPANS = [7, 14, 30].map((value) => ({ value, label: SPAN_TEXT[value] })); // 얼마나 살지 고르는 값
const SAFETY = [1, 3, 7].map((value) => ({ value, label: `${value}일` })); // 늦게 올 때 여유

// 새로 고른 칸만 직접 고른 값으로 표시한다
function sourceOf(saved: AccountSummary["defaults"]["lead_days"], picked: boolean) {
  if (picked || saved.source === "user") return "직접 고른 값";
  return saved.value === null ? undefined : "앱이 채운 값"; // 값이 없으면 출처도 없다
}

export default function SettingsDefaults() {
  const router = useRouter(); // 설정으로 돌아가기
  const me = useGet<Me>("/api/me"); // 포장과 배송에 쓰는 주말 설정
  const account = useGet<AccountSummary>(me.data && !me.data.withdrawal ? "/api/account" : null); // 계산 기본값과 출처
  const [lead, setLead] = useState<Days>(); // 새로 고른 걸리는 날
  const [span, setSpan] = useState<number>(); // 새로 고른 며칠치
  const [safety, setSafety] = useState<number>(); // 새로 고른 여유
  const [open, setOpen] = useState(false); // 걸리는 날 창
  const [failed, setFailed] = useState(""); // 저장하지 못한 이유
  if (me.data?.withdrawal) return <WithdrawalChoice withdrawal={me.data.withdrawal} />; // 먼저 답해야 한다
  if (!me.data || !account.data) return <Loading error={me.error ?? account.error} onRetry={() => { me.reload(); account.reload(); }} />; // 먼저 저장된 값을 읽는다

  const { lead_days, span_days, safety_days } = account.data.defaults; // 저장된 값과 출처
  const wait = lead?.lead_days ?? lead_days.value; // 보이는 걸리는 날
  const edited = !!lead || span !== undefined || safety !== undefined; // 고쳐서 보낼 값이 있는지

  // 안 건드린 칸의 출처는 그대로 둔다
  async function save() {
    setFailed(""); // 지난 오류를 지운다
    try {
      await send("PATCH", "/api/workspace", { ...lead && daysBody(lead), span_days: span, safety_days: safety }); // 바꾼 값만 보낸다
      router.push("/settings"); // 저장한 뒤 돌아간다
    } catch (e) {
      setFailed(errorText(e)); // 같은 값으로 다시 저장할 수 있다
    }
  }

  return (
    <Screen onBack={() => router.push("/settings")} foot={<Button disabled={!edited} onClick={save}>{edited ? "저장하기" : "바꾼 값이 없어요"}</Button>}>
      <Heading title="계산 기본값" />
      {/* 세 가지 계산값의 출처를 각각 보여 준다 */}
      <Row title="며칠 만에 와요?" right={wait === null ? "자료 없음" : `${wait}일`} rightNote={sourceOf(lead_days, !!lead)} onClick={() => setOpen(true)} />
      <Section>한 번에 며칠치를 사요?</Section>
      <Row title="살 양" right={`${span ?? span_days.value}일`} rightNote={sourceOf(span_days, span !== undefined)} />
      <Segment label="살 양" options={SPANS} value={span ?? span_days.value} onChange={setSpan} />
      <Section>며칠치 더 챙겨요?</Section>
      <Row title="여유" right={`${safety ?? safety_days.value}일`} rightNote={sourceOf(safety_days, safety !== undefined)} />
      <Segment label="여유" options={SAFETY} value={safety ?? safety_days.value} onChange={setSafety} />
      {failed && <Notice tone="hot" text={failed} />}
      {open && (
        <DaysSheet leadDays={wait ?? LEAD_START} countWeekends={lead ? lead.count_weekends : me.data.workspace.count_weekends} deliversWeekend={lead ? lead.delivers_weekend : me.data.workspace.delivers_weekend} onSave={(days) => { setLead(days); setOpen(false); }} onClose={() => setOpen(false)} />
      )}
    </Screen>
  );
}
