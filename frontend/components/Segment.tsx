import s from "./ui.module.css"; // 부품의 모양

// 여럿 가운데 하나를 고르는 줄. 아직 안 골랐으면 value는 null
export function Segment<T extends string | number>({ label, options, value, onChange, separated }: { label: string; options: { value: T; label: string }[]; value: T | null; separated?: boolean; onChange: (value: T) => void }) {
  return (
    <div className={separated ? s.receivedChoices : s.segment} role="group" aria-label={label}>
      {options.map((o) => (
        <button key={o.value} type="button" aria-pressed={o.value === value} onClick={() => onChange(o.value)}>
          {o.label}
        </button>
      ))}
    </div>
  );
}
