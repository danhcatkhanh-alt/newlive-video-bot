"""Đăng bài tuyển dụng NewLive lên Threads (và fanpage tuyển dụng nếu có mã) mà không cần Claude.

Mỗi lần chạy đăng 1 bài: chữ lấy xoay vòng trong tuyen-dung/bai.json, ảnh xoay vòng trong tuyen-dung/anh/.
Thứ tự tính theo ngày giờ nên không cần ghi lại gì: 2 bài liền nhau luôn khác chữ và khác ảnh.
Ảnh được Threads tải từ raw.githubusercontent.com (kho này công khai).
"""
import json, os, sys, time
from datetime import datetime, timedelta, timezone
from pathlib import Path
import requests

E = os.environ
ROOT = Path(__file__).parent
TEXTS = json.loads((ROOT / "tuyen-dung/bai.json").read_text(encoding="utf-8"))
IMAGES = sorted(p.name for p in (ROOT / "tuyen-dung/anh").iterdir() if p.suffix.lower() in (".jpg", ".jpeg", ".png"))
TH = "https://graph.threads.net/v1.0"
G = "https://graph.facebook.com/v21.0"


def log(*a): print(*a, flush=True)


def slot():
    """Số thứ tự lượt đăng: 2 lượt mỗi ngày (sáng/chiều theo giờ VN)."""
    if E.get("SLOT", "").strip():
        return int(E["SLOT"])
    now = datetime.now(timezone(timedelta(hours=7)))
    return now.toordinal() * 2 + (0 if now.hour < 14 else 1)


def image_url(name):
    repo, sha = E["GITHUB_REPOSITORY"], E.get("GITHUB_SHA") or "main"
    return f"https://raw.githubusercontent.com/{repo}/{sha}/tuyen-dung/anh/{name}"


def post_threads(text, url):
    uid, tok = E["THREADS_USER_ID"], E["THREADS_TOKEN"]
    c = requests.post(f"{TH}/{uid}/threads", data={"media_type": "IMAGE", "image_url": url, "text": text,
                                                    "access_token": tok}, timeout=60)
    if not c.ok: raise RuntimeError(f"Threads tạo bài lỗi: {c.text[:300]}")
    cid = c.json()["id"]
    for _ in range(20):
        s = requests.get(f"{TH}/{cid}", params={"fields": "status,error_message", "access_token": tok}, timeout=30).json()
        if s.get("status") == "FINISHED": break
        if s.get("status") == "ERROR": raise RuntimeError(f"Threads xử lý ảnh lỗi: {s}")
        time.sleep(5)
    p = requests.post(f"{TH}/{uid}/threads_publish", data={"creation_id": cid, "access_token": tok}, timeout=60)
    if not p.ok: raise RuntimeError(f"Threads đăng lỗi: {p.text[:300]}")
    return p.json()["id"]


def post_fanpage(text, url):
    pid, tok = E.get("FB_TD_PAGE_ID"), E.get("FB_TD_PAGE_TOKEN")
    if not (pid and tok):
        log("Fanpage tuyển dụng: chưa có FB_TD_PAGE_ID / FB_TD_PAGE_TOKEN, bỏ qua.")
        return None
    r = requests.post(f"{G}/{pid}/photos", data={"url": url, "message": text, "access_token": tok}, timeout=120)
    if not r.ok: raise RuntimeError(f"Fanpage đăng lỗi: {r.text[:300]}")
    return r.json().get("post_id") or r.json().get("id")


def main():
    n = slot()
    text, img = TEXTS[n % len(TEXTS)], IMAGES[(n * 3) % len(IMAGES)]
    if len(text) > 500: sys.exit(f"Bài {n % len(TEXTS) + 1} dài {len(text)} ký tự, Threads chỉ cho 500.")
    url = image_url(img)
    log(f"Lượt {n}: bài {n % len(TEXTS) + 1}/{len(TEXTS)}, ảnh {img}, {len(text)} ký tự")
    if E.get("DRY_RUN") == "1":
        log("Chạy thử, không đăng.\n" + text); return
    for _ in range(12):
        if requests.head(url, timeout=30).status_code == 200: break
        time.sleep(5)
    errors = []
    for name, fn in (("Threads", post_threads), ("Fanpage", post_fanpage)):
        try:
            r = fn(text, url)
            if r: log(f"{name}: đã đăng, id {r}")
        except Exception as e:
            errors.append(f"{name}: {e}"); log(f"{name}: LỖI {e}")
    if errors: sys.exit(1)


if __name__ == "__main__":
    main()
