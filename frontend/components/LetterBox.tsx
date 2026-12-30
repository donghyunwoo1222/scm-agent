import type { Order } from "../lib/types.ts"; // 보낼 글의 모양
import s from "./letter.module.css"; // 이 파일 부품들의 모양

// 글을 복사한다. 됐으면 true, 브라우저가 막았으면 false
export async function copyText(text: string): Promise<boolean> {
  try {
    await navigator.clipboard.writeText(text); // https나 내 컴퓨터에서만 된다
    return true;
  } catch {
    return false; // 화면이 글을 그대로 보여 주고 직접 복사하게 한다
  }
}

// 거래처에 보낼 글 상자. letter를 주면 상품마다 '빼기'를 둘 수 있고, 복사에 실패하면 글 전체를 보여 준다
export function LetterBox({ text, letter, failed, onDrop, receipt }: { text: string; letter?: Order["letter"]; failed: boolean; receipt?: boolean; onDrop?: (lineId: number) => void }) {
  if (failed || !letter) {
    return (
      <>
        {/* 복사에 실패했을 때만 알린다 */}
        {failed && (
          <p role="alert" className={s.failed}>
            복사가 안 됐어요. 아래 글을 길게 눌러 복사해 주세요
          </p>
        )}
        {/* 길게 눌러 고를 수 있는 글 */}
        <p className={receipt ? s.receipt : s.plain}>{text}</p>
      </>
    );
  }
  return (
    <div className={s.box}>
      {/* 인사 */}
      <span className={s.hello}>{letter.hello}</span>
      {letter.lines.map(({ line_id, text: line }, i) => (
        // 번호가 없는 줄은 옵션들 위에 한 번만 쓰는 상품 이름이다
        <div key={line_id ?? `head-${i}`} className={line_id === null ? s.head : s.line}>
          <span>{line}</span>
          {line_id !== null && onDrop && (
            <button type="button" aria-label={`${line.replace(/^(- |\d+\. )/, "")} 빼기`} onClick={() => onDrop(line_id)}>
              빼기
            </button>
          )}
        </div>
      ))}
      {/* 마지막 말 */}
      <span className={s.bye}>{letter.bye}</span>
    </div>
  );
}
