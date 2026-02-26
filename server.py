#!/usr/bin/env python3
import json
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib import request, error

BASE_DIR = Path(__file__).resolve().parent
HTML_FILE = BASE_DIR / "claude_helpinghand.html"


def read_case_files(case_dir: Path):
    file_texts = []
    for file_path in sorted(case_dir.iterdir()):
        if file_path.is_file():
            try:
                content = file_path.read_text(encoding="utf-8")
            except UnicodeDecodeError:
                content = "[텍스트가 아닌 파일이어서 내용을 읽지 못함]"
            file_texts.append(f"===== 파일명: {file_path.name} =====\n{content}\n")
    return "\n".join(file_texts)


def call_claude(api_key: str, model: str, context_text: str, user_message: str):
    endpoint = "https://api.anthropic.com/v1/messages"
    prompt = (
        "아래는 특정 사건 폴더 내 파일 내용입니다. 이 내용을 참고하여 사용자의 질문에 답변하세요.\n\n"
        f"[사건 폴더 파일 내용 시작]\n{context_text}\n[사건 폴더 파일 내용 끝]\n\n"
        f"사용자 질문: {user_message}"
    )
    payload = {
        "model": model,
        "max_tokens": 2048,
        "messages": [{"role": "user", "content": prompt}],
    }

    req = request.Request(
        endpoint,
        data=json.dumps(payload).encode("utf-8"),
        method="POST",
        headers={
            "content-type": "application/json",
            "x-api-key": api_key,
            "anthropic-version": "2023-06-01",
        },
    )

    try:
        with request.urlopen(req, timeout=120) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            chunks = data.get("content", [])
            text_chunks = [c.get("text", "") for c in chunks if c.get("type") == "text"]
            return "\n".join(text_chunks).strip()
    except error.HTTPError as e:
        detail = e.read().decode("utf-8", errors="ignore")
        raise RuntimeError(f"Claude API 오류 ({e.code}): {detail}")
    except error.URLError as e:
        raise RuntimeError(f"네트워크 오류: {e}")


def append_log(case_dir: Path, question: str, answer: str):
    log_path = case_dir / "Log.txt"
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    log_entry = (
        f"\n===== {now} =====\n"
        f"질문:\n{question}\n\n"
        f"답변:\n{answer}\n"
    )
    with log_path.open("a", encoding="utf-8") as f:
        f.write(log_entry)


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path in ["/", "/claude_helpinghand.html"]:
            if not HTML_FILE.exists():
                self.send_error(404, "claude_helpinghand.html not found")
                return
            content = HTML_FILE.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(content)))
            self.end_headers()
            self.wfile.write(content)
            return
        self.send_error(404, "Not found")

    def do_POST(self):
        if self.path != "/api/send":
            self.send_error(404, "Not found")
            return

        try:
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length)
            body = json.loads(raw.decode("utf-8"))

            api_key = body.get("apiKey", "").strip()
            model = body.get("model", "").strip()
            folder_name = body.get("folderName", "").strip()
            message = body.get("message", "").strip()

            if not api_key or not model or not folder_name or not message:
                raise ValueError("필수 입력값(API Key, 모델명, 폴더명, 질문)이 누락되었습니다.")

            case_dir = BASE_DIR / folder_name
            if not case_dir.exists() or not case_dir.is_dir():
                raise FileNotFoundError(f"사건 폴더를 찾을 수 없습니다: {case_dir}")

            context_text = read_case_files(case_dir)
            answer = call_claude(api_key, model, context_text, message)
            append_log(case_dir, message, answer)

            self._send_json(200, {"answer": answer})
        except Exception as e:
            self._send_json(400, {"error": str(e)})

    def _send_json(self, status_code, obj):
        data = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(status_code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


if __name__ == "__main__":
    server = ThreadingHTTPServer(("0.0.0.0", 8000), Handler)
    print("서버 실행: http://localhost:8000")
    print("주의: 이 파일(server.py), html 파일, 사건 폴더들을 같은 위치에 두세요.")
    server.serve_forever()
