# Ghi một lần, kiểm thử nhiều lần

## Tab Benchmark trên staging

Build bằng `npm --prefix src/frontend run build:static -- --staging` trong thư mục đầu ra sạch. Không đưa các tệp staging còn sót lại vào bản production. CI production dùng checkout mới và không bật cờ này.

- Từ thư mục gốc chạy `.venv/Scripts/python.exe tests/recording/export.py` để tạo gói `.cache/gaze-replay/<ma-luot>.gaze` từ lượt đã ghim. Gói chứa khuôn mặt, thời gian, quỹ đạo chấm và hiệu chỉnh. Chỉ mở bằng trình duyệt trên máy tin cậy.
- Nhập gói một lần trong tab Benchmark. Trình duyệt kiểm tra mã băm video rồi lưu vào IndexedDB riêng của tên miền staging. Không gửi video lên máy chủ. Dùng cùng trình duyệt và hồ sơ cho các lần sau.
- **Test bằng video gốc** chạy lại toàn bộ video và so sánh bản lọc theo độ nhiễu với đối chứng. Có thể xóa từng video hoặc ghi lượt mới.
- **Test thủ công** cho phép tự hiệu chỉnh hoặc chọn hiệu chỉnh của bản ghi đã nhập. Giữ nguyên camera, màn hình, mức zoom và tư thế nếu dùng lại hiệu chỉnh. Vì kết quả chạy tay chỉ hiển thị trên trang, hãy lưu lại số liệu trước khi rời trang.
- Bật **Tự động ghi video benchmark** trước khi chạy Test thủ công để lưu webcam không âm thanh, hiệu chỉnh và thời gian chấm của từng lượt. Trang bỏ qua phần hiệu chỉnh và thời gian nghỉ. Esc hủy lượt đang ghi. Sau khi lưu, mở liên kết dưới kết quả hoặc chọn lượt theo ngày giờ trong **Test bằng video gốc**. Bản ghi chỉ có trong trình duyệt hiện tại, có thể mất nếu xóa dữ liệu trang. Việc ghi hình có thể làm giảm tốc độ lấy mẫu trên máy yếu.

Chạy từ thư mục gốc trên máy có Python 3.11+, Playwright Chromium, Node và các gói của `src/frontend`. Server dùng model, WASM và worker trong `src/frontend/dist-static`. Nếu chưa có build hoặc vừa thay worker/model, chạy `npm --prefix src/frontend run build:static` trước. Mã nhận diện, tracking và bộ lọc được đọc lại ở mỗi lượt chạy đầy đủ.

```powershell
.venv/Scripts/python.exe tests/recording/server.py
```

Mở http://127.0.0.1:5192 bằng Chrome. Bật webcam, nhìn lần lượt 9 điểm. Hiệu chỉnh tự lưu. Bấm **Ghi 45 giây** khi sẵn sàng. Giữ nguyên tư thế, nhìn tâm 3 giây rồi bám chấm 42 giây. Esc hủy lượt đang ghi. Đợi thông báo đã lưu trước khi đóng tab. Server tự chạy phép đo đầu tiên. Trang đo trực tiếp ở cổng 5191 hoạt động độc lập.

## Chạy lại

```powershell
.venv/Scripts/python.exe tests/recording/run.py
.venv/Scripts/python.exe tests/recording/run.py --fast
.venv/Scripts/python.exe tests/recording/run.py --head-pose
.venv/Scripts/python.exe tests/recording/run.py --id <ma-luot>
.venv/Scripts/python.exe tests/recording/check.py
node tests/recording/synthetic.mjs 818273
```

