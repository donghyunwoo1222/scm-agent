"use client"; // 휴대폰 기능을 읽어야 해서 브라우저에서 돈다

import { useEffect, useState } from "react"; // 화면이 기억하는 값과 처음 할 일
import { decidePushState, isIos, isKakaoTalk, type PushState } from "./push-state"; // 상태를 정하는 규칙
import styles from "./page.module.css"; // 이 화면의 모양

// 상태마다 보여 줄 제목과 다음에 할 일
const STATE_TEXT: Record<PushState, { title: string; help: string }> = {
  unsupported: { title: "지원 안 됨", help: "이 브라우저에서는 알림을 받을 수 없어요. 주소가 https로 시작하는지, 휴대폰과 브라우저가 최신인지 확인해 주세요." },
  "needs-install": { title: "홈 화면에 추가해야 함", help: "아이폰은 홈 화면에 추가한 뒤 그 아이콘으로 열어야 알림을 켤 수 있어요." },
  denied: { title: "거절함", help: "휴대폰 설정에서 이 앱(또는 브라우저)의 알림을 허용한 뒤 다시 열어 주세요." },
  off: { title: "꺼짐", help: "아래 '알림 켜기'를 누르면 휴대폰이 허용할지 물어봐요." },
  on: { title: "켜짐", help: "시험 알림을 보낸 뒤 10초 안에 앱을 닫아 보세요." },
};

// 휴대폰에서 지금 상태를 읽는다. 알림을 허용할지 묻지는 않는다
async function readPushState(): Promise<PushState> {
  const supported = "serviceWorker" in navigator && "PushManager" in window && "Notification" in window; // 알림 기능이 있는지
  // 알림을 맡을 서비스 워커를 등록하고, 이미 신청해 둔 것이 있는지 본다
  const worker = supported ? await navigator.serviceWorker.register("/sw.js") : null;
  return decidePushState({
    supported,
    ios: isIos(navigator.userAgent, navigator.maxTouchPoints),
    installed: window.matchMedia("(display-mode: standalone)").matches, // 홈 화면 아이콘으로 열었는지
    permission: supported ? Notification.permission : "default",
    subscribed: !!(await worker?.pushManager.getSubscription()),
  });
}

