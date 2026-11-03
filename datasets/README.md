# Dataset loaders

Dataset thật được chuẩn bị bằng `scripts/prepare_mpiigaze.py` trước khi viết loader.
Đầu vào loader tiếp theo: `data/manifests/mpiigaze_frames.csv` và subject split JSON.
Ảnh/nhãn vẫn nằm trong file MAT, không nhân bản ảnh thành hàng trăm nghìn file.

Chia theo người bằng `python scripts/split_mpiigaze.py`, dùng cấu hình
`configs/splits/smoke.json`: train p00–p09 (10 người), validation p10–p11
(2 người), test p12–p14 (3 người), không trùng người giữa các tập.
Đầu ra trong `data/manifests/splits/`: `train.csv`, `validation.csv`, `test.csv`
và `summary.json`. Mỗi dòng giữ nguyên một cặp mắt của cùng frame;
tỉ lệ 10:2:3 là số người, không phải số frame.

Mỗi record trả về phải giữ subject/day/frame_index, tên mắt và coordinate frame.
Pose trong Normalized là Rodrigues vector; cần đổi sang pitch/yaw theo tài liệu
MPIIGaze. Không dùng trực tiếp ba phần tử như Euler angles.
