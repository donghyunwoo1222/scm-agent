"use client"; // 버튼을 누르는 일을 다뤄서 브라우저에서 돈다

import { useRouter } from "next/navigation"; // 화면 옮기기
import { Button } from "../components/Button"; // 버튼
import { Heading, Screen } from "../components/Screen"; // 화면 틀

// 없는 주소를 열었을 때. 로그인하지 않았으면 오늘 화면이 로그인으로 보내 준다
export default function NotFound() {
  const router = useRouter(); // 화면 옮기기
  return (
    // 뒤로 가기로 없는 주소에 돌아오지 않게 바꿔치기한다
    <Screen foot={<Button onClick={() => router.replace("/")}>오늘 화면으로</Button>}>
      <Heading title="없는 화면이에요" sub="주소가 바뀌었거나 잘못 적혔을 수 있어요" />
    </Screen>
  );
}
