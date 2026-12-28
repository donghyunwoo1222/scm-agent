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

// 방금 한 일을 알리는 줄. told를 안 주면 앞 화면이 남긴 말을 보여 준다
export function ToldLine({ told, onUndone }: { told?: Told | null; onUndone: () => void }) {
  const router = useRouter(); // 화면 옮기기
  const [kept] = useState<Told | null>(() => JSON.parse(sessionStorage.getItem(SLOT) ?? "null")); // 앞 화면이 남긴 말
  const [gone, setGone] = useState(false); // 되돌렸는지
  const [failed, setFailed] = useState(""); // 되돌리지 못한 이유
  useEffect(() => sessionStorage.removeItem(SLOT), []); // 한 번 보여 줬으면 지운다
  const now = told ?? kept; // 이 화면에서 한 일이 먼저다
  if (!now || gone) return null;

  // 되돌리고 그 화면으로 간다
  async function undo() {
    try {
      await send("POST", now!.path!, now!.body);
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
