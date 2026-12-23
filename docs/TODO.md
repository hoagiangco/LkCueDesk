# LK CueDeck — TODO

## Đã sửa (2026-12-22) — v1.0.1
1. Phím Duck (`D`) không ổn định: tắt auto-repeat cho các phím toggle; tự nhả focus `QLineEdit` khi click ra ngoài hoặc bấm `Esc`.
2. Multi-select bằng chuột (Explorer + Playlist): kéo từ dòng chưa chọn = quét chọn nhiều dòng; kéo từ dòng đã chọn = kéo thả (`src/ui/selectable_views.py`).
3. Khóa phím tắt chính khi mở hộp thoại phụ (`About`, `Track Settings`, `SFX Pad`, modal) để `Esc`/`D`/`Space` không tác động nhầm lên nhạc đang phát.
4. Sửa lỗi Undo/Redo khi đang phát làm tách tham chiếu `CueTrack` giữa Playlist, `AudioEngine` và `WaveformBar`.
5. Chặn lỗi `RuntimeError: Signal source has been deleted` khi tắt app sớm trong lúc FFmpeg/`libmpv` nền còn chạy.
6. Chế độ chạy từ mã nguồn ưu tiên đọc `assets/about.json`; bản đóng gói (`sys.frozen`) chỉ đọc module nhúng mã hóa `_about_embed.py`.
7. Đồng bộ multi-select cho `Duplicate` và `Clear Cue` (1 bước Undo, nhãn menu hiển thị số lượng).
8. Xóa bài đang phát sẽ dừng phát sạch sẽ và gỡ icon `▶` khỏi tiêu đề tab.
9. Khóa `seek_absolute` (`Left`/`Right`) trong phạm vi `[cue_in, cue_out - 0.05]`.
10. Cập nhật `_duck_target_gain` khi đổi mức Duck lúc fade đang chạy.

## Trạng thái
- Đã kiểm tra tự động toàn bộ lỗi và chuẩn bị đóng gói `LKCueDeck_Setup_1.0.1.exe`.
