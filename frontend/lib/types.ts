// 서버와 주고받는 값의 모양. 날짜는 "2027-01-02", 금액은 원 단위 정수, 모르는 값은 null이다(0이 아니다)

export type Day = string; // "2027-01-02" 모양의 한국 날짜
export type Source = "assumed" | "recounted" | "measured"; // 직접 알려 주신 값 / 다시 센 재고로 배운 값 / 실제 판매 기록
export type Span = 7 | 14 | 30; // 한 번에 사는 날수
export type DueState = "estimated" | "confirmed" | "unknown"; // 도착일: 규칙으로 센 날 / 거래처가 답한 날 / 모름
export type HoldReason = "later" | "skip_once" | "supplier_out"; // 나중에 / 이번만 빼기 / 거래처에 물건이 없어요
export type Status = "approved" | "ordered" | "received" | "closed" | "cancelled"; // 승인함 / 주문함 / 도착 / 마감 / 취소

// ---- 판매 파일 ----

export type Shop = "smartstore" | "coupang"; // 파일을 받을 수 있는 쇼핑몰
export type Channel = Shop | "other"; // 파는 곳. other는 매장이나 다른 쇼핑몰

// 상품 하나가 한 곳에서 하루에 얼마나 팔리는지
export type Place = {
  channel: Channel; // 파는 곳
  basis: "measured" | "answered" | "few_days" | "before_stockout" | "missing" | "ask"; // 실제 기록 / 알려 주신 값 / 며칠뿐인 자료 / 품절 전 / 자료 없음 / 물어봐야 함
  daily_text: string; // "하루 10개"
  days: number; // 평균을 낸 날수
  last_on: Day | null; // 자료가 있는 마지막 날. 파일이 없으면 null
  days_old: number | null; // 그날부터 며칠 지났는지
};

// GET /api/sales
export type Sales = {
  sells_on: Channel[] | null; // 어디서 파는지. null이면 아직 묻지 않았다
  files: { id: number; channel: Shop; from_on: Day; to_on: Day; uploaded_on: Day; undone: boolean }[]; // 넣은 파일
  places: { channel: Shop; last_on: Day; days_old: number }[]; // 쇼핑몰마다 자료가 있는 마지막 날
};

export type SalesColumns = { order: string | null; product: string | null; option: string | null; qty: string | null; date: string | null; status: string[] }; // 고른 칸의 이름. 못 찾았으면 null
export type SalesGap = { from_on: Day; to_on: Day }; // 주문이 하나도 없는 기간
export type SalesItem = { key: number; name: string; option_name: string; qty: number; product_id: number | null; renamed_from: number | null; like_id: number | null }; // 처음 보는 상품. 이름이 같아 저절로 이었으면 product_id가, 이름이 바뀐 것 같으면 renamed_from(옛 상품)이, 다른 쇼핑몰에서 파는 같은 상품 같으면 like_id가 있다
export type SalesCounts = Record<"new" | "same" | "cancelled" | "returned" | "exchanged" | "unpaid" | "unknown" | "unreadable", number>; // 종류마다 몇 건인지

// POST /api/sales/check. 꼭 필요한 칸을 못 찾았으면 period부터 뒤는 모두 null이다
export type SalesCheck = {
  columns: { name: string; private: boolean }[]; // 파일의 칸. private은 구매자 칸이라 고를 수 없다
  picked: SalesColumns; // 고른 칸
  confirmed: boolean; // 전에 맞다고 한 칸인지. 그러면 다시 묻지 않는다
} & (
  | { period: null }
  | {
      period: SalesGap; // 판매를 세는 기간
      changed: boolean; // 넣으면 바뀌는 것이 있는지. false면 이미 넣은 파일이다
      counts: SalesCounts;
      asks: { text: string; count: number }[]; // 처음 보는 상태 가운데 아직 답하지 않은 것
      gaps: SalesGap[]; // 정말 안 팔렸는지 물을 기간
      items: SalesItem[]; // 처음 보는 상품. 많이 팔린 순서
      goods: Pick<SalesItem, "name" | "option_name" | "qty">[]; // 파일에서 많이 팔린 상품 5개까지. 맞는 파일인지 알아보게 한다
      goods_count: number; // 파일에서 팔린 상품의 수
      ask_places: boolean; // "어디서 파세요?"를 물어야 하는지
      seen: string; // 넣을 때 그대로 돌려보낸다. 그 사이에 바뀌었는지 서버가 안다
    }
);

