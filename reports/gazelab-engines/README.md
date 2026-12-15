# GazeLab · WebGPU, WASM và backend ở 0,2–0,4 giây/chấm

**WebGPU là lựa chọn tốt nhất trên máy thử nghiệm** nếu muốn phản hồi nhanh. Ở 0,2 giây/chấm, WebGPU cho 5,64 mẫu/chấm, backend cục bộ 3,46 và WASM 0,64. Tuy nhiên, không chế độ nào đạt một lần trúng ở tốc độ này. Chuyển nơi suy luận giúp lấy mẫu dày hơn nhưng chưa giải quyết được sai số vị trí.

## Kết quả sau hiệu chỉnh và lọc

Mỗi dòng gồm 50 lượt nhìn. Độ trễ tính bằng ms, độ rung và sai số tính bằng px trên màn hình 1280 × 720. P50 và P95 lấy trên các mẫu gộp của cả ba khối cùng tốc độ và chế độ.

| Giây/chấm | Chế độ | FPS | Output P50 / P95 | Canvas P50 / P95 | Rung RMS | Sai số TB | Trúng |
|---|---|---:|---:|---:|---:|---:|---:|
| 0,4 | Backend | 18,65 | 37,46 / 97,11 | 51,33 / 121,04 | 27,91 | 172,82 | 1/50 |
| 0,4 | WebGPU | **28,80** | 30,44 / 40,44 | 45,23 / 66,61 | 22,45 | 177,92 | 1/50 |
| 0,4 | WASM | 3,15 | 285,47 / 623,03 | 285,75 / 635,89 | — | 185,67 | 0/50 |
| 0,3 | Backend | 19,33 | 44,48 / 85,98 | 61,42 / 109,22 | 33,77 | 175,03 | 1/50 |
| 0,3 | WebGPU | **29,20** | 29,94 / 40,16 | 50,29 / 65,12 | 22,73 | 181,91 | 0/50 |
| 0,3 | WASM | 3,27 | 317,69 / 435,86 | 301,28 / 443,71 | — | 179,93 | 0/50 |
| 0,2 | Backend | 17,30 | 34,74 / 141,02 | 56,96 / 171,80 | 19,35 | 183,79 | 0/50 |
| 0,2 | WebGPU | **28,20** | 34,20 / 43,13 | 51,20 / 70,32 | 15,38 | 185,97 | 0/50 |
| 0,2 | WASM | 3,20 | 321,84 / 507,53 | 324,56 / 422,51 | — | 170,98 | 0/50 |

**Cách đọc.** FPS đếm các ảnh được lấy trong cửa sổ đo và có kết quả, kể cả khi trả về sau thời điểm kết thúc. Output tính từ lúc chọn ảnh cắt sẵn đến lúc xử lý xong kết quả. Canvas tính đến lần đầu vẽ mẫu, chỉ tính các mẫu thực sự được vẽ. Vì vậy P50 hoặc P95 canvas có thể thấp hơn output khi bộ mẫu khác nhau. Chưa tính webcam, MediaPipe, phơi sáng hay phần cứng màn hình. Backend dùng WebSocket localhost, chưa có chi phí Internet.

Sai số là trung bình khoảng cách Euclid đến nhãn theo từng mẫu. Độ rung lấy căn bậc hai của trung bình tổng phương sai hai trục trong nửa cuối mỗi chấm. Mỗi chấm đủ hai mẫu có trọng số ngang nhau. Phép đo ngắn có thể bao gồm phần chuyển động còn lại sau đổi chấm. WebGPU đo được 50/50 cụm ở cả ba tốc độ. Backend đo được 49, 47 và 25 cụm theo thứ tự 0,4, 0,3 và 0,2 giây. WASM không có cụm nào đủ hai mẫu trong nửa cuối, nên không thể ước lượng độ rung theo cách này. WASM bỏ trống hoàn toàn 3, 5 và 18 chấm. Không nên kết luận WASM chính xác hơn từ sai số 170,98 px ở 0,2 giây.

## Có đủ thời gian ghi nhận một lần trúng không?

Giữ nguyên tiêu chí bán kính 5% đường chéo (73,43 px), duy trì 150 ms, tối đa 300 ms giữa hai mẫu. Để tách giới hạn do nhịp lấy mẫu, gán mọi tọa độ đầu ra vào đúng tâm chấm ngay lập tức, giữ nguyên mốc thu mẫu rồi chạy lại hàm chấm điểm. Bảng dưới là số chấm **tối đa có thể trúng** trong 50 lượt với lịch đã đo, không phải độ chính xác thực tế.

| Giây/chấm | Backend | WebGPU | WASM |
|---|---:|---:|---:|
| 0,4 | 50 | 50 | 13 |
| 0,3 | 48 | 50 | 4 |
| 0,2 | 23 | 45 | 0 |

