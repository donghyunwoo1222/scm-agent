"use client"; // 동의를 기억하고 보낸다

import Link from "next/link"; // 문서로 가는 링크
import { useState } from "react"; // 화면이 기억하는 값
import { Button } from "../components/Button"; // 버튼
import { LegalLinks } from "../components/Legal"; // 처리방침과 약관 링크
import { Notice } from "../components/Notice"; // 오류 안내
import { CheckRow } from "../components/Row"; // 체크하는 줄
import { Heading, Loading, Screen } from "../components/Screen"; // 화면 틀
import { errorText, send } from "../lib/api.ts"; // 서버에 보내기
import type { Legal } from "../lib/types.ts"; // 서버 답의 모양
import { useGet } from "../lib/useGet.ts"; // 서버에서 읽기
import s from "./agree.module.css"; // 작은 링크의 모양

// 처음 가입하거나 약관이 바뀌었을 때 한 번 묻는다
export function Agree({ onDone }: { onDone: () => void }) {
  const { data, error, reload } = useGet<{ legal: Legal | null }>("/api/legal"); // 지금 공개한 약관의 판
  const [picked, setPicked] = useState<number | null>(null); // 체크한 판의 번호. 미리 체크해 두지 않는다
  const [failed, setFailed] = useState(""); // 저장하지 못한 이유
  if (!data) return <Loading error={error} onRetry={reload} />; // 판을 알아야 물을 수 있다
  const version = data.legal?.version; // 지금 보이는 판
  const checked = picked === version; // 그 사이 약관이 바뀌었으면 체크가 풀린다

  // 본 판의 번호를 함께 보낸다
  async function agree() {
    setFailed(""); // 지난 오류를 지운다
    try {
      await send("POST", "/api/account/agree", { version: picked });
      onDone(); // 다시 읽으면 업무 화면이 열린다
    } catch (e) {
      setFailed(errorText(e)); // 이유를 보인다
      reload(); // 약관이 바뀌었다는 답이면 새 판을 읽는다
    }
  }

  return (
    <Screen
      foot={
        <>
          {failed && <Notice tone="hot" text={failed} />}
          <Button disabled={!checked} onClick={agree}>시작하기</Button>
          <LegalLinks />
        </>
      }
    >
      <Heading title={"시작하기 전에\n확인해 주세요"} />
      <div className={s.box}>
        <CheckRow title="[필수] 이용약관에 동의합니다" note="서버 운영과 보관은 AWS 시드니에 맡겨요" checked={checked} onToggle={() => setPicked(checked ? null : (version ?? null))} />
      </div>
      {/* 동의하지 않아도 나갈 수 있다 */}
      <Link className={s.leave} href="/settings">동의하지 않으면 설정에서 로그아웃하거나 탈퇴할 수 있어요</Link>
    </Screen>
  );
}
