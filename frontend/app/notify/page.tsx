"use client"; // 휴대폰의 알림 기능을 다뤄서 브라우저에서 돈다

import { useRouter } from "next/navigation"; // 화면 옮기기
import { use, useEffect, useRef, useState } from "react"; // 주소와 화면이 기억하는 값
import { Button } from "../../components/Button"; // 버튼
import { Icon } from "../../components/Icon"; // 줄이기, 늘리기
import { Notice } from "../../components/Notice"; // 알림 줄
import { Row } from "../../components/Row"; // 목록의 한 줄
import { Heading, Loading, Screen } from "../../components/Screen"; // 화면 틀
import ui from "../../components/ui.module.css"; // 하나씩 줄이고 늘리는 칸의 모양
import { ApiError, errorText, send } from "../../lib/api.ts"; // 서버에 보내기
import { hourText } from "../../lib/format.ts"; // 시각을 말로
import { guard } from "../../lib/guard.ts"; // 두 번 누름 막기
import { cannotText, forgetAsked, isRegistered, readPushState, registerPush, subscribe } from "../../lib/push.ts"; // 이 기기의 알림
import type { Me } from "../../lib/types.ts"; // 서버가 주는 값의 모양
import { useGet } from "../../lib/useGet.ts"; // 서버에서 읽기
import { hasTold, keepTold, ToldLine } from "../order/Told"; // 방금 한 일
import { isIos, type PushState } from "../push-test/push-state"; // 이 기기의 상태
import { WithdrawalChoice } from "../settings/Withdrawal"; // 탈퇴 뒤 복구 선택
import s from "./page.module.css"; // 이 화면의 모양

const FIRST = 7; // 고를 수 있는 가장 이른 시간
const LAST = 20; // 가장 늦은 시간

// 아이폰 홈 화면에 넣는 순서
const STEPS = [
  { title: "1. 공유 버튼을 눌러요", note: "네모에서 화살표가 올라가는 그림이에요" },
  { title: "2. 홈 화면에 추가를 눌러요", note: "안 보이면 목록을 위로 올려요" },
  { title: "3. 새로 생긴 그림을 눌러 열어요", note: "로그인하면 알림을 켤 수 있어요" },
];

