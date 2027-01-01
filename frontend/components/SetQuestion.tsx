import { MAX_SET_SIZE, SET_QUESTION } from "../lib/setUnits.ts"; // 질문과 입력 범위
import type { SetAnswer, SetUnit } from "../lib/types.ts"; // 답변의 모양
import { Segment } from "./Segment"; // 기존 선택 버튼
import s from "./stock.module.css"; // 재고 화면의 모양

const OPTIONS: { value: SetUnit; label: string }[] = [ // 두 가지 세는 단위
  { value: "piece", label: "낱개로 세어요" }, // 한 개씩 센다
  { value: "set", label: "세트로 세어요" }, // 한 묶음씩 센다
];

export function SetQuestion({ hint, value, onChange }: { hint: number | null; value?: SetAnswer; onChange: (value: SetAnswer) => void }) {
  return (
    <div className={s.setFields}>
      <p>{SET_QUESTION}</p>{/* 센 상품 바로 아래에 묻는다 */}
      <Segment label={SET_QUESTION} options={OPTIONS} value={value?.unit ?? null} onChange={(unit) => onChange({ unit })} />
      {value?.unit === "piece" && (hint === null ? (
        <label>한 세트에 몇 개가 들었나요?<input type="number" inputMode="numeric" min={1} max={MAX_SET_SIZE} value={value.per_sale ?? ""} onChange={(e) => onChange({ unit: "piece", per_sale: e.currentTarget.valueAsNumber || undefined })} /></label>
      ) : <p>판매 한 건에 {hint}개씩 줄어요.</p>)}{/* 낱개로 셀 때만 구성을 확인한다 */}
    </div>
  );
}
