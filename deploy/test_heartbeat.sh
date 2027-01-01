#!/usr/bin/env bash
# heartbeat.sh 시험. 가짜 curl, docker, df를 끼워 이상이 있을 때 신호를 안 보내는지 본다. 인터넷과 Docker를 쓰지 않는다.
set -euo pipefail # 예상과 다르면 바로 멈춘다
here=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd) # 시험할 파일이 있는 폴더다
box=$(mktemp -d) # 쓰고 버리는 폴더다
trap 'rm -rf -- "$box"' EXIT # 끝나면 치운다
export HOME="$box/home" BOX="$box" # 진짜 홈 폴더를 건드리지 않는다
mkdir -p "$box/bin" "$box/deploy" "$HOME/scm-backups" # 가짜 명령, 설정, 백업 폴더를 만든다
cp "$here/heartbeat.sh" "$box/deploy/" # 진짜 .env 옆에서 돌리지 않는다
printf '%s\n' 'APP_ORIGIN=https://shop.test # 설명' 'HEARTBEAT_SERVICE_URL=https://ping.test/service' \
  'HEARTBEAT_UPKEEP_URL="https://ping.test/upkeep"' > "$box/deploy/.env" # 만든 값만 쓴다
cat > "$box/bin/curl" <<'FAKE'
#!/usr/bin/env bash
url=${!#} # 마지막 인자가 주소다
case "$url" in
  https://shop.test/health) [[ "$SITE" == ok ]] && echo '{"status":"ok"}' || exit 22 ;; # 503이면 curl -f가 22로 끝난다
  */wrong) printf 'OK (not found)' ;; # 감시 서비스는 없는 주소에도 200으로 답한다
  *) echo "${url##*/}" >> "$BOX/pings"; printf OK ;; # 어떤 신호를 보냈는지 적는다
esac
FAKE
printf '#!/usr/bin/env bash\necho "$JOBS"\n' > "$box/bin/docker" # 5분 작업의 상태를 답한다
printf '#!/usr/bin/env bash\nprintf "Use%%%%\\n %%s%%%%\\n" "$DISK"\n' > "$box/bin/df" # 디스크 사용률을 답한다
chmod +x "$box/bin/"* # 실행할 수 있게 한다
export PATH="$box/bin:$PATH" # 가짜를 먼저 찾게 한다

check() { # 이름, 기대하는 신호, 기대하는 종료 번호. 상황은 앞에 붙인 환경 변수로 준다
  : > "$box/pings" # 앞 시험의 신호를 비운다
  local code=0 got # 종료 번호와 실제 신호다
  bash "$box/deploy/heartbeat.sh" > "$box/log" || code=$? # 실패도 결과라 멈추지 않는다
  got=$(paste -sd ' ' "$box/pings") # 보낸 신호를 한 줄로 모은다
  if [[ "$got" != "$2" || "$code" != "$3" ]]; then # 기대와 다르면 알린다
    echo "틀림: $1 (신호 '$got', 종료 $code)"; cat "$box/log"; exit 1 # 기록을 함께 보여 준다
  fi
  echo "통과: $1" # 맞았다
}

touch "$HOME/scm-backups/.last-ok" # 방금 백업에 성공했다
SITE=ok JOBS=healthy DISK=84 check '모두 정상이면 둘 다 보낸다' 'service upkeep' 0
SITE=down JOBS=healthy DISK=84 check '사이트나 DB가 안 되면 서비스 신호만 끊는다' 'upkeep' 1
SITE=ok JOBS=unhealthy DISK=84 check '작업이 멈추면 서비스 신호만 끊는다' 'upkeep' 1
SITE=ok JOBS= DISK=84 check '작업 컨테이너가 없어도 끊는다' 'upkeep' 1
SITE=ok JOBS=healthy DISK=85 check '디스크가 차면 관리 신호만 끊는다' 'service' 1
touch -d '27 hours ago' "$HOME/scm-backups/.last-ok" # 어제 백업이 실패했다
SITE=ok JOBS=healthy DISK=84 check '백업이 오래되면 관리 신호만 끊는다' 'service' 1
rm "$HOME/scm-backups/.last-ok" # 한 번도 성공하지 못했다
SITE=ok JOBS=healthy DISK=84 check '백업 기록이 없어도 끊는다' 'service' 1
touch "$HOME/scm-backups/.last-ok" # 다시 정상이다
echo 'HEARTBEAT_SERVICE_URL=https://ping.test/wrong' >> "$box/deploy/.env" # 주소를 잘못 적는다
SITE=ok JOBS=healthy DISK=84 check '주소가 틀리면 실패로 끝난다' 'upkeep' 1
echo 'HEARTBEAT_SERVICE_URL=' >> "$box/deploy/.env" # 주소를 비운다
SITE=ok JOBS=healthy DISK=84 check '주소를 안 적으면 실패로 끝난다' 'upkeep' 1
