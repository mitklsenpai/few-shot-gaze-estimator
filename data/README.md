# Dữ liệu nghiên cứu

Dataset đầu tiên: MPIIGaze, dùng cho nghiên cứu phi thương mại.
[Nguồn MPI và điều khoản](https://www.mpi-inf.mpg.de/departments/computer-vision-and-machine-learning/research/gaze-based-human-computer-interaction/appearance-based-gaze-estimation-in-the-wild).

## Trạng thái đã xác minh ngày 2026-11-01

- Archive tải đủ 2.102.164.307 byte; SHA-256:
  `b0710f16131888e6d2694fb6f29fede5123fd644912ec45905182a188fe78909`.
- Đã trích xuất Normalized và metadata (879.447.201 byte); Original images vẫn ở archive.
- 15 subjects p00–p14, 521 file MAT, 213.658 paired frame records, 427.316 eye images.
- Ảnh `uint8`, shape `(N,36,60)`; gaze và pose `(N,3)` cho từng mắt.
- Tất cả file qua kiểm tra shape, finite labels, unit gaze và số hàng hai mắt.
- Số frame Normalized thực tải ít hơn số 213.659 công bố một frame;
  chưa xác định nguyên nhân, không thêm mẫu hoặc thay số đếm để khớp bài báo.
- Đã tạo manifest, smoke split 10/2/3 người và 15 outer folds 12/2/1.
- Chưa tạo support/query episodes, chưa chuyển pose sang góc, chưa huấn luyện.

Đây là bản đầy đủ Normalized, không đồng nhất với evaluation subset 3.000 eye samples/người.
README trong archive xác nhận evaluation eyes có thể lấy từ các face frames khác nhau;
không ghép chúng tùy ý thành paired-eye dataset.

```powershell
conda activate C:\vnu\lab\project\pet-project\.conda
powershell -ExecutionPolicy Bypass -File scripts/download_mpiigaze.ps1
python scripts/extract_mpiigaze.py
python scripts/prepare_mpiigaze.py
python -m unittest discover -s tests -v
```

- `raw/`: archive gốc và dữ liệu Normalized/metadata được chọn; không đổi ảnh gốc.
- `processed/mpiigaze/`: 5 fold MAT v7.3, mỗi fold 10 train/2 val/3 test subjects;
  ảnh float32 `[0,1]`, giữ nguyên `1×36×60`, gaze 3D và pose Rodrigues từng mắt.
- `manifests/mpiigaze_frames.csv`: mỗi dòng một frame, hai mắt vẫn là một shot.
- `reports/archive.json`: SHA-256 cục bộ, không phải checksum do tác giả công bố.
- `reports/mpiigaze_audit.json`: schema, số mẫu thật, hash từng MAT.
- `configs/splits/`: smoke, LOPO 12/2/1 và `five_fold/` 10/2/3 theo người.

Pipeline hiện tại và hướng dẫn Dataset/DataLoader: [datasets/README.md](../datasets/README.md).
Chạy `python -m scripts.process_mpiigaze`, sau đó
`python -m scripts.check_processed_mpiigaze` từ thư mục gốc.
MAT processed và báo cáo sinh ra được giữ cục bộ, không commit ảnh vào Git.

Chỉ coi dataset sẵn sàng sau khi archive được kiểm tra và audit thành công.
Không huấn luyện từ `.part`. Không đưa ảnh hoặc PDF tham khảo vào Git.
Manifest chưa tự chứng minh tương ứng với evaluation subset chuẩn của bài báo.
Gaze và pose của hai mắt có frame normalization riêng; không trộn vector khác frame.
