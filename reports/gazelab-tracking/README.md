# GazeLab · Kiểm tra tốc độ bám mắt

**Bản mới cập nhật thường xuyên hơn.** Trong phép phát lại cục bộ với ONNX thật, tốc độ tăng từ 11,62 lên 18,92 mẫu hợp lệ mỗi giây. Sai số trung bình giảm 6,77 px. Độ rung tăng 0,90 px và số lượt trúng giảm 2 trên 100 lượt chấm. Chưa có bằng chứng rằng độ chính xác khi dùng webcam thật được cải thiện.

## Kết quả trong trình duyệt

Mỗi cột là trung bình của hai lượt cùng phiên bản, mỗi lượt 50 giây. Với P50 và P95, tính phân vị riêng ở từng lượt rồi lấy trung bình. Tỉ lệ trúng cộng số chấm qua cả hai lượt.

| Chỉ số | Trước | Sau | Thay đổi |
|---|---:|---:|---:|
| Mẫu hợp lệ mỗi giây | 11,62 | 18,92 | +62,8% |
| Từ ảnh mắt đến output P50 | 111,40 ms | 53,00 ms | −52,4% |
| Từ ảnh mắt đến output P95 | 192,64 ms | 83,00 ms | −56,9% |
| Từ ảnh mắt đến canvas P50 | 125,70 ms | 70,65 ms | −43,8% |
| Từ ảnh mắt đến canvas P95 | 213,56 ms | 103,76 ms | −51,4% |
| Phản hồi sau đổi điểm P50 | 155,25 ms | 93,35 ms | −39,9% |
| Độ rung RMS | 30,00 px | 30,90 px | +3,0% |
| Sai số trung bình toàn lượt | 180,47 px | 173,70 px | −3,8% |
| Sai số trong 500 ms cuối mỗi điểm | 166,94 px | 169,33 px | +1,4% |
| Số chấm trúng | 9/100 | 7/100 | −2 điểm phần trăm |

**Độ trễ phụ thuộc tải máy.** Cùng model và CPU, thời gian suy luận P50 tăng từ 30,32 lên 82,06 ms qua bốn lượt. Lượt cuối của bản cũ còn chờ thêm 109,07 ms ngoài suy luận ở P50. Lượt đầu của bản cũ có độ trễ thấp hơn cả hai lượt mới. Không thể quy toàn bộ mức giảm trung bình cho thay đổi mã nguồn. Cả hai lượt mới đều lấy được nhiều mẫu hơn cả hai lượt cũ nhưng chưa duy trì được 20 mẫu/s.

| Lượt | Mẫu/s | Suy luận P50 (ms) | Output P50 (ms) | Canvas P50 (ms) | Rung (px) | Sai số (px) | Trúng |
|---|---:|---:|---:|---:|---:|---:|---:|
| 1 · Cũ | 12,00 | 30,32 | 32,35 | 50,40 | 29,44 | 181,38 | 4/50 |
| 2 · Mới | 22,86 | 39,12 | 41,20 | 59,60 | 31,32 | 174,04 | 4/50 |
| 3 · Mới | 14,98 | 62,15 | 64,80 | 81,70 | 30,49 | 173,35 | 3/50 |
| 4 · Cũ | 11,24 | 82,06 | 190,45 | 201,00 | 30,55 | 179,56 | 5/50 |

Ở lượt 4, một điểm không có đủ hai mẫu trong nửa giây cuối để đo rung. Các lượt khác đều đo được 50/50 điểm. Bản mới bỏ qua 346 và 742 thông báo khung hình khi bận. Bản cũ lấy mẫu theo đồng hồ nên không đếm được số thông báo bị bỏ qua theo cách này.

## Hai bộ lọc nhận cùng đầu vào

| Đầu vào | Rung cũ | Rung mới | Sai số cũ | Sai số mới |
|---|---:|---:|---:|---:|
| Phát lại 1.500 mẫu ở 30 Hz | 38,03 px | 33,26 px | 175,56 px | 173,66 px |
| 150 cặp ảnh gốc, không lặp | 40,59 px | 33,47 px | 167,49 px | 165,91 px |

Khi kiểm soát đầu vào, độ rung giảm lần lượt 12,6% và 17,5%. Trong trình duyệt, số lượng và thời điểm của các mẫu khác nhau giữa hai bản. Chỉ số rung đo trên các tập mẫu khác nhau có thể đi ngược kết quả khi kiểm tra riêng bộ lọc.