// 파일 때문에 달라진 상품
export type SalesChange = Record<"before" | "after", { daily_text: string; source: Source; stock: number | null }> & { product_id: number; name: string; option_name: string | null; stock_unit?: SetUnit };

// POST /api/sales/files. file_id가 null이면 새로 바뀔 것이 없어 저장하지 않았다
export type SalesDone = { file_id: number | null; period: SalesGap; counts: SalesCounts; changed: SalesChange[]; new_products: number };

// 파일을 넣은 뒤 물어볼 상품 하나
export type TodoItem = {
  product_id: number; // 상품 번호
  name: string; // 상품 이름
  option_name: string | null; // 옵션
  count_id: number; // 마지막으로 센 기록. 답할 때 그대로 돌려보낸다
  counted_on: Day; // 그날
  counted_at: string | null; // 그때의 시각. 재고 파일로 지난날의 재고를 넣었으면 모른다
  qty: number; // 물어볼 수량
  stock_unit?: SetUnit; // 세트 상품의 단위
};
export type TodoReturn = TodoItem & { kind: "return" | "exchange" }; // 반품이나 교환이 끝난 상품
export type TodoDay = { on: Day; channel: Shop; items: TodoItem[] }; // 재고를 센 날과, 그날 팔린 상품. qty는 그날의 판매다

// GET /api/sales/todo
export type TodoResell = Pick<TodoItem, "product_id" | "name" | "option_name" | "qty" | "stock_unit"> & { stopped_on: Day }; // 그만 팔았는데 그 뒤에 팔린 상품
export type Todo = { resell: TodoResell[]; returns: TodoReturn[]; days: TodoDay[] };
export type Answered = { batch_id?: string; todo: Todo }; // 답한 뒤. batch_id로 되돌린다. 다시 파는지의 답에는 없다

// ---- 재고 파일 ----

export type StockColumns = { product: string | null; option: string | null; stock: string | null }; // 고른 칸의 이름
export type StockFileRow = { key: number; name: string; option_name: string; qty: number; product_id: number | null; like_id: number | null }; // 이름이 같은 상품이 있으면 product_id가, 비슷하면 like_id가 있다

// POST /api/stock/file. 저장하지 않고 읽기만 한다. 칸을 못 찾았으면 rows가 null이다
export type StockCheck = {
  columns: { name: string; private: boolean }[]; // 파일의 칸
  picked: StockColumns; // 고른 칸
  rows: StockFileRow[] | null; // 재고를 읽은 줄
  skipped: number; // 재고가 비었거나 숫자가 아닌 줄
  twice: number; // 여러 번 적혀 뺀 상품
  stopped: number; // 이제 안 파는 상품
};

// ---- 설정, 거래처, 상품 ----

// 사업장 기본값. null은 아직 답하지 않아서 앱이 처음 값으로 채운다는 뜻이다
export type Workspace = {
  name: string | null; // 가게 이름
  safety_days: number | null; // 늦게 올 때를 위한 여유
  span_days: number | null; // 한 번에 며칠치를 사는지
  lead_days: number | null; // 며칠 만에 오는지
  count_weekends: boolean | null; // 답한 날수에 주말이 들어 있는지
  delivers_weekend: boolean | null; // 주말에도 오는지
};

// GET /api/me
export type Me = {
  workspace: Workspace; // 사업장 기본값
  setup_done: boolean; // 첫 설정을 마쳤는지
  account_key: string; // 적던 내용을 계정마다 나눠 두는 뜻 없는 글자
  withdrawal: { delete_on: Day; can_restore: boolean } | null; // 복구 선택과 삭제 날짜
  needs_terms: boolean; // 이용약관에 동의를 받아야 하는지
  notify: {
    on: boolean | null; // 알림을 받을지. null이면 아직 묻지 않았다
    hour: number; // 매일 받는 시간(7~20)
    public_key: string | null; // 알림을 신청할 때 쓰는 키. null이면 서버에서 알림을 켜지 않았다
    devices: number; // 알림을 받을 기기 수
  };
  today: Day; // 한국의 오늘
};

