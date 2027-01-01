"use client"; // 누르는 일을 다뤄서 브라우저에서 돈다

import { useRouter } from "next/navigation"; // 화면 옮기기
import { useState } from "react"; // 화면이 기억하는 값
import { Button } from "../../components/Button"; // 버튼
import { Heading, Loading, Screen } from "../../components/Screen"; // 화면 틀
import { Row } from "../../components/Row"; // 한 줄
import { loadDraft, saveDraft } from "../../lib/draft.ts"; // 적던 내용 보관
import type { DraftRow } from "../../lib/start.ts"; // 적던 줄의 모양
import type { Me } from "../../lib/types.ts"; // 서버가 주는 값의 모양
import { useGet } from "../../lib/useGet.ts"; // 서버에서 읽기
import s from "./page.module.css"; // 안내 화면의 번호 모양

// 처음 온 사람에게 보여 주는 순서
const STEPS = [
  ["파는 상품", "판매 파일 또는 직접 적기"],
  ["며칠 만에 오는지", "주문하고 받을 때까지"],
  ["주문할 수량 확인", "앱이 계산해서 보여 줘요"],
];

// 첫 설정의 첫 화면. 판매 파일로 시작할지 직접 적을지 고른다
export default function StartPage() {
  const router = useRouter(); // 화면 옮기기
  const { data: me, error, reload } = useGet<Me>("/api/me"); // 누구의 내용인지
  const [started, setStarted] = useState(false); // 안내에서 시작하기를 눌렀는지
  if (!me) return <Loading error={error} onRetry={reload} />;
  const kept = loadDraft<{ rows: DraftRow[] }>(me.account_key, "start-products")?.rows?.some((r) => r.name.trim()); // 직접 적다가 닫았는지
  // 처음이면 무엇을 하는지부터 알려 준다. 한 번 시작한 기기에는 다시 보이지 않는다
  if (!started && !kept && !loadDraft<boolean>(me.account_key, "intro-seen")) {
    const start = () => {
      saveDraft(me.account_key, "intro-seen", true); // 다음에는 건너뛴다
      setStarted(true);
    };
    return (
      <Screen foot={<Button onClick={start}>시작하기</Button>}>
        <Heading title={"세 가지만 알려 주시면\n주문할 때를 알려 드려요"} />
        <ol className={s.steps}>
          {STEPS.map(([title, note], i) => (
            <li key={title}>
              <span className={s.number} aria-hidden="true">{i + 1}</span>
              <Row title={title} note={note} />
            </li>
          ))}
        </ol>
      </Screen>
    );
  }
  return (
    <Screen
      progress={20}
      foot={
        <>
          <Button onClick={() => router.push("/sales")}>판매 파일 올리기</Button>
          <Button kind="quiet" onClick={() => router.push("/start/products")}>
            {kept ? "적던 상품 이어서 적기" : "파일 없이 직접 적기"}
          </Button>
        </>
      }
    >
      <Heading title={"판매 파일을 올리면\n상품을 한 번에 넣어요"} sub="상품 이름과 하루에 몇 개 팔리는지 읽어 와요" />
      <Row title="어떤 파일이에요?" note="스마트스토어나 쿠팡에서 받은 한 달 주문 파일" />
      <Row title="파일이 PC에 있어요?" note="PC에서 같은 카카오 계정으로 로그인해 올려 주세요" />
    </Screen>
  );
}
