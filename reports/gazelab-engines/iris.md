# GazeLab · Mống mắt + p06

GazeLab mặc định theo dõi mống mắt với p06. Bật **Hiện vùng nhìn trực tiếp** khi thử ảnh động. Model vẫn là p06 gốc. Ảnh mắt được xử lý tại máy. Chưa có phép đo độ chính xác đầu cuối của chế độ này bằng webcam thật.

![Mô phỏng màu khi nhìn cùng vị trí từ 0,2 đến 1,2 giây](fixation-preview.png)

## Kiểm tra nhịp cập nhật

Chromium, video giả lập 30 FPS, mốc mắt giả lập, p06 thật, phiên dài 2 giây. Đây là kiểm tra hoạt động ngắn. Thời gian phát hiện mốc mắt thật và thời gian màn hình hiển thị không có trong phép đo này.

| Cấu hình | Số mẫu thu được | Số kết quả p06 dùng trong lúc quan sát |
|---|---:|---:|
| WebGPU, 9 điểm | 46 | 46 |
| Mống mắt + p06 qua WebGPU, 9 điểm | 58 | 14 |
| WASM, 5 điểm | 8 | 8 |
| Mống mắt + p06 qua WASM, 5 điểm | 60 | 8 |

Các lượt dùng 0,2 giây/chấm, riêng lượt mống mắt với WebGPU dùng 0,8 giây/chấm để kiểm tra màu nóng. Khi p06 chạy nền, ứng dụng đo vị trí mống mắt ở các khung hình xen giữa. Mẫu nội suy để vẽ không được đưa vào kết quả. Không dùng tỉ lệ trúng của video giả lập để đánh giá độ chính xác.

## Kiểm tra riêng bộ lọc

Phát lại các dự đoán p06 từ 150 cặp ảnh mắt SAGE của một người, 50 mục tiêu, 30 Hz giả lập, 1280 × 720. Cùng chuỗi đầu vào cho cả hai bộ lọc. Độ rung RMS được tính quanh tâm các mẫu ở nửa cuối mỗi mục tiêu. Sai số trung bình đo khoảng cách đến nhãn trên tất cả các mẫu. Dữ liệu đã dùng để tinh chỉnh tham số và thiếu tọa độ mống mắt nên chỉ đánh giá được bộ lọc trên chuỗi này.

| Giây/chấm | Rung cũ → mới (px) | Sai số cũ → mới (px) |
|---|---:|---:|
| 0,4 | 29,72 → 24,89 | 180,08 → 181,75 |
| 0,3 | 32,95 → 31,32 | 180,98 → 184,54 |
| 0,2 | 15,66 → 12,02 | 185,28 → 197,80 |

Ở cả ba tốc độ, độ rung giảm nhưng sai số tăng. Việc chờ xác nhận những cú nhảy rất xa có thể làm chậm phản hồi. Bảng trên ghi nhận kết quả ở thời điểm thử nghiệm trước khi bỏ bộ chọn trên giao diện và chỉnh ngưỡng màu.

## Chạy lại từ thư mục dự án

```powershell
npm.cmd --prefix src/frontend run build:static
node --test src/frontend/*.test.js
python src/frontend/check_local.py
node tests/benchmark_iris.mjs --sage
```

Cần kích hoạt môi trường Python của dự án và có dữ liệu SAGE cục bộ. Các dòng đầu của bài đo Node dùng tín hiệu tổng hợp để kiểm tra nhiễu, sáu kết quả cuối dùng SAGE.