Ở 0,2 giây, mẫu đầu trong vùng phải xuất hiện trước mốc 50 ms và phải có mẫu sau cách ít nhất 150 ms trước khi chấm biến mất. Ngay cả khi lịch lấy mẫu cho phép, độ lệch vị trí và quá trình chuyển điểm vẫn có thể làm mất lần trúng. Hệ thống không tự nới tiêu chí theo tốc độ.

## Đối chiếu trên cùng 150 cặp ảnh gốc

Mỗi ảnh chạy một lần ở cả ba chế độ. Dùng chung phép chiếu, không lọc thời gian. Độ rung dưới đây tính quanh tâm từng bộ ba ảnh cùng nhãn. Phép đo này cho phép so sánh khi số lượng mẫu hoàn toàn giống nhau.

| Chế độ | Sai số TB (px) | Rung RMS (px) | Chênh tọa độ lớn nhất so với backend (px) |
|---|---:|---:|---:|
| Backend | 176,33991 | 64,89339 | 0 |
| WebGPU | 176,33991 | 64,89339 | 0,000485 |
| WASM | 176,33990 | 64,89338 | 0,000249 |

Chênh lệch từng thành phần vector tối đa 3,43 × 10⁻⁷ với WebGPU và 1,20 × 10⁻⁷ với WASM. Sai khác sau lọc lớn hơn vì các chế độ lấy ảnh ở các mốc khác nhau và hệ số lọc phụ thuộc thời gian.

## Phương pháp và giới hạn

- Chromium 160.0.8195.19 trên Windows, WebGPU phần cứng Intel gen-12lp, ONNX Runtime Web 1.31.1, WASM 4 luồng trong Web Worker. Backend ONNX Runtime 1.32.0, CPU 2 luồng. Thời gian khởi tạo cục bộ gồm tải file và một lượt làm nóng là 1,78 giây cho WebGPU và 1,24 giây cho WASM. Không cộng khởi tạo vào số đo khi chạy.
- Dùng chung file p06.onnx 45.191.590 byte. SHA-256 `1658bfd7e46d546c85b7ccd7fbb9d5be3f8529f6bc51a3cd5faf0fbc2172992e`. Không đổi model, trọng số, kích thước đầu vào, bộ lọc hoặc quy tắc chấm điểm.
- Nguồn SAGE Desktop một người, 15 cặp đầu dùng cho hiệu chỉnh 5 điểm. 150 cặp tiếp theo thuộc 50 lượt nhìn, mỗi lượt chỉ có ba ảnh thật. Giữ nguyên thứ tự nhãn, phát lại các ảnh trong mỗi nhóm ở 30 Hz theo hoán vị cố định. Không có timestamp gốc, ảnh toàn mặt hoặc tọa độ mống mắt. Hai đặc trưng mống mắt được đặt bằng 0 ở cả ba chế độ. Khoảng nhảy của nhãn SAGE khác quy luật tạo chấm trong ứng dụng. Kết quả không đại diện cho phản ứng sinh lý hoặc độ chính xác khi người dùng nhìn chấm thật.
- Ba khối gồm 16, 17, 17 lượt nhìn. Xoay thứ tự chế độ và tốc độ giữa các khối. Mỗi cặp chế độ và tốc độ có tổng thời lượng 20, 15 hoặc 10 giây. Mỗi lượt dùng trình thu mẫu của ứng dụng, đồng hồ khung hình mô phỏng 30 Hz, suy luận thật, lớp màu trực tiếp và bộ lọc thích nghi. Lần thử dùng nguồn camera giả bị mất callback giữa chừng đã được loại bỏ hoàn toàn.
- Tải CPU và GPU thay đổi trong suốt quá trình. Đây là phép đo phát triển trên một máy. Trong hai kiểm thử giao diện riêng với video và mốc mắt giả lập, WebGPU hiệu chỉnh 9 điểm và WASM hiệu chỉnh 5 điểm đều lưu được phiên khi không có API. Thử chặn khởi tạo WebGPU cũng xác nhận tự động chuyển sang WASM.

## Chạy lại

Từ thư mục gốc, sử dụng môi trường có phụ thuộc API, OpenCV, Playwright và Chromium. Giữ sẵn bộ dữ liệu và file model. Benchmark khởi động tạm một API cục bộ và yêu cầu WebGPU phần cứng để tránh đo nhầm chế độ.

```powershell
npm.cmd --prefix src/frontend ci
npm.cmd --prefix src/frontend run build
python tests/benchmark_engines.py
npm.cmd --prefix src/frontend run build:static
python src/frontend/check_local.py
node --test src/frontend/*.test.js
python -m pytest src/api tests/test_client_calibration.py -q
```

[Kết quả JSON từng cấu hình và từng khối](results.json) · [Mã đo trình duyệt](../../tests/gazelab_engines.js) · [Mã tổng hợp](../../tests/benchmark_engines.py)
