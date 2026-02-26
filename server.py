#!/usr/bin/env python3
import json
import shutil
import subprocess
import tempfile
import zipfile
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib import error, request
from xml.etree import ElementTree

BASE_DIR = Path(__file__).resolve().parent
HTML_FILE = BASE_DIR / "claude_helpinghand.html"
MAX_CHARS_PER_FILE = 150000
TEXT_EXTENSIONS = {
    ".txt", ".md", ".csv", ".json", ".xml", ".yaml", ".yml", ".log", ".rtf", ".py",
}


def read_text_with_fallback(file_path: Path):
    for enc in ("utf-8", "cp949", "euc-kr", "latin-1"):
        try:
            return file_path.read_text(encoding=enc)
        except UnicodeDecodeError:
            continue
    raise UnicodeDecodeError("unknown", b"", 0, 1, "지원하는 텍스트 인코딩으로 읽을 수 없음")


def parse_docx(file_path: Path):
    # 외부 라이브러리 없이 docx(=zip+xml)에서 본문 텍스트 추출
    with zipfile.ZipFile(file_path, "r") as zf:
        xml = zf.read("word/document.xml")
    root = ElementTree.fromstring(xml)
    ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
    lines = []
    for paragraph in root.findall(".//w:p", ns):
        runs = [t.text or "" for t in paragraph.findall(".//w:t", ns)]
        line = "".join(runs).strip()
        if line:
            lines.append(line)
    return "\n".join(lines)


def run_command_text(cmd):
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        raise RuntimeError((result.stderr or result.stdout or "명령 실행 실패").strip())
    return result.stdout


def parse_doc(file_path: Path):
    # 오래된 .doc는 전용 툴이 필요함. 가능한 도구를 순서대로 시도.
    if shutil.which("antiword"):
        return run_command_text(["antiword", str(file_path)])
    if shutil.which("catdoc"):
        return run_command_text(["catdoc", str(file_path)])
    if shutil.which("soffice"):
        with tempfile.TemporaryDirectory() as td:
            out_dir = Path(td)
            subprocess.run(
                ["soffice", "--headless", "--convert-to", "txt:Text", "--outdir", str(out_dir), str(file_path)],
                capture_output=True,
                text=True,
                check=False,
            )
            converted = out_dir / f"{file_path.stem}.txt"
            if converted.exists():
                return read_text_with_fallback(converted)
    raise RuntimeError(
        ".doc 파일 파싱 도구가 없습니다. Windows에서 아래 중 하나를 설치하세요: "
        "LibreOffice(soffice), antiword, catdoc"
    )


def parse_pdf(file_path: Path):
    # 1) PyPDF 우선
    try:
        from pypdf import PdfReader  # type: ignore

        reader = PdfReader(str(file_path))
        pages = []
        for idx, page in enumerate(reader.pages, start=1):
            pages.append(f"--- PDF 페이지 {idx} ---\n{page.extract_text() or ''}")
        return "\n".join(pages).strip()
    except Exception:
        pass

    # 2) 시스템 pdftotext fallback
    if shutil.which("pdftotext"):
        with tempfile.TemporaryDirectory() as td:
            out_file = Path(td) / "output.txt"
            subprocess.run(
                ["pdftotext", "-layout", str(file_path), str(out_file)],
                capture_output=True,
                text=True,
                check=False,
            )
            if out_file.exists():
                return read_text_with_fallback(out_file)

    raise RuntimeError(
        "PDF 파싱에 실패했습니다. `pip install pypdf` 또는 poppler(pdftotext)를 설치하세요."
    )


def extract_text(file_path: Path):
    ext = file_path.suffix.lower()

    if ext in TEXT_EXTENSIONS:
        return read_text_with_fallback(file_path)
    if ext == ".docx":
        return parse_docx(file_path)
    if ext == ".doc":
        return parse_doc(file_path)
    if ext == ".pdf":
        return parse_pdf(file_path)

    # 확장자가 애매하면 텍스트 시도로 한 번 읽어봄
    try:
        return read_text_with_fallback(file_path)
    except Exception:
        return "[지원하지 않는 형식이라 내용을 읽지 못함]"


def read_case_files(case_dir: Path):
    file_texts = []
    for file_path in sorted(case_dir.iterdir()):
        if not file_path.is_file():
            continue

        try:
            content = extract_text(file_path)
            if len(content) > MAX_CHARS_PER_FILE:
                content = content[:MAX_CHARS_PER_FILE] + "\n[내용이 길어 일부만 전송됨]"
        except Exception as e:
            content = f"[파일 파싱 실패: {e}]"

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
