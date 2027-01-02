"use client"; // 오늘 화면에서 바로 답해요

import { useState } from "react"; // 답과 오류를 기억해요
import { errorText, isCode, send } from "../lib/api"; // 답을 보내고 오류를 읽어요
import { count, fullName, monthDay } from "../lib/format"; // 수와 이름과 날짜를 읽기 쉽게 적어요
import type { SetUnit, SpeedProposal } from "../lib/types"; // 오늘 받은 판매 속도
import { Button } from "./Button"; // 같은 버튼을 써요
import { Notice } from "./Notice"; // 결과를 알려요
import s from "./speed.module.css"; // 비교표의 간격

const MISSING = "자료 없음"; // 아직 모르는 값에 써요
const amount = (qty: number | null, unit?: SetUnit) => qty === null ? MISSING : count(qty, unit); // 0개는 아는 값이에요

function prompt(item: SpeedProposal) { // 실제 변화에 맞게 물어요
  if (item.direction === "down") return "요즘 절반 이하로 팔려요. 이 속도로 계산할까요?"; // 느려졌어요
  if (item.from_zero) return "요즘 판매가 늘었어요. 이 속도로 계산할까요?"; // 평소 0이면 배수를 말하지 않아요
  return item.double ? "요즘 2배로 팔려요. 이 속도로 계산할까요?" : "요즘 2배 이상 팔려요. 이 속도로 계산할까요?"; // 빨라졌어요
}

export function SpeedCard({ item, onAnswered }: { item: SpeedProposal; onAnswered: () => void }) { // 상품 하나의 판매 속도를 보여 줘요
  const [saved, setSaved] = useState<boolean | null>(null); // 다시 읽는 동안 답을 표시해요
  const [error, setError] = useState<unknown>(null); // 실패하면 다시 눌러 볼 수 있어요
  const { original, adjusted } = item; // 두 계산을 나란히 놓아요
  const accepted = item.answer === "yes" || saved === true; // 받은 답이나 방금 저장한 답을 봐요
  const rows = [ // 왼쪽에 이름을, 오른쪽에 값을 적어요
    ["하루 판매량", original.daily_text ?? MISSING, adjusted.daily_text ?? MISSING], // 하루에 팔린 수
    ["주문할 때의 재고", amount(original.reorder_point, item.stock_unit), amount(adjusted.reorder_point, item.stock_unit)], // 주문할 재고 기준
    ["오늘 주문량", amount(original.order_qty, item.stock_unit), amount(adjusted.order_qty, item.stock_unit)], // 오늘 주문할 수
  ];

  async function answer(yes: boolean) { // 눌렀던 질문에 답해요
    setError(null); // 지난 오류를 치워요
    try {
      await send("POST", `/api/products/${item.product_id}/speed`, { proposal_id: item.id, yes }); // 서버에 답을 저장해요
      setSaved(yes); // 다시 읽기 전에도 버튼을 닫아요
      onAnswered(); // 오늘 주문량과 질문을 다시 읽어요
    } catch (problem) {
      setError(problem); // 화면에서 실패한 이유를 알려요
    }
  }

  return (
    <article className={s.card}>
      {/* 이름과 질문을 같이 읽어요 */}
      <h3>{fullName(item)}</h3>
      <p>{accepted ? "새 판매 속도로 계산하고 있어요." : saved === false ? "원래 계산을 써요." : prompt(item)}</p>
      {accepted && <p className={s.since}>{monthDay(item.since)}부터의 판매로 계산해요.</p>}
      {/* 행사로 며칠만 많이 팔린 속도로 계산하면 너무 많이 사게 돼요 */}
      {!accepted && saved === null && item.direction === "up" && <p className={s.since}>행사 때문에 늘었다면 ‘아니요’를 눌러 주세요</p>}
      {/* 같은 줄에서 원래 값과 새 값을 비교해요 */}
      <table aria-label={`${fullName(item)} 판매 속도 계산 비교`}>
        <thead>
          <tr><td /><th scope="col">원래 계산</th><th scope="col">새 계산</th></tr>
        </thead>
        <tbody>
          {rows.map(([label, before, after]) => (
            <tr key={label}><th scope="row">{label}</th><td>{before}</td><td>{after}</td></tr>
          ))}
        </tbody>
      </table>
      {/* 아직 답하지 않았으면 네와 아니요를 골라요 */}
      {!accepted && saved === null && (
        <div className={s.actions}>
          <Button kind="quiet" onClick={() => answer(false)}>아니요</Button>
          <Button kind="weak" onClick={() => answer(true)}>네</Button>
        </div>
      )}
      {/* 다른 기기에서 바뀌었으면 다시 읽을 수 있어요 */}
      {error != null && <Notice text={errorText(error)} action={isCode(error, "SPEED_CHANGED") ? { label: "다시 읽기", onClick: onAnswered } : undefined} />}
    </article>
  );
}
