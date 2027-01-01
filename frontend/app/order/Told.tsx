"use client"; // 이 탭에 남겨 둔 말을 읽는다

import { useRouter } from "next/navigation"; // 화면 옮기기
import { useEffect, useState } from "react"; // 화면이 기억하는 값
import { Notice } from "../../components/Notice"; // 알림 줄
import { errorText, send } from "../../lib/api.ts"; // 서버에 보내기
import { guard } from "../../lib/guard.ts"; // 두 번 누름 막기
import s from "./order.module.css"; // 주문 화면들의 모양

const SLOT = "told"; // 다음 화면에 넘길 말을 두는 자리

// 방금 한 일. path가 있으면 '되돌리기'를 보여 주고, back은 되돌린 뒤 갈 주소다
export type Told = { text: string; path?: string; body?: unknown; back?: string };

// 다음 화면에서 한 번만 보여 줄 말을 남긴다
export const keepTold = (told: Told) => sessionStorage.setItem(SLOT, JSON.stringify(told));

// 되돌리기나 취소로 배운 값까지 전으로 돌아갔을 때 하는 말
export const UNLEARNED = "이 주문을 보고 바꾼 계산도 전으로 돌렸어요";

// 앞 화면이 남긴 말이 아직 있는지
export const hasTold = () => sessionStorage.getItem(SLOT) !== null;

let shown: string | null = null; // 지금 화면이 보여 주느라 지운 말

// 보여 주던 말을 다음 화면에서도 보여 준다. PC는 오늘 화면을 먼저 보인 뒤에 알림을 물으러 갈 수 있다
export const tellAgain = () => shown && sessionStorage.setItem(SLOT, shown);

// 방금 한 일을 알리는 줄. told를 안 주면 앞 화면이 남긴 말을 보여 준다. stay면 다음 화면에서도 보여 준다
export function ToldLine({ told, stay = false, onUndone }: { told?: Told | null; stay?: boolean; onUndone: () => void }) {
  const router = useRouter(); // 화면 옮기기
  const [kept] = useState<Told | null>(() => JSON.parse(sessionStorage.getItem(SLOT) ?? "null")); // 앞 화면이 남긴 말
  const [gone, setGone] = useState(false); // 되돌렸는지
  const [failed, setFailed] = useState(""); // 되돌리지 못한 이유
  useEffect(() => {
    if (stay || told) return;
    shown = sessionStorage.getItem(SLOT);
    sessionStorage.removeItem(SLOT); // 한 번 보여 줬으면 지운다. 이 화면의 말을 보여 줄 때는 다음 화면에 넘길 말을 두고 간다
    return () => {
      shown = null; // 화면을 떠났다
    };
  }, [stay, told]);
  const now = told ?? kept; // 이 화면에서 한 일이 먼저다
  if (!now || gone) return null;

  // 되돌리고 그 화면으로 간다
  async function undo() {
    try {
      const answer = await send<{ unlearned?: boolean } | undefined>("POST", now!.path!, now!.body);
      sessionStorage.removeItem(SLOT); // 되돌린 일은 다음 화면에서 말하지 않는다
      if (answer?.unlearned) keepTold({ text: UNLEARNED }); // 배운 값도 함께 돌아간 것은 알린다
      setGone(true);
      if (now!.back) router.push(now!.back);
      onUndone();
    } catch (e) {
      setFailed(errorText(e)); // 그 사이 도착을 적었으면 되돌릴 수 없다
    }
  }
  return (
    <div className={s.told}>
      {/* 되돌리지 못했으면 그 이유를 보여 준다 */}
      {failed ? <Notice tone="hot" text={failed} /> : <Notice text={now.text} action={now.path ? { label: "되돌리기", onClick: () => guard.run(undo) } : undefined} />}
    </div>
  );
}
