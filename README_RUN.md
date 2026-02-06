# Crypto Event Radar (R10 Bundle)

목표: **버튼 1회 클릭**으로
`수집 → 중복제거 → 자동분류 → UI 표시`가 끊기지 않게 돌아가는 최소 동작(MVP-1)입니다.

---

## 0) 폴더 위치(권장)
예: `C:\work\crypto_etl_r10_mvp`

압축을 푼 뒤, PowerShell은 **해당 폴더에서** 실행하세요.

---

## 1) 가장 쉬운 실행(권장)
### (A) 더블클릭
- `START_PLATFORM.bat` 더블클릭

### (B) PowerShell 1줄
```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\run_all_singleurl.ps1
```

✅ 이 스크립트는 아래를 자동으로 처리합니다.
- `.venv`가 없으면 **자동 생성 + requirements 설치**
- **포트 충돌**이면
  - 같은 프로젝트에서 띄운 이전 프로세스면 **자동 종료 후 재시작**
  - 다른 프로그램이 쓰는 포트면 **자동으로 빈 포트를 찾아 변경**

실행 후 콘솔에 아래처럼 찍힙니다.
- `PLATFORM : http://127.0.0.1:8510`  (숫자는 상황에 따라 바뀔 수 있음)
- `API docs  : http://127.0.0.1:8510/api/docs`

---

## 2) 접속(브라우저)
- 콘솔에 출력된 `PLATFORM` URL을 **브라우저 주소창**에 입력
- API 문서는 **단일 URL 내부 경로**로 접근
  - `/api/docs`

> 주의: URL을 PowerShell 창에 입력하면 “명령어”로 인식되어 에러가 납니다.

---

## 3) MVP-1 동작
### (권장) UI에서 버튼 1회 클릭
- 플랫폼 접속 후 **[버튼 1 ▶ 실행]** 클릭
- 정상이라면 대시보드에 **수집 N / 분류 N**이 0이 아닌 값으로 표시됩니다.

---

## 4) 종료(권장)
### (A) 더블클릭
- `STOP_PLATFORM.bat` 더블클릭

### (B) PowerShell 1줄
```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\stop_all.ps1
```

---

## 로그/DB
- 로그: `out\logs\*.log`
- 런타임(포트/ PID): `out\run\runtime.json`
- DB: `out\crypto_live.db`

---

## (참고) 분리 실행(디버그용)
```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\run_all.ps1
# UI:  http://127.0.0.1:8501
# API: http://127.0.0.1:8000/docs
```
