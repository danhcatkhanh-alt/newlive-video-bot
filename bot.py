"""NewLive room-video bot: Google Drive -> ffmpeg 30s template -> Facebook Page, Threads, TikTok.
Runs on GitHub Actions at 11:00 and 21:00 (VN). State lives in posted.json (committed back)."""
import json, os, re, random, subprocess, sys, time, requests
from pathlib import Path
from google.oauth2 import service_account
from googleapiclient.discovery import build
from googleapiclient.http import MediaIoBaseDownload

ROOT = Path(__file__).parent
STATE = ROOT / "posted.json"
E = os.environ
G = "https://graph.facebook.com/v21.0"

def log(*a): print(*a, flush=True)

def drive():
    info = json.loads(E["GDRIVE_SA_JSON"])
    creds = service_account.Credentials.from_service_account_info(info, scopes=["https://www.googleapis.com/auth/drive.readonly"])
    return build("drive", "v3", credentials=creds)

def _plain(t):
    import unicodedata
    t = unicodedata.normalize("NFD", t.replace("đ", "d").replace("Đ", "D"))
    return re.sub(r"\s+", " ", "".join(c for c in t if unicodedata.category(c) != "Mn")).strip().lower()

def restore_accents(street):
    """'Nguyen Trai' -> 'Nguyễn Trãi' using streets.txt (names that already have accents are kept)."""
    if not street.isascii(): return street
    f = ROOT / "streets.txt"
    known = {_plain(l): l.strip() for l in f.read_text(encoding="utf-8").splitlines() if l.strip() and not l.startswith("#")} if f.exists() else {}
    return known.get(_plain(street), street)

def parse_name(name):
    """'Ba Tháng Hai Q10 - nhinh 5.mp4' -> ('Ba Tháng Hai - Quận 10', '5', '10')"""
    m = re.match(r"(?i)\s*(.+?)[\s-]+(?:qu[aậ]n|q)\.?\s*(\d+)\s*[-–—_]*\s*(?:nh[iỉ]nh|gi[aá])?\s*([\d.,]+)", Path(name).stem)
    if not m: raise ValueError(f"Tên file sai mẫu '<Tên đường> Q<số> - nhinh <giá>': {name}")
    street, num, price = restore_accents(m.group(1).strip(" -")), m.group(2), m.group(3).replace(",", ".")
    return f"{street} - Quận {num}", price, num

def pick(svc, posted):
    fid = re.sub(r"[?#].*", "", E["GDRIVE_FOLDER_ID"].strip()).rstrip("/").split("/")[-1]  # accepts the full link too
    q = f"'{fid}' in parents and mimeType contains 'video/' and trashed=false"
    files = svc.files().list(q=q, orderBy="createdTime", fields="files(id,name)",
                         supportsAllDrives=True, includeItemsFromAllDrives=True).execute()["files"]
    if E.get("DRY_RUN") == "1" or E.get("THREADS_ONLY") == "1": files = files[::-1]  # preview: newest upload first
    return next((f for f in files if f["id"] not in posted), None)

def fetch_drive_music(svc):
    """Songs in a Drive sub-folder of the video folder named Nhac / Nhạc / Music join the music pool (and replace the built-in ones)."""
    folder = re.sub(r"[?#].*", "", E["GDRIVE_FOLDER_ID"].strip()).rstrip("/").split("/")[-1]
    kw = dict(supportsAllDrives=True, includeItemsFromAllDrives=True, fields="files(id,name)")
    subs = svc.files().list(q=f"'{folder}' in parents and mimeType='application/vnd.google-apps.folder' and trashed=false", **kw).execute()["files"]
    log("Thư mục con trong Drive:", [x["name"] for x in subs])
    sub = [x for x in subs if _plain(x["name"]) in ("nhac", "music", "nhac nen")]
    if not sub: return 0
    songs = svc.files().list(q=f"'{sub[0]['id']}' in parents and trashed=false and mimeType!='application/vnd.google-apps.folder'", **kw).execute()["files"]
    songs = [f for f in songs if re.search(r"(?i)\.(mp3|m4a|wav|aac|ogg|flac)$", f["name"]) or True]
    log("Bài nhạc trong thư mục:", [f["name"] for f in songs])
    d = ROOT / "assets" / "music"; d.mkdir(parents=True, exist_ok=True)
    for f in songs:
        p = d / ("drive-" + re.sub(r"[^\w.-]+", "_", Path(f["name"]).stem) + ".mp3")
        if not p.exists():
            raw = d / "tmp_dl"; download(svc, f["id"], raw)
            r = subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", str(raw), "-vn", "-b:a", "192k", str(p)])
            raw.unlink()
            if r.returncode: log("Bỏ qua file không đọc được:", f["name"])
    return len(list(d.glob("drive-*.mp3")))