// 휴대폰 알림 시험 화면
export default function PushTestPage() {
  const [pushState, setPushState] = useState<PushState>(); // 지금 상태. 확인하기 전에는 비어 있다
  const [server, setServer] = useState<{ public_key: string; had_cookie: boolean }>(); // 서버가 준 값
  const [kakaoTalk, setKakaoTalk] = useState(false); // 카카오톡 안인지
  const [address, setAddress] = useState(""); // 다른 브라우저에 붙여 넣을 주소
  const [message, setMessage] = useState(""); // 버튼을 누른 결과
  const [busy, setBusy] = useState(false); // 처리하는 중인지

  // 화면이 처음 열리면 휴대폰과 서버의 상태를 읽는다
  useEffect(() => {
    async function start() {
      setKakaoTalk(isKakaoTalk(navigator.userAgent));
      setAddress(window.location.href);
      try {
        setPushState(await readPushState());
      } catch {
        setPushState("unsupported"); // 서비스 워커를 등록하지 못하면 알림을 받을 수 없다
      }
      try {
        const response = await fetch("/api/push-test/state", { cache: "no-store" });
        if (response.ok) setServer(await response.json());
        else setMessage("서버에서 알림 시험이 꺼져 있거나 문제가 있어요."); // 꺼져 있으면 404가 온다
      } catch {
        setMessage("서버에 연결하지 못했어요. 인터넷을 확인하고 다시 열어 주세요.");
      }
    }
    void start();
  }, []);

  // 버튼을 누른 일을 한 번에 하나만 하고, 실패하면 알려 준다
  async function run(work: () => Promise<string>, failed: string) {
    setBusy(true);
    setMessage("");
    try {
      setMessage(await work());
    } catch {
      setMessage(failed);
    } finally {
      setBusy(false);
    }
  }

  // 알림 켜기: 허용을 묻고, 허용하면 알림을 받을 곳을 만든다
  async function turnOn() {
    if ((await Notification.requestPermission()) === "granted") {
      const worker = await navigator.serviceWorker.ready; // 서비스 워커가 준비될 때까지 기다린다
      await (await worker.pushManager.getSubscription())?.unsubscribe(); // 서버 키가 바뀌었을 수 있어 새로 만든다
      try {
        await worker.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: server!.public_key }); // 새로 신청한다
      } finally {
        setPushState(await readPushState()); // 실패해도 지금 상태를 다시 읽는다. 꺼졌는데 "켜짐"으로 남지 않게 한다
      }
    }
    const next = await readPushState(); // 바뀐 상태를 읽는다
    setPushState(next); // 화면에 보여 준다
    return next === "on" ? "알림을 켰어요." : "알림을 허용하지 않았어요.";
  }

  // 시험 알림: 구독 정보를 서버에 보내고 10초 뒤에 받는다
  async function sendTest() {
    const worker = await navigator.serviceWorker.ready;
    const response = await fetch("/api/push-test/send", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(await worker.pushManager.getSubscription()),
    });
    if (response.status === 429) return "기다리는 알림이 많아요. 잠시 뒤에 다시 눌러 주세요.";
    if (!response.ok) return `보내지 못했어요. (번호 ${response.status})`;
    return "10초 뒤에 보내요. 지금 앱을 닫아 보세요.";
  }

  // 주소 복사: 막혀 있으면 직접 복사하게 안내한다
  async function copyAddress() {
    await navigator.clipboard.writeText(address);
    return "주소를 복사했어요. 사파리나 크롬에 붙여 넣어 주세요.";
  }

  const text = pushState && STATE_TEXT[pushState]; // 지금 상태의 글
  const canTurnOn = !!server && (pushState === "off" || pushState === "on"); // 켤 수 있는 상태인지

  return (
    <main className={styles.page}>
      <h1 className={styles.title}>알림 시험</h1>

      {/* 카카오톡 안에서는 알림을 켤 수 없어서 맨 위에 먼저 알린다 */}
      {kakaoTalk && (
        <section className={styles.notice} aria-labelledby="kakao-title">
          <h2 id="kakao-title">카카오톡 안에서 열었어요</h2>
          <p>여기에서는 알림을 켤 수 없어요. 아이폰은 사파리, 안드로이드는 크롬으로 열어 주세요.</p>
          <ol>
            <li>화면 구석의 더보기(점 세 개)나 공유 버튼을 눌러요.</li>
            <li>&lsquo;다른 브라우저로 열기&rsquo;나 &lsquo;Safari로 열기&rsquo;를 눌러요. 이름은 조금 다를 수 있어요.</li>
            <li>버튼이 안 보이면 아래에서 주소를 복사해 사파리나 크롬에 붙여 넣어요.</li>
          </ol>
          <p className={styles.address}>{address}</p>
          <button
            type="button"
            className={styles.secondary}
            onClick={() => run(copyAddress, "복사하지 못했어요. 위 주소를 길게 눌러 복사해 주세요.")}
          >
            주소 복사
          </button>
        </section>
      )}

      {/* 지금 상태. 바뀌면 화면 읽기 프로그램이 읽어 준다 */}
      <section aria-labelledby="state-title">
        <h2 id="state-title">지금 상태</h2>
        <dl className={styles.rows} aria-live="polite">
          <div>
            <dt>알림</dt>
            <dd>{text?.title ?? "확인하고 있어요"}</dd>
          </div>
          <div>
            <dt>시험용 쿠키</dt>
            <dd>{server ? (server.had_cookie ? "남아 있어요" : "없어서 새로 넣었어요") : "자료 없음"}</dd>
          </div>
        </dl>
        <p className={styles.help}>{text?.help}</p>
        <button
          type="button"
          className={styles.secondary}
          disabled={!canTurnOn || busy}
          onClick={() => run(turnOn, "알림을 켜지 못했어요. 잠시 뒤에 다시 눌러 주세요.")}
        >
          {pushState === "on" ? "알림 다시 켜기" : "알림 켜기"}
        </button>
      </section>

      {/* 홈 화면에 추가하는 방법 */}
      <section aria-labelledby="install-title">
        <h2 id="install-title">홈 화면에 추가하기</h2>
        <h3>아이폰 (사파리)</h3>
        <ol>
          <li>공유 버튼(네모에서 위로 나가는 화살표)을 눌러요. 안 보이면 더보기(점 세 개)를 먼저 눌러요.</li>
          <li>&lsquo;홈 화면에 추가&rsquo;를 누르고 &lsquo;추가&rsquo;를 눌러요.</li>
          <li>홈 화면에 생긴 아이콘으로 다시 열어요.</li>
        </ol>
        <h3>안드로이드 (크롬)</h3>
        <ol>
          <li>오른쪽 위 점 세 개를 눌러요.</li>
          <li>&lsquo;홈 화면에 추가&rsquo;나 &lsquo;앱 설치&rsquo;를 눌러요.</li>
          <li>홈 화면에 생긴 아이콘으로 다시 열어요.</li>
        </ol>
      </section>

      {/* 자판이 올라왔을 때 아래 버튼이 보이는지 본다. 적은 글은 저장하지 않는다 */}
      <section aria-labelledby="keyboard-title">
        <h2 id="keyboard-title">자판 확인</h2>
        <label className={styles.label} htmlFor="keyboard">
          아래 칸을 누르고, 맨 아래 버튼이 자판에 가리는지 봐 주세요.
        </label>
        <input id="keyboard" className={styles.input} autoComplete="off" placeholder="아무 글이나" />
      </section>

      {/* 화면 아래에 붙어 있는 버튼 */}
      <div className={styles.bottom}>
        <p role="status">{message}</p>
        <button
          type="button"
          className={styles.primary}
          disabled={pushState !== "on" || !server || busy}
          onClick={() => run(sendTest, "서버에 연결하지 못했어요. 인터넷을 확인해 주세요.")}
        >
          10초 뒤 시험 알림 보내기
        </button>
      </div>
    </main>
  );
}
