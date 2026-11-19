# TASK: Add GazeRecorder-Style Head-Aware Calibration Mode

## 1. Mục tiêu

Bổ sung một chế độ calibration mới vào hệ thống Gaze Estimation hiện tại, lấy cảm hứng từ quy trình Eye Calibration + Head Pose Calibration của GazeRecorder.

**Tên option mới:** `Advanced Calibration (Eye + Head Pose)`

Chế độ này phải hoạt động song song với các phương pháp calibration hiện có. Không xóa, ghi đè hoặc thay đổi hành vi của các chế độ cũ.

## 2. Phân tích hệ thống hiện tại

Kiến trúc model:

```text
Left Eye ──┐
           ├── ResNet-18 Shared Encoder
Right Eye ─┘              │
                          ▼
                         MLP
                          │
                    Gaze Vector 3D
```

Trước khi triển khai:

- Kiểm tra toàn bộ pipeline calibration hiện có.
- Xác định hệ tọa độ của gaze vector 3D: head-relative hay camera-relative.
- Kiểm tra cách chuyển đổi gaze vector thành tọa độ màn hình.
- Kiểm tra phần center bias, smoothing và các phép biến đổi tại lớp visualization.
- Tận dụng các module Face Landmark, Head Pose, Screen Projection hiện có nếu phù hợp.
- Không sửa kiến trúc hoặc trọng số model chính.

Không giả định head pose hoặc gaze vector đang sử dụng một hệ tọa độ cụ thể khi chưa kiểm tra code.

## 3. Thêm calibration option mới

Trong giao diện chọn phương pháp calibration, bổ sung:

**Advanced Calibration (Eye + Head Pose)**

Mô tả trên UI:

"Hiệu chuẩn nâng cao bằng chuyển động mắt và tư thế đầu, giúp cải thiện độ ổn định của dự đoán gaze khi người dùng di chuyển đầu."

Khi chọn option này, chạy quy trình gồm 5 giai đoạn:

### Phase 1 — Head Alignment

Hiển thị camera preview và một khung hướng dẫn vị trí đầu.

Yêu cầu:

- Phát hiện khuôn mặt và hai mắt.
- Hiển thị khung đầu hoặc face mesh đơn giản.
- Theo dõi head position và yaw, pitch, roll.
- Hướng dẫn người dùng căn giữa khuôn mặt.
- Kiểm tra khoảng cách và góc quay đầu nằm trong ngưỡng phù hợp.
- Hiển thị trạng thái hợp lệ hoặc cần điều chỉnh.
- Chỉ bắt đầu thu dữ liệu khi tracking ổn định.

Không yêu cầu người dùng phải giữ đầu bất động tuyệt đối.

### Phase 2 — Eye Calibration

Hiển thị 13 điểm calibration phân bố trên màn hình, bao gồm tâm, các góc và các vùng trung gian.

Yêu cầu:

- Người dùng giữ đầu tương đối ổn định.
- Di chuyển mắt để nhìn vào từng điểm.
- Mỗi điểm có animation chuyển vị trí và trạng thái thu mẫu.
- Thu nhiều mẫu gaze vector 3D cho từng target.
- Lưu head pose, confidence, timestamp và tọa độ target.
- Bỏ các mẫu không hợp lệ do chớp mắt, mất tracking hoặc chuyển động quá mạnh.
- Không sử dụng một dự đoán đơn lẻ làm đại diện cho cả target.

### Phase 3 — Head Pose Calibration

Đây là phần quan trọng nhất của option mới.

Hiển thị một hoặc nhiều target cố định trên màn hình và hướng dẫn người dùng **giữ mắt nhìn target trong khi di chuyển đầu**.

Các chuyển động cần hỗ trợ:

1. Quay đầu sang trái (yaw).
2. Quay đầu sang phải (yaw).
3. Ngẩng đầu lên (pitch).
4. Cúi đầu xuống (pitch).
5. Nghiêng đầu sang trái (roll).
6. Nghiêng đầu sang phải (roll).
7. Dịch chuyển đầu nhẹ sang trái, phải, lên, xuống nếu hệ thống đo được vị trí 3D đáng tin cậy.