def download(svc, fid, out):
    with open(out, "wb") as fh:
        dl = MediaIoBaseDownload(fh, svc.files().get_media(fileId=fid))
        done = False
        while not done: _, done = dl.next_chunk()

def run(cmd): log("$", " ".join(cmd)); subprocess.run(cmd, check=True)

def text_png(text, font, size, out, fill, stroke, sw, max_w=None, gradient=None, burst=False, emoji=False):
    """Render one styled caption to a transparent PNG (PIL handles Vietnamese and the emoji)."""
    import math
    from PIL import Image, ImageDraw, ImageFont
    a = ROOT / "assets"
    ft = ImageFont.truetype(str(a / font), size)
    if max_w:
        while ft.getbbox(text, stroke_width=sw)[2] > max_w and size > 30:
            size -= 2; ft = ImageFont.truetype(str(a / font), size)
    l, t, r, b = ft.getbbox(text, stroke_width=sw); tw, th = r - l, b - t
    k = Image.open(a / "khoai.png").convert("RGBA") if emoji else None
    if k: k.thumbnail((int(th * 1.3), int(th * 1.3)))
    pad = 40 if burst else 10
    W = tw + 2 * pad + (k.width + 6 if k else 0); H = th + 2 * pad
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
    if burst:
        cx, cy, rx, ry, n = pad + tw / 2, H / 2, tw / 2 + pad - 4, H / 2 - 4, 22
        d.polygon([(cx + (rx if i % 2 == 0 else rx - 14) * math.cos(math.pi * i / n),
                    cy + (ry if i % 2 == 0 else ry - 12) * math.sin(math.pi * i / n)) for i in range(2 * n)],
                  fill=(255, 221, 0, 235))
    pos = (pad - l, pad - t)
    if gradient:
        d.text(pos, text, font=ft, fill=stroke, stroke_width=sw, stroke_fill=stroke)
        mask = Image.new("L", (W, H), 0); ImageDraw.Draw(mask).text(pos, text, font=ft, fill=255)
        g = Image.new("RGBA", (W, H))
        for y in range(H):
            f = y / H; c = tuple(int(gradient[0][i] * (1 - f) + gradient[1][i] * f) for i in range(3))
            ImageDraw.Draw(g).line([(0, y), (W, y)], fill=c + (255,))
        im.paste(g, (0, 0), mask)
    else:
        d.text(pos, text, font=ft, fill=fill, stroke_width=sw, stroke_fill=stroke)
    if k: im.alpha_composite(k, (pad + tw + 6, int(H / 2 - k.height / 2)))
    im.save(out)

