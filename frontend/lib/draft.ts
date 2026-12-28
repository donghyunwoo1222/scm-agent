// 적던 내용을 이 기기에 남긴다. 계정마다 이름을 나눠서 다른 사람 것과 섞이지 않는다

const nameOf = (account: string, name: string) => `draft:${account}:${name}`; // 보관함 이름

// 적던 내용을 남긴다. 날짜가 바뀌면 버릴 것에만 day를 넣는다
export function saveDraft(account: string, name: string, value: unknown, day?: string): void {
  try {
    localStorage.setItem(nameOf(account, name), JSON.stringify({ value, day })); // 글자로 바꿔 넣는다
  } catch {
    // 보관함이 꽉 찼거나 막혀 있어도 적는 일은 계속할 수 있어야 한다
  }
}

// 적던 내용을 꺼낸다. 없거나, 못 읽거나, 날짜가 바뀌었으면 null
export function loadDraft<T>(account: string, name: string, day?: string): T | null {
  try {
    const saved = JSON.parse(localStorage.getItem(nameOf(account, name)) ?? "null"); // 없으면 null
    return saved && saved.day === day ? saved.value : null; // 날짜까지 같아야 쓴다
  } catch {
    return null; // 깨진 내용은 없는 것으로 본다
  }
}

// 서버에 저장했으면 적던 내용은 지운다
export function clearDraft(account: string, name: string): void {
  localStorage.removeItem(nameOf(account, name));
}

// 로그아웃할 때 부른다. 적던 내용과 요청 번호를 모두 지운다
export function clearAllDrafts(): void {
  for (const key of Object.keys(localStorage)) {
    if (key.startsWith("draft:") || key.startsWith("key:")) localStorage.removeItem(key); // 우리 것만 지운다
  }
}
