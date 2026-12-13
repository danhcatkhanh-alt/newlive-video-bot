"""NewLive recruitment bot (GitHub Actions, official APIs only).
MODE=post : post one recruitment post (rotating text + poster) to the FB page and Threads.
MODE=reply: answer new comments under our own FB page posts and Threads posts, once each, with the Zalo info.
State (rotation index + hashed ids of answered comments) lives in tuyen-dung/state.json. The repo is public,
so no names or user ids are stored, only short hashes."""
import hashlib, json, os, re, time, requests
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).parent
TD = ROOT / "tuyen-dung"
STATE = TD / "state.json"
E = os.environ
G = "https://graph.facebook.com/v21.0"
T = "https://graph.threads.net/v1.0"
VN = timezone(timedelta(hours=7))
DRY = E.get("DRY_RUN") == "1"
REPO = E.get("GITHUB_REPOSITORY", "danhcatkhanh-alt/newlive-video-bot")
POSTERS = sorted(p.name for p in TD.glob("poster-*.jpg"))
TOPICS = ["Tuyển Dụng HCM", "Việc Làm TPHCM", "Tìm Việc Làm TPHCM", "Việc Làm Sinh Viên", "Việc làm Partime"]
REPLIES = [
    "Chào bạn, cảm ơn bạn đã quan tâm! Bạn nhắn Zalo 0354.629.934 (Mr. Danh) chữ \"ỨNG TUYỂN\" để mình hẹn phỏng vấn nha. Không đi làm trực tiếp được thì làm CTV online, khách chốt là có hoa hồng 1–2,5 triệu/phòng.",
    "Hi bạn, bên NewLive (VP Q3) đang nhận người, không cần kinh nghiệm, có đào tạo. Bạn kết bạn Zalo 0354.629.934 (Mr. Danh) để được tư vấn chi tiết nhé. Ở xa thì có thể làm CTV online.",
    "Cảm ơn bạn nhé! Thu nhập tuỳ vị trí, Mr. Danh sẽ giải thích rõ qua Zalo 0354.629.934. Bạn nhắn \"ỨNG TUYỂN\" là được gọi lại trong ngày, làm part-time hoặc CTV online đều được.",
]

def log(*a): print(*a, flush=True)
def h(x): return hashlib.sha1(str(x).encode()).hexdigest()[:12]
def load(): return json.loads(STATE.read_text()) if STATE.exists() else {"i": 0, "done": []}
def save(s):
    s["done"] = s["done"][-3000:]
    STATE.write_text(json.dumps(s, ensure_ascii=False, indent=0))

def texts():
    parts = (TD / "mau-bai.md").read_text(encoding="utf-8").split("\n---\n")[1:]
    return [p.strip().split("\n", 1)[1].strip() for p in parts]

def short(t, n=450):
    """Threads allows 500 characters: drop hashtags, then whole lines from the middle, keep the contact line."""
    t = "\n".join(l for l in t.splitlines() if not l.startswith("#"))
    lines = t.splitlines()
    while len("\n".join(lines)) > n and len(lines) > 3: lines.pop(-2 if "Zalo" not in lines[-2] else -3)
    return "\n".join(lines)[:n]

def img_url(name): return f"https://raw.githubusercontent.com/{REPO}/main/tuyen-dung/{name}"

# ---------- Facebook page ----------
def fb():
    return (E.get("TD_PAGE_ID") or "").strip(), (E.get("TD_PAGE_TOKEN") or "").strip()

def fb_post(text, image):
    pid, tok = fb()
    r = requests.post(f"{G}/{pid}/photos", data={"url": img_url(image), "caption": text, "access_token": tok}, timeout=120)
    r.raise_for_status(); return r.json().get("post_id") or r.json().get("id")

def fb_reply_all(state, text_for):
    pid, tok = fb()
    since = int((datetime.now(timezone.utc) - timedelta(days=10)).timestamp())
    posts = requests.get(f"{G}/{pid}/posts", params={"since": since, "limit": 50, "access_token": tok,
                         "fields": "id,comments.limit(100).filter(stream){id,from,message,created_time}"}, timeout=60).json()
    if "error" in posts: log("FB: không đọc được bình luận:", posts["error"].get("message")); return 0
    n = 0
    for p in posts.get("data", []):
        for c in p.get("comments", {}).get("data", []):
            if (c.get("from") or {}).get("id") == pid or h("fb" + c["id"]) in state["done"]: continue
            msg = text_for(c.get("message", ""))
            if DRY: log("FB [thử] sẽ trả lời:", c.get("message", "")[:60]); continue
            r = requests.post(f"{G}/{c['id']}/comments", data={"message": msg, "access_token": tok}, timeout=60).json()
            if "error" in r: log("FB: lỗi trả lời:", r["error"].get("message")); continue
            # private reply in Messenger (one allowed per comment); ignore if the app lacks the permission
            pr = requests.post(f"{G}/{pid}/messages", json={"recipient": {"comment_id": c["id"]}, "message": {"text": msg},
                                "access_token": tok}, timeout=60).json()
            log("FB: đã trả lời 1 bình luận", "+ nhắn riêng" if "error" not in pr else "(nhắn riêng: " + pr["error"].get("message", "")[:80] + ")")
            state["done"].append(h("fb" + c["id"])); n += 1; time.sleep(20)
    return n

