import assert from "node:assert/strict"; // 예상한 날짜와 결과를 비교한다
import { test } from "node:test"; // 새 도구 없이 날짜 계산을 검사한다
import { calendarWeeks, limitDay, moveMonth, periodHasDays } from "./calendar.ts"; // 달력에서 쓰는 날짜 계산

test("윤년과 월말에도 날짜가 밀리지 않는다", () => { // 월을 옮길 때 없는 날짜를 처리한다
  assert.equal(moveMonth("2028-01-31", 1), "2028-02-29"); // 윤년 2월에는 29일이 있다
  assert.equal(moveMonth("2027-03-31", -1), "2027-02-28"); // 평년 2월은 28일에 끝난다
  assert.equal(moveMonth("2027-12-31", 1), "2028-01-31"); // 해가 바뀌어도 같은 일을 유지한다
});

test("시안의 2월은 월요일에 시작하고 마지막 주에 빈칸이 있다", () => { // 요일과 주의 배치를 검사한다
  const weeks = calendarWeeks("2027-02-04"); // 기기 날짜 대신 시험에서 정한 날짜를 쓴다
  assert.deepEqual(weeks[0].slice(0, 3), [null, "2027-02-01", "2027-02-02"]); // 일요일은 비워 둔다
  assert.deepEqual(weeks.at(-1), ["2027-02-28", null, null, null, null, null, null]); // 다음 달은 표시하지 않는다
  assert.equal(calendarWeeks("9999-12-31").flat().filter(Boolean).at(-1), "9999-12-31"); // 마지막 연도에서도 달을 끝까지 그린다
});

test("날짜 이동은 가장 이른 날과 가장 늦은 날에 멈춘다", () => { // 경계 날짜를 포함하는지 확인한다
  assert.equal(limitDay("2027-02-04", "2027-02-05"), "2027-02-05"); // 내일부터 고르는 달력
  assert.equal(limitDay("2027-02-05", undefined, "2027-02-04"), "2027-02-04"); // 오늘까지 고르는 달력
  assert.equal(limitDay("2027-02-02", "2027-01-28", "2027-02-04"), "2027-02-02"); // 범위 안에서 선택한 날짜는 그대로 받는다
});

test("고를 수 있는 날이 있는 달과 해만 연다", () => { // 첫날이나 마지막 날 하나만 있어도 열 수 있다
  const min = "2027-12-31"; // 12월 마지막 날부터 고를 수 있다
  const max = "2028-01-01"; // 다음 해 1월 첫날까지 고를 수 있다
  assert.equal(periodHasDays("2027-12", min, max), true); // 마지막 날 한 칸이 남았다
  assert.equal(periodHasDays("2028-01", min, max), true); // 첫날 한 칸이 남았다
  assert.equal(periodHasDays("2028-02", min, max), false); // 범위 뒤의 달은 고를 수 없다
  assert.equal(periodHasDays("2027-11", min, max), false); // 범위 앞의 달은 고를 수 없다
  assert.equal(periodHasDays("2027", min, max), true); // 해의 마지막 날도 센다
  assert.equal(periodHasDays("2028", min, max), true); // 해의 첫날도 센다
  assert.equal(periodHasDays("2026", min), false); // 시작일만 있어도 지난 해를 막는다
  assert.equal(periodHasDays("2029", undefined, max), false); // 마지막 날만 있어도 다음 해를 막는다
  assert.equal(periodHasDays("2028-01", "2028-01-02", max), false); // 시작일이 더 늦으면 그달에도 고를 날이 없다
});
