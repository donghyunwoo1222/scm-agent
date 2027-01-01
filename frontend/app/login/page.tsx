"use client"; // 누르는 일과 브라우저 종류를 다룬다

import Link from "next/link"; // 앱 안에서 화면을 옮기는 링크
import { useRouter } from "next/navigation"; // 화면을 옮기는 도구
import { use, useState, useSyncExternalStore } from "react"; // 화면이 기억하는 값
import { Button } from "../../components/Button"; // 버튼
import { LegalLinks } from "../../components/Legal"; // 처리방침과 약관 링크
import { Notice } from "../../components/Notice"; // 알림 줄
import { Row } from "../../components/Row"; // 목록의 한 줄
import { Heading, Screen } from "../../components/Screen"; // 화면 틀
import { errorText, send, toError } from "../../lib/api.ts"; // 서버에 보내기
import { isIos, isKakaoTalk } from "../push-test/push-state"; // 어느 브라우저인지
import s from "./page.module.css"; // 이 화면의 모양

const KAKAO = "/api/auth/kakao/start"; // 카카오 로그인을 시작하는 주소
const STOCK = [50, 40, 30, 20, 10, 0]; // 예시: 하루 10개씩 줄어드는 재고
const DAY = ["오늘", "내일", "2일 뒤", "3일 뒤", "4일 뒤", "5일 뒤"]; // 요일은 여는 날마다 달라서 쓰지 않는다

// 카카오에서 돌아왔을 때의 말
const RESULT: Record<string, string> = {
  failed: "로그인이 끝나지 않았어요. 다시 한 번 눌러 주세요",
  cancelled: "로그인을 그만뒀어요. 시작하려면 아래 버튼을 눌러 주세요",
};

// 카카오톡 안에서 열었으면 옮겨 갈 브라우저 이름. 아니면 빈 글자
const readBrowser = () => (isKakaoTalk(navigator.userAgent) ? (isIos(navigator.userAgent, navigator.maxTouchPoints) ? "사파리" : "크롬") : "");
const never = () => () => {}; // 브라우저 종류는 바뀌지 않아서 지켜볼 것이 없다

// 예시 제안과 로그인
export default function LoginPage({ searchParams }: { searchParams: Promise<{ login?: string }> }) {
  const { login } = use(searchParams); // failed 또는 cancelled
  const router = useRouter();
  const [notice, setNotice] = useState(RESULT[login ?? ""] ?? ""); // 버튼 위에 보일 말
  const [stay, setStay] = useState(false); // 카카오톡 안에서 계속하기로 했는지
  const outside = useSyncExternalStore(never, readBrowser, () => ""); // 옮겨 갈 브라우저 이름

  // 카카오로 시작하기. 아직 준비 중이면 화면을 떠나지 않고 서버의 말을 보여 준다
  async function kakao() {
    setNotice("");
    try {
      const answer = await fetch(KAKAO, { redirect: "manual", cache: "no-store" }); // 카카오로 보내는 답인지 먼저 본다
      // eslint-disable-next-line @next/next/no-location-assign-relative-destination -- 앱 화면이 아니라 서버 주소라서 라우터로 갈 수 없다
      if (answer.type === "opaqueredirect") return window.location.assign(KAKAO); // 준비됐으면 옮겨 간다
      setNotice(toError(answer.status, await answer.text()).message); // "카카오 로그인은 아직 준비 중이에요"
    } catch {
      setNotice("인터넷이 끊겼어요. 연결되면 다시 눌러 주세요");
    }
  }

  // 시험용 로그인. 개발할 때만 보인다
  async function dev() {
    setNotice("");
    try {
      await send("POST", "/api/auth/dev-login");
      router.replace("/"); // 갈 곳은 첫 화면이 정한다
    } catch (e) {
      setNotice(errorText(e));
    }
  }

  const foot =
    outside && !stay ? (
      <>
        {/* 카카오톡에는 다른 브라우저로 여는 주소가 있다 */}
        <Button onClick={() => window.location.assign(`kakaotalk://web/openExternal?url=${encodeURIComponent(window.location.origin)}`)}>{outside}로 열기</Button>
        <Button kind="quiet" onClick={() => setStay(true)}>
          여기서 계속하기
        </Button>
      </>
    ) : (
      <>
        {notice && <Notice tone="hot" text={notice} />}
        <Button onClick={kakao}>카카오로 시작하기</Button>
        <p className={s.promise}>저장한 상품은 PC에서도 이어 할 수 있어요</p>
        {/* 개발용 로그인을 켠 빌드에서만 보이는 작은 길. 배포에서는 /push-test를 주소로 직접 연다 */}
        {process.env.NEXT_PUBLIC_DEV_LOGIN === "true" && (
          <div className={s.small}>
            <Button kind="quiet" onClick={dev}>
              시험용으로 들어가기
            </Button>
            <Link href="/push-test">알림 시험하기</Link>
          </div>
        )}
      </>
    );

  return (
    <Screen
      foot={
        <>
          {foot}
          <LegalLinks />
        </>
      }
    >
      {/* 카카오톡 안에서는 알림을 받을 수 없어서 먼저 알린다 */}
      {outside && !stay && (
        <div className={s.inapp}>
          <Row title={`${outside}에서 열어 주세요`} note="카카오톡 안에서는 알림을 받을 수 없어요" noteTone="body" />
        </div>
      )}
      <Heading title={"몇 개 주문할지\n대신 계산해요"} sub="떨어지기 전에 먼저 알려 드려요" />
      {/* 만든 자료로 된 예시 제안 */}
      <section className={s.demo} aria-label="예시 제안">
        <div className={s.demoTop}>
          <strong>텀블러 검정</strong>
          <span className={s.tag}>예시</span>
        </div>
        <p className={s.qty}>170개</p>
        <p className={s.left}>
          <strong>5일 뒤 떨어져요</strong>. 오늘 주문하면 5일 뒤에 와요
        </p>
        {/* 줄어드는 재고 막대 */}
        <div className={s.bars} role="img" aria-label="남는 재고 예상. 지금 50개, 5일 뒤 떨어져요">
          {STOCK.map((n, i) => (
            <span key={n} className={n ? s.bar : s.empty}>
              <span>{n}</span>
              {/* 50개일 때 120px. 0개도 얇은 선으로 보인다 */}
              <span className={s.fill} style={{ height: Math.max(4, n * 2.4) }} />
              <span>{DAY[i]}</span>
            </span>
          ))}
        </div>
        <Row title="와플 행주" note="6일 뒤 떨어져요" right="92개" />
        <Row title="머그컵 흰색" note="7일 뒤 떨어져요" right="116개" />
      </section>
    </Screen>
  );
}