## Bộ lọc phản hồi nhanh đến đâu?

Bài thử bước nhảy dùng tọa độ lý tưởng chuyển ngay sang vị trí mới rồi giữ yên. Bảng đo số mili giây từ **mẫu đầu tiên tại vị trí mới** đến khi đầu ra đi được ít nhất 95% quãng đường. Không tính thời gian chờ camera, suy luận, mạng hay hiển thị. Giá trị 0 nghĩa là đạt ngưỡng ngay trong mẫu đầu tiên.

| Tần số đầu vào | EMA cũ, mọi bước | Mới, bước 5% | Mới, bước 10% | Mới, bước 20% | Mới, bước 35% |
|---|---:|---:|---:|---:|---:|
| 12 Hz | 250 | 333 | 167 | 167 | 0 |
| 20 Hz | 150 | 100 | 100 | 100 | 0 |
| 30 Hz | 100 | 67 | 67 | 67 | 0 |

Khoảng dịch chuyển tính theo đường chéo màn hình. Ở 12 Hz, bước nhỏ 5% vẫn chậm hơn EMA cũ khoảng 83 ms. Khi nhìn cố định, bộ lọc làm giảm ảnh hưởng của một mẫu bất thường. Khi di chuyển, nó dùng khoảng cách và mức nhất quán của tối đa ba mẫu để tăng trọng số cho vị trí mới. Một dự đoán sai đủ xa vẫn có thể làm con trỏ nhảy. Vệt màu chỉ tồn tại 250 ms nên khi nhiều mẫu bị mất, lớp màu có thể tắt giữa hai mẫu.

## Phạm vi

So sánh bộ lấy mẫu và bộ lọc trong GazeLab web trên cùng máy, cùng ResNet18 hai mắt p06 và cùng phép hiệu chỉnh ridge. Không huấn luyện lại, lượng tử hóa hoặc thay đổi trọng số. Tệp [results.json](results.json) lưu phiên bản phần mềm, mã SHA-256 của model, dữ liệu và các số đo từng lượt.

## Cách đo

1. Dùng phiên SAGE Desktop `user01/session_20261203_142813.npz` có 165 cặp ảnh mắt của một người, màn hình 1280 × 720. Dùng 15 cặp đầu cho 5 điểm hiệu chỉnh và 150 cặp tiếp theo cho 50 lượt nhìn, mỗi lượt 3 cặp ảnh. Không đưa ảnh kiểm tra vào phép fit. Bộ lọc đã được điều chỉnh sau khi xem số liệu của phiên này, nên đây là đánh giá phát triển.
2. Dùng góc hai khóe mắt để căn chỉnh ảnh 80 × 80 theo giả định camera 16:9, chuyển sang ảnh xám 60 × 36, cân bằng histogram. Bộ dữ liệu thiếu vị trí mống mắt nên cả hai phiên bản đều đặt hai đặc trưng này bằng 0. Dữ liệu đã cắt không cho phép đo thời gian phát hiện khuôn mặt hoặc mất nhận diện trong điều kiện thật.
3. Mỗi lượt nhìn được mô phỏng dài 1 giây. Phát mỗi ảnh của bộ ba 10 lần theo hoán vị cố định với seed 20261215. Một chuỗi gồm 1.500 mẫu tại 30 Hz, chỉ có 150 cặp ảnh gốc. Tần số và chuyển động giữa các điểm là giả lập. Không suy ra thời gian phản ứng của người từ benchmark này.
4. Đo trong Chromium với tín hiệu camera giả lập để kích hoạt callback khung hình. Ảnh đầu vào mô hình lấy từ chuỗi trên theo thời gian thực. Dùng WebSocket trên localhost, chạy ONNX CPU thật, bật heatmap và làm nóng trước khi đo. Bản cũ mô phỏng đúng vòng chờ 80 ms, tối đa 3 yêu cầu, EMA 0,55 và vệt 1.200 ms. Bản mới chạy trực tiếp mã ứng dụng, bộ lọc thích nghi và vệt 250 ms. Thứ tự chạy là cũ, mới, mới, cũ, mỗi lượt 50 giây. Mỗi bản lấy được tập con khác nhau vì lịch lấy mẫu khác nhau.
5. Để tách riêng ảnh hưởng của bộ lọc, hai bản còn nhận cùng chuỗi 1.500 đầu vào, không bỏ mẫu. Phép kiểm tra bổ sung dùng 150 ảnh đúng thứ tự, không lặp, đặt lại bộ lọc ở mỗi nhóm ba ảnh. Giả định khoảng cách 120 ms theo mức tối thiểu trong notebook thu thập vì tệp gốc không lưu timestamp.