// GET /api/account
export type AccountSummary = {
  counts: { products: number; suppliers: number; orders: number; incoming: number }; // 가게 자료 개수
  defaults: Record<"lead_days" | "span_days" | "safety_days", { value: number | null; source: "user" | "app" }>; // 계산값과 출처
  delete_on: Day; // 자료를 지울 날짜
  support_url: string | null; // 문의할 주소
};

// GET /api/legal의 legal. 글이나 값이 하나라도 비면 null이 온다
export type Legal = { privacy: string; terms: string; version: number }; // 두 글과 이용약관의 판

// GET /api/arrival: 저장하지 않는 도착일 미리 보기
export type Arrival = {
  ordered_on: Day; // 주문하는 날
  arrival_on: Day; // 오는 날
  wait_days: number; // 달력으로 기다리는 날수
  count_weekends: boolean; // 주말을 넣어 셌는지
};

export type SupplierRef = { id: number; name: string }; // 목록에서 쓰는 거래처

// 거래처. null인 칸은 사업장 기본값을 쓴다
export type Supplier = SupplierRef & {
  lead_days: number | null; // 며칠 만에 오는지
  count_weekends: boolean | null; // 답한 날수에 주말이 들어 있는지
  delivers_weekend: boolean | null; // 주말에도 오는지
  span_days: number | null; // 한 번에 며칠치를 사는지
  min_order_amount: number | null; // 최소 주문 금액
  arrival_on: Day; // 오늘 주문하면 오는 날
  wait_days: number; // 달력으로 기다리는 날수
};

// 상품 재고. 한 번도 안 셌으면 재고 전체가 null이다
export type Stock = {
  expected: number; // 지금 예상 재고
  counted: number; // 마지막으로 센 수량
  counted_on: Day; // 센 날
  as_of: Day; // 자료 기준일
  needs_count: boolean; // 다시 세어야 하는지
  mismatch: boolean; // 기록과 맞지 않는지
};

export type SetUnit = "piece" | "set"; // 재고를 세는 단위
export type SetAnswer = { unit: SetUnit; per_sale?: number }; // 답한 단위와 구성
export type SetRule = {
  pending: boolean; // 아직 단위를 모르는지
  hint: number | null; // 이름에 적힌 개수
  unit: SetUnit | null; // 지금 세는 단위
  per_sale: number | null; // 판매 한 건에 빠지는 수
  counted?: { quantity: number; on: Day } | null; // 전에 센 재고. 단위만 답하면 그대로 쓴다
  incoming: { id: number; quantity: number; due_on: Day | null }[]; // 오는 중인 줄
};

export type Product = {
  id: number; // 상품 번호
  group_id: number; // 옵션을 묶는 번호
  name: string; // 원래 이름
  short_name: string | null; // 짧은 이름
  display_name: string; // 화면에 보일 이름
  option_name: string | null; // 색이나 크기
  supplier: SupplierRef | null; // 거래처. 아직 모르면 null
  sales_qty: number | null; // 알려 주신 판매량
  sales_days: 1 | 7 | 30 | null; // 그 판매량이 며칠 동안인지
  daily_text: string; // "하루 10개"
  source: Source; // 판매량의 출처
  places: Place[]; // 파는 곳마다의 판매량. 판매 파일과 이어지지 않았으면 비었다
  unit_price: number | null; // 단가
  box_size: number | null; // 한 박스에 몇 개
  status: "active" | "stopped"; // 파는 중 / 이제 안 팔아요
  stock: Stock | null; // 재고. 안 셌으면 null
  reorder_point: number | null; // 주문할 때가 되는 수
  incoming_qty: number; // 오는 중인 수량
  set_rule?: SetRule | null; // 세트 상품의 재고 기준
  next_due_on: Day | null; // 다음 주문 예상일
  hold: { reason: HoldReason; until_on: Day | null } | null; // 제안을 미룬 이유
  stockout_on: Day | null; // 떨어지는 날
  days_left: number | null; // 며칠 뒤 떨어지는지
  urgent: boolean; // 지금 주문해도 비는 날이 있는지
  due: boolean; // 지금 주문할 때인지
};

