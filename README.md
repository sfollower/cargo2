# AutoFleet Pro

다차량 유지비·연비·소모품 알람 관리 웹앱 (스마트폰 우선). 서버 없이 GitHub Pages로 동작합니다.

## 폴더 구성 (모두 같은 폴더에 두세요)

| 파일 | 역할 |
|---|---|
| `index.html` | 앱 본체 |
| `data.json` | **내 데이터 파일** (차량·지출·소모품·설정) |
| `manifest.webmanifest`, `sw.js`, `icon.svg`, `icon-192.png`, `icon-512.png` | 홈 화면 설치(PWA)·오프라인 지원 |

## 배포

1. 위 파일을 저장소에 올립니다.
2. 저장소 Settings → Pages → Branch(`main`, `/ (root)`) 선택.
3. `https://<계정>.github.io/<저장소>/` 를 폰 Chrome/Safari로 열고 **홈 화면에 추가**.

## 데이터 저장 방식

- 앱을 열면 같은 폴더의 `data.json`을 읽습니다.
- 변경 내용은 먼저 폰(브라우저)에 저장되어 오프라인에서도 쓸 수 있습니다.
- **자동 저장(권장)**: 앱 우측 상단 ⚙ 설정 → GitHub 연결에 토큰을 입력하면, 기록할 때마다 `data.json`이 저장소에 자동 커밋됩니다.
  - GitHub → Settings → Developer settings → Fine-grained tokens → 이 저장소만 선택, **Contents: Read and write**.
  - 토큰은 그 기기의 브라우저에만 저장되며 `data.json`에는 포함되지 않습니다.
- **수동 저장**: 설정 → `data.json 내보내기` 후 저장소의 파일과 교체.

## 주의

- **저장소가 public이면 `data.json`(번호판, 지출 내역)도 누구나 볼 수 있습니다.** 개인 정보가 신경 쓰이면 private 저장소를 쓰세요(private 저장소의 Pages는 유료 플랜 필요).
- 샘플 데이터가 들어 있습니다. 설정 → `모든 데이터 지우기`로 비운 뒤 내 차량을 등록하세요.
- `index.html`을 수정해 재배포했다면 `sw.js`의 `CACHE` 버전 숫자를 올려야 폰에 즉시 반영됩니다.
- 여러 기기에서 동시에 수정하면 마지막에 저장한 쪽이 이깁니다. 다른 기기에서 고친 내용을 받으려면 설정 → `다시 불러오기`.

## 암호화 (선택)

설정 → 데이터 암호화에서 암호를 지정하면 `data.json`, 이 기기의 저장본, GitHub 토큰이 AES-256-GCM으로 암호화되고 앱을 열 때마다 암호를 묻습니다.

- 암호는 코드나 저장소 어디에도 저장되지 않습니다. **잊으면 복구할 수 없으니** 평문 백업(CSV 등)을 따로 보관하세요.
- 숫자 4자리처럼 짧은 암호는 파일이 공개돼 있으면 무차별 대입으로 풀릴 수 있습니다. 8자 이상 권장.
- 암호화 이전에 올라간 커밋은 GitHub 기록(History)에 평문으로 남습니다. 완전히 지우려면 저장소를 새로 만드세요.

## GitHub 토큰 만들기

1. GitHub 로그인 → 우측 상단 프로필 → Settings → Developer settings → Personal access tokens → **Fine-grained tokens** → Generate new token
2. Repository access: **Only select repositories** → 이 저장소만 선택
3. Permissions → Repository permissions → **Contents: Read and write**
4. 만료일을 정하고 생성 → 표시되는 `github_pat_…` 값을 복사 (한 번만 보입니다)
5. 앱 설정 → GitHub 자동 저장 연결에 계정, 저장소, 토큰을 입력 → `연결 테스트`