## Định nghĩa

- **FPS** là số mẫu trả về hợp lệ chia cho thời gian lấy mẫu. Tính cả mẫu thu trước khi hết giờ và trả về sau đó.
- **Output** đo từ lúc chọn ảnh đã cắt đến khi nhận phản hồi và xử lý tọa độ. **Paint** đo đến khi mẫu được ghi lên canvas lần đầu. Loại các mẫu không được vẽ khỏi thống kê paint. Các mốc này chưa gồm phần cứng webcam, MediaPipe, đường truyền Internet hoặc độ trễ vật lý của màn hình.
- **Phản hồi sau đổi điểm** đo từ thời điểm chuyển sang nhóm ảnh mới tới lần vẽ đầu tiên có mẫu của nhóm đó, bất kể tọa độ đã tới đích hay chưa. Có tối đa 49 lần đổi nhóm mỗi lượt.
- **Độ rung RMS** lấy căn bậc hai của trung bình phương khoảng cách đến tâm cụm mẫu trong 500 ms cuối mỗi điểm, mỗi cụm có ít nhất hai mẫu và cùng trọng số. **Sai số** là trung bình khoảng cách Euclid từ từng mẫu đến nhãn. Cả hai dùng pixel, càng thấp càng tốt.
- **Tỉ lệ trúng** áp dụng nguyên quy tắc GazeLab, bán kính 5% đường chéo trong ít nhất 150 ms và khoảng trống tối đa 300 ms. Nhãn là tọa độ chấm, không phải vị trí mắt đo bằng thiết bị tham chiếu.

## Lần thử trước khi tinh chỉnh

Ở [lần đo đầu tiên](initial.json), bản thử đạt trung bình 21,71 mẫu/s so với 12,00 của bản cũ. Độ rung trong trình duyệt tăng từ 30,45 lên 33,98 px. Khi hạ xuống còn ba ảnh gốc mỗi điểm, độ rung tăng từ 40,59 lên 49,35 px. Kết quả này dẫn đến việc giới hạn trọng số của mẫu mới khi tốc độ lấy mẫu thấp và kiểm tra thêm độ nhất quán của các bước dịch chuyển nhỏ. Bảng kết quả chính chỉ dùng bốn lượt chạy lại sau thay đổi.

## Kiểm thử giao diện

Script `check.py` dùng nguồn video tổng hợp của Chromium và giả lập các mốc khuôn mặt khi chạy phiên. Ở bản cuối, phiên ảnh tĩnh 10 giây có 82 mẫu hợp lệ, 84 lần lấy mẫu không hợp lệ và 27 thông báo bị bỏ qua khi bận. Phiên chấm đỏ 10 giây có 89 mẫu hợp lệ, 81 lần lấy mẫu không hợp lệ và 29 thông báo bị bỏ qua khi bận. Đây là kiểm thử chức năng với ảnh tổng hợp, không dùng để kết luận tốc độ nhận diện mắt người. Khi phân tích webcam thật, cần kiểm tra thêm `diagnostics.losses` và `diagnostics.skippedBusy` trong JSON để phân biệt mất tín hiệu với chờ xử lý.

## Chạy lại

Từ thư mục gốc, dùng môi trường dự án có OpenCV, Playwright Chromium, phụ thuộc của API và model `src/api/p06.onnx`. Benchmark dùng máy chủ cục bộ tạm thời, không mở webcam thật và không gửi ảnh ra ngoài máy.

```powershell
python tests/benchmark_gazelab.py
node --test src/frontend/*.test.js
python -m pytest src/api -q
npm.cmd --prefix src/frontend run build
python src/frontend/check.py
python src/frontend/check.py --dots
```

Để chạy nhanh riêng kiểm tra bộ lọc, dùng `python tests/benchmark_gazelab.py --runs 0 --output .cache/offline.json`. Để giữ kết quả chuẩn, chỉ định tệp khác qua `--output` khi thử cấu hình mới.