Thiết kế UI:

- Camera preview có khung đầu.
- Hiển thị hướng dẫn chuyển động bằng mũi tên.
- Có chỉ báo trạng thái head pose hiện tại.
- Khi đầu đạt tư thế yêu cầu và ổn định, tự động thu mẫu.
- Hiển thị tiến độ của từng hướng.
- Không yêu cầu góc quay quá lớn gây mất tracking.

Để tránh dữ liệu calibration chỉ đại diện cho một vùng màn hình, sử dụng ít nhất 3 target nằm tại các vị trí khác nhau.

Ghi lại cho mỗi mẫu:

```javascript
{
  gazeVector: [gx, gy, gz],
  headPosition: [hx, hy, hz],
  headRotation: [yaw, pitch, roll],
  target: [screenX, screenY],
  timestamp: 0,
  confidence: 1.0,
  phase: "head_calibration"
}
```

Nếu không có headPosition đáng tin cậy, chỉ sử dụng các thành phần đo được và thông báo rõ trong UI/debug logs.

### Phase 4 — Personalized Calibration Fitting

Không train lại ResNet-18 hoặc MLP chính.

Xây dựng một calibration correction layer độc lập.

Pipeline mong muốn:

```text
Gaze Vector 3D
      │
      ├──── Head Pose
      │
      ▼
3D Screen Projection
      │
      ▼
Personalized Correction Layer
      │
      ▼
Corrected Screen Coordinates
```

Yêu cầu:

- Nếu gaze vector là head-relative, chuyển nó về camera/world coordinates đúng cách.
- Nếu gaze vector đã camera-relative, không áp dụng head rotation thêm lần nữa.
- Dùng screen geometry và vị trí mắt khi có đủ thông tin đáng tin cậy.
- Nếu chưa có hình học màn hình đầy đủ, sử dụng phương pháp mapping phù hợp với output hiện tại và ghi rõ hạn chế.
- Thử Ridge Regression làm phương pháp correction ban đầu.
- Cho phép bổ sung RBF hoặc phương pháp phi tuyến về sau.
- Chuẩn hóa đặc trưng đầu vào trước khi fit.
- Sử dụng regularization để giảm overfitting.
- Có phương án fallback sang calibration cũ nếu fit thất bại.
- Lưu correction parameters riêng cho profile mới.

Một biểu diễn có thể thử nghiệm:

```text
features = [
  projectedGazeX,
  projectedGazeY,
  yaw,
  pitch,
  roll,
  headX,
  headY,
  headZ
]

correctedXY = calibrationModel(features)
```

Không bắt buộc sử dụng tất cả đặc trưng. Chỉ đưa vào những dữ liệu có độ tin cậy phù hợp.

### Phase 5 — Validation

Sau khi fit, hiển thị các điểm validation chưa dùng trong quá trình training calibration.

Yêu cầu:

- So sánh raw gaze và corrected gaze.
- Tính sai số theo pixel hoặc đơn vị màn hình đã biết.
- Hiển thị sai số trung bình, median và P90.
- Đánh giá sai số khi đầu ở tư thế trung tính và khi đầu lệch.
- Cho phép người dùng retry calibration nếu kết quả không đạt yêu cầu.
- Không tự tuyên bố calibration thành công chỉ vì quá trình fitting hoàn tất.

## 4. Runtime Integration

Sau calibration, hệ thống sử dụng pipeline:

```text
Webcam
  │
  ▼
ResNet-18 + MLP
  │
  ▼
Gaze Vector 3D
  │
  ├──────── Head Pose Estimation
  │
  ▼
Screen Projection
  │
  ▼
Selected Calibration Mode
  │
  ├── Existing Calibration
  │
  └── Advanced Eye + Head Pose Calibration
  │
  ▼
Final Screen Coordinates
  │
  ▼
Gaze Visualization Overlay
```

