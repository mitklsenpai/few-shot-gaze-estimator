# Few-Shot Gaze Estimator

Nghiên cứu gaze estimation tổng quát nhiều người và hiệu chuẩn 1/3/5 mẫu,
với head pose và dữ liệu có sẵn. Hiện tại không triển khai phần cứng/camera.

- [Phase 1: nghiên cứu, kiến trúc, dataset và giao thức đánh giá](docs/phase1_research_design.md)
- [Related work và giới hạn tính mới](docs/related_work.md)

Môi trường Conda sẵn có đang dùng (không tạo thêm môi trường):

```powershell
conda activate C:\vnu\lab\project\pet-project\.conda
```

Dataset MPIIGaze Normalized đã tải và audit: 15 người, 521 file MAT,
213.658 frame, 427.316 ảnh mắt grayscale 36×60. Pipeline tạo MAT cho 5 fold
10 train/2 val/3 test theo người, ảnh float32 `[0,1]`, giữ kích thước `1×36×60`,
gaze 3D và pose Rodrigues từng mắt. Có Dataset/DataLoader đọc từng frame và
angular loss chuẩn hóa vector. [Cách xử lý và tạo batch](datasets/README.md).
Chưa huấn luyện hoặc báo cáo số liệu accuracy. Môi trường dùng Python 3.12
và PyTorch 2.14.1+cu126 có sẵn. CNN forward/backward đã chạy trên CPU và GPU MX330.

Kiểm tra môi trường sau khi kích hoạt Conda:

```powershell
python scripts/check_torch.py
```

[Hướng dẫn tải và audit dataset](data/README.md).
Hai PDF người dùng cung cấp được giữ cục bộ trong `references/`, không đưa vào Git.

```text
configs/       Cấu hình dataset và subject splits
data/          Archive, dữ liệu gốc, manifests và báo cáo audit
datasets/      Dataset/DataLoader cho MAT processed
models/        Eye encoder, head-pose encoder, regressor, adapter (bước tiếp theo)
src/           preprocessing, training, calibration, inference, evaluation, visualization
experiments/   Cấu hình và kết quả thí nghiệm
scripts/       Tải, giải nén, audit dữ liệu và kiểm tra tài liệu
tests/         Kiểm thử preparation, fold, processing, DataLoader và angular loss
checkpoints/   Model checkpoints cục bộ
notebooks/     Phân tích khám phá
docs/          Thiết kế và related work
references/    PDF kế thừa cục bộ và provenance
```

`environment.yml` là đặc tả để tạo một môi trường riêng trên máy khác nếu cần;
không dùng nó để cập nhật hàng loạt môi trường chung đang dùng.
`environment.resolved.yml` ghi snapshot phiên bản của môi trường thực tế trên Windows.
`configs/existing-env-constraints.txt` ghi các phiên bản NumPy/PyTorch/torchvision
được giữ nguyên khi bổ sung thư viện dữ liệu. `.venv` và môi trường `few-shot-gaze`
đã được loại bỏ; dự án dùng chung môi trường nên thay đổi dependency sau này cần
kiểm tra cả dự án đang dùng môi trường đó.
