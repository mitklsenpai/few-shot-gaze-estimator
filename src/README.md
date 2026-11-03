# Các bước tiếp theo

- `preprocessing/`: geometry, pose conversion và normalization có kiểm thử.
- `training/`: global model, validation theo người, checkpoint và logging.
- `calibration/`: bias/ridge trước, pose-aware adapter sau.
- `inference/`: ảnh/video file có sẵn; chưa kết nối camera.
- `evaluation/`: angular metrics, support/query disjoint, macro subject statistics.
- `visualization/`: calibration curves và phân tích pose shift.

`losses.py` đã có angular loss cho gaze 3D, chuẩn hóa độ dài ngay trong loss.
Pipeline preprocessing nằm ở `scripts/process_mpiigaze.py`; giữ nguyên ảnh
36×60, gaze 3D và pose Rodrigues từng mắt. Chưa triển khai huấn luyện model.