Chỉ áp dụng correction layer khi người dùng chọn Advanced Calibration và profile tương ứng hợp lệ.

Khi chuyển về calibration cũ, phải giữ nguyên kết quả và hành vi như trước.

## 5. Yêu cầu về visualization

Phần visualization phải độc lập với calibration.

- Không tự động kéo gaze về tâm màn hình.
- Không thêm center bias cố định.
- Không dùng smoothing quá mạnh gây độ trễ.
- Giữ hiệu ứng Pastel Gaze Halo hiện tại.
- Khi mất tracking, overlay fade out.
- Có khả năng bật chế độ debug hiển thị raw gaze, corrected gaze và target.

## 6. Lưu trữ dữ liệu

Tạo calibration profile riêng:

```javascript
{
  type: "advanced_eye_head_pose",
  version: 1,
  modelVersion: "...",
  screenConfig: {},
  coordinateSystem: "...",
  preprocessingConfig: {},
  calibrationParameters: {},
  calibrationMetrics: {},
  createdAt: "..."
}
```

Yêu cầu:

- Không ghi đè profile của các calibration mode khác.
- Kiểm tra độ tương thích của profile khi tải lại.
- Recalibrate khi screen geometry hoặc model thay đổi làm profile không còn hợp lệ.
- Không lưu ảnh khuôn mặt nếu không cần thiết.

## 7. Yêu cầu kỹ thuật

- Ưu tiên tái sử dụng framework và thư viện đã có.
- Không tự ý thay đổi model inference.
- Không train lại ResNet-18 hoặc MLP.
- Tách calibration UI, sample collector, correction model và runtime adapter.
- Xử lý đầy đủ trường hợp mất tracking, outlier và thiếu dữ liệu head pose.
- Không chặn UI trong quá trình fitting.
- Có khả năng bật/tắt mode mới bằng cấu hình.
- Viết test cho coordinate transforms, calibration fitting, profile loading và fallback.

## 8. Acceptance Criteria

Chỉ coi task hoàn thành khi:

- Option mới xuất hiện trong giao diện chọn calibration.
- Tất cả calibration mode cũ vẫn hoạt động.
- Có Head Alignment UI.
- Có Eye Calibration 13 điểm.
- Có Head Pose Calibration theo các hướng.
- Có Personalized Correction Layer.
- Có bước Validation độc lập.
- Có profile lưu riêng.
- Gaze Overlay sử dụng corrected coordinates khi chọn mode mới.
- Không có center bias nhân tạo ở lớp visualization.
- Mô hình ResNet-18 + MLP giữ nguyên trọng số.

## 9. Đánh giá hiệu quả

Thực hiện phép so sánh giữa:

A. Existing Calibration.

B. Advanced Eye Calibration không dùng head sweep.

C. Advanced Eye + Head Pose Calibration.

Sử dụng cùng các điểm validation và nhiều tư thế đầu.

Báo cáo sai số và độ ổn định của cả ba phương án. Không mặc định rằng Advanced Calibration luôn tốt hơn.

## 10. Cách thực hiện

1. Đọc codebase và xác định kiến trúc thực tế.
2. Xác định các file/module cần sửa.
3. Triển khai option mới mà không phá vỡ API hiện tại.
4. Viết unit test và integration test.
5. Chạy các test hiện có.
6. Báo cáo các file đã thay đổi, kết quả test, phần đã hoàn thiện và các giới hạn còn tồn tại.

**Quan trọng:** Đây là một calibration mode mới lấy cảm hứng từ GazeRecorder, không phải sao chép hoặc khẳng định đã biết thuật toán nội bộ của GazeRecorder. Ưu tiên tính đúng đắn của hệ tọa độ, dữ liệu hiệu chuẩn và độ chính xác thực nghiệm hơn việc chỉ tái tạo giao diện.