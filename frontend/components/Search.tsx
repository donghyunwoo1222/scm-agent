import s from "./stock.module.css"; // 이 부품의 모양

// 상품 이름으로 찾는 칸
export function Search({ value, onChange }: { value: string; onChange: (value: string) => void }) {
  return <input className={s.search} type="search" aria-label="상품 찾기" placeholder="상품 찾기" autoComplete="off" maxLength={100} value={value} onChange={(e) => onChange(e.target.value)} />;
}
