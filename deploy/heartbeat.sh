#!/usr/bin/env bash
# 2분마다 cron이 부른다. 이상이 없을 때만 밖의 감시 서비스에 "정상" 신호를 보낸다.
# 신호가 끊기면 감시 서비스가 메일을 보낸다. 서버가 통째로 꺼져도 신호가 끊기므로 알 수 있다.
set -uo pipefail # 하나가 실패해도 나머지를 확인해야 해서 -e는 쓰지 않는다
deploy_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd) # 어느 폴더에서 실행해도 배포 파일을 찾는다
backup_ok="$HOME/scm-backups/.last-ok" # backup.sh가 끝까지 성공하면 시각을 새로 남기는 파일이다
disk_limit=85 # 디스크를 이만큼(%) 쓰면 알린다 [임시]
broken=0 # 이상이 하나라도 있으면 1이 된다

read_env() { # 운영 설정에서 값 하나를 읽는다. 파일을 실행하지 않는다
  sed -n "s/^$1=//p" "$deploy_dir/.env" | tail -n 1 | sed 's/[[:space:]]#.*//' | tr -d "\"' \r" # 줄 끝 설명, 따옴표, 빈칸, 윈도 줄바꿈은 뺀다
} # 값 읽기가 끝났다

say() { # 이상을 서버 기록에만 남긴다. 밖으로는 내용을 보내지 않는다
  printf '%s %s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$1" # 세계 표준시와 짧은 이유를 적는다
  broken=1 # 마지막에 실패로 끝낸다
} # 기록이 끝났다

ping_out() { # 이름이 $1인 설정의 주소로 정상 신호를 보낸다
  local url # 이 함수 안에서만 쓰는 이름이다
  url=$(read_env "$1") # 신호 주소를 아는 사람은 가짜 신호를 보낼 수 있어 .env에만 둔다
  if [[ -z "$url" ]]; then say "$1 값이 비어 있음"; return; fi # 안 적은 것을 정상으로 넘기지 않는다
  # 주소가 틀려도 200과 "OK (not found)"로 답하므로 글까지 본다. 잠깐 실패하면 두 번 더 한다
  [[ "$(curl -fsS --max-time 10 --retry 2 "$url")" == OK ]] || say "$1 신호를 보내지 못함" # 연결 실패와 틀린 주소를 함께 잡는다
} # 신호 보내기가 끝났다

# 1. 서비스: 셀러와 같은 길(CloudFront → 화면 → 서버 → DB)과 5분 작업을 본다.
site=ok # 이상을 찾으면 비운다
if ! curl -fsS --max-time 10 "$(read_env APP_ORIGIN)/health" 2>/dev/null | grep -q '"status":"ok"'; then # DB가 안 되면 503이 온다
  site= # 신호를 보내지 않는다
  say '사이트나 DB가 응답하지 않음' # 자세한 원인은 서버 로그에서 본다
fi # 사이트 확인이 끝났다
jobs=$(timeout 20 docker compose --env-file "$deploy_dir/.env" -f "$deploy_dir/compose.yml" ps --format '{{.Health}}' jobs 2>/dev/null) # compose.yml의 상태 확인 결과를 읽는다
if [[ "$jobs" != healthy ]]; then # 꺼졌거나 12분 넘게 정상 종료가 없다
  site= # 신호를 보내지 않는다
  say '5분 작업이 정상이 아님' # 작업 로그에서 원인을 본다
fi # 작업 확인이 끝났다
if [[ -n "$site" ]]; then ping_out HEARTBEAT_SERVICE_URL; fi # 둘 다 정상일 때만 보낸다

# 2. 관리: 당장 멈추지는 않지만 오늘 안에 봐야 하는 백업과 디스크다.
upkeep=ok # 이상을 찾으면 비운다
if [[ -z "$(find "$backup_ok" -mmin -1560 2>/dev/null)" ]]; then # 26시간 = 하루 + 여유 2시간
  upkeep= # 신호를 보내지 않는다
  say '26시간 안에 S3까지 올린 백업이 없음' # 업로드만 실패해도 여기에 걸린다
fi # 백업 확인이 끝났다
used=$(df --output=pcent "$HOME" | tail -n 1 | tr -dc '0-9') # 쓴 비율에서 숫자만 남긴다
if (( ${used:-100} >= disk_limit )); then # 읽지 못하면 꽉 찬 것으로 본다
  upkeep= # 신호를 보내지 않는다
  say "디스크를 ${used:-?}% 사용 중" # 비율만 적는다
fi # 디스크 확인이 끝났다
if [[ -n "$upkeep" ]]; then ping_out HEARTBEAT_UPKEEP_URL; fi # 둘 다 정상일 때만 보낸다
exit "$broken" # 직접 실행했을 때도 이상이 있었는지 알 수 있다
