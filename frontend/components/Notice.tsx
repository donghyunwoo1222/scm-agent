import s from "./ui.module.css"; // 부품의 모양

// 한 일이나 문제를 알리는 줄. hot은 화면 읽기 프로그램이 바로 읽는다
export function Notice({ tone = "ink", text, action, className }: { tone?: "ink" | "hot"; text: string; className?: string; action?: { label: string; onClick: () => void } }) {
  return (
    <div className={className ? `${s.notice} ${className}` : s.notice} role={tone === "hot" ? "alert" : "status"}>
      {/* 알리는 말 */}
      <span className={s[tone]}>{text}</span>
      {/* 되돌리기처럼 이어서 할 일 */}
      {action && (
        <button type="button" onClick={action.onClick}>
          {action.label}
        </button>
      )}
    </div>
  );
}