def render(src, street, price, out, out_fb, used=()):
    """Copies the NewLive template: street title ~1-3s, 'Nhỉnh X🍠' all the time, 'Newlive có phòng xịn' at the bottom."""
    a = ROOT / "assets"
    songs = sorted((a / "music").glob("drive-*.mp3")) or sorted((a / "music").glob("*.mp3"))  # the user's own songs first
    # never reuse a song until every song has been used once; newest uses are at the end of `used`
    fresh = [p for p in songs if p.stem not in used]
    music = (random.choice(fresh) if fresh else max(songs, key=lambda p: list(used)[::-1].index(p.stem)
             if p.stem in used else 10**6)) if songs else None  # no music -> silent track
    p_st, p_pr, p_nl = (out.with_suffix(f".{n}.png") for n in ("street", "price", "nl"))
    text_png(street.upper(), "BeVietnamPro-ExtraBoldItalic.ttf", 84, p_st, "black", "white", 5, max_w=1000)
    text_png(f"Nhỉnh {price}", "BeVietnamPro-ExtraBold.ttf", 56, p_pr, None, (20, 40, 90), 4,
             gradient=((120, 255, 120), (0, 200, 230)), burst=True, emoji=True)
    text_png("Newlive có phòng xịn", "ZillaSlab-Bold.ttf", 76, p_nl, "white", (0, 0, 0, 90), 3)
    vf = (
        "[0:v]scale=1080:1920:force_original_aspect_ratio=increase:flags=lanczos,crop=1080:1920,unsharp=5:5:0.7:5:5:0.0,setsar=1,fps=30,trim=0:30,setpts=PTS-STARTPTS[bg];"
        "[2:v]format=rgba,fade=in:st=0.8:d=0.3:alpha=1,fade=out:st=2.7:d=0.3:alpha=1[st];"
        "[bg][5:v]overlay=(W-w)/2:510-h/2:enable='lt(t,0.1)'[v0];"  # frame 0 = TikTok cover: street + price
        "[v0][st]overlay=(W-w)/2:510-h/2:enable='between(t,0.8,3)'[v1];"
        "[v1][3:v]overlay=(W-w)/2+20:655-h/2[v2];"
        "[v2][4:v]overlay=(W-w)/2:1735-h/2[v]"
    )
    run(["ffmpeg", "-loglevel", "error", "-y", "-i", str(src), *(["-ss", E.get("MUSIC_SKIP", "5"), "-stream_loop", "-1", "-i", str(music)] if music else ["-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo"]),
         "-loop", "1", "-t", "30", "-i", str(p_st), "-i", str(p_pr), "-i", str(p_nl), "-i", str(p_st),
         "-filter_complex", vf, "-map", "[v]", "-map", "1:a",
         "-af", "atrim=0:30,loudnorm=I=-14:TP=-1.5:LRA=9,afade=t=out:st=28.5:d=1.5", "-t", "30",
         "-c:v", "libx264", "-preset", "medium", "-crf", "16", "-pix_fmt", "yuv420p",
         "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", str(out)])
    run(["ffmpeg", "-loglevel", "error", "-y", "-i", str(out), "-vf", "scale=720:-2", "-c:v", "libx264", "-b:v", "1500k",
         "-c:a", "aac", "-b:a", "96k", "-movflags", "+faststart", str(out_fb)])
    return music.stem if music else "(không nhạc)"

def host_video(path):
    """Threads cannot download Facebook CDN links, so the video is put on a temporary branch of this (public) repo
    and fetched from raw.githubusercontent.com. Returns (url, cleanup_function)."""
    import tempfile, uuid
    repo, tok = E["GITHUB_REPOSITORY"], E["GITHUB_TOKEN"]
    name = f"v-{uuid.uuid4().hex[:12]}.mp4"
    tmp = Path(tempfile.mkdtemp()); (tmp / name).write_bytes(Path(path).read_bytes())
    git = lambda *a, **k: subprocess.run(["git", *a], cwd=tmp, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **k)
    git("init", "-q", "-b", "threads-media"); git("add", name)
    git("-c", "user.name=newlive-bot", "-c", "user.email=bot@users.noreply.github.com", "commit", "-qm", "video tam cho Threads")
    remote = f"https://x-access-token:{tok}@github.com/{repo}.git"
    git("push", "-q", "--force", remote, "threads-media")
    url = f"https://raw.githubusercontent.com/{repo}/threads-media/{name}"
    for _ in range(12):  # wait until raw.githubusercontent serves it
        h = requests.head(url, timeout=30)
        if h.status_code == 200: break
        time.sleep(5)
    log("Link video Threads:", f"raw.githubusercontent.com/.../{name}", "| HTTP", h.status_code, "|", h.headers.get("content-type"))
    def cleanup():
        try: git("push", "-q", remote, "--delete", "threads-media")
        except Exception: pass
    return url, cleanup

def fb_source_url(vid):
    """Public CDN link of the uploaded Facebook video; Threads needs a URL (a service account cannot store files on Drive)."""
    for _ in range(40):
        r = requests.get(f"{G}/{vid}", params={"fields": "source,status", "access_token": E["FB_PAGE_TOKEN"]}).json()
        if r.get("source"):
            try:
                h = requests.head(r["source"], allow_redirects=True, timeout=30)
                from urllib.parse import urlparse
                log("Link video:", urlparse(r["source"]).netloc, "| HTTP", h.status_code, "|", h.headers.get("content-type"), "|", h.headers.get("content-length"), "| trạng thái FB:", r.get("status"))
            except Exception as e: log("Link video: không kiểm tra được", type(e).__name__)
            return r["source"]
        time.sleep(15)
    raise RuntimeError("Facebook chưa xử lý xong video, không lấy được link cho Threads")

def post_facebook(path, caption, published=True):
    with open(path, "rb") as fh:
        r = requests.post(f"https://graph-video.facebook.com/v21.0/{E['FB_PAGE_ID']}/videos",
                          data={"access_token": E["FB_PAGE_TOKEN"], "description": caption, "published": "true" if published else "false"},
                          files={"source": fh}, timeout=600)
    r.raise_for_status(); return r.json()["id"]

