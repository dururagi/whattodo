# Claude Helping Hand (초간단 버전)

브라우저 단독 HTML은 보안상 로컬 폴더 읽기/쓰기(특히 `Log.txt` 자동 누적)가 거의 불가능합니다.
그래서 **HTML + 아주 작은 Python 서버 1개** 조합으로 만들었습니다.

## 파일 배치
`C:\Users\haemi\Desktop\Claude_helpinghand` 폴더 안에 아래처럼 두세요.

- `claude_helpinghand.html`
- `server.py`
- 사건 폴더들 (예: `사건A`, `사건B` ...)

## 실행 방법 (Windows)
1. `Claude_helpinghand` 폴더에서 터미널(또는 PowerShell) 열기
2. (권장) PDF 파싱 정확도 향상을 위해 1회 설치:
   ```powershell
   py -m pip install pypdf
   ```
3. 실행:
   ```powershell
   py server.py
   ```
4. 브라우저에서 접속:
   - `http://localhost:8000`

## 동작 방식
- UI에서 API Key / 모델명 / 사건 폴더명 / 질문 입력 후 `Send`
- 서버가 해당 사건 폴더 안 **모든 파일 내용**을 읽어 Claude API에 함께 전달
- Claude 답변을 화면에 표시
- 같은 사건 폴더의 `Log.txt`에 질문/답변을 **append(누적 저장)**
  - `Log.txt` 없으면 자동 생성
  - 있으면 뒤에 계속 이어서 기록

## 문서 파싱 지원
- `.txt`, `.md`, `.csv`, `.json`, `.xml`, `.yaml`, `.yml`, `.log`, `.rtf` 등 텍스트 파일
- `.docx` (내장 파서)
- `.pdf` (`pypdf` 우선, 없으면 `pdftotext` 시도)
- `.doc` (`antiword`/`catdoc`/`LibreOffice` 중 설치된 도구 사용)

### .doc / .pdf가 안 읽히면
- PDF:
  - `py -m pip install pypdf`
- DOC(구형 Word): 아래 중 하나 설치
  - LibreOffice (soffice)
  - antiword
  - catdoc

## 참고
- 모델명은 Claude 콘솔에서 지원되는 정확한 ID를 입력해야 합니다.
- 예시 기본값은 바꿔서 사용하세요.