// GET /api/history의 한 줄
export type StockRow = {
  on: Day; // 날짜
  kind: "sale_estimate" | "sale" | "receipt" | "return" | "exchange" | "count" | "void" | "return_void" | "count_void"; // 예상 판매 / 판매 / 도착 / 반품 / 교환 / 센 재고 / 도착 되돌림 / 반품이나 교환 되돌림 / 쇼핑몰 이름을 옮겨 센 재고를 못 쓰게 됨
  product_id: number; // 상품 번호
  name: string; // 상품 이름
  option_name: string | null; // 옵션
  stock_unit?: SetUnit; // 세트 상품을 그때 세던 단위
  change: number | null; // 늘거나 준 수량. 견줄 재고가 없으면 null
  stock_after: number | null; // 그때 남은 재고. 아직 안 센 상품이면 null
  order_id: number | null; // 이어진 주문
  note: string | null; // 덧붙인 말
};

export type MallName = { id: number; channel: Shop; name: string; option_name: string; own: boolean; leaves: boolean }; // 쇼핑몰에서 쓰는 이름. own이면 이 상품과 이름이 같고, leaves면 옮길 때 이 상품이 목록에서 빠진다
export type ProductDetail = Product & { history: StockRow[]; mall_items: MallName[] }; // GET /api/products/{id}

// ---- 오늘과 제안 ----

export type Total = { amount: number; unknown_count: number }; // 아는 금액의 합, 가격을 모르는 상품 수

// 계산 보기의 한 줄. 모두 더하면 주문 수량이다
export type ReasonLine = {
  kind: "until_arrival" | "after_arrival" | "until_next" | "safety" | "stock" | "stock_on_arrival" | "incoming" | "box";
  days: number | null; // 며칠치인지
  qty: number; // 더하면 +, 빼면 −
};

export type Basis = "due" | "weekend_ahead" | "soon" | "moved"; // 주문할 때 / 주말 몫 미리 / 곧 / 이번만 다른 곳

// 제안 하나
export type Item = {
  product_id: number; // 상품 번호
  group_id: number; // 옵션을 묶는 번호
  name: string; // 화면에 보일 이름
  needs_short_name: boolean; // 짧은 이름을 물어야 하는지
  option_name: string | null; // 옵션
  basis: Basis | null; // 왜 보여 주는지. 미리 보기에서 아직 때가 아니면 null
  suggested_qty: number; // 계산한 수량
  order_qty: number; // 박스에 맞춘 주문 수량
  stock_unit?: SetUnit; // 세트 상품은 재고와 같은 단위로 주문해요
  unit_price: number | null; // 단가
  amount: number | null; // 금액
  box_size: number | null; // 한 박스에 몇 개
  stock_expected: number; // 지금 예상 재고
  daily_text: string; // "하루 10개"
  source: Source; // 판매량의 출처
  places: Place[]; // 파는 곳마다의 판매량. 판매 파일과 이어지지 않았으면 비었다
  data_as_of: Day; // 자료 기준일
  stockout_on: Day | null; // 떨어지는 날
  days_left: number | null; // 며칠 뒤 떨어지는지
  arrival_on: Day; // 오늘 주문하면 오는 날
  wait_today: number; // 오늘 주문하면 기다리는 날수
  wait_tomorrow: number; // 내일 주문하면 기다리는 날수
  empty_days: number; // 오늘 주문해도 비는 날수
  urgent: boolean; // 급한지
  shortage: { arrives_on: Day; days: number; qty: number; empty_days: number } | null; // 오는 물건을 기다리다 비는 경우
  unconfirmed_qty: number; // 언제 올지 몰라서 뺀 수량
  recount: { expected: number; days_since: number; mismatch: boolean } | null; // 센 지 오래됐거나 재고가 안 맞을 때 묻는 말
  lines: ReasonLine[]; // 계산 보기
  last_order: { ordered_on: Day; qty: number } | null; // 지난번 주문
  span_days: number; // 며칠치로 계산했는지
  safety_days: number; // 여유를 며칠 뒀는지
  incoming_qty: number; // 오는 중인 수량
  learned: { answer_id: number; kind: LearnKind; before_qty: number | null } | null; // 배운 값으로 계산했으면 전 값의 수량. 그때는 주문할 때가 아니었으면 null
};

