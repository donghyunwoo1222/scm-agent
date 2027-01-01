// 개인정보 처리방침과 이용약관. 서버가 준 글을 화면이 그릴 조각으로 나눈다

export type LegalDoc = { path: string; title: string; key: "privacy" | "terms" }; // 주소, 제목, 서버 답의 이름
export type Block = { kind: "title"; text: string } | { kind: "text"; text: string } | { kind: "list"; items: string[] } | { kind: "table"; head: string[]; rows: string[][] }; // 조각 하나

export const PRIVACY: LegalDoc = { path: "/privacy", title: "개인정보 처리방침", key: "privacy" };
export const TERMS: LegalDoc = { path: "/terms", title: "이용약관", key: "terms" };

const cells = (line: string) => line.split("|").slice(1, -1).map((cell) => cell.trim()); // "| 가 | 나 |" → ["가", "나"]

// 글을 조각으로 나눈다. 우리 글에 쓰는 네 가지(## 제목, - 목록, | 표 |, 문단)만 안다
export function blocks(text: string): Block[] {
  const made: Block[] = [];
  for (const part of text.trim().split(/\n\s*\n/)) {
    const lines = part.split("\n").map((line) => line.trim()); // 빈 줄로 나눈 한 묶음
    if (lines[0].startsWith("## ")) made.push({ kind: "title", text: lines[0].slice(3) });
    else if (lines[0].startsWith("- ")) made.push({ kind: "list", items: lines.map((line) => line.slice(2)) });
    else if (lines[0].startsWith("|")) made.push({ kind: "table", head: cells(lines[0]), rows: lines.slice(2).map(cells) }); // 둘째 줄은 구분선이다
    else made.push({ kind: "text", text: lines.join(" ") });
  }
  return made;
}
