// 시안에 있는 선 아이콘. 24칸 안에 그린 선의 길이다
const PATHS = {
  back: "M15 5l-7 7 7 7", // 뒤로
  next: "M9 5l7 7-7 7", // 들어가기
  down: "M6 9l6 6 6-6", // 펼치기
  check: "M5 12.5l4.5 4.5L19 7.5", // 고름
  erase: "M19 12H5M11 6l-6 6 6 6", // 한 글자 지우기. 토스 숫자판처럼 화살표만 그린다
  wait: "M12 4v8.5l5 3.5", // 아직. 동그라미 안에 넣으면 시계다
  close: "M7 7l10 10M17 7L7 17", // 안 함
  minus: "M5 12h14", // 줄이기
  plus: "M5 12h14M12 5v14", // 늘리기
  today: "M4 11l8-7 8 7v9H4z", // 오늘
  goods: "M4 8l8-4 8 4v8l-8 4-8-4zM4 8l8 4 8-4M12 12v8", // 상품
  history: "M6 4h12v16H6zM9 9h6M9 13h6", // 기록
};

// 아이콘. 뜻은 버튼의 이름표가 알려 주므로 화면 읽기 프로그램은 건너뛴다
export function Icon({ name, size = 24, width = 2 }: { name: keyof typeof PATHS; size?: number; width?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={width} strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" style={{ display: "block", flex: "none" }}>
      {/* 글자와 같은 색으로 그린다 */}
      <path d={PATHS[name]} />
    </svg>
  );
}
