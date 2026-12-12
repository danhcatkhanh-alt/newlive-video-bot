# Bot đăng video phòng NewLive

Chạy trên GitHub Actions lúc 11:00 và 21:00 (giờ Việt Nam), không cần máy tính.

1. Lấy video mới nhất chưa đăng trong thư mục Google Drive (tên file: `Tô Hiến Thành Q10 - nhinh 9.mp4`).
2. Ghép mẫu 30s: tên đường, "Nhỉnh X🍠", "Newlive có phòng xịn", nhạc ngẫu nhiên trong `assets/music/`.
3. Đăng TikTok, fanpage Facebook, Threads. Ghi vào `posted.json` để không đăng trùng.

Chạy tay: tab **Actions** > **Dang video phong** > **Run workflow**.

Secrets cần có (Settings > Secrets and variables > Actions): `GDRIVE_SA_JSON`, `GDRIVE_FOLDER_ID`,
`FB_PAGE_ID`, `FB_PAGE_TOKEN`, `THREADS_USER_ID`, `THREADS_TOKEN`, `TIKTOK_TOKEN`.
Biến `TIKTOK_DIRECT=1` khi TikTok đã duyệt quyền đăng thẳng (chưa có thì video vào mục nháp).

## Đăng bài tuyển dụng (không tốn token)
`dang_tuyen_dung.py` + `.github/workflows/dang-tuyen-dung.yml`: 10:00 và 19:00 (giờ VN) đăng 1 bài tuyển dụng có ảnh lên Threads,
dùng lại `THREADS_USER_ID`, `THREADS_TOKEN`. Chữ xoay vòng trong `tuyen-dung/bai.json`, ảnh trong `tuyen-dung/anh/`.
Muốn đăng cả fanpage "Newlive - Tuyển dụng": thêm secret `FB_TD_PAGE_ID` (440020892107696) và `FB_TD_PAGE_TOKEN` (mã trang).
Sửa chữ: chỉnh `bai.json` (mỗi bài ≤ 500 ký tự).
