# Phase 1 — Research and System Design

Ngày khảo sát: 2026-11-01. Trạng thái: thiết kế nghiên cứu, chưa có kết quả thực nghiệm.
Phạm vi: dữ liệu có sẵn; không camera trực tiếp, IR hardware hay thu thập người tham gia.
Các kích thước mạng, seed, ngưỡng và siêu tham số dưới đây là lựa chọn ban đầu của dự án,
không phải kết quả đã kiểm chứng hoặc thông số được sao chép từ bài báo.

## Mục lục

1. [Kế thừa](#1-kế-thừa)
2. [Dataset](#2-dataset)
3. [Kiến trúc và hình học](#3-kiến-trúc-và-hình-học)
4. [Phương pháp hiệu chuẩn](#4-phương-pháp-hiệu-chuẩn)
5. [Huấn luyện](#5-huấn-luyện)
6. [Giao thức đánh giá](#6-giao-thức-đánh-giá)
7. [Thí nghiệm](#7-thí-nghiệm)
8. [Thứ tự triển khai](#8-thứ-tự-triển-khai)

## 1. Kế thừa

Luận văn [Deja (2010), chương 5–6](https://home.agh.edu.pl/~horzyk/pracedyplom/2010SzymonDeja/2010szymondeja-pracdypl.pdf)
đặt bài toán kết hợp chuyển động mắt và đầu để ánh xạ gaze lên màn hình.
Đối chiếu và quyết định thiết kế:

| Thành phần 2010 | Vai trò | Thay thế dự kiến; lợi ích cần kiểm chứng |
|---|---|---|
| Viola–Jones | Phát hiện mặt/mắt | Detector/landmarks hiện đại khi cần ảnh gốc |
| Harris + Lucas–Kanade | Chọn và theo dõi điểm | Landmarks từng ảnh; tránh phụ thuộc chuỗi |
| POSIT | Tư thế đầu từ mô hình 3D | Pose dataset trước; SolvePnP khi đủ hình học |
| Ngưỡng kép thích nghi | Định vị tâm vùng tối mắt | CNN học đặc trưng; giảm quy tắc thủ công |
| Homography | Ánh xạ sau hiệu chuẩn | Residual ít tham số cho người mới |
| Gaze từ hình học đặc trưng | Ước lượng điểm nhìn | Hồi quy hướng 3D từ dữ liệu |

Đây là kế thừa cách phân rã bài toán, không tái lập toàn bộ hệ thống.
Homography và residual 3D giải quyết hai không gian đầu ra khác nhau;
không xem residual là phép thay thế tương đương về hình học.

[Kasneci et al. (2024)](https://arxiv.org/html/2404.15435v1)
là nền tảng về eye tracking, calibration, chất lượng dữ liệu và diễn giải phép đo.
Dự án kế thừa việc định nghĩa rõ nhãn, đơn vị, hiệu chuẩn và đánh giá;
không dùng tutorial làm bằng chứng cho tính mới của mô hình.

Khảo sát few-shot và giới hạn tuyên bố mới nằm trong [related_work.md](related_work.md).
Kết hợp eye + head pose đã tồn tại; cần chứng minh đóng góp bằng thực nghiệm đối chứng.

## 2. Dataset

Các thống kê dưới đây mô tả bản công bố; số mẫu thực dùng chỉ được chốt sau audit file.

| Dataset | Quy mô công bố | Ảnh/định dạng | Gaze | Pose và hình học | Quyết định |
|---|---|---|---|---|---|
| MPIIGaze | 15 người; 213,659 ảnh | RGB gốc; eye patches Normalized `.mat` | Hướng 3D normalized; bản gốc có target | Pose **ước lượng**; calibration camera/monitor ở bản gốc | Bắt đầu tại đây |
| ETH-XGaze | 110 người; hơn 1 triệu ảnh | RGB mặt; normalized HDF5 | Hướng gaze, code biểu diễn pitch/yaw | `face_head_pose`; camera/normalization trong phát hành tương ứng | Stress test sau baseline |
| GazeCapture | Phát hành 1,474 người; 2,445,504 frame, 1,490,959 có detection đầy đủ | RGB face/eyes; ảnh + JSON | Target 2D, gồm cm và iOS points | Không coi device IMU là head pose; không giả định có tia gaze 3D | Nhánh 2D sau này |
| OpenEDS 2019 | 152 người; 12,759 ảnh segmentation; thêm tập không nhãn/chuỗi | NIR eye images | Không đủ bằng chứng nhãn gaze regression từ segmentation | Không giả định head pose hay màn hình | Không dùng làm benchmark gaze chính |
| OpenEDS2020 | Bản arXiv mô tả 80 người, 550,400 ảnh ở nhánh gaze prediction | Chuỗi ảnh mắt | Có gaze vectors trong nhánh gaze prediction | Chưa xác nhận pose đầu ngoại tại/camera ở gói tải | Ứng viên IR, cần audit phiên bản |

Nguồn: [MPIIGaze](https://www.collaborative-ai.org/research/datasets/MPIIGaze/),
[ETH-XGaze](https://ait.ethz.ch/xgaze),
[code ETH chính thức](https://github.com/xucong-zhang/ETH-XGaze),
[GazeCapture README chính thức](https://github.com/CSAILVision/GazeCapture),
[OpenEDS paper](https://arxiv.org/abs/1905.03702),
[OpenEDS NIR challenge paper](https://research.nvidia.com/sites/default/files/pubs/2019-11_Content-Consistent-Generation-of/openeds_challenge_iccv.pdf),
[OpenEDS2020 arXiv](https://arxiv.org/abs/2005.03876).
OpenEDS2020 có khác biệt thống kê giữa các phiên bản/task; không trộn với bản challenge
[Sensors 2021](https://www.mdpi.com/1424-8220/21/14/4769).

### Vì sao chọn MPIIGaze

Chi phí chạy nhỏ, có subject IDs và eye/pose/gaze normalized để xây pipeline trước.
Hạn chế: ít người, pose không cực đoan như ETH-XGaze, pose không phải ground truth độc lập.
Mỗi ngày/frame có hai mắt: không mặc định hai eye records thuộc evaluation subset
là cặp đồng thời; chỉ ghép bằng khóa nguồn xác thực.
Khởi đầu bằng single-eye baseline, sau đó paired-eye trên dữ liệu xác nhận ghép được.
Không gọi kết quả dùng toàn bộ Normalized là tái lập chính xác benchmark evaluation subset.

MPIIGaze cho mục đích khoa học phi thương mại; ETH-XGaze có CC BY-NC-SA 4.0 kèm điều kiện;
GazeCapture giới hạn nghiên cứu. OpenEDS cần kiểm tra điều khoản và đường truy cập hiện hành.
Không tải từ mirror không rõ quyền. Trong Phase 1 chưa tải/giải nén thử nên chưa xác nhận
khả năng truy cập gói dữ liệu thực tế. Không đưa raw data vào Git.

### Audit bắt buộc trước training

- Ghi URL, phiên bản, điều khoản, checksum, schema thực và số người/mẫu sau lọc.
- Kiểm tra `.mat` version/keys, dtype, kích thước, grayscale/RGB của patches thực tế.
- Phân biệt subject/day/frame/eye; gaze target, eye center và gaze direction.
- Xác minh chiều vector, frame tọa độ, radians/degrees, thứ tự pitch/yaw,
  Rodrigues vector so với Euler angles. Không coi rotation vector là yaw/pitch/roll.
- Ghi phép flip mắt và biến đổi nhãn đồng bộ; không flip ảnh đơn lẻ.
- Kiểm tra mẫu trùng, lỗi ảnh, nhãn nonfinite, vector zero, phân bố pose/gaze từng người.
- Phân biệt camera calibration files với support labels của few-shot calibration.
- Mọi dataset có thể split theo subject khi định danh phù hợp; IR chỉ được dùng
  cho pose-aware evaluation khi xác nhận có pose tương thích. Với ETH, holdout nội bộ
  các subject có nhãn; không lấy hidden test labels để fit adapter.

## 3. Kiến trúc và hình học

Luồng: eye image(s) → shared CNN → eye features;
head pose → MLP → pose features;
concatenation → global MLP → gaze angles → unit vector;
support của người mới → adapter → calibrated angles → unit vector.

Thiết kế đầu tiên:

- Eye encoder: CNN ba khối Conv–ReLU–Pool (16/32/64 channels), adaptive pooling,
  projection 64 chiều. Không phụ thuộc pretrained download.
- Single-eye là baseline kiểm tra. Paired-eye dùng shared weights, concatenate hai
  vector theo thứ tự mắt cố định, đầu vào khởi điểm 36×60; giữ aspect ratio đã xác minh.
- Head encoder: normalized pitch/yaw → Linear(2,16)–ReLU–Linear(16,16).
  Chỉ dùng roll/translation khi schema có và thí nghiệm cần; không điền nhãn giả.
- Regressor: concat → Linear(…,64)–ReLU–Linear(64,2).
  No-pose baseline bỏ nhánh pose; thêm control cùng số tham số nếu cần.
- Backbone đóng băng khi cá nhân hóa, adapter lưu riêng theo subject và checkpoint hash.

Chọn đầu ra hai góc a=(pitch θ, yaw ψ), radians. Một **quy ước nội bộ dự kiến**:

\[
v(a)=(-\cos\theta\sin\psi,-\sin\theta,-\cos\theta\cos\psi).
\]

Importer phải chuyển dữ liệu sang quy ước này, không mặc định mọi dataset tuân theo nó.
Unit test các hướng chuẩn, round-trip, flip, normalization và inverse rotation là điều kiện
trước training. Khi hai mắt normalized trong frame khác nhau, cần phép quay về frame chung
để kết hợp nhãn; nếu thiếu phép đổi thì giữ single-eye, không trung bình vector khác frame.

Training loss ban đầu: trung bình `1 - dot(v_pred, v_true)` trên unit vectors.
Evaluation angular error dùng atan2(norm(cross), dot), đổi sang độ; xử lý ổn định số.
Không cộng residual trực tiếp vào unit vector mà không chuẩn hóa. Thiết kế này cộng residual
vào hai góc rồi chuyển về unit vector. Gần cực/cắt nhánh yaw cần wrapped difference;
scope MPIIGaze trước, kiểm tra riêng ETH có góc lớn.
Không suy ra screen points khi thiếu eye origin và camera–screen geometry.

## 4. Phương pháp hiệu chuẩn

Với support S={(I_i,h_i,a_i)}, global prediction a0_i và residual r_i=a_i−a0_i
(wrapped angular difference), so sánh theo thứ tự:

| Phương pháp | Đại lượng fit từ support | Mục đích |
|---|---|---|
| Zero-shot | Không | Mốc toàn cục |
| Bias | b=mean(r_i) | Baseline 2 tham số |
| Ridge output | r ≈ W[1,a0] | Hiệu chỉnh affine quanh identity |
| Regularized feature adapter | r ≈ W[1,z_small] | Kiểm tra đặc trưng; z_small học từ train thôi |
| Pose residual | r ≈ b+B(h−mean(h_support)) | Đo hiệu ứng pose tường minh |
| FAZE/meta-learning | Episodic train, thích nghi head nhỏ | Sau khi baseline tái lập được |

Ridge output là trường hợp cụ thể của linear adapter. Feature adapter phải giới hạn chiều
(ví dụ 8 chiều) bằng projection học trên train; không đưa feature hàng trăm chiều vào 1-shot
rồi diễn giải khả năng khái quát từ training fit.
Fit ridge bằng solve/SVD với λ>0, không inverse ma trận thủ công; intercept có penalty riêng.
λ, projection và mọi quy tắc được chọn trên validation subjects bằng support/query episodes.
Không chia validation thêm từ 1–5 support images của người test để tune λ.

### Hướng đề xuất: pose residual co về bias khi thiếu thông tin

Giả thuyết: pose residual chỉ hữu ích nếu support chứa đủ biến thiên pose.
Fit:

\[
\min_{b,B}\frac1k\sum_i\|r_i-b-B\tilde h_i\|_2^2
 +\lambda_b\|b\|_2^2+\lambda_B\|B\|_F^2,
\quad \tilde h_i=D_{train}^{-1}(h_i-\bar h_S).
\]

Đặt C_S=(1/k)Σ h_tilde_i h_tilde_i^T và
α_S=λ_min(C_S)/(λ_min(C_S)+τ), τ>0 từ validation.
Inference: a_personal=a0+b+α_S B h_tilde.
Với k=1 hoặc support thiếu rank, α=0: chỉ giữ bias; không tuyên bố học được phụ thuộc pose
từ một mẫu. Đây là **heuristic đề xuất**, có thể quá bảo thủ với biến thiên một chiều.
So sánh α=1, bias-only, spectral shrinkage từng trục và bỏ B để biết gate có ích hay không.
Ridge vốn đã regularize khi support thiếu thông tin; gate chỉ đáng giữ nếu cải thiện thêm.

Đóng góp ứng viên là cơ chế regularization/gating có kiểm chứng dưới pose shift,
không phải ý tưởng kết hợp head pose + few-shot. Prior art đã có FAZE và pose-diverse
calibration; cần đọc và đối chiếu trực tiếp trước khi đặt tên phương pháp hoặc tuyên bố mới.
Không bảo đảm adapter sẽ thắng bias, đặc biệt với 1–3 mẫu.

## 5. Huấn luyện

1. Smoke split cố định: p00–p09 train, p10–p11 validation, p12–p14 test;
   chỉ dùng để debug, không là kết luận chính.
2. Đánh giá chính: 15 outer leave-one-subject-out folds. Với test p_i,
   validation p_(i+1 mod 15), p_(i+2 mod 15), 12 người còn lại train.
   Đây là protocol riêng có validation tách người, khác train-on-14 LOPO benchmark.
3. Chọn cấu hình bằng validation của từng fold theo ngân sách định trước;
   không đổi không gian tìm kiếm khi xem test. Không chọn checkpoint theo test.
4. Chuẩn hóa ảnh/pose bằng train statistics; subject-balanced sampler tránh người nhiều ảnh
   chi phối. Validation và query giữ phân bố tự nhiên, aggregate equal-subject.
5. Khởi điểm AdamW, lr=1e-3, weight_decay=1e-4, batch=128, tối đa 50 epochs,
   early stopping patience=8 theo validation mean angular error. Các giá trị cần tune.
6. Seed training 17/29/43; smoke dùng một seed. Seed Python/NumPy/Torch/workers,
   deterministic flags và ghi rõ giới hạn tái lập trên GPU.
7. Checkpoint best + last gồm model, optimizer, scheduler nếu dùng, epoch, RNG,
   cấu hình, split manifest, preprocessing version, dependency versions và Git revision.
8. Log CSV/JSONL: loss, angular error, lr, thời gian, parameter count, sample counts.
   Không log kết quả synthetic như kết quả dataset thật.

Augmentation ban đầu chỉ photometric nhẹ trên train. Không crop/rotate/flip làm thay đổi
hình học nếu chưa có phép cập nhật gaze/pose tương ứng. Không lấy test images để fit
BatchNorm, PCA, normalization hoặc chọn support policy.

## 6. Giao thức đánh giá

### Định nghĩa shot và support/query

Một shot = **một frame có nhãn** của một người; cặp hai mắt cùng frame vẫn là một shot.
Một target có nhiều frame không thành nhiều vị trí hiệu chuẩn. Báo cả `n_images`,
`n_unique_targets` khi có target IDs; không tự suy ra target IDs từ góc liên tục.

Với mỗi subject và trial:

1. Tách query cố định bằng day/session hoặc block thời gian trước khi chọn support.
   Nếu đủ ngày: dùng ngày sớm nhất đủ ≥10 frame hợp lệ làm support pool;
   query là các ngày sau. Ghi ngày và số mẫu; không đổi ngày theo error.
2. Nếu không đủ ngày: dùng block thời gian không chồng lấn có khoảng cách một recording
   session; nếu không có metadata xác định session thì không gắn nhãn cross-session.
   Báo random frame-disjoint là đánh giá phụ, có nguy cơ tương quan thời gian.
3. Tạo 30 support orders với seed 1000–1029, lấy prefix k∈{1,3,5,9,10};
   giữ query giống nhau cho mọi k và mọi adapter. Zero-shot chạy trên query đó.
4. Đảm bảo frame IDs không trùng; loại tất cả eye views/copies của support khỏi query.
   Nếu pool không đủ 10 thì báo thiếu và số trial thực, không sample có hoàn lại.
5. Fit adapter chỉ trên support. BatchNorm/model eval mode, không cập nhật backbone.
6. Lưu IDs, seed, global/calibrated prediction, GT, pose, latency và lỗi từng query.

Support selection chính là random hợp lệ. Pose-diverse farthest-point selection là
thí nghiệm riêng, chỉ dùng pose không nhãn gaze và báo số candidate frames cần quan sát.
Không so random bias với pose-diverse proposed rồi quy toàn bộ cải thiện cho adapter.
Mọi adapter chạy trên cùng support orders của từng selection policy.

### Pose shift

- Định nghĩa d(q,S)=min_i ||D_train^-1(h_q−h_i)||_2 trong không gian pitch/yaw.
- Chốt biên bin bằng phân vị khoảng cách của **validation episodes**, dùng lại trên test.
- Báo mean/error count theo bin gần/xa và yaw/pitch bins có biên cố định từ validation.
- Thử support frontal/query nonfrontal bằng ngưỡng chốt ở validation; báo coverage,
  số subject đủ mẫu. Không ép MPIIGaze cung cấp extreme pose nếu dữ liệu không có.
- Tách ảnh hưởng pose và gaze target bằng phân tầng gaze khi đủ mẫu; nếu không đủ,
  báo confounding, không kết luận nhân quả về head pose.

### Chỉ số và thống kê

Mean, median, SD, P90/P95 angular error (độ) trên query; số mẫu mỗi bin.
Tính mean error từng subject/trial trước, average trials rồi macro-average subjects.
SD query error và SD giữa subjects là hai cột riêng; không gọi SD là standard error.
Báo thêm frame-pooled metric dưới nhãn riêng.
Improvement tuyệt đối = error_zero−error_calibrated; tương đối = improvement/error_zero.
Cho phép giá trị âm và báo số subject bị giảm chất lượng.

95% CI cho mean paired improvement bằng bootstrap subject clusters
(giữ các trials trong cùng subject); trials không phải người độc lập.
Kèm paired per-subject differences và độ nhạy qua ba training seeds.
Không coi p-value từ hàng nghìn frames tương quan là bằng chứng mạnh.

Latency: batch=1, eval/inference mode, 50 warmups + 500 lượt đo dự kiến,
GPU synchronize khi đo GPU, ghi thiết bị, precision, kích thước input, median/P95.
Tách model forward, adapter fit và preprocessing; báo số trainable/total parameters.
Pixel error chỉ ở nhánh có screen geometry/GT phù hợp; GazeCapture có iOS points
và cm, không gọi points là pixels.

## 7. Thí nghiệm

| ID | So sánh có kiểm soát | Kết quả cần xuất |
|---|---|---|
| E1 | Global single-eye rồi paired-eye, người chưa thấy | Per-subject zero-shot error |
| E2 | Cùng data/split, có/không pose; capacity control | Paired deltas và pose bins |
| E3 | k=0/1/3/5/9/10, bias trước | Calibration curve và CI |
| E4 | Bias/ridge/feature adapter/pose residual/gated | Cùng support/query, fit time |
| E5 | Gần/xa support pose; random/pose-diverse | Error theo khoảng cách, coverage |
| E6 | 15 folds; ETH internal labeled holdout sau | Macro metrics, subject variation |
| E7 | Bỏ pose, bỏ gate, α=1, single/paired eyes | Kiểm chứng từng thành phần |

Meta-learning/FAZE chỉ thêm sau khi E1–E4 ổn định, theo protocol paper và protocol chung
được phân biệt rõ. Cross-subject cùng dataset không đồng nghĩa cross-dataset hay RGB→IR.
Không chuyển trực tiếp trọng số RGB sang IR rồi tuyên bố robustness khi chưa đánh giá.
Đầu ra bảng: method/k/seed/subject/trial/n_query/error statistics; bảng tổng hợp và
calibration curves, pose-shift curves, per-subject paired plot, error distribution.
Chưa có con số accuracy, speed hoặc improvement nào được đo trong Phase 1.

## 8. Thứ tự triển khai

| Bước | File/thành phần dự kiến | Điều kiện hoàn thành |
|---|---|---|
| 1 | `scripts/audit_mpiigaze.py`, `datasets/schema.py` | Schema thật, counts, provenance; lỗi rõ khi thiếu nhãn |
| 2 | `src/preprocessing/geometry.py`, `tests/test_geometry.py` | Round-trip, frame/flip/vector tests |
| 3 | `datasets/mpiigaze.py`, `configs/splits/` | Subject/frame leakage assertions; manifest tái lập |
| 4 | `models/eye_encoder.py`, `head_pose_encoder.py`, `gaze_regressor.py` | Shape test và tiny-batch overfit |
| 5 | `src/training/`, `configs/`, checkpoint/logging | Smoke train/val, reload dự đoán nhất quán |
| 6 | `src/evaluation/metrics.py`, zero-shot CLI | Góc 0°/90°/180°, per-subject aggregation |
| 7 | `models/calibration_adapter.py`, `src/calibration/` | Bias/ridge, k=1, rank-deficient, không mutate backbone |
| 8 | `src/evaluation/episodes.py` | Support/query disjoint, grouped views, deterministic trials |
| 9 | `experiments/`, `src/visualization/` | E1–E4 real-data tables/plots và provenance |
| 10 | Gated pose adapter, E5/E7, related-work comparison | Gate ablation, negative outcomes cũng báo |
| 11 | ETH importer, FAZE/meta-learning nếu cần | Nhãn/frame tương thích và protocol riêng rõ |
| 12 | `src/inference/`, demo ảnh/video file | Overlay hướng gaze; không giả screen cursor |

Chỉ tạo dependencies đã dùng ở mỗi phase; dự kiến Python/PyTorch/OpenCV/NumPy/SciPy,
Pandas/Matplotlib/scikit-learn, thêm h5py nếu schema cần. Pin phiên bản sau khi kiểm tra
môi trường và GPU. Mỗi phase có README commands chạy lại và artifact output.
Data adapter trả record chuẩn có source/subject/frame/eye/coordinate metadata để tương lai
thêm nguồn IR mà không buộc training hoặc inference biết chi tiết thiết bị.

**Bước kế tiếp:** Phase 2 audit một gói MPIIGaze hợp lệ, khóa quy ước hình học và split.
Chỉ bắt đầu training sau khi các kiểm tra dữ liệu/hình học qua; không tạo toàn bộ hệ thống
chưa kiểm chứng trong một lượt.
