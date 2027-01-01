import { createContext } from "react"; // 안쪽 화면에 값을 넘기는 도구

// PC 왼쪽 목록 안에서만 지금 주소가 들어 있다. 휴대폰이나 오른쪽 내용이면 null
export const ListPane = createContext<string | null>(null);

export const SAVED = "app-saved"; // 저장이 끝났다고 왼쪽 목록에 알리는 이름
