import { basisText, count, fullName, hasWeekend, reasonLine, signed, warnText } from "../lib/format.ts"; // 문장
import type { Item } from "../lib/types.ts"; // 제안의 모양
import { Button } from "./Button"; // 확인 버튼
import { Sheet } from "./Sheet"; // 아래에서 올라오는 창
import s from "./ui.module.css"; // 부품의 모양

// 계산 보기. 줄을 모두 더하면 주문 수량이 된다. item이 null이면 닫혀 있다
export function WhySheet({ item, onClose, onFixStock }: { item: Item | null; onClose: () => void; onFixStock?: () => void }) {
  if (!item) return null;
  const warn = warnText(item); // 먼저 알려야 하는 말
  return (
    <Sheet open over={fullName(item)} title={`왜 ${count(item.order_qty)}예요?`} onClose={onClose}>
      {warn && <p className={s.warn}>{warn}</p>}
      {/* 이유를 차례로 보여 준다 */}
      <dl className={s.lines}>
        {item.lines.map((line) => (
          <div key={line.kind}>
            <dt>{reasonLine(line, hasWeekend(item.arrival_on, item.wait_today))}</dt>
            {/* 빼는 줄에만 부호를 붙인다 */}
            <dd>{line.qty < 0 ? signed(line.qty) : count(line.qty)}</dd>
          </div>
        ))}
        <div className={s.sum}>
          <dt>주문할 수량</dt>
          <dd>{count(item.order_qty)}</dd>
        </div>
      </dl>
      {/* 자료 기준일과, 직접 알려 주신 값인지 */}
      <p className={s.basis}>{basisText(item)}</p>
      <Button onClick={onClose}>확인</Button>
      {onFixStock && (
        <Button kind="quiet" onClick={onFixStock}>
          재고 고치기
        </Button>
      )}
    </Sheet>
  );
}