def threads_via_repo(path, caption):
    url, cleanup = host_video(path)
    try: return post_threads(url, caption)
    finally: cleanup()

def post_threads(url, caption):
    uid, tok = E["THREADS_USER_ID"], E["THREADS_TOKEN"]
    base = f"https://graph.threads.net/v1.0/{uid}"
    c = requests.post(f"{base}/threads", data={"media_type": "VIDEO", "video_url": url, "text": caption,
                                               "access_token": tok}, timeout=60)
    c.raise_for_status(); cid = c.json()["id"]
    for _ in range(40):
        s = requests.get(f"https://graph.threads.net/v1.0/{cid}", params={"fields": "status,error_message", "access_token": tok}).json()
        if s.get("status") == "FINISHED": break
        if s.get("status") == "ERROR": raise RuntimeError(f"Threads xử lý lỗi: {s}")
        time.sleep(15)
    p = requests.post(f"{base}/threads_publish", data={"creation_id": cid, "access_token": tok}, timeout=60)
    p.raise_for_status(); return p.json()["id"]

def post_tiktok(path, caption):
    """Uses Direct Post if the TikTok app is audited (TIKTOK_DIRECT=1), else sends to the TikTok inbox as a draft."""
    tok = E["TIKTOK_TOKEN"]; size = path.stat().st_size
    direct = E.get("TIKTOK_DIRECT") == "1"
    url = "https://open.tiktokapis.com/v2/post/publish/" + ("video/init/" if direct else "inbox/video/init/")
    body = {"source_info": {"source": "FILE_UPLOAD", "video_size": size, "chunk_size": size, "total_chunk_count": 1}}
    if direct: body["post_info"] = {"title": caption, "privacy_level": "PUBLIC_TO_EVERYONE"}
    r = requests.post(url, json=body, headers={"Authorization": f"Bearer {tok}"}, timeout=60)
    r.raise_for_status(); d = r.json()["data"]
    with open(path, "rb") as fh:
        u = requests.put(d["upload_url"], data=fh, headers={"Content-Type": "video/mp4",
                         "Content-Range": f"bytes 0-{size-1}/{size}"}, timeout=600)
    u.raise_for_status(); return d["publish_id"] + ("" if direct else " (nháp)")

def check_tokens():
    """Prints which accounts the saved tokens can reach (no posting, no secrets printed)."""
    try:
        r = requests.get(f"{G}/{E['FB_PAGE_ID']}", params={"fields": "name", "access_token": E["FB_PAGE_TOKEN"]}, timeout=30).json()
        log("Facebook:", r.get("name") or str(r)[:200], "| ID Trang:", r.get("id"), "| ID đã nhập khớp:", str(r.get("id")) == E["FB_PAGE_ID"].strip())
        d = requests.get(f"{G}/debug_token", params={"input_token": E["FB_PAGE_TOKEN"], "access_token": E["FB_PAGE_TOKEN"]}, timeout=30).json().get("data", {})
        log("Mã Facebook: loại", d.get("type"), "| còn hiệu lực:", d.get("is_valid"), "| hết hạn (0 = không bao giờ):", d.get("expires_at"), "| quyền:", d.get("scopes"))
    except Exception as e: log("Facebook: lỗi", type(e).__name__)
    if E.get("THREADS_TOKEN"):
        try:
            r = requests.get("https://graph.threads.net/v1.0/me", params={"fields": "id,username", "access_token": E["THREADS_TOKEN"]}, timeout=30).json()
            rf = requests.get("https://graph.threads.net/refresh_access_token", params={"grant_type": "th_refresh_token", "access_token": E["THREADS_TOKEN"]}, timeout=30).json()
            log("Threads gia hạn thử:", "OK, sống thêm (giây)=" + str(rf.get("expires_in")) if rf.get("access_token") else str(rf.get("error", rf))[:200])
            log("Threads:", r.get("username") or str(r)[:150], "| ID đúng là:", r.get("id"), "| ID đã nhập khớp:", str(r.get("id")) == E.get("THREADS_USER_ID", "").strip())
        except Exception as e: log("Threads: lỗi", type(e).__name__)

