#!/usr/bin/env bash
# 사용법은 bash deploy/backup.sh [S3버킷이름]이다. 버킷을 생략하면 로컬에만 둔다.
set -euo pipefail # 백업이나 암호화 중 하나라도 실패하면 멈춘다
umask 077 # 새 파일과 폴더는 실행한 사용자만 읽을 수 있게 한다
mkdir -p -- "$HOME/.gnupg" # 새 서버에는 암호화 도구의 폴더가 없어 먼저 만든다

if (( $# > 1 )); then # 안내에 없는 인자가 들어오면 멈춘다
  printf '%s\n' '사용법: bash deploy/backup.sh [S3버킷이름]' >&2 # 올바른 사용법을 알린다
  exit 2 # 인자 오류를 반환한다
fi # 인자 검사가 끝났다
bucket=${1:-} # 버킷을 비우면 AWS에 연결하지 않는다
deploy_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd) # 어느 폴더에서 실행해도 배포 파일을 찾는다
compose=(docker compose --env-file "$deploy_dir/.env" -f "$deploy_dir/compose.yml") # 운영 구성만 선택한다
key_file="$HOME/.scm-backup-key" # 별도로 보관하는 암호 파일이다
if [[ ! -r "$key_file" || ! -s "$key_file" ]]; then # 읽을 수 있는 비어 있지 않은 암호 파일이 필요하다
  printf '%s\n' '홈 폴더의 .scm-backup-key를 준비해 주세요.' >&2 # 암호 값은 표시하지 않는다
  exit 1 # 암호가 없으면 작업을 시작하지 않는다
fi # 암호 파일을 확인했다

backup_dir="$HOME/scm-backups" # 저장소 밖에 암호화된 백업을 둔다
mkdir -p -- "$backup_dir" # 백업 폴더를 만든다
stamp=$(date -u +%Y%m%dT%H%M%SZ) # 백업 이름에 세계 표준시를 넣는다
partial=$(mktemp "$backup_dir/.scm-$stamp-XXXXXX") # 같은 폴더에 겹치지 않는 임시 파일을 만든다
trap 'rm -f -- "$partial"' EXIT # 실패하거나 끝나면 임시 파일을 치운다
trap 'exit 1' HUP INT TERM # 중단되면 임시 파일 정리를 거친다

# DB 컨테이너 안에서 로컬 소켓으로 덤프하고, 평문은 파이프로만 넘긴다.
"${compose[@]}" exec -T db pg_dump -U scm -d scm_agent -Fc | # PostgreSQL 복구 도구용 형식으로 뽑는다
  gpg --no-options --batch --yes --no-symkey-cache --pinentry-mode loopback --passphrase-file "$key_file" --cipher-algo AES256 --output "$partial" --symmetric # 암호는 파일에서 읽는다
test -s "$partial" # 비어 있는 파일을 백업으로 인정하지 않는다
backup="$backup_dir/${partial##*/.}.dump.gpg" # 성공한 파일은 숨김 표시를 떼고 확장자를 붙인다
mv -- "$partial" "$backup" # 두 작업이 끝난 파일만 한 번에 공개한다

if [[ -n "$bucket" ]]; then # 버킷을 고른 경우에만 올린다
  aws --region "${SCM_BACKUP_REGION:-ap-southeast-2}" s3 cp --only-show-errors "$backup" "s3://$bucket/scm-backups/${backup##*/}" # EC2 역할을 쓰며 실패 시 로컬 백업은 남는다
fi # 업로드 또는 로컬 저장이 끝났다
[[ -z "$bucket" ]] || touch -- "$backup_dir/.last-ok" # S3까지 올린 시각만 남긴다. heartbeat.sh가 이것으로 백업 실패를 알아챈다
printf '백업 완료: %s\n' "$backup" # 암호화된 파일 위치만 알린다

# 새 백업에 성공했을 때만 여기까지 온다. 서버에 남은 30일 지난 백업을 지운다. 보관함의 30일 만료와 기간을 맞춘다
find "$backup_dir" -maxdepth 1 -type f -name 'scm-*.dump.gpg' -mtime +29 -delete
