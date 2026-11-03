# Khảo sát few-shot gaze estimation và giới hạn tuyên bố tính mới

Ngày đối chiếu nguồn: 2026-11-01. Đây là khảo sát ban đầu có chọn lọc, chưa phải
systematic review. Không có số đo thực nghiệm của dự án trong tài liệu này.

## Các công trình cần đối chiếu

| Công trình | Nội dung đã xác minh từ nguồn chính | Ý nghĩa cho dự án |
|---|---|---|
| [FAZE, Park et al., ICCV 2019](https://openaccess.thecvf.com/content_ICCV_2019/html/Park_Few-Shot_Adaptive_Gaze_Estimation_ICCV_2019_paper.html) | Học biểu diễn rotation-aware bằng disentangling encoder-decoder; kết hợp meta-learning để thích nghi với ít mẫu | Baseline nâng cao cần khảo sát; few-shot gaze và rotation-aware representation đã có trước |
| [FAZE, bản đầy đủ](https://openaccess.thecvf.com/content_ICCV_2019/papers/Park_Few-Shot_Adaptive_Gaze_Estimation_ICCV_2019_paper.pdf) | Tách yếu tố appearance, gaze và head pose trong latent space; có reconstruction và embedding consistency objectives | Ghép head pose vào personalization không đủ để xác lập đóng góp mới |
| [SPAZE, Lindén et al., ICCVW 2019](https://arxiv.org/abs/1807.00664) | Biểu diễn biến thiên cá nhân bằng không gian tham số thấp chiều; calibration thành bài toán tối ưu nhỏ; khảo sát mô hình ba chiều mỗi mắt | Đối chứng cho lý do chỉ thích nghi rất ít tham số khi k nhỏ |
| [A Differential Approach for Gaze Estimation, Liu et al.](https://arxiv.org/abs/1904.09459) | Dự đoán khác biệt gaze giữa hai ảnh mắt cùng người và suy ra gaze mới từ ảnh calibration | Baseline theo cặp có thể hữu ích hơn việc chỉ hồi quy gaze tuyệt đối |
| [He et al., On-device Few-shot Personalization, ICCVW 2019](https://research.google/pubs/on-device-few-shot-personalization-for-real-time-gaze-estimation/) | Few-shot personalization cho gaze 2D trên điện thoại với ít điểm calibration | Không so trực tiếp metric 2D trên điện thoại với angular error 3D |
| [Siegfried và Odobez, TOMM 2022](https://publications.idiap.ch/publications/show/4611) | Calibration online bằng weak labels từ attention priors; phân tích ích lợi của head pose trong calibration | Head-pose-dependent calibration cũng có tiền lệ ngoài thiết lập supervised few-shot |
| [Zhao et al., Pose-Robust Calibration Strategy, BMVC 2025](https://bmva-archive.org.uk/bmvc/2025/assets/papers/Paper_358/paper.pdf) | Phân tích đa dạng gaze/head pose lúc calibration và đề xuất dynamic calibration cho PoG trên điện thoại | Pose coverage và kiểm tra robustness sau calibration đã là câu hỏi nghiên cứu công khai |

Mã nguồn FAZE do tác giả phát hành:
[NVlabs/few_shot_gaze](https://github.com/NVLabs/few_shot_gaze).
Repository mô tả DT-ED và meta-learning trên gaze embeddings, đồng thời dẫn tới
preprocessing MPIIGaze/GazeCapture. Cần kiểm tra dependency và giao thức gốc trước
khi quyết định tái lập; không mặc định chạy lại toàn bộ FAZE là bước đầu phù hợp.

## Phân biệt baseline, giả thuyết và đóng góp

**Baseline của dự án:** zero-shot, bias correction, ridge trên dự đoán/đặc trưng
đóng băng, regularized linear adapter. Đây là những kỹ thuật chuẩn; không gán
chúng là đóng góp mới.

**Giả thuyết đề xuất:** residual calibration thấp chiều có điều kiện theo head
pose, shrink về hiệu chỉnh bias khi support ít hoặc pose coverage hẹp. Chỉ học
adapter cá nhân; giữ nguyên backbone. Mục tiêu là ổn định với k = 1, 3, 5 và
giảm sai số khi pose query lệch khỏi support. Đây là hướng thiết kế cần kiểm chứng,
chưa phải phương pháp đã chứng minh ưu việt hay chưa từng xuất hiện.

Đóng góp có thể bảo vệ chỉ xuất hiện sau khi:

1. Chỉ rõ khác biệt toán học và thiết lập so với FAZE, SPAZE, differential gaze
   và pose-robust calibration 2025.
2. Dùng cùng backbone, subject split, support/query và budget tuning để tách
   lợi ích adapter khỏi lợi ích dữ liệu hoặc kiến trúc lớn hơn.
3. Chứng minh cải thiện trên nhiều người, nhiều support draws và pose shift;
   báo cáo cả các trường hợp calibration làm kết quả tệ hơn.
4. So sánh với ridge có cùng head-pose features và cùng regularization budget;
   nếu không vượt đối chứng này, giữ phương pháp như baseline thực dụng.
5. Mở rộng tìm kiếm citation/backward-forward và công trình gần ngày nộp bài.
   Khảo sát hiện tại không chứng minh tính mới tuyệt đối.

## Thứ tự nghiên cứu khả thi

1. Global CNN và bias correction: kiểm tra pipeline và leakage.
2. Ridge/linear residual với frozen features: kiểm tra baseline mạnh, rẻ.
3. Head-pose-conditioned residual và đánh giá pose shift có kiểm soát.
4. SPAZE/differential baseline nếu dữ liệu và thời gian cho phép.
5. FAZE/meta-learning sau khi giao thức cơ bản chạy đúng; reproduction phải dùng
   preprocessing và split được mô tả rõ, không trộn kết quả bài báo với số đo mới.

Không quy đổi các con số trong những bài này thành kết quả dự kiến của dự án.
Không dùng thứ hạng giữa các bài làm bằng chứng nếu khác split, số ảnh hay số
vị trí calibration, preprocessing, dữ liệu huấn luyện hoặc metric.