// 오늘 화면의 거래처 한 묶음. supplier가 null이면 "거래처를 정해 주세요"
export type TodayGroup = {
  supplier: SupplierRef | null; // 거래처
  arrival_on: Day; // 오늘 주문하면 오는 날
  wait_today: number; // 오늘 주문하면 기다리는 날수
  wait_tomorrow: number; // 내일 주문하면 기다리는 날수
  order_by: Day | null; // 이날까지 주문해야 한다
  urgent: boolean; // 급한지
  waiting_order_id: number | null; // 승인해 두고 아직 안 보낸 주문
  total: Total; // 합계
  minimum: { amount: number; short_by: number | null } | null; // 최소 주문 금액. short_by가 null이면 확실하지 않다
  due_count: number; // 주문할 상품 수
  items: Item[]; // 주문할 상품
  soon: Item[]; // 곧 주문할 상품
  held: { product_id: number; name: string; option_name: string | null; reason: HoldReason; until_on: Day | null }[]; // 미룬 상품
};

// GET /api/today
type SpeedCalc = { // 한 가지 속도로 계산한 값
  daily_text: string | null; // 하루에 팔리는 수를 읽기 쉽게 적은 말
  reorder_point: number | null; // 이 수까지 재고가 내려오면 주문해요
  order_qty: number | null; // 오늘 주문할 수량
};

export type SpeedProposal = { // 판매 속도 질문과 계산 비교
  id: number; // 질문 번호
  product_id: number; // 답을 저장할 상품 번호
  name: string; // 상품 이름
  option_name: string | null; // 옵션 이름
  stock_unit?: SetUnit; // 세트 상품의 단위
  direction: "up" | "down"; // 빨라졌는지 느려졌는지
  answer: "yes" | null; // 받아들였는지 아직 답하지 않았는지
  since: Day; // 새 계산에 쓸 첫날
  double: boolean; // 정확히 두 배인지
  from_zero: boolean; // 평소 판매량이 0인지
  original: SpeedCalc; // 평소대로 계산한 값
  adjusted: SpeedCalc; // 새 속도를 쓴 값
};

export type Today = {
  today: Day; // 한국의 오늘
  groups: TodayGroup[]; // 급한 순서의 거래처
  closure_notices: { supplier_id: number; start_on: Day; end_on: Day; days: number }[]; // 미리 주문할 상품이 있는 거래처의 쉬는 날
  waiting: { order_id: number; supplier: SupplierRef | null; line_count: number; total: Total; approved_on: Day; asks_price: boolean }[]; // 아직 주문 전. asks_price면 가격을 묻는 중이다
  arriving: {
    order_id: number; // 주문 번호
    supplier: SupplierRef | null; // 거래처
    ordered_on: Day; // 주문한 날
    due_on: Day | null; // 오는 날
    overdue: boolean; // 지났는지
    due_state: DueState; // 오는 날의 출처
    closure_delayed: boolean; // 적어 둔 예정일보다 쉬는 날 때문에 늦을 수 있는지
    line_count: number; // 상품 수
    first_item: string; // 첫 상품 이름
    qty: number; // 수량
  }[]; // 오는 물건
  ask_due: { order_id: number; line_id: number; version: number; product_id: number; product_name: string; option_name: string | null; qty: number; stock_unit?: SetUnit; due_on: Day | null }[]; // "아직 안 왔나요?"
  count: { total: number; counted: number }; // 재고를 넣을 상품 수와 센 상품 수
  upcoming: { product_id: number; name: string; option_name: string | null; next_due_on: Day; days: number; stock_expected: number; stock_unit?: SetUnit }[]; // 다음에 주문할 상품 3개
  calm_count: number; // 지금 주문하지 않아도 되는 상품 수
  recounts: number[]; // 오늘 다시 셀 상품 번호. 많아야 3개
  data_as_of: Day | null; // 자료 기준일. 센 상품이 없으면 null
  old_sales: { channel: Shop; days_old: number } | null; // 새 판매 파일을 올려야 할 쇼핑몰. 7일을 넘지 않았으면 null
  speeds: SpeedProposal[]; // 답할 질문과 지금 쓰는 새 판매 속도
};

