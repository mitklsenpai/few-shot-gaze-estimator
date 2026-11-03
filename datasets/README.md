# Dataset loaders

Dataset thật được audit bằng `scripts/prepare_mpiigaze.py`, sau đó xử lý bằng
`scripts/process_mpiigaze.py`. Loader `datasets/mpiigaze.py` đọc MAT đã xử lý
theo từng frame, không nạp toàn bộ fold vào RAM.

Chia theo người bằng `python scripts/split_mpiigaze.py`, dùng cấu hình
`configs/splits/smoke.json`: train p00–p09 (10 người), validation p10–p11
(2 người), test p12–p14 (3 người), không trùng người giữa các tập.
Đầu ra trong `data/manifests/splits/`: `train.csv`, `validation.csv`, `test.csv`
và `summary.json`. Mỗi dòng giữ nguyên một cặp mắt của cùng frame;
tỉ lệ 10:2:3 là số người, không phải số frame.

Giao thức 5 fold: chạy `python scripts/split_mpiigaze.py --five-folds`.
Test lần lượt là p00–p02, p03–p05, p06–p08, p09–p11, p12–p14;
validation lấy 2 người kế tiếp theo vòng (fold 5 dùng p00–p01),
train lấy 10 người còn lại. Mỗi người xuất hiện trong test đúng một lần;
không trùng người giữa train/validation/test trong cùng fold.
Cấu hình lưu ở `configs/splits/five_fold/fold_1.json` đến `fold_5.json`.
Manifest lưu ở `data/manifests/five_fold/fold_1/` đến `fold_5/`,
mỗi thư mục chứa `train.csv`, `validation.csv`, `test.csv`, `summary.json`.
Số người test bằng nhau giữa các fold; số frame phụ thuộc từng người.

## Xử lý raw → processed

Chạy từ thư mục gốc với môi trường Conda của dự án:

```powershell
python -m scripts.process_mpiigaze
python -m scripts.check_processed_mpiigaze
python -m unittest discover -s tests -v
```

Đầu vào: `data/raw/MPIIGaze/Data/Normalized/p??/*.mat` và 5 cấu hình fold.
Đầu ra: `data/processed/mpiigaze/fold_1/` đến `fold_5/`; mỗi fold có
`train.mat`, `validation.mat`, `test.mat`, `subjects.json`.
`report.json` lưu số frame, schema, split và SHA-256 của từng nguồn raw.
`validation.json` chỉ được ghi sau khi đối chiếu toàn bộ dữ liệu đầu ra với raw.

Pipeline kiểm tra shape, dtype, NaN/Inf, gaze khác zero/gần unit và số dòng
hai mắt bằng nhau. Dữ liệu lỗi làm dừng xử lý; không bỏ riêng một mắt/frame.
Ảnh giữ nguyên hình học và giá trị pixel qua phép `float32(image) / 255`:
không resize, crop, flip hoặc chuẩn hóa thống kê từ val/test.
Mỗi dòng output lấy hai mắt và nhãn từ cùng file MAT, cùng chỉ số dòng.
Gaze 3D giữ riêng hệ tọa độ của từng mắt; pose giữ vector Rodrigues,
không chuyển sang Euler và không trộn gaze/pose giữa hai mắt.

Mỗi sample của PyTorch có các trường:

| Trường | Dạng |
|---|---|
| `left_image`, `right_image` | float32 tensor `(1,36,60)`, trong `[0,1]` |
| `left_gaze`, `right_gaze` | float32 tensor `(3,)`, hướng 3D gốc |
| `left_pose`, `right_pose` | float32 tensor `(3,)`, Rodrigues từng mắt |
| `subject_id` | Chuỗi `p00`–`p14` |
| `frame_id` | Chuỗi duy nhất `subject/day/row_index`, ví dụ `p00/day01/0` |
| `frame_index` | Chỉ số dòng zero-based trong MAT gốc |

`frame_id` dùng dòng MAT, không phải tên ảnh camera gốc. Hai mắt là một sample.
MAT dùng định dạng v7.3/HDF5, nén lossless; header/metadata và chiều trục tuân theo
[quy ước MATLAB v7.3](https://pythonhosted.org/hdf5storage/storage_format.html).
Trong MATLAB, `left_image` có shape `N×1×36×60`; qua h5py, shape trên đĩa là
`60×36×1×N`. Loader đảo trục về `(1,36,60)`. ID lưu dưới dạng ma trận char;
ví dụ dùng `strtrim(data.frame_id(i,:))` sau `data = load('test.mat')`.
SciPy `loadmat` không đọc v7.3; dùng loader dự án hoặc h5py khi làm việc trong Python.
Chưa chạy MATLAB để kiểm thử trực tiếp lệnh `load`; kiểm thử đã xác nhận header
v7.3, metadata và roundtrip h5py/PyTorch.

Output chỉ được công bố khi xử lý thành công mọi file. Pipeline từ chối ghi đè
output đã có; dùng `--output data/processed/mpiigaze_new` khi cần chạy lại.
Ảnh được lưu riêng trong từng fold, vì vậy dữ liệu processed lớn hơn raw.

## Dataset, DataLoader và angular loss

```python
from datasets import make_dataloaders
from src.losses import angular_loss

def main():
    loaders = make_dataloaders(
        root='data/processed/mpiigaze', fold=1,
        batch_size=64, num_workers=2, seed=1000,
    )
    batch = next(iter(loaders['train']))
    print(batch['left_image'].shape)  # (64, 1, 36, 60)
    print(batch['right_gaze'].shape)  # (64, 3)
    print(batch['left_pose'].shape)   # (64, 3), Rodrigues
    # Minh họa: prediction = model(...) phải dự đoán trong frame của mắt trái.
    prediction = batch['left_gaze'] * 2
    loss = angular_loss(prediction, batch['left_gaze'])
    print(loss.item())  # xấp xỉ 0 radians, bất biến theo độ dài vector

if __name__ == '__main__':  # Bắt buộc khi dùng worker trên Windows.
    main()
```

`loaders['train']` shuffle có seed; `validation` và `test` giữ thứ tự.
Các tập có batch riêng, không drop batch cuối. Mỗi worker tự mở handle HDF5;
không truyền handle đã mở qua multiprocessing. `num_workers=0` phù hợp notebook.
`angular_loss` chuẩn hóa độ dài prediction/target ngay trong loss, trả mean angle
theo radians, từ chối vector zero/NaN/Inf. Tính loss riêng từng mắt và tổng hợp
hai scalar loss khi cần; không lấy trung bình hai gaze trong các hệ tọa độ khác nhau.
