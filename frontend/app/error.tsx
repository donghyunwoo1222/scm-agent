"use client"; // 그리다가 난 오류는 브라우저에서만 잡을 수 있다

import { usePathname } from "next/navigation"; // 지금 주소
import { useEffect } from "react"; // 화면이 뜬 뒤에 할 일
import { Heading, Screen } from "../components/Screen"; // 화면 틀
import s from "../components/ui.module.css"; // 버튼의 모양

// 화면을 그리다가 오류가 났을 때. 오류 내용은 보여 주지 않고, 적던 내용(draft)도 건드리지 않는다
export default function ErrorPage({ reset }: { reset: () => void }) {
  const home = usePathname() === "/"; // 이미 오늘 화면인지
  // 보던 화면이 통째로 바뀌었으니 화면 읽기 프로그램이 제목부터 읽게 한다
  useEffect(() => {
    const title = document.querySelector<HTMLElement>("main h1"); // 이 화면의 제목
    title?.setAttribute("tabindex", "-1"); // 제목은 원래 초점을 받지 못한다
    title?.focus();
  }, []);
  return (
    <Screen
      foot={
        <>
          {/* 공용 Button은 저장 응답을 기다리는 동안 모두 잠긴다. 그 사이에 오류가 나도 나갈 수 있게 여기서는 쓰지 않는다 */}
          {/* 새 버전이 올라와 옛 파일을 못 받은 오류도 풀리게 통째로 새로 연다 */}
          {/* 인터넷이 끊겼으면 앱 밖의 오류 화면으로 나가지 않게 이 자리에서 다시 그린다 */}
          <button type="button" className={s.main} onClick={() => (navigator.onLine ? window.location.reload() : reset())}>
            다시 시도하기
          </button>
          {/* 이 화면만 계속 안 열릴 때 나갈 길 */}
          {!home && (
            // 바깥 틀이 멈췄을 때는 라우터가 없어서 주소를 바로 바꾼다
            <button type="button" className={s.quiet} onClick={() => window.location.replace("/")}>
              오늘 화면으로
            </button>
          )}
        </>
      }
    >
      {/* 저장이 됐는지는 여기서 알 수 없어서 단정하지 않는다 */}
      <Heading title="화면을 보여 드리지 못했어요" sub={"방금 저장하던 것이 있으면, 다시 연 뒤\n저장됐는지 확인해 주세요"} />
    </Screen>
  );
}