def probe_threads():
    """Creates (but never publishes) Threads containers to see which kind of input the API accepts."""
    uid, tok = E["THREADS_USER_ID"], E["THREADS_TOKEN"]
    base = f"https://graph.threads.net/v1.0/{uid}"
    tests = []
    w = ROOT / "work"; w.mkdir(exist_ok=True)
    flower = w / "flower.mp4"
    flower.write_bytes(requests.get("https://interactive-examples.mdn.mozilla.net/media/cc0-videos/flower.mp4", timeout=60).content)
    url, cleanup = host_video(flower)
    tests.append(("video mẫu qua link kho GitHub", {"media_type": "VIDEO", "video_url": url}))
    for name, data in tests[::-1][:1] if E.get("PROBE_LAST") == "1" else tests:
        c = requests.post(f"{base}/threads", data={**data, "access_token": tok}, timeout=60).json()
        if "id" not in c: log("Probe", name, "tạo lỗi:", str(c)[:250]); continue
        for _ in range(12):
            st = requests.get(f"https://graph.threads.net/v1.0/{c['id']}", params={"fields": "status,error_message", "access_token": tok}).json()
            if st.get("status") in ("FINISHED", "ERROR", "EXPIRED"): break
            time.sleep(10)
        log("Probe", name, "->", st)

def main():
    if E.get("THREADS_PROBE") == "1": probe_threads(); return
    if E.get("DRY_RUN") == "1": check_tokens()
    if E.get("CHECK_ONLY") == "1": return
    posted = json.loads(STATE.read_text()) if STATE.exists() else {}
    svc = drive()
    f = pick(svc, {} if E.get('DRY_RUN') == '1' or E.get('THREADS_ONLY') == '1' else posted)  # preview ignores the posted list
    if not f: log("Hết video mới, bỏ qua."); return
    street, price, qnum = parse_name(f["name"])
    try: log("Nhạc từ Drive:", fetch_drive_music(svc), "bài")
    except Exception as e: log("Không đọc được thư mục Nhac:", type(e).__name__)
    tags = f"#phongtrogiare #phongtrosinhvien #canhodichvu #canhoquan{qnum} #newlivechothue"
    caption_tt = f"{street} | Nhỉnh {price}🍠 {tags}"[:150]
    caption = (f"{street} | Nhỉnh {price}🍠\n"
               f"Phòng xịn, có sẵn nội thất, dọn vào ở ngay.\n"
               f"Nhắn Zalo 0354.629.934 hoặc inbox page để xem phòng!\n{tags}")
    work = ROOT / "work"; work.mkdir(exist_ok=True)
    src, out, out_fb = work / "src.mp4", work / f"{street}.mp4", work / f"{street}_fb.mp4"
    download(svc, f["id"], src)
    used = [r.get("song") for r in posted.values()]
    song = render(src, street, price, out, out_fb, used)
    if E.get("THREADS_ONLY") == "1":  # test: newest Drive video -> Threads only (video is hosted as a hidden, unpublished Facebook video)
        log("threads", "OK", threads_via_repo(out_fb, caption)); return
    if E.get("DRY_RUN") == "1" or not any(E.get(k) for k in ("FB_PAGE_TOKEN", "THREADS_TOKEN", "TIKTOK_TOKEN")):
        log("Chạy thử: chỉ làm video, không đăng, không ghi posted.json"); return
    rec = {"name": f["name"], "time": time.strftime("%Y-%m-%d %H:%M"), "song": song}
    posted[f["id"]] = rec; STATE.write_text(json.dumps(posted, ensure_ascii=False, indent=1))  # mark first: never post twice
    errors = []
    out_tt = work / f"{street}_tiktok.mp4"  # no music: trending sound is added in the TikTok app when posting the draft
    run(["ffmpeg", "-loglevel", "error", "-y", "-i", str(out), "-c:v", "copy", "-an", str(out_tt)])
    for name, fn in [("tiktok", lambda: post_tiktok(out_tt, caption_tt)),
                     ("facebook", lambda: post_facebook(out, caption)),
                     ("threads", lambda: threads_via_repo(out_fb, caption))]:
        need = {"tiktok": "TIKTOK_TOKEN", "facebook": "FB_PAGE_TOKEN", "threads": "THREADS_TOKEN"}[name]
        if not E.get(need): rec[name] = "chưa nối"; log(name, "bỏ qua, chưa có", need); continue
        try: rec[name] = fn(); log(name, "OK", rec[name])
        except Exception as e: rec[name] = f"LỖI: {e}"; errors.append(name); log(name, "LỖI", e)
    STATE.write_text(json.dumps(posted, ensure_ascii=False, indent=1))
    if errors: sys.exit(f"Lỗi khi đăng: {', '.join(errors)}")

if __name__ == "__main__": main()