# ---------- Threads ----------
def th():
    return (E.get("TD_THREADS_USER_ID") or "").strip(), (E.get("TD_THREADS_TOKEN") or "").strip()

def th_publish(data):
    uid, tok = th()
    c = requests.post(f"{T}/{uid}/threads", data={**data, "access_token": tok}, timeout=60).json()
    if "error" in c: raise RuntimeError(c["error"].get("message"))
    for _ in range(20):
        s = requests.get(f"{T}/{c['id']}", params={"fields": "status,error_message", "access_token": tok}, timeout=30).json()
        if s.get("status") == "FINISHED": break
        if s.get("status") == "ERROR": raise RuntimeError(str(s))
        time.sleep(5)
    p = requests.post(f"{T}/{uid}/threads_publish", data={"creation_id": c["id"], "access_token": tok}, timeout=60).json()
    if "error" in p: raise RuntimeError(p["error"].get("message"))
    return p["id"]

def th_post(text, image, topic):
    base = {"media_type": "IMAGE", "image_url": img_url(image), "text": short(text)}
    try: return th_publish({**base, "topic_tag": topic})
    except RuntimeError as e:
        log("Threads: bỏ chủ đề rồi thử lại:", str(e)[:120]); return th_publish(base)

def th_reply_all(state, text_for):
    uid, tok = th()
    me = requests.get(f"{T}/me", params={"fields": "id,username", "access_token": tok}, timeout=30).json()
    mine = requests.get(f"{T}/{uid}/threads", params={"fields": "id,timestamp", "limit": 25, "access_token": tok}, timeout=60).json()
    if "error" in mine: log("Threads: không đọc được bài:", mine["error"].get("message")); return 0
    cutoff = datetime.now(timezone.utc) - timedelta(days=10)
    n = 0
    for p in mine.get("data", []):
        if datetime.strptime(p["timestamp"], "%Y-%m-%dT%H:%M:%S%z") < cutoff: continue
        rs = requests.get(f"{T}/{p['id']}/replies", params={"fields": "id,text,username,is_reply_owned_by_me",
                          "access_token": tok}, timeout=60).json()
        if "error" in rs: log("Threads: không đọc được trả lời (cần quyền threads_read_replies):", rs["error"].get("message")); return n
        for c in rs.get("data", []):
            if c.get("is_reply_owned_by_me") or c.get("username") == me.get("username") or h("th" + c["id"]) in state["done"]: continue
            if DRY: log("Threads [thử] sẽ trả lời:", (c.get("text") or "")[:60]); continue
            try:
                th_publish({"media_type": "TEXT", "text": text_for(c.get("text") or ""), "reply_to_id": c["id"]})
                log("Threads: đã trả lời 1 bình luận"); state["done"].append(h("th" + c["id"])); n += 1; time.sleep(20)
            except RuntimeError as e: log("Threads: lỗi trả lời (cần quyền threads_manage_replies?):", str(e)[:150])
    return n

# ---------- main ----------
def main():
    state = load(); mode = E.get("MODE", "reply")
    has_fb, has_th = all(fb()), all(th())
    log(f"Chế độ {mode} | Trang FB: {'có' if has_fb else 'chưa nối'} | Threads: {'có' if has_th else 'chưa nối'} | thử: {DRY}")
    if mode == "post":
        start = E.get("START_DATE", "")
        if start and datetime.now(VN).strftime("%Y-%m-%d") < start:
            log("Chưa tới ngày bắt đầu", start, "(lịch hẹn sẵn trên trang vẫn chạy), bỏ qua."); return
        ts = texts(); i = state["i"]
        text, image, topic = ts[i % len(ts)], POSTERS[i % len(POSTERS)], TOPICS[i % len(TOPICS)]
        log("Bài số", i % len(ts) + 1, "| ảnh", image, "| chủ đề", topic)
        if DRY: log("---- FB ----\n" + text + "\n---- Threads (" + str(len(short(text))) + " ký tự) ----\n" + short(text)); return
        if has_fb:
            try: log("FB: đã đăng", fb_post(text, image))
            except Exception as e: log("FB: lỗi đăng", str(e)[:200])
        if has_th:
            try: log("Threads: đã đăng", th_post(text, image, topic))
            except Exception as e: log("Threads: lỗi đăng", str(e)[:200])
        state["i"] = i + 1
    else:
        k = state.get("r", 0)
        def text_for(_msg):
            nonlocal k; k += 1; return REPLIES[k % len(REPLIES)]
        n = (fb_reply_all(state, text_for) if has_fb else 0) + (th_reply_all(state, text_for) if has_th else 0)
        state["r"] = k; log("Tổng số bình luận đã trả lời lần này:", n)
    if not DRY: save(state)

if __name__ == "__main__":
    main()
