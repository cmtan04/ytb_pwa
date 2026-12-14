# Spec: YouTube Music PWA (v1)

**Trạng thái:** Draft (đang brainstorm, chờ duyệt trước khi lập plan và viết code)

## 1. Bối cảnh & Mục tiêu
- **Nhu cầu:** Ứng dụng nghe nhạc & xem video âm nhạc cá nhân giống YouTube Premium (không quảng cáo, phát nhạc nền, kho video đa dạng).
- **Đối tượng & Thiết bị:** Cá nhân tự dùng trên iPhone (không có máy Mac để build/sideload app native).
- **Môi trường mạng:** Dùng cả qua Wi-Fi tại nhà và 4G/5G khi ra ngoài.

## 2. Phạm vi v1

### Đã chốt
1. **Tìm kiếm:** Tìm kiếm video/âm nhạc từ YouTube, phát không quảng cáo.
2. **Phát nhạc nền trên iPhone:**
   - Tiếp tục phát ổn định khi tắt màn hình hoặc chuyển sang app khác.
   - Tách rõ **Audio mode** (dùng `<audio>` để tránh iOS Safari tự pause `<video>` khi khóa màn hình) và **Video mode** (đồng bộ timestamp khi chuyển đổi).
3. **Điều khiển màn hình khóa (Lock Screen):**
   - Dùng Media Session API hiển thị ảnh bìa, tên bài, nút play/pause, tua, chuyển bài trước/sau trong hàng đợi.
4. **Trình chiếu lên TV / Máy chiếu:**
   - **AirPlay:** Hỗ trợ AirPlay trực tiếp từ trình phát `<video>` trên Safari.
   - **Chế độ màn hình TV (`/tv`):** Ghép nối bằng mã hoặc QR qua WebSocket để iPhone làm điều khiển từ xa cho TV/máy chiếu có trình duyệt nhưng không có AirPlay.
   - *(Ghi chú: Nếu chạy backend tại mạng LAN ở nhà, có thể mở rộng Cast lên Chromecast / Android TV / DLNA).*

### Đang đề xuất bổ sung vào v1 (chờ chốt cuối)
5. **Quản lý Playlist:**
   - Tạo, đổi tên, xóa playlist; thêm/xóa bài trực tiếp từ kết quả tìm kiếm.
   - Phát toàn bộ playlist (tuần tự, trộn bài, lặp lại) và dùng chung hàng đợi khi trình chiếu lên `/tv`.
   - Hỗ trợ dán link playlist YouTube có sẵn để nhập nhanh.
   - Lưu trữ bằng `sqlite3` trên backend để đồng bộ đa thiết bị và tránh bị iOS Safari xóa cache cục bộ.

### Ngoài phạm vi v1 (Non-goals)
- Tải nhạc/video offline.
- Đăng nhập hoặc đồng bộ tài khoản YouTube.

## 3. Đề xuất kiến trúc & công nghệ (chưa chốt chính thức)
- **Backend:** Python (`FastAPI` + `yt-dlp` + `sqlite3`)
  - Proxy stream hỗ trợ HTTP Range để phát ổn định trên iOS Safari.
  - WebSocket cho đồng bộ điều khiển từ xa `/tv`.
  - Bảo vệ truy cập bằng mã PIN cá nhân khi mở ra internet (4G/5G).
- **Frontend:** PWA gọn nhẹ bằng HTML/CSS/JS thuần, tối ưu tốc độ tải qua 4G và hỗ trợ Add to Home Screen trên iPhone Safari.
- **Triển khai:** Một codebase dùng chung, có thể chạy ngay trên máy Windows kết hợp Cloudflare Tunnel (miễn phí, hỗ trợ Cast LAN khi ở nhà) hoặc deploy lên VPS/Cloud để chạy 24/7.

## 4. Bước tiếp theo
1. Chốt chính thức phần quản lý playlist và lựa chọn tech stack.
2. Hoàn thiện spec và duyệt thiết kế.
3. Lập plan triển khai chi tiết và bắt đầu code.
