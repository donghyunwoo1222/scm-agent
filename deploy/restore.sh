#!/usr/bin/env bash
# 사용법은 bash deploy/restore.sh 백업파일 [--replace]이다. 기본은 새 DB로 복구한다.
set -euo pipefail # 중간 명령 하나라도 실패하면 멈춘다
umask 077 # 복호화된 임시 파일은 실행 사용자만 읽을 수 있게 한다
mkdir -p -- "$HOME/.gnupg" # 새 서버에는 암호화 도구의 폴더가 없어 먼저 만든다

if (( $# < 1 || $# > 2 )) || [[ $# == 2 && ${2:-} != --replace ]]; then # 백업 경로와 선택 인자를 확인한다
  printf '%s\n' '사용법: bash deploy/restore.sh 백업파일 [--replace]' >&2 # 올바른 사용법을 알린다
  exit 2 # 인자 오류를 반환한다
fi # 인자 검사가 끝났다
archive=$1 # 로컬에 내려받은 암호화 백업 경로다
key_file="$HOME/.scm-backup-key" # 백업 때와 같은 암호 파일이 필요하다
if [[ ! -f "$archive" || ! -s "$archive" || ! -r "$key_file" || ! -s "$key_file" ]]; then # 복구에 필요한 파일을 먼저 확인한다
  printf '%s\n' '백업 파일과 홈 폴더의 .scm-backup-key를 확인해 주세요.' >&2 # 암호 값은 표시하지 않는다
  exit 1 # 파일을 준비한 뒤 다시 시도한다
fi # 파일 검사가 끝났다
if [[ ${2:-} == --replace ]]; then # 운영 DB 교체는 직접 입력받는다
  printf '%s' '서버·예약 작업·화면을 멈춘 뒤 교체하려면 scm_agent를 직접 입력하세요: ' >&2 # 바뀌는 대상을 보여 준다
  if [[ ! -t 0 ]] || ! read -r confirm || [[ $confirm != scm_agent ]]; then # 터미널에서 이름을 정확히 입력해야 한다
    printf '%s\n' '운영 DB 교체를 취소했습니다.' >&2 # 기존 DB에는 아직 작업하지 않았다
    exit 1 # 취소를 호출자에게 알린다
  fi # 교체 확인을 받았다
fi # 기본 복구에는 교체 확인이 필요 없다

deploy_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd) # 어느 폴더에서 실행해도 배포 파일을 찾는다
db=(docker compose --env-file "$deploy_dir/.env" -f "$deploy_dir/compose.yml" exec -T db) # 운영 DB 컨테이너에만 명령을 보낸다
stamp="$(date -u +%Y%m%d_%H%M%S)_$$" # 복구할 DB마다 겹치지 않는 이름을 만든다
dump=$(mktemp) # 로컬에 잠깐 쓸 복호화 파일을 만든다
restore_db="scm_restore_$stamp" # 기본 복구와 교체 준비에 같은 이름 규칙을 쓴다
previous_db="scm_previous_$stamp" # 교체 전 DB를 보관할 이름이다
created=0 # 우리가 만든 DB만 정리하도록 표시한다
cleanup() { # 성공 여부에 따라 복구용 DB와 평문 파일을 정리한다
  rm -f -- "$dump" # 작업이 끝나면 복호화 파일을 지운다
  if (( created )); then # 복구나 교체가 실패하면 새로 만든 DB를 정리한다
    "${db[@]}" dropdb -U scm --if-exists "$restore_db" || printf '복구용 DB를 확인해 주세요: %s\n' "$restore_db" >&2 # 정리 실패 시 DB 이름을 알린다
  fi # 운영 DB는 정리 대상이 아니다
} # 정리 함수가 끝났다
trap cleanup EXIT # 모든 정상 종료와 오류에서 정리한다
trap 'exit 1' HUP INT TERM # 중단되면 정리를 거친다

# 암호가 맞고 파일 검사가 끝난 뒤에만 DB에 손댄다.
gpg --no-options --batch --yes --no-symkey-cache --pinentry-mode loopback --passphrase-file "$key_file" --output "$dump" --decrypt < "$archive" # 백업 파일은 표준 입력으로 읽는다
test -s "$dump" # 복호화 결과가 비어 있으면 멈춘다
"${db[@]}" createdb -U scm -T template0 "$restore_db" # 빈 DB를 먼저 만든다
created=1 # 이 실행에서 만든 DB만 실패 시 지운다
"${db[@]}" pg_restore -U scm -d "$restore_db" --single-transaction --exit-on-error < "$dump" # 오류가 나면 복구를 되돌린다

if [[ ${2:-} == --replace ]]; then # 확인한 경우에만 운영 DB를 바꾼다
  # 아래 두 이름 변경은 한 묶음이다. 접속이 남아 있거나 둘 중 하나가 실패하면 운영 DB 이름이 유지된다.
  "${db[@]}" psql -X -U scm -d postgres -v ON_ERROR_STOP=1 -1 -f - <<SQL # 관리용 DB에 접속해서 이름만 바꾼다
ALTER DATABASE scm_agent RENAME TO $previous_db; -- 교체 전 DB를 보관한다
ALTER DATABASE $restore_db RENAME TO scm_agent; -- 복구된 DB를 운영 이름으로 바꾼다
SQL
  created=0 # 성공한 교체 뒤에는 DB를 지우지 않는다
  printf '운영 DB 교체 완료. 이전 DB: %s\n' "$previous_db" # 필요할 때 이전 DB를 찾을 수 있다
else # 기본 복구는 운영 DB를 그대로 둔다
  created=0 # 복구 확인에 쓸 새 DB를 남긴다
  printf '새 DB 복구 완료: %s\n' "$restore_db" # 확인할 DB를 알려 준다
fi # 복구를 마쳤다
