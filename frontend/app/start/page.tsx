"use client"; // 누르는 일을 다뤄서 브라우저에서 돈다

import { useRouter } from "next/navigation"; // 화면 옮기기
import { Button } from "../../components/Button"; // 버튼
import { Heading, Loading, Screen } from "../../components/Screen"; // 화면 틀
import { Row } from "../../components/Row"; // 한 줄
import { loadDraft } from "../../lib/draft.ts"; // 적던 내용 보관
import type { DraftRow } from "../../lib/start.ts"; // 적던 줄의 모양
import type { Me } from "../../lib/types.ts"; // 서버가 주는 값의 모양
import { useGet } from "../../lib/useGet.ts"; // 서버에서 읽기

// 첫 설정의 첫 화면. 판매 파일로 시작할지 직접 적을지 고른다
export default function StartPage() {
  const router = useRouter(); // 화면 옮기기
  const { data: me, error, reload } = useGet<Me>("/api/me"); // 누구의 내용인지
  if (!me) return <Loading error={error} onRetry={reload} />;
  const kept = loadDraft<{ rows: DraftRow[] }>(me.account_key, "start-products")?.rows?.some((r) => r.name.trim()); // 직접 적다가 닫았는지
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
