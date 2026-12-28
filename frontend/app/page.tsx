import Link from "next/link"; // 앱 안에서 화면을 옮기는 링크

// 첫 화면. 실제 화면은 8번 이슈부터 만들고, 지금은 앱이 열리는지만 보여 준다
export default function Home() {
  return (
    // 화면 가장자리에서 24px 띄운다
    <main style={{ padding: 24 }}>
      {/* 화면 제목 */}
      <h1 style={{ fontSize: 20 }}>발주 에이전트</h1>
      {/* 아직 만드는 중이라는 안내 */}
      <p style={{ color: "var(--text-sub)" }}>화면을 준비하고 있어요.</p>
      {/* 홈 화면 앱에는 주소창이 없어서 시험 화면으로 가는 길을 둔다. 시험이 끝나면 지운다 */}
      <Link href="/push-test" style={{ display: "inline-block", padding: "12px 0", color: "var(--blue)" }}>
        알림 시험하기
      </Link>
    </main>
  );
}