- Dùng `--id <ma-luot> --pin` để ghim bản ghi trên máy. Các lần chạy sau dùng lượt đã ghim trong `.cache/gaze-replay/pinned.txt`. Nếu chưa ghim, dùng lượt mới nhất. Chỉ dùng `--id` để đổi lượt tạm thời. Chạy đầy đủ để kiểm tra từ ảnh qua MediaPipe, ONNX WASM, iris tracker, căn tâm, bộ lọc và vùng sáng. Không mở webcam. Chỉ ghép vị trí chấm khi tính điểm.
- `--fast` dùng tọa độ thô của lần đo đầu tiên. Dùng khi chỉ thay căn tâm, bộ lọc hoặc hiển thị vùng nhìn. Chạy đầy đủ khi thay nhận diện, model hoặc iris tracker.
- `--head-pose` thử bù góc quay và cúi/ngẩng dựa trên các mốc khuôn mặt từ video. Cần có baseline. Thử nghiệm dùng tư thế trung vị khi nhìn tâm, không hiệu chỉnh lại theo chấm di chuyển. `withoutPose` dùng cùng mẫu mắt và cùng bộ lọc. `poseDelta` là kết quả bật bù trừ kết quả tắt bù. Đây là thử nghiệm offline, chưa bật trong ứng dụng.
- `check.py` kiểm tra luồng lưu, tải lại và so sánh hai lần phát lại với chế độ nhanh bằng camera và mốc mắt giả trong thư mục tạm. Không dùng kết quả giả để đánh giá độ chính xác.
- `synthetic.mjs` kiểm tra bộ lọc hiển thị bằng 576 chuỗi độc lập với webcam. Đổi số nguyên cuối lệnh để tạo quỹ đạo khác. Mỗi phiên bản cần dùng cùng seed khi so sánh. Sai số tính theo phần trăm đường chéo từ trọng tâm mật độ trước khi tô màu. Không so trực tiếp đơn vị này với sai số pixel của video. Mô phỏng không kiểm tra nhận diện mắt hoặc calibration.
- `summary` cho biết sai số trung bình vùng sáng và trung vị độ lệch ngang sau 4 giây giữ tâm đầu tiên. Giá trị âm là lệch trái. `delta` bằng lần chạy hiện tại trừ lần đầu. Trang 5192 hiển thị kết quả lần đầu. Mỗi lần chạy lại lưu báo cáo riêng.
- `jitterPx` đo độ phân tán gộp hai đoạn giữ tâm, bao gồm cả độ trôi giữa đầu và cuối lượt. `stepPx` đo mức dịch chuyển RMS giữa các mẫu liên tiếp trong hai đoạn này. Kiểm tra cả hai cùng sai số từng pha để phát hiện trường hợp giảm trễ nhưng tăng rung.
- `farMedianMs` là trung vị thời gian vùng sáng đi qua đường giữa màn hình khi chấm nhảy xa. Kiểm tra cả số lần vượt qua `farCrossings`. Độ trễ từng hướng chỉ xuất hiện khi tín hiệu đủ khớp chuyển động. `lossPct` tính trên các khung hình đã ghi trong 42 giây. Khung bị bỏ lúc ghi được báo riêng.
- Độ trễ dùng thời gian đã ghi và mô phỏng vẽ ngay ở từng mẫu. Dự đoán ONNX có hiệu lực từ khung kế tiếp. Không dùng thời gian xử lý offline để suy ra FPS hoặc độ trễ thật của máy. Video nén JPEG và một lượt nhìn chỉ phù hợp để so sánh trên cùng dữ liệu. Dùng trang trực tiếp để kiểm chứng trải nghiệm.

## So sánh các tổ hợp

```powershell
.venv/Scripts/python.exe tests/recording/compare.py
.venv/Scripts/python.exe tests/recording/compare.py --cached
node --test tests/recording/strategies.test.mjs
.venv/Scripts/python.exe tests/motion/server.py --preview
```

Lệnh đầu đọc video đã ghim một lần, lưu tín hiệu vào `signals.json` cạnh video rồi đánh giá các tổ hợp. Dùng `--cached` khi chỉ thay bộ lọc hiển thị. Nếu đổi model, nhận diện hoặc cách trích xuất tư thế, chạy lại từ video. Các phương pháp chỉ nhận tín hiệu quan sát, thông số hiệu chỉnh và kích thước màn hình. Quỹ đạo chấm chỉ được thêm khi tính điểm.

Mỗi lượt tạo `comparisons/<ma-lan-chay>/report.json`. So sánh với `control` trên chính các mẫu của lượt đó. Kết quả trùng nhau có thể xuất hiện khi bước căn tâm không đủ tin cậy nên tự tắt. Mỗi bước gần hoặc xa phải đổi phía qua đường giữa và giữ phía mới ít nhất hai mẫu. Mỗi lần bỏ lỡ được tính 1.000 ms trong trung bình `ResponseMs`. `farMedianMs` vẫn dùng định nghĩa cũ để đối chiếu với báo cáo trước.

`passes` yêu cầu giảm sai số tổng, không tăng độ phân tán khi giữ tâm, bước rung, mất mẫu, độ trễ theo hướng đo được, thời gian đáp ứng và sai số từng nhóm gần/xa. Cần bắt được ít nhất một bước mỗi nhóm và không giảm số bước bắt được. Xem thêm `nearHits` và `farHits` vì qua ngưỡng vẫn có thể bỏ lỡ bước. Không dùng một lượt đã xem nhiều lần để kết luận khả năng tổng quát.

Mở http://127.0.0.1:5194 để thử bù ngang. “Phản hồi nhanh” dùng `fixed-x-responsive-trail`. “Lọc theo độ nhiễu” dùng `fixed-x-fixation-trail`. Chạy `node tests/recording/synthetic.mjs 173911 responsive` hoặc thay `responsive` bằng `control`, `fixation` để thử riêng bộ lọc trên tín hiệu mô phỏng với tư thế cố định.

## Dữ liệu riêng tư

`.cache/gaze-replay/calibration.json` giữ hiệu chỉnh gần nhất. Mỗi thư mục `recordings/<ma-luot>` bên dưới `.cache/gaze-replay` giữ video khuôn mặt MJPEG không âm thanh, manifest gồm thời gian, vị trí chấm và bản sao hiệu chỉnh, cùng `baseline.json`, `baseline.log` và `runs/<ma-lan-chay>/report.json`. Thời gian chuẩn của từng ảnh nằm trong manifest. Video không mã hóa trên đĩa. Không đưa dữ liệu này lên Git hoặc CI. Xóa thư mục của lượt khi không cần lưu nữa. Xóa cả file hiệu chỉnh nếu muốn xóa cấu hình đã lưu.
