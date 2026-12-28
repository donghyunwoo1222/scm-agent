"use client"; // 로그인과 설정 상태를 브라우저에서 확인한다

import { useRouter } from "next/navigation"; // 화면을 옮기는 도구
import { use, useCallback, useEffect, useState } from "react"; // 처음 할 일
import { Loading } from "../components/Screen"; // 읽는 동안의 화면
import { get, takeBack } from "../lib/api.ts"; // 서버에서 읽기
import { nextStep } from "../lib/start.ts"; // 갈 곳을 정하는 규칙
import type { Me, Product } from "../lib/types.ts"; // 서버가 주는 값의 모양

// 첫 화면. 어디로 갈지만 정한다. 오늘 화면은 9번 이슈에서 만든다
export default function Home({ searchParams }: { searchParams: Promise<{ login?: string }> }) {
  const { login } = use(searchParams); // 카카오 로그인이 안 됐으면 서버가 이유를 붙여 보낸다
  const router = useRouter();
  const [error, setError] = useState<unknown>(); // 읽지 못한 이유

  // 로그인, 상품, 걸리는 날 순서로 빠진 것을 찾는다
  const decide = useCallback(async () => {
    setError(undefined); // 다시 부를 때 앞의 오류를 지운다
    if (login) return router.replace(`/login?login=${encodeURIComponent(login)}`); // 이유를 그대로 넘긴다
    try {
      const me = await get<Me>("/api/me"); // 로그인하지 않았으면 get이 /login으로 보낸다
      const { products } = await get<{ products: Product[] }>("/api/products"); // 적은 상품이 있는지
      router.replace(nextStep(me.workspace.lead_days, products) ?? takeBack() ?? "/start/result"); // 설정이 끝났으면 보던 화면으로
    } catch (e) {
      setError(e); // 끊겼으면 다시 부르게 한다
    }
  }, [login, router]);

  useEffect(() => {
    const start = setTimeout(decide); // 화면을 그린 뒤 시작한다
    return () => clearTimeout(start); // 개발 모드가 두 번 불러도 한 번만 한다
  }, [decide]);

  return <Loading error={error} onRetry={decide} />;
}
