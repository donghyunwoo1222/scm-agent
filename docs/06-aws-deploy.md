# 시드니 AWS 서버 한 대에 올리기

[확정] 브라우저 → CloudFront 기본 HTTPS 주소 → 시드니 EC2 `t4g.small` 한 대 → 화면, API, PostgreSQL, 5분 작업 순서로 연결한다. 콘솔 설정, Arm 이미지 빌드, 실제 2GB 서버 운영, 배포 주소의 카카오 로그인, S3 업로드는 **시험하지 않음**.

2026-12-30에 PC의 Docker(Intel/AMD)에서 가짜 값으로 확인한 것: 네 서비스가 모두 켜짐, 시험용 로그인 막힘(404), 20개 동시 요청 25초 동안 메모리 합계 약 398MiB(상한 1,600MiB), 로컬 백업과 새 DB 복구, 운영 DB 교체, 틀린 키와 깨진 파일 거절. 빈 가게 한 곳으로 잰 값이라 자료가 많을 때는 다를 수 있다.

 가입은 배포할 때 한다.

## 1. 가입과 비용 알림

1. [예전 방식 가입 주소](https://signin.aws.amazon.com/signup?request_type=register)를 열고 `Free account plan`을 고른다. 가입 화면의 세부 표시와 계정별 서비스 사용 가능 여부는 [모름]. AWS Organizations를 만들거나 가입하지 않는다. Organizations에 가입하면 유료 플랜으로 자동 전환된다. [가입 안내](https://docs.aws.amazon.com/accounts/latest/reference/getting-started.html) · [플랜 안내](https://docs.aws.amazon.com/awsaccountbilling/latest/aboutv2/free-tier-plans.html)
2. 처음 만든 관리자 계정(root)의 `Security credentials`에서 MFA를 등록한다. MFA는 비밀번호 외에 한 번 더 확인하는 장치다. 이후 일상 운영에는 필요한 권한을 받은 별도 로그인 계정을 쓴다. [root MFA 등록](https://docs.aws.amazon.com/IAM/latest/UserGuide/enable-mfa-for-root.html)
3. `Billing and Cost Management`에서 남은 크레딧과 만료일을 확인한다. `Budgets`에서 월 예산을 만들고 실제 비용과 예상 비용 알림을 받을 주소를 확인한다. 예를 들어 월 20달러에 50%, 80%, 100%를 설정하면 10, 16, 20달러를 기준으로 알림을 받는다. 알림은 늦을 수 있으므로 잔액도 직접 확인한다. [예산 알림](https://docs.aws.amazon.com/cost-management/latest/userguide/budgets-managing-costs.html)
4. [임시] Free 플랜에서는 가짜 자료로 평가한다. AWS 약관은 평가용 Free 플랜에서 민감한 자료를 처리하지 말라고 안내한다. 실제 셀러 자료를 받기 전에 4절의 보안 보완과 플랜 전환 여부를 정한다. [Free Tier 약관](https://aws.amazon.com/free/terms/)

## 2. 시드니에 백업 보관함과 서버 만들기

1. AWS 콘솔 지역을 시드니(`ap-southeast-2`)로 고른다. S3에 전용 버킷(파일 보관함)을 만들고 모든 퍼블릭 액세스 차단을 켠다. 기본 암호화는 켜 둔다. 수명 주기 규칙에서 미완료 분할 업로드를 7일 뒤 정리하도록 고른다. 수명 주기 규칙은 `scm-backups/` 경로에만 적용하고 완성된 백업은 30일 뒤 만료시킨다. [공개 차단](https://docs.aws.amazon.com/AmazonS3/latest/userguide/access-control-block-public-access.html) · [미완료 업로드 정리](https://docs.aws.amazon.com/AmazonS3/latest/userguide/mpu-abort-incomplete-mpu-lifecycle-config.html)
2. IAM에서 EC2용 역할(서버에 맡기는 권한)을 만든다. SSM 접속용 `AmazonSSMManagedInstanceCore`를 붙인다. S3 권한은 아래 한 문장으로 제한한다. `BACKUP_BUCKET`을 만든 버킷 이름으로 바꾸고 역할을 EC2에 연결한다. 복구 담당자는 별도의 AWS 계정 권한으로 보관한 파일을 내려받는다. AWS 액세스 키는 만들거나 서버에 저장할 필요가 없다. [EC2 역할 설정](https://docs.aws.amazon.com/systems-manager/latest/userguide/setup-instance-permissions.html) · [S3 작업별 권한](https://docs.aws.amazon.com/AmazonS3/latest/userguide/using-with-s3-policy-actions.html)

   ```json
   {
     "Version": "2012-10-17",
     "Statement": [{
       "Effect": "Allow",
       "Action": "s3:PutObject",
       "Resource": "arn:aws:s3:::BACKUP_BUCKET/scm-backups/*"
     }]
   }
   ```

3. EC2 보안 그룹(접속 허용 목록)의 들어오는 규칙에 TCP 80번 하나를 추가한다. 출처는 IPv4용 `com.amazonaws.global.cloudfront.origin-facing` 관리형 prefix list(CloudFront 서버 주소 목록)다. 목록 하나가 보안 그룹 규칙 한도에서 55개를 차지한다. SSH 22번, API 8000번, DB 5432번은 열지 않는다. SSM Agent 등이 외부 서비스에 연결할 수 있게 나가는 연결을 허용한다. [AWS 관리형 목록](https://docs.aws.amazon.com/vpc/latest/userguide/working-with-aws-managed-prefix-lists.html) · [SSM 접속 조건](https://docs.aws.amazon.com/systems-manager/latest/userguide/session-manager-prerequisites.html)
4. [임시] `Ubuntu Server 24.04 LTS`의 `64-bit (Arm)` 이미지, `t4g.small`, 암호화한 gp3 20GiB 디스크로 시작한다. 보안 그룹과 EC2 역할을 붙인다. CloudFront가 연결할 수 있는 퍼블릭 서브넷에서 공인 IPv4를 켜고 공개 DNS 이름을 적어 둔다. 중지했다 시작해 공인 주소가 바뀌면 CloudFront의 원본 주소도 고친다. 비용 예측을 쉽게 하려면 CPU 크레딧 모드에 `Standard`를 고른다. CPU 사용이 계속 높으면 속도가 낮아질 수 있다. `t4g.small`은 2GiB Arm이며 AWS 문서의 Free Tier 대상 유형이다. 시드니에서 이 조합의 선택 가능 여부, 시점별 요금과 잔여 크레딧은 콘솔에서 확인한다 [모름]. [기종 사양](https://docs.aws.amazon.com/ec2/latest/instancetypes/gp.html) · [EC2 Free Tier](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/ec2-free-tier-usage.html) · [공인 주소](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/using-instance-addressing.html) · [CPU 크레딧 모드](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/burstable-performance-instances-standard-mode.html)
5. EC2에서 인스턴스 → 연결 → `Session Manager`를 고른다. 연결 메뉴가 활성화되지 않으면 역할, SSM Agent, 나가는 HTTPS 연결을 확인한다. 연결되면 `sudo -iu ubuntu`로 작업 사용자를 바꾼다. [Session Manager로 접속](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/connect-with-systems-manager-session-manager.html) · [Ubuntu SSM Agent](https://docs.aws.amazon.com/systems-manager/latest/userguide/agent-install-ubuntu.html)

## 3. 서버 준비

Ubuntu 기본 패키지에서 필요한 도구를 설치한다. Docker 그룹은 관리자 수준 권한을 주므로 이 서버의 운영자만 넣는다. 설치 뒤 SSM에서 다시 `sudo -iu ubuntu`로 들어온다. S3를 쓸 때는 [AWS CLI 설치 안내](https://docs.aws.amazon.com/cli/latest/userguide/getting-started-install.html)의 Linux ARM 절차로 CLI v2도 준비한다. [Ubuntu Compose 패키지](https://packages.ubuntu.com/docker-compose) · [Docker 그룹 권한](https://docs.docker.com/engine/install/linux-postinstall/)

```bash
sudo apt update # Ubuntu 패키지 목록을 받는다
sudo apt install docker.io docker-compose-v2 git gpg openssl cron nano # 운영 도구를 설치한다
sudo systemctl enable --now docker cron # 부팅할 때 Docker와 예약 실행을 켠다
sudo usermod -aG docker ubuntu # 운영자에게 Docker 권한을 준다
```

스왑은 RAM이 모자랄 때 잠시 쓰는 디스크 공간이다. `swapon --show`로 기존 스왑을 보고, 없다면 다음을 한 번만 실행한다. 빌드 전 디스크에 2GiB 이상 여유가 있는지 `df -h /`로 확인한다.

```bash
sudo fallocate -l 2G /swapfile # 암호화된 디스크에 스왑 공간을 만든다
sudo chmod 600 /swapfile # 관리자만 읽을 수 있게 한다
sudo mkswap /swapfile # 스왑으로 쓸 수 있게 준비한다
sudo swapon /swapfile # 지금부터 사용한다
printf '/swapfile none swap sw 0 0\n' | sudo tee -a /etc/fstab # 재시작해도 사용한다
free -h # RAM과 스왑 크기를 확인한다
```

## 4. CloudFront와 카카오 준비

1. CloudFront 배포를 만들고 원본 유형은 `Custom origin`, 원본 도메인은 EC2 공개 DNS 이름으로 넣는다. 원본 프로토콜은 `HTTP only`, 포트는 `80`으로 고른다. 보안 그룹의 80번과 Compose 기본값을 맞춘다. [사용자 지정 원본](https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/DownloadDistValuesOrigin.html)
2. 기본 동작에서 뷰어 프로토콜은 `HTTPS only`, 허용 메서드는 `GET, HEAD, OPTIONS, PUT, POST, PATCH, DELETE`를 고른다. 캐시 정책은 `CachingDisabled`, 원본 요청 정책은 `AllViewer`로 설정한다. 카카오가 돌려주는 쿼리, 로그인 쿠키, 저장 요청의 `Origin` 헤더도 서버까지 간다. 오류 캐시를 따로 설정하는 경우 `Error Caching Minimum TTL`을 0초로 둔다. 로그인 콜백 쿼리가 기록될 수 있으므로 CloudFront 접근 로그는 이 구성에서 켜지 않는다. [기본 동작 설정](https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/DownloadDistValuesCacheBehavior.html) · [캐시 정책](https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/using-managed-cache-policies.html) · [AllViewer 정책](https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/using-managed-origin-request-policies.html) · [오류 캐시](https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/HTTPStatusCodes.html)
3. 배포의 기본 `cloudfront.net` 도메인을 복사한다. 카카오 개발자 콘솔에서 카카오 로그인을 켜고 `https://<배포 도메인>/api/auth/kakao/callback`을 리다이렉트 URI에 추가한다. REST API 키와 켜진 클라이언트 시크릿을 준비한다. 앱이 쓰는 값과 카카오에 등록한 주소가 글자까지 같아야 한다. [카카오 로그인 설정](https://developers.kakao.com/docs/latest/ko/kakaologin/prerequisite) · [카카오 REST API](https://developers.kakao.com/docs/latest/ko/kakaologin/rest-api)

**[임시] 남는 위험**

- 브라우저에서 CloudFront까지는 HTTPS지만, CloudFront에서 EC2까지는 HTTP라 로그인 쿠키와 요청 내용이 그 구간에서 암호화되지 않는다. 실제 자료를 받기 전에 원본에 도메인과 신뢰받는 인증서를 붙여 CloudFront 원본도 `HTTPS only`로 바꾸는 것을 권한다. 브라우저 주소는 CloudFront 기본 주소를 계속 쓸 수 있다. [원본 HTTPS 조건](https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/using-https-cloudfront-to-custom-origin.html)
- 관리형 목록은 다른 사람의 CloudFront에서도 이 원본으로 접근할 수 있게 한다. 공개 이용 전 원본 앞에서 우리 CloudFront만 추가하는 비밀 헤더를 검사하고, 값이 없거나 틀리면 403으로 거절하는 구성을 권한다. 비밀 헤더는 원본 HTTPS와 함께 적용하고 다른 배포를 통한 접근도 차단됐는지 확인한다. 현재 구성에는 헤더 검사가 없다. [CloudFront 원본 비밀 헤더](https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/add-origin-custom-headers.html)

## 5. 배포하고 확인하기

운영자가 배포할 버전을 `/home/ubuntu/scm-agent`에 내려받고 그 폴더에서 실행한다. 새 서버에서 예시를 한 번 복사한다. DB 암호는 비밀번호 관리 도구에서 만든 32바이트 무작위 16진수처럼 긴 값을 쓴다. 운영 설정은 `nano`로 직접 입력한다.

```bash
cd /home/ubuntu/scm-agent # 배포할 버전이 들어 있는 폴더로 간다
(umask 077; cp -n deploy/.env.example deploy/.env) # 사용자만 읽는 설정 파일을 처음에 한 번 만든다
chmod 600 deploy/.env # 운영자만 읽고 쓰게 한다
nano deploy/.env # 화면 주소와 비밀 값을 입력한다
git rev-parse --short=12 HEAD # 이미지 이름표로 쓸 버전 번호를 확인한다
```

| 설정 | 넣을 내용 |
| --- | --- |
| `POSTGRES_PASSWORD` | 첫 실행 전에 만든 DB 비밀번호. 기존 DB에서 이 줄만 바꾸면 실제 DB 암호는 바뀌지 않는다. |
| `APP_ORIGIN` | `https://`와 배포 도메인. 마지막 `/` 없이 입력한다. |
| `KAKAO_REST_API_KEY`, `KAKAO_CLIENT_SECRET` | 카카오에서 받은 두 값. |
| `KAKAO_REDIRECT_URI` | 4절에서 카카오에 등록한 콜백 전체 주소. |
| `KAKAO_ADMIN_KEY` | 탈퇴 30일 뒤 카카오 연결을 끊는 키. 아래 설명대로 넣는다. |
| `HTTP_PORT`, `PUSH_TEST_ENABLED` | 비워 두면 각각 80과 꺼짐이다. |
| `APP_IMAGE_TAG` | 위 명령이 출력한 버전 번호. 갱신할 때마다 바꾼다. |
| `VAPID_PRIVATE_KEY`, `VAPID_SUBJECT` | 푸시를 쓸 때만 둘 다 입력한다. |
| `SUPPORT_URL` | 문의하기를 누르면 열 주소. `https://`부터 적는다. 비우면 설정 화면에서 숨긴다. |
| `LEGAL_`로 시작하는 여덟 개 | 개인정보 처리방침과 이용약관의 빈칸에 들어갈 값. 뜻은 `deploy/.env.example`에 있다. 시행일은 `2027-01-31` 모양으로 적는다. 누구나 볼 수 있게 화면에 나온다. 하나라도 비면 두 문서와 링크를 숨긴다. |

```bash
docker compose --env-file deploy/.env -f deploy/compose.yml config --quiet # 비밀 값을 화면에 출력하지 않고 구성을 확인한다
docker compose --env-file deploy/.env -f deploy/compose.yml build backend frontend # Arm용 서버와 화면을 이 EC2에서 만든다
docker compose --env-file deploy/.env -f deploy/compose.yml up -d --no-build # 만든 이미지를 쓰고 예약 작업도 함께 켠다
docker compose --env-file deploy/.env -f deploy/compose.yml ps # 네 서비스가 차례로 healthy가 되는지 본다
docker compose --env-file deploy/.env -f deploy/compose.yml logs --tail=20 jobs # 작업이 5분 간격으로 도는지 본다
```

**카카오 어드민 키.** 카카오 개발자 콘솔의 [앱] > [어드민 키]에 있고 앱 소유자만 볼 수 있다. 반드시 로그인에 쓰는 것과 **같은 앱**의 키를 넣는다. 다른 앱의 키를 넣으면 카카오가 "연결되지 않은 사용자"라고 답해, 실제로는 연결이 남았는데 끊긴 것으로 처리할 수 있다. 이 키는 모든 사용자의 연결을 끊을 수 있으므로 서버의 `deploy/.env`에만 적고, 콘솔에서 이 키의 [호출 허용 IP 설정]에 EC2 공인 IP를 등록하는 것을 권한다. IP가 바뀌면 카카오가 거절하므로 함께 고친다. [어드민 키](https://developers.kakao.com/docs/ko/app-setting/app#admin-key)

키가 비었거나 카카오가 거절하면 가게 자료는 예정대로 지우고 회원번호만 남긴 채 5분마다 다시 끊는다. 이때 `logs jobs`에 `카카오 연결 못 끊은 계정 N개`가 나온다. 이 글이 계속 보이면 키와 허용 IP를 확인한다.

CloudFront HTTPS 주소의 `/health`에서 `{"status":"ok"}`를 확인한다. 브라우저에서 시험용 로그인 버튼이 없는지, 카카오 로그인과 저장 요청이 되는지 확인한다. 두 브라우저에서 서로 다른 계정으로 로그인해 각자의 자료만 보이는지도 확인한다. `docker stats --no-stream`에서 메모리를 보고, 재시작이 반복되면 `ps`와 `logs`로 원인을 확인한다. 컨테이너 메모리 상한의 합은 1,600MiB이며 빌드에 쓰는 메모리는 이 합계에 들어가지 않는다.

## 6. 매일 백업하기

운영 사용자의 홈에 있는 `~/.scm-backup-key`를 사용한다. 기존 파일은 그대로 쓴다. 처음 만드는 경우 비밀번호 관리자에서 생성하고 저장한 한 줄 암호를 서버에서 입력이 숨겨진 프롬프트로 옮긴다. 키를 잃으면 백업을 열 수 없다. 백업, 키, 운영 설정을 공개 저장소에 올리지 않는다. S3 업로드용 AWS CLI는 EC2 역할을 쓴다. [EC2 역할로 CLI 사용](https://docs.aws.amazon.com/cli/latest/userguide/cli-configure-metadata.html)

백업 키를 비밀번호 관리자에 보관한 것을 확인한 뒤 처음 백업한다. `SCM_BACKUP_REGION`은 S3 버킷의 리전이며, 생략하면 시드니다. 버킷을 다른 리전에 만들었다면 이 설정을 해당 리전으로 바꾼다.

```bash
SCM_BACKUP_REGION=ap-southeast-2 bash deploy/backup.sh BACKUP_BUCKET
```

버킷 이름을 빼면 `~/scm-backups`에만 저장한다. `pg_dump`가 PostgreSQL 복구 도구용 형식으로 자료를 내보내면 GPG로 암호화한 뒤 올린다. 업로드가 실패하면 명령은 오류로 끝나고 완성된 로컬 파일이 남는다. 새 백업에 성공하면 `~/scm-backups`에서 30일 지난 백업을 지운다. 백업이 계속 실패하면 옛 파일은 지우지 않는다. 처음에는 출력된 파일 이름이 S3에도 있는지 콘솔에서 확인한다.

첫 백업과 복구 연습에 성공하고 자동 실행 승인을 받은 뒤, `timedatectl`에서 서버가 UTC인지 확인하고 `crontab -e`로 운영 사용자의 예약을 편집한다. 아래는 UTC 18시, 한국 시각 다음 날 오전 3시에 실행하는 예다. `BACKUP_BUCKET`을 바꾼다. AWS CLI를 사용자 폴더에 설치한 경우에도 아래 검색 경로를 쓴다.

```cron
# cron이 Docker와 AWS CLI를 찾을 폴더다.
PATH=/home/ubuntu/.local/bin:/usr/local/bin:/usr/bin:/bin
SCM_BACKUP_REGION=ap-southeast-2
# 매일 백업하고 결과와 오류를 사용자 홈의 로그에 남긴다.
0 18 * * * /bin/bash /home/ubuntu/scm-agent/deploy/backup.sh BACKUP_BUCKET >> /home/ubuntu/scm-backup.log 2>&1
```

다음 날 로그와 S3 파일 시각을 확인한다. 로컬 백업과 로그가 쌓이므로 `df -h`로 남은 공간을 살핀다. S3 복사본을 확인하고 정한 보관 기간이 지난 로컬 파일을 정리한다. 서버를 잃으면 최근 백업 뒤 들어온 자료는 사라질 수 있다.

## 7. 복구를 연습하기

로컬 PC의 Docker에서 별도 프로젝트와 새 볼륨으로 DB만 켜 복구를 연습한다. 연습용 설정과 비밀번호 관리자에 보관한 백업 키 사본을 준비하고, `BACKUP_BUCKET`과 `BACKUP_FILE`을 확인한 이름으로 바꾼다. `BACKUP_FILE`은 확장자까지 포함한다.

```bash
COMPOSE_PROJECT_NAME=scm-restore-drill docker compose --env-file deploy/.env -f deploy/compose.yml up -d db # 별도 작업 폴더에서 연습용 DB만 켠다
umask 077 # 내려받는 파일을 사용자만 읽게 한다
aws --region ap-southeast-2 s3 cp s3://BACKUP_BUCKET/scm-backups/BACKUP_FILE "$HOME/BACKUP_FILE" # 이름을 아는 백업을 내려받는다
COMPOSE_PROJECT_NAME=scm-restore-drill bash deploy/restore.sh "$HOME/BACKUP_FILE" # 연습 컨테이너에서 새 DB를 만든다
COMPOSE_PROJECT_NAME=scm-restore-drill docker compose --env-file deploy/.env -f deploy/compose.yml exec db psql -U scm -d RESTORED_DB -c '\dt' # 출력된 DB 이름으로 바꿔 표를 확인한다
```

백업 시점의 표 개수와 표별 행 수를 복구한 DB와 비교한다. 운영 자료의 내용은 출력하지 않는다. 화면까지 시험하려면 연습 서버에서만 아래 교체 절차를 따라 복구된 자료를 `scm_agent`로 연결한다. 5절대로 서비스를 켜고 화면에서 읽고 저장해 본다. 복구 때 평문은 서버 임시 파일로 잠깐 저장되므로 암호화된 디스크와 충분한 여유 공간이 필요하다. 강제 종료나 전원 장애 뒤에는 임시 평문이 남았는지 확인한다.

운영 복구가 필요할 때만 화면, 예약 작업, 서버를 멈추고 현재 DB를 별도로 백업한다. `--replace`를 준 뒤 터미널에 `scm_agent`를 직접 입력하면 새 DB 복구가 성공한 경우에만 두 DB의 이름을 바꾼다. 다른 DB 접속도 닫아야 이름을 바꿀 수 있다. 이전 DB 이름은 출력에 남는다.

```bash
docker compose --env-file deploy/.env -f deploy/compose.yml stop frontend jobs backend # 자료를 쓰는 작업을 멈춘다
bash deploy/backup.sh BACKUP_BUCKET # 교체 직전의 운영 DB도 보관한다
bash deploy/restore.sh "$HOME/BACKUP_FILE" --replace # 이름을 직접 입력한 뒤 운영 DB를 교체한다
docker compose --env-file deploy/.env -f deploy/compose.yml up -d --no-build # 운영 서비스를 다시 켠다
```

## 8. 갱신하고 되돌리기

1. 점검 시간을 알리고 현재 Git 버전, `APP_IMAGE_TAG`, 정상 백업 파일 이름을 기록한다. 이전 이미지를 보관한다. 화면·예약 작업·서버를 멈춘 다음 백업해 새 입력이 없는 시점의 복구 파일을 확보한다.
2. 배포할 버전으로 옮기고 `.env`의 `APP_IMAGE_TAG`를 새 버전으로 바꾼다. 5절대로 빌드하고 켠다. 서버가 시작할 때 Alembic이 DB 표를 갱신한다. 상태 확인과 가짜 자료 저장까지 통과하면 이용을 다시 연다.
3. 실패하면 화면·예약 작업·서버를 멈추고 이전 Git 버전과 이미지 이름표로 돌아간다. DB 구조가 바뀌었거나 호환 여부를 모르면, 이용을 다시 열기 전에 7절대로 갱신 직전 백업을 복구한다. 교체 이후 입력한 자료가 있으면 되살릴 범위를 먼저 확인한다. 이전 구성이 가진 이미지로 `up -d --no-build`를 실행하고 상태를 확인한다.

## 9. 6개월 종료에 대비하기

가입 6개월과 크레딧 소진 중 먼저 오는 때 Free 플랜이 끝난다. 계정이 닫히면 EC2와 S3 자료에 접근할 수 없다. AWS는 이후 90일 동안 자료를 보관하며, 그 안에 유료 전환을 하지 않으면 자료를 지운다고 안내한다. 남은 크레딧과 현재 요금은 결제 화면에서 직접 확인한다. [Free 플랜 종료 안내](https://docs.aws.amazon.com/awsaccountbilling/latest/aboutv2/free-tier-plans.html)

먼저 올 것으로 예상되는 종료일보다 한 달 앞서 운영을 계속할지 정한다. 계속하면 요금과 보안을 확인한 뒤 유료로 전환한다. 종료하거나 옮기면 사용자에게 날짜를 알리고 쓰기 작업을 멈춘 시점의 마지막 백업을 만든다. AWS 밖의 안전한 장소에 암호화한 사본을 내려받고, 복구 키와 운영 설정은 따로 보관한다. 복구를 확인한 뒤 운영자가 CloudFront, EC2, EBS, 공인 주소, S3를 정리하고 결제 화면에서 남은 자원을 확인한다.

## 10. 서버가 멈추면 메일 받기

서버가 2분마다 스스로 점검하고, 정상일 때만 밖의 감시 서비스 [Healthchecks.io](https://healthchecks.io/)에 "정상" 신호를 보낸다. 신호가 끊기면 감시 서비스가 메일을 보낸다. 서버가 통째로 꺼져도 신호가 끊기므로 알 수 있다. 무료이고 카드가 필요 없다(신호 20개까지). 밖으로 보내는 것은 신호뿐이며 상품명, 회원번호, 오류 내용은 보내지 않는다. 다만 감시 서비스에는 서버의 IP 주소와 신호를 받은 시각이 남는다.

| 신호 | 이런 때 끊긴다 | 메일이 오기까지 |
| --- | --- | --- |
| 서비스 | 서버 꺼짐, 사이트 안 열림, DB 안 됨 | 약 5~7분 |
| 서비스 | 5분 작업이 12분 넘게 정상으로 끝나지 않음 | 작업이 마지막으로 끝난 뒤 약 20분 |
| 관리 | 26시간 안에 S3까지 올린 백업이 없음, 디스크를 85% 이상 씀 [임시] | 약 1시간 |

잠깐 끊겼다가 5분 안에 돌아오면 울리지 않는다. 멈춰 있는 동안 메일은 한 번만 온다. 다시 살아나면 메일이 오는지는 공식 문서에 "상태가 바뀔 때 알린다"고만 적혀 있어, 아래 시험에서 직접 확인한다 [모름]. [기간과 여유 시간](https://healthchecks.io/docs/configuring_checks/) · [알림 설정](https://healthchecks.io/docs/configuring_notifications/)

### 켜는 방법

화면의 버튼 이름은 로그인하지 않고 문서로만 확인해 조금 다를 수 있다.

1. Healthchecks.io에 알림을 받을 메일로 가입한다. 비밀번호는 직접 입력한다. 휴대폰 메일 앱의 알림도 켠다.
2. 체크(신호를 기다리는 항목) 두 개를 만들고 일정 종류는 `Simple`로 고른다. `Period`는 신호가 오는 간격, `Grace Time`은 늦어도 기다려 주는 시간이다.

   | 이름 | Period | Grace Time |
   | --- | --- | --- |
   | 서비스 | 2분 | 5분 |
   | 관리 | 2분 | 1시간 |

   이름에 사이트 주소나 회사명을 넣지 않는다. 두 체크 모두 메일 알림이 켜져 있는지 확인한다.
3. 체크마다 나오는 `https://hc-ping.com/...` 주소를 복사해 서버의 `deploy/.env`에 넣는다. 이 주소를 아는 사람은 가짜 정상 신호를 보낼 수 있으므로 비밀번호처럼 다룬다.

   ```bash
   cd /home/ubuntu/scm-agent # 배포한 폴더로 간다
   nano deploy/.env # HEARTBEAT_SERVICE_URL에 서비스, HEARTBEAT_UPKEEP_URL에 관리 주소를 넣는다
   grep HEARTBEAT deploy/.env # 두 주소가 뒤바뀌지 않았는지 각 체크의 주소와 비교한다
   ```

4. 두 주소가 뒤바뀌면 둘 다 `Up`으로 보이지만 사이트가 멈춰도 한 시간 뒤에야 메일이 오므로 위에서 꼭 비교한다. 이제 백업을 한 번 성공시킨다. S3까지 올려야 성공 시각이 남는다. 그다음 점검을 직접 실행한다.

   ```bash
   bash deploy/backup.sh BACKUP_BUCKET # BACKUP_BUCKET을 실제 버킷 이름으로 바꾼다
   bash deploy/heartbeat.sh; echo "결과 $?" # 아무 글 없이 "결과 0"이면 정상이다
   ```

5. Healthchecks.io에서 두 체크가 `Up`인지 본다. 신호를 한 번도 받지 않은 `New` 상태에서는 알림이 오지 않는다.
6. `crontab -e`로 6절의 백업 줄 아래에 다음을 더한다. 6절의 `PATH` 줄이 위에 있어야 한다.

   ```cron
   # 2분마다 점검하고 이상이 있을 때만 이유를 남긴다.
   */2 * * * * /bin/bash /home/ubuntu/scm-agent/deploy/heartbeat.sh >> /home/ubuntu/scm-heartbeat.log 2>&1
   ```

### 시험하는 방법

운영 서버를 끄지 않고 신호만 멈춘다.

1. `crontab -e`에서 위의 `*/2`로 시작하는 줄 맨 앞에 `#`을 붙여 저장한다.
2. 약 7분 뒤 "서비스" 메일이 오는지 본다.
3. `#`을 지우고 저장한다. 2분 안에 체크가 `Up`으로 돌아오는지, 회복 메일이 오는지 본다.

### 알림이 왔을 때 할 일

1. 휴대폰에서 사이트를 열어 본다.
2. AWS 콘솔의 EC2에서 서버가 `Running`인지 보고 Session Manager로 접속한다(2절 5번). 서버가 꺼졌거나 접속이 안 되면 EC2 화면에서 상태를 확인하고 재부팅한다. `중지` 후 `시작`은 공인 주소를 바꿀 수 있으므로, 그렇게 했다면 CloudFront의 원본 주소도 고친다.
3. 접속되면 점검을 직접 실행한다. 무엇이 이상한지 한 줄로 나온다.

   ```bash
   sudo -iu ubuntu # 작업 사용자로 바꾼다
   cd /home/ubuntu/scm-agent # 배포한 폴더로 간다
   bash deploy/heartbeat.sh # 이상한 것을 알려 준다
   docker compose --env-file deploy/.env -f deploy/compose.yml ps -a # 꺼졌거나 unhealthy인 서비스를 찾는다
   ```

4. 나온 글에 따라 다음을 한다.

   | 나온 글 | 할 일 |
   | --- | --- |
   | 사이트나 DB가 응답하지 않음 | 아래 명령으로 기록을 보고 다시 켠다. 서비스가 모두 `healthy`면 CloudFront 설정과 원본 주소를 본다. |
   | 5분 작업이 정상이 아님 | 아래 `jobs`가 들어간 두 명령으로 기록을 보고 다시 켠다. |
   | 26시간 안에 S3까지 올린 백업이 없음 | `tail -n 20 ~/scm-backup.log`로 이유를 보고 6절의 백업을 직접 실행한다. |
   | 디스크를 N% 사용 중 | `df -h`와 `docker system df`로 무엇이 큰지 본다. 지우기 전에 S3에 백업이 있는지 확인한다. DB 볼륨은 지우지 않는다. |
   | 신호를 보내지 못함 / 값이 비어 있음 | `.env`의 신호 주소가 맞는지 본다. 맞으면 Healthchecks.io가 멈췄을 수 있다. |

   ```bash
   docker compose --env-file deploy/.env -f deploy/compose.yml logs --tail=50 backend db # 최근 기록을 본다
   docker compose --env-file deploy/.env -f deploy/compose.yml up -d --no-build # 꺼진 서비스를 다시 켠다
   docker compose --env-file deploy/.env -f deploy/compose.yml logs --tail=50 jobs # 5분 작업의 최근 기록을 본다
   docker compose --env-file deploy/.env -f deploy/compose.yml restart jobs # 5분 작업을 다시 켠다
   ```

5. 점검을 다시 실행해 아무 글도 나오지 않는지, 체크가 `Up`으로 돌아왔는지 본다. 아무 이상이 없는데 메일이 왔다면 `~/scm-heartbeat.log`에서 그 시각의 기록을 본다(세계 표준시라 한국 시각보다 9시간 늦다).

### 알아채지 못하는 것

- 5분 작업은 돌지만 일부 가게의 계산만 실패하는 경우. `logs jobs`의 `계산 못 한 곳`으로 본다.
- 점검이 서버 안에서 사이트 주소를 열기 때문에, 특정 지역이나 통신사에서만 사이트가 안 열리는 경우.
- Healthchecks.io가 멈춘 경우. 한 달에 한 번 로그인해 두 체크가 `Up`인지 본다.
- 8절의 갱신처럼 일부러 5분 넘게 끌 때는 메일이 온다. 정상이다.