export type Plans = { items: Item[]; total: Total; arrival_on: Day; wait_days: number }; // GET /api/plans: 저장하지 않는 미리 보기

// ---- 주문 ----

export type OrderSummary = {
  id: number; // 주문 번호
  supplier: SupplierRef | null; // 거래처
  status: Status; // 상태
  on: Day; // 주문일. 없으면 승인일
  first_item: string; // 첫 상품 이름
  line_count: number; // 상품 수
  total: Total; // 합계
  due_on: Day | null; // 오는 날
  partly_received: boolean; // 일부만 왔는지
};

export type OrderLine = {
  id: number; // 줄 번호
  version: number; // 바뀔 때마다 1씩 커지는 번호. 다른 기기에서 바꿨는지 본다
  product_id: number; // 상품 번호
  group_id: number; // 옵션을 묶는 번호
  name: string; // 상품 이름
  option_name: string | null; // 옵션
  box_size: number | null; // 한 박스에 몇 개
  qty: number; // 주문 수량
  stock_unit?: SetUnit; // 세트 상품을 주문한 때의 단위
  now_unit?: SetUnit; // 온 수량과 남은 수량의 단위
  unit_price: number | null; // 단가
  amount: number | null; // 금액
  status: Status; // 줄의 상태
  due_on: Day | null; // 오는 날
  due_state: DueState; // 오는 날의 출처
  received_qty: number; // 온 수량(불량 포함)
  rejected_qty: number; // 불량 수량
  remaining_qty: number; // 아직 안 온 수량
};

export type Order = {
  id: number; // 주문 번호
  supplier: SupplierRef | null; // 거래처
  status: Status; // 줄에서 구한 상태
  approved_on: Day | null; // 승인일
  ordered_on: Day | null; // 주문일
  received_on: Day | null; // 도착일
  is_direct: boolean; // 직접 적은 주문인지
  asks_price: boolean; // 가격부터 묻는 글로 시작했는지. 상품마다 어떻게 됐는지 답해야 끝난다
  total: Total; // 합계
  message: string; // 보낼 글 전체
  letter: { hello: string; lines: { line_id: number | null; text: string }[]; bye: string }; // 보낼 글을 나눈 것. 묶음 이름 줄은 번호가 없다
  last_receipt: {
    batch_id: string; // 도착을 적은 묶음 번호
    lines: { line_id: number; arrived_qty: number; rejected_qty: number; in_count: boolean; stock_unit?: SetUnit }[]; // 줄마다 온 수량. in_count면 센 재고에 이미 들어 있어 더하지 않았다
    extras: { product_id: number; name: string; option_name: string | null; qty: number; in_count: boolean; stock_unit?: SetUnit }[]; // 주문하지 않았는데 와서 팔기로 한 상품
    message: string | null; // 덜 왔을 때 보낼 글
    arrival: ReceivingDraft | null; // 끝낼 때 적은 그대로. 되돌리면 다시 연다
    can_undo: boolean; // 되돌릴 수 있는지
  } | null;
  receipt_letters: { batch_id: string; arrived_on: Day | null; message: string }[]; // 보관한 도착 글
  already_incoming: { product_id: number; qty: number }[]; // 이미 오는 중인 수량
  lines: OrderLine[]; // 상품 줄
  unlearned?: boolean; // 되돌리기와 취소의 답에만 있다. 이 주문을 보고 배운 값도 전 값으로 돌렸는지
};

// 발주서 인쇄에 쓰는 정보
export type PrintOrder = {
  shop_name: string | null; // 가게 이름
  date: Day | null; // 발주서에 적는 날
  lines: { name: string; option: string | null; qty: number; stock_unit?: SetUnit | null }[]; // 상품과 옵션, 주문 수량과 단위
};

// ---- 주문하는 모습을 보고 배우기 ----

