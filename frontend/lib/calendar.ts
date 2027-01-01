import { addDays } from "./order.ts"; // 시간대에 영향받지 않는 날짜 더하기
import type { Day } from "./types.ts"; // 연-월-일 문자열

export const firstOfMonth = (day: Day): Day => `${day.slice(0, 7)}-01`; // 그달의 첫날
export const dayOfWeek = (day: Day) => new Date(day).getUTCDay(); // 일요일은 0으로 센다
const FIRST_DAY = "0001-01-01"; // 네 자리 연도에서 서버가 받는 가장 이른 날
const LAST_DAY = "9999-12-31"; // 네 자리 연도에서 서버가 받는 가장 늦은 날

export function periodHasDays(period: string, min = FIRST_DAY, max = LAST_DAY): boolean { // 연도나 연월 안에 고를 수 있는 날이 있는지 본다
  if (min && max && min > max) return false; // 시작일이 마지막 날보다 늦으면 범위가 비어 있다
  return (!min || period >= min.slice(0, period.length)) && (!max || period <= max.slice(0, period.length)); // 같은 해나 달의 경계 날짜도 포함한다
}

export function moveMonth(day: Day, step: number): Day { // 월을 옮기고 가능하면 일은 유지한다
  const first = new Date(firstOfMonth(day)); // 날짜 문자열은 UTC 자정으로 읽힌다
  first.setUTCMonth(first.getUTCMonth() + step + 1, 0); // 옮긴 달의 마지막 날을 구한다
  const number = Math.min(Number(day.slice(8)), first.getUTCDate()); // 31일이 없으면 마지막 날을 쓴다
  first.setUTCDate(number); // 같은 일 또는 마지막 날로 맞춘다
  return limitDay(first.toISOString().slice(0, 10)); // 네 자리 연도 날짜로 돌려준다
}

export function calendarWeeks(day: Day): (Day | null)[][] { // 앞뒤 빈칸을 포함해 한 주씩 만든다
  const first = firstOfMonth(day); // 표시할 달의 첫날
  const last = new Date(first); // 마지막 날을 알아낼 UTC 날짜
  last.setUTCMonth(last.getUTCMonth() + 1, 0); // 다음 달의 0일이 이 달의 마지막 날이다
  const blanks = dayOfWeek(first); // 첫날 앞의 빈칸 수
  const days = last.getUTCDate(); // 이 달의 날짜 수
  const rows = Math.ceil((blanks + days) / 7); // 마지막 날이 들어가는 줄까지 그린다
  return Array.from({ length: rows }, (_, row) => Array.from({ length: 7 }, (_, column) => { // 한 주는 일곱 칸이다
    const offset = row * 7 + column - blanks; // 이 칸이 첫날에서 며칠 떨어졌는지
    return offset >= 0 && offset < days ? addDays(first, offset) : null; // 이 달 밖은 빈칸이다
  }));
}

export function limitDay(day: Day, min = FIRST_DAY, max = LAST_DAY): Day { // 날짜를 고를 수 있는 범위에 맞춘다
  if (day.startsWith("+")) return max; // 다섯 자리 연도로 넘어간 날짜는 끝에 멈춘다
  if (min && day < min) return min; // 너무 이르면 가장 이른 날
  if (max && day > max) return max; // 너무 늦으면 가장 늦은 날
  return day; // 범위 안에서는 그대로 쓴다
}