// 알림을 받을지 묻는 화면이자 알림 설정
export default function NotifyPage({ searchParams }: { searchParams: Promise<{ from?: string }> }) {
  const fromSettings = use(searchParams).from === "settings"; // 설정에서 들어왔는지
  const router = useRouter(); // 화면 옮기기
  const { data: me, error, reload } = useGet<Me>("/api/me"); // 지금 알림 설정
  const [state, setState] = useState<PushState>(); // 이 기기의 상태. 확인하기 전에는 비어 있다
  const [picked, setPicked] = useState<number | null>(null); // 고른 시간. 안 골랐으면 저장된 시간을 쓴다
  const [failed, setFailed] = useState(""); // 켜지 못한 이유

  const open = useRef(false); // 이 화면이 아직 열려 있는지
  useEffect(() => {
    open.current = true;
    return () => {
      open.current = false; // 떠난 뒤에 늦게 끝난 일이 화면을 옮기지 않게 한다
    };
  }, []);

  useEffect(() => {
    readPushState().then(setState, () => setState("unsupported")); // 서비스 워커를 등록하지 못하면 알림을 받을 수 없다
  }, []);
  if (me?.withdrawal) return <WithdrawalChoice withdrawal={me.withdrawal} />; // 자료를 되살릴지 먼저 묻는다
  if (!me || !state) return <Loading error={error} onRetry={reload} />;

  const { on, hour: saved, public_key, devices } = me.notify;
  const hour = picked ?? saved; // 화면에 보일 시간
  const when = hourText(hour).join(" "); // "아침 9시"
  const here = on && devices > 0 && state === "on" && isRegistered(me.account_key); // 이 기기로 이미 받고 있는지
  const others = on && devices > (here ? 1 : 0); // 다른 기기로도 받고 있는지
  const cannot = public_key ? cannotText(state, navigator.userAgent, isIos(navigator.userAgent, navigator.maxTouchPoints)) : { title: "알림은 아직\n준비 중이에요", sub: "알림이 없어도 모두 쓸 수 있어요" };
  const home = () => router.replace(fromSettings ? "/settings" : "/"); // 열어 본 화면으로

  // 서버에 보내고, 한 일을 오늘 화면에 남기고 돌아간다
  async function save(work: () => Promise<string>) {
    setFailed("");
    try {
      const text = await work(); // 오늘 화면에 보일 말
      if (!open.current) return; // 기다리다 다른 화면으로 갔다
      if (!fromSettings && !hasTold()) keepTold({ text }); // 오늘로 갈 때 방금 한 주문의 '되돌리기'를 우선한다
      home();
    } catch (e) {
      setFailed(e instanceof ApiError ? errorText(e) : "알림을 켜지 못했어요. 조금 뒤 다시 눌러 주세요");
      readPushState().then(setState, () => setState("unsupported")); // 켜다가 멈췄으면 상태가 바뀌었을 수 있다
    }
  }

  const change = (body: { on?: boolean; hour?: number }) => send("PATCH", "/api/notify", body); // 고른 값만 저장

  // 끄거나 '나중에'. 휴대폰의 허용 창은 띄우지 않는다
  async function turnOff() {
    await change({ on: false });
    return on ? "알림을 껐어요. 설정에서 다시 켤 수 있어요" : "알림은 설정에서 켤 수 있어요";
  }

  // 휴대폰의 허용 창을 띄운다. 답하지 않고 떠날 수 있으므로 버튼을 잠그고 기다리지 않는다
  async function ask() {
    const answer = await Notification.requestPermission();
    if (!open.current) return; // 답하기 전에 다른 화면으로 갔다
    guard.release(); // 이미 허용했으면 답이 바로 와서, 방금 누른 것과 겹친 누름으로 보인다
    await guard.run(() => save(() => turnOn(answer)));
  }

  // 켜기: 허용했으면 이 기기를 등록한다
  async function turnOn(answer: NotificationPermission) {
    if (answer !== "granted") return on && devices ? "이 기기에서는 알림을 허용하지 않았어요" : turnOff(); // 다른 기기로 받고 있으면 그대로 둔다
    await registerPush(me!, await subscribe(public_key!));
    await change({ on: true, hour });
    return `${on ? "" : "내일부터 "}${when}에 알려 드릴게요`;
  }

  // 시간만 바꾸기
  async function changeHour() {
    await change({ hour }); // 알림을 받을지에 대한 답은 그대로 둔다
    return `${when}로 바꿨어요`;
  }

  return (
    <Screen
      status={!fromSettings && <ToldLine stay onUndone={forgetAsked} />}
      title="알림"
      onBack={home}
      foot={
        <>
          {failed && <Notice tone="hot" text={failed} />}
          {fromSettings && hour !== saved ? (
            <Button onClick={() => save(changeHour)}>시간 저장하기</Button>
          ) : cannot || (here && hour === saved) ? (
            <Button onClick={home}>확인</Button>
          ) : (
            <Button onClick={() => (here ? save(changeHour) : void ask())}>{here ? `${when}에 받기` : "알림 받기"}</Button>
          )}
          {/* 켤 수 없는 기기에서는 묻지 않은 채로 둔다. 홈 화면 앱에서 열면 그때 묻는다 */}
          {(on || !cannot) && (
            <Button kind="quiet" onClick={() => save(turnOff)}>
              {others ? "모든 기기에서 알림 끄기" : on ? "알림 끄기" : "나중에"}
            </Button>
          )}
        </>
      }
    >
      {/* 첫 주문을 마치고 왔으면 그 주문을 여기에서도 되돌릴 수 있다. 되돌리면 그 주문 화면으로 간다 */}
      {cannot ? (
        <>
          <Heading {...cannot} />
          {public_key && state === "needs-install" && <div className={s.steps}>{STEPS.map((x) => <Row key={x.title} {...x} />)}</div>}
        </>
      ) : (
        <Heading title={others && !here ? "이 기기로도\n알려 드릴까요?" : <><em>{when}</em>{`에\n알려 ${here ? "드려요" : "드릴까요?"}`}</>} sub="볼 것이 있는 날에만 하루 한 번 보내요" />
      )}
      {/* 한 시간 일찍, 고른 시간, 한 시간 늦게 */}
      {(!cannot || fromSettings) && (
        <div className={ui.stepper}>
          <button type="button" aria-label="한 시간 일찍" disabled={hour <= FIRST} onClick={() => setPicked(hour - 1)}>
            <Icon name="minus" />
          </button>
          <span aria-live="polite">
            <span className={s.part}>{hourText(hour)[0]}</span>
            {hourText(hour)[1]}
          </span>
          <button type="button" aria-label="한 시간 늦게" disabled={hour >= LAST} onClick={() => setPicked(hour + 1)}>
            <Icon name="plus" />
          </button>
        </div>
      )}
      {!cannot && (
        <>
          <div className={s.sample}>
            <Row title="이렇게 와요" note="주문할 때가 된 상품이 3개 있어요" noteTone="body" />
          </div>
          <p className={s.sub}>내일까지 떨어질 상품이 새로 생기면 오후 3시에 한 번 더 알려 드려요</p>
        </>
      )}
    </Screen>
  );
}