export type LearnKind = "late" | "early" | "weekend" | "span" | "sales"; // 늦음 / 빨라짐 / 주말에도 옴 / 며칠치 / 파는 양

// GET /api/orders/{id}/question, GET /api/products/{id}/question. evidence와 to는 답할 때 그대로 돌려보낸다
export type Question = { evidence: string } & (
  | { kind: "late" | "early" | "weekend"; from: number; to: number; arrived_on: Day; skips_weekends: boolean } // 걸리는 날. skips_weekends면 주말을 빼고 센 날수다
  | { kind: "span"; from: number; to: number } // 며칠치
  | { kind: "sales"; from: [number, number]; to: [number, number]; from_text: string; to_text: string } // 판매량 [개수, 기간]
  | { kind: "missing"; from: [number, number]; to: null; from_text: string; to_text: null } // 도착을 안 적은 것 같다. 답을 보내지 않는다
);

// ---- 도착 ----

// 세던 수량. 끝내기 전까지는 재고가 바뀌지 않는다
export type ReceivingDraft = {
  arrived_on: Day | null; // 온 날. 모르면 null
  lines: { id: number; version: number; arrived_qty: number; rejected_qty: number; checked: boolean; in_count: boolean | null; count_id?: number }[]; // 줄마다 센 수량
  extras: { product_id: number | null; name: string | null; qty: number; keep: boolean; in_count?: boolean | null; count_id?: number }[]; // 주문하지 않은 상품. keep이면 팔고, 아니면 돌려보낸다
};

export type Receiving = { order: Order; draft: ReceivingDraft | null }; // GET /api/orders/{id}/receiving
export type Received = { batch_id: string; order: Order; products: Product[]; message: string | null }; // POST /api/orders/{id}/receive

// ---- 409로 돌아오는 자세한 내용 ----

export type ConflictDetails = {
  PLAN_CHANGED: { product_id: number; before: number; now: number }[]; // 수량이 바뀌었다. now가 0이면 주문하지 않아도 된다
  ALREADY_APPROVED: { product_id: number; order_id: number }[]; // 이미 승인했다
  APPROVED_EXISTS: { product_id: number; order_id: number; qty: number }[]; // 승인해 둔 주문이 있다
  UNUSUAL_STOCK: { product_id?: number; index?: number; days: number }[]; // 90일치가 넘는 재고
  SET_UNIT_REQUIRED: { product_id?: number; index?: number; hint?: number | null }[]; // 낱개인지 세트인지 먼저 답해야 한다
  COUNTED_LATER: { product_id: number }[]; // 넣으려는 날보다 뒤에 센 기록이 있다
  ASK_IN_COUNT: { line_id: number | null; product_id: number; counted: number; stock_unit?: SetUnit | null; count_id: number }[]; // 센 재고에 들어 있는지 묻는다. 주문하지 않은 상품이면 line_id가 null이다
  ALREADY_RECEIVED: { lines: { id: number; received_qty: number; just_received_qty: number; just_rejected_qty: number }[]; order: Order }; // 다른 기기에서 먼저 적었다
  CHANGED_ELSEWHERE: Order | { product_id: number; supplier_id: number }[]; // 다른 기기에서 바꿨다. 승인할 때는 상품마다 지금 거래처를 준다
  ASK_DUE: { product_id: number; order_id: number; line_id: number }[]; // 전에 주문한 것이 왔는지 먼저 물어야 한다
  CANNOT_PLAN: { product_id: number }[]; // 재고나 걸리는 날을 모른다
  DUPLICATE_SUPPLIER: { id: number }; // 같은 이름의 거래처가 있다
  BELOW_RECEIVED: { received: number }; // 이미 온 수량보다 작다
  COUNT_NEEDED: { product_id: number; name: string; option_name: string | null }[]; // 합치려면 다시 세야 한다
  ORDER_LEFT: { product_id: number; order_id: number; approved: boolean }[]; // 안 보낸 글(approved)이나 오는 물건이 있어 합칠 수 없다
  WRONG_COLUMN: { field: keyof SalesColumns } & Pick<SalesCheck, "columns" | "picked">; // 고른 칸이 틀린 것 같다. 다시 고를 수 있게 칸 목록도 준다
};
