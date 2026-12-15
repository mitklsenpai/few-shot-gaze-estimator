# GazeLab MVP

[Ứng dụng](https://gaze-lab-mvp.vercel.app) chạy trong trình duyệt trên máy tính. Chọn ảnh, nhập số giây quan sát không âm (0 mặc định là vô hạn, chấp nhận dấu phẩy hoặc chấm thập phân), bật webcam rồi chọn **Bắt đầu toàn màn hình**. Rê chuột hoặc dùng phím mũi tên để xem sơ đồ trong danh sách Hiệu chỉnh. Chọn 5 điểm (tâm và bốn góc) hoặc 9 điểm (mặc định, thêm trung điểm bốn cạnh) khi thiết lập phiên. Hai cấu hình được lưu độc lập. File cũ thiếu `point_count` được coi là 9 điểm. Vùng nhìn trực tiếp bật mặc định để trình diễn. Lớp màu nóng dần khi bạn giữ ánh nhìn tại cùng một vùng. Khi đo phản ứng tự nhiên, bỏ chọn mục này trước khi bắt đầu. Kết quả vẫn có bản đồ nhiệt và đường nhìn. Chỉ dùng lại hiệu chỉnh toàn màn hình cùng kích thước và tỉ lệ điểm ảnh. Với chế độ Vô hạn, nhấn **Kết thúc và lưu** để xem kết quả và lưu thời lượng thực tế. Esc trong lúc quan sát sẽ tạm dừng. Chuyển tab sẽ hủy phiên và tắt camera. Dùng nút bên cạnh Hiệu chỉnh để nhập hoặc tải JSON. Hiệu chỉnh lại khi đổi tư thế, màn hình hoặc webcam.

## Xếp hạng online

Mỗi hồ sơ trình duyệt mới tự nhận một biệt danh ngẫu nhiên khi mở trang. Các tab cùng hồ sơ dùng chung tên. Ứng dụng chỉ đăng ký tên với máy chủ khi người chơi lưu tên hoặc bắt đầu thi sau hiệu chỉnh. Nếu tên mặc định đã có người dùng, ứng dụng tự chọn tên khác khi đăng ký lượt thi. Luyện tập không tạo bản ghi trên máy chủ.

Chọn avatar cạnh **Hướng dẫn** để đổi biệt danh công khai. Tên dài 2–24 ký tự, không phân biệt chữ hoa và chữ thường khi kiểm tra trùng. Đổi tên giữ nguyên tổng Elo. Quyền chỉnh sửa và thi gắn với mã riêng trong trình duyệt. Nếu xóa dữ liệu trang hoặc đổi thiết bị, người chơi sẽ có hồ sơ mới. Không có chức năng khôi phục bằng tên.

Chọn **Xếp hạng → Thi xếp hạng** hoặc **Ảnh động → Thi xếp hạng**. Mỗi lượt có 30 chấm × 0,6 giây, tổng 18 giây quan sát. Luyện tập cho phép tùy chỉnh tốc độ, không cần hồ sơ và không cộng điểm. Phiên bị hủy, thiếu chấm hoặc không có mẫu mắt sẽ không được cộng điểm.

| Mức của phiên | Tỉ lệ trúng | Số chấm trúng | Elo cộng |
|---|---|---|---|
| Top 1 | Từ 90% | 27–30 | 40 |
| Top 2 | Từ 80% đến dưới 90% | 24–26 | 20 |
| Top 3 | Từ 60% đến dưới 80% | 18–23 | 10 |
| Top 4 | Từ 40% đến dưới 60% | 12–17 | 5 |
| Top 5 | Dưới 40% | 0–11 | 1 |

Bảng hiển thị 100 người có tổng Elo cao nhất và hạng riêng của người xem. Người bằng điểm cùng hạng. Hồ sơ gửi biệt danh qua `/profile`. Lượt thi dùng mã do `/start` cấp. Khi kết thúc, trình duyệt gửi mã lượt và số chấm trúng đến `/finish` kèm mã xác thực. Máy chủ kiểm tra thời hạn, chủ sở hữu và tổng điểm trước khi cộng một lần. Kết quả do trình duyệt tính nên vẫn có thể bị giả mạo. Không gửi tọa độ, ảnh mắt hay dữ liệu hiệu chỉnh cho bảng xếp hạng.

Khi tab **Xếp hạng** đang hiển thị, trình duyệt nhận tín hiệu `changed` qua WebSocket `/leaderboard/live` rồi đọc lại bảng và hạng cá nhân qua HTTPS. Kênh này không gửi tên, điểm hoặc mã người chơi. Máy chủ kiểm tra `PRAGMA data_version` trên một kết nối SQLite dùng chung mỗi 250 ms khi có người xem. Cả thay đổi trực tiếp trong SQLite và thay đổi qua API đều được phát hiện. Không cần bảng lưu sự kiện.

Rời bảng hoặc ẩn tab sẽ đóng kết nối. Khi người dùng quay lại, ứng dụng đồng bộ lại bảng. Nếu mất WebSocket, trình duyệt tự kết nối lại và tạm thời truy vấn qua HTTPS khoảng mỗi 6 giây. Nút **Làm mới** vẫn cho phép kiểm tra ngay.

## Chạy model trên máy người dùng, không cần API

Trang công khai mặc định theo dõi mống mắt và chạy p06 trong trình duyệt. Ứng dụng tự chọn bộ xử lý và không hiển thị bộ chọn WebGPU/WASM. Chỉ bản phát triển có cấu hình API mới có thêm lựa chọn **Máy chủ**.

Để chạy bản tĩnh từ thư mục gốc, dùng file model gốc ở `src/api/p06.onnx`. Git bỏ qua tệp này. Các lệnh dưới đây tải bản đã công khai nếu máy chưa có model. Build kiểm tra SHA-256 trước khi chép tệp vào thư mục xuất.

```powershell
if (!(Test-Path -LiteralPath 'src/api/p06.onnx')) {
    Invoke-WebRequest -Uri 'https://gaze-lab-mvp.vercel.app/p06-1658bfd7e46d546c.onnx' -OutFile 'src/api/p06.onnx'
}
npm.cmd --prefix src/frontend ci
npm.cmd --prefix src/frontend run build:static
python src/frontend/preview.py
```

Mở http://127.0.0.1:5173. Script Python chỉ phục vụ file tĩnh từ `src/frontend/dist-static`. Cũng có thể đưa nội dung thư mục này lên hosting HTTPS tại đường dẫn gốc. Không mở trực tiếp qua file://. Đặt MIME cho .mjs là text/javascript và .wasm là application/wasm. Dùng hai header `Cross-Origin-Opener-Policy: same-origin` và `Cross-Origin-Embedder-Policy: require-corp` để bật WASM đa luồng, tối đa 4 luồng. Nếu không có cách ly nguồn, WASM dùng một luồng.

Lần đầu, trình duyệt tải model 45,2 MB cùng runtime tương ứng từ cùng trang. Người có quyền truy cập trang có thể tải bản sao trọng số. Trình duyệt có thể lưu các file trong bộ nhớ đệm. Không có cam kết mở lại ngoại tuyến khi nguồn file tĩnh không còn hoạt động.

Kiểm thử bằng `python src/frontend/check_local.py` sau khi build bản tĩnh và cài Playwright Chromium. Lệnh này dùng video giả, kiểm tra hiệu chỉnh 5/9 điểm và tự chuyển WebGPU sang WASM mà không mở dịch vụ API. Xem [báo cáo so sánh ba chế độ](../reports/gazelab-engines/README.md).

## Bám mống mắt giữa các lần dự đoán

Bật webcam rồi thực hiện hiệu chỉnh 5 hoặc 9 điểm. Nếu chọn **Ảnh động**, bật **Hiện vùng nhìn trực tiếp** để thấy heatmap. Khi không bật, ứng dụng vẫn thu và lưu mẫu.

- Mỗi khung hình hợp lệ được chiếu lên màn hình từ vị trí mống mắt so với hai khóe mắt. Hiệu chỉnh tạo thêm một phép chiếu riêng cho tín hiệu này. Hiệu chỉnh cũ thiếu phép chiếu đó sẽ cần thực hiện lại. Giữ đầu ổn định vì phép chiếu có thể sai khi thay đổi tư thế.
- p06 chạy trong Web Worker qua WebGPU hoặc WASM. Khi quan sát, các lần gửi cách nhau ít nhất 120 ms, tối đa một yêu cầu đang xử lý. Mỗi kết quả hợp lệ được so với ước lượng mống mắt của **cùng khung hình** để cập nhật dần độ lệch. Bỏ qua kết quả trễ quá 600 ms, mất mắt hoặc chuyển sang đoạn quan sát mới. Khi hiệu chỉnh, từng mẫu vẫn cần kết quả p06.
- Heatmap trực tiếp và video phát lại cộng các vùng Gaussian trong 1,2 giây gần nhất. Từng mẫu mờ dần tại vị trí đã đo. Vùng giao nhau nóng hơn, đi từ xanh qua vàng, cam đến đỏ khi giữ mắt ổn định khoảng một giây. Nếu nhìn sang vùng khác, ứng dụng không tự vẽ thêm mẫu vào khoảng trống. Bản đồ cuối phiên tích lũy trên toàn bộ thời gian quan sát. Cách tính trúng chấm và thang Elo giữ nguyên.
- JSON của chế độ mới có `diagnostics.engine.tracking` bằng `iris`, `filter` bằng `steady-v1` và `anchors` đếm số yêu cầu nền đã gửi, đã dùng và đã loại. Khi dừng có thể còn một yêu cầu đang chạy. `outputMs` đo tới khi có tọa độ từ mống mắt. `inferenceMs` chỉ tồn tại trên những mẫu có kết quả p06 đã dùng. `paintMs` đo tới lúc cập nhật canvas, chưa gồm thời gian màn hình phát sáng.

## Dữ liệu và phương pháp

- MediaPipe chạy trong trình duyệt. Mỗi mẫu gồm 4.320 byte theo thứ tự mắt trái rồi mắt phải, mỗi mắt 60 × 36 mức xám đã cân bằng histogram. Web Worker hoặc máy chủ trả một vector đơn vị của ResNet18 hai mắt p06. Ảnh khuôn mặt đầy đủ, tên file và ảnh quan sát không gửi đến API.
- Hiệu chỉnh dùng tọa độ 5 hoặc 9 điểm và trung vị 5 mẫu mỗi điểm gồm hai độ dốc từ vector gaze và hai độ lệch mống mắt. Trình duyệt thực hiện hồi quy ridge và kiểm tra bằng cách bỏ lần lượt từng điểm. Chế độ máy chủ gọi POST /calibrate với cùng thuật toán. Ngưỡng 0,36 theo hệ tọa độ chuẩn hóa là tham số thử nghiệm. Không diễn giải thành độ góc.
- Cách xoay và cắt mắt theo khóe mắt trên web khác phép chuẩn hóa 3D của MPIIGaze. Kết quả LOPO không đại diện độ chính xác của MVP. Cần đánh giá trên các điểm độc lập với người thật.
- Trình duyệt áp dụng ma trận hiệu chỉnh, làm mượt và lưu IndexedDB theo origin. Mỗi phiên chứa bản sao hiệu chỉnh. Xóa hiệu chỉnh hiện tại vẫn giữ bản trong các phiên cũ. Xóa cả phiên hoặc dữ liệu trang để dọn toàn bộ. File tải xuống do người dùng tự quản lý.
- CSV dùng mili giây từ đầu phiên và tọa độ viewport chuẩn hóa 0–1 tính từ góc trên trái, bao gồm phần viền ảnh. JSON có thêm kích thước màn hình, cấu hình và ảnh. Bản đồ nhiệt ước lượng thời gian nhìn tích lũy theo vùng từ các mẫu hợp lệ. Đường nhìn nối các mẫu hợp lệ.
- API suy luận tùy chọn không có cơ sở dữ liệu. Dịch vụ bảng xếp hạng lưu hai cột SQLite là `name` và `elo`. Hạng được tính khi truy vấn. Uvicorn tắt log truy cập. Bộ đếm giới hạn yêu cầu dùng mã băm tạm thời trong RAM. Cloudflare chuyển tiếp HTTPS đến máy chủ. CORS giới hạn origin trình duyệt.

## API tùy chọn cho chế độ Máy chủ

| Đường dẫn | Giao thức | Chức năng |
|---|---|---|
| `/health` | GET | Kiểm tra model, kích thước mẫu và đường dẫn WebSocket |
| `/stream` | WebSocket | Gửi từng mẫu nhị phân, nhận một tin nhắn JSON có trường `vector` gồm x, y, z theo thứ tự gửi |
| `/predict` | POST | Dự đoán một mẫu nhị phân, dùng khi không mở được WebSocket hoặc kết nối gián đoạn |
| `/calibrate` | POST | Nhận mảng 5 hoặc 9 đối tượng gồm `x`, `y`, `features` và trả tham số ánh xạ để lưu cục bộ |
| `/openapi.json` | GET | Đặc tả HTTP và mô tả giao thức WebSocket |

Trình duyệt bắt đầu với một yêu cầu và có thể tăng đến ba yêu cầu đang xử lý khi thời gian chờ ngoài suy luận tăng. Nếu mất WebSocket hoặc chờ quá 2,2 giây, trình duyệt gửi lại các mẫu đang chờ bằng HTTP và tiếp tục dùng HTTP đến khi tắt webcam. WebSocket đóng sau 60 giây không gửi mẫu. Việc tạo file phiên, CSV và ảnh kết quả diễn ra trên thiết bị. Máy chủ không nhận lịch sử phiên.

## Lấy mẫu và theo dõi độ trễ

Ứng dụng lấy ảnh theo `requestVideoFrameCallback`. Với trình duyệt thiếu API này, ứng dụng kiểm tra số khung hình hoặc thời gian video ở mỗi lần vẽ. Khi tất cả yêu cầu đều bận, ứng dụng chỉ ghi nhận có khung hình mới để đọc ngay khi có chỗ trống. Bộ lọc thích nghi dùng thời gian giữa hai mẫu và khoảng dịch chuyển theo đường chéo màn hình. Bộ lọc đặt lại sau khi tiếp tục phiên hoặc khi cách mẫu trước hơn 250 ms.

Trong JSON, `samples` chứa tọa độ đã lọc dùng để hiển thị kết quả và chấm điểm. `rawSamples` chứa tọa độ sau hiệu chỉnh và giới hạn trong màn hình, trước bộ lọc. Hai mảng cùng dạng `[time_ms,x,y]` và cùng chỉ số với `diagnostics.timings`. Khi HTTP trả kết quả sai thứ tự, lớp trực tiếp bỏ qua kết quả cũ còn phiên lưu lọc lại theo thứ tự thu ảnh. CSV giữ nguyên ba cột đầu và bổ sung tọa độ trước lọc cùng các cột thời gian cho phiên mới.

| Trường | Cách đo |
|---|---|
| `detectMs`, `cropMs` | Phát hiện khuôn mặt bằng MediaPipe và xử lý vùng mắt |
| `requestMs` | Gửi ảnh đến lúc trình duyệt nhận và đọc xong kết quả |
| `inferenceMs` | Thời gian suy luận trong Web Worker hoặc tiến trình API, gồm chuẩn hóa đầu vào và đọc vector |
| `overheadMs` | Thời gian yêu cầu trừ suy luận, gồm truyền dữ liệu, hàng đợi và xử lý giao thức |
| `outputMs` | Từ lúc ứng dụng bắt đầu đọc ảnh đến khi xử lý xong phản hồi, gồm cập nhật lớp trực tiếp nếu bật |
| `paintMs` | Từ lúc đọc ảnh đến khi ghi mẫu lên canvas lần đầu. Để trống nếu không vẽ |

Các thời gian trên chồng lấn nhau. Không cộng các cột để tính tổng. Mốc đo không bao gồm phơi sáng camera hoặc thời gian màn hình thực sự phát sáng. Khi API cũ chỉ trả `vector`, hai cột suy luận và thời gian ngoài suy luận để trống.

`diagnostics.losses` chứa cặp thời gian và lý do như `no_face`, `eye_closed`, `eye_too_small`, `flat_crop`, `crop_outside`, `video_unavailable` hoặc `invalid_vector`. `diagnostics.skippedBusy` đếm các thông báo khung hình đã bị thay thế trong lúc chờ. Chúng không được đưa vào danh sách mất nhận diện. Quy tắc chấm điểm giữ nguyên.

`diagnostics.engine.provider` cho biết chế độ thực thi thực tế. Máy khách chỉ xử lý một yêu cầu tại một thời điểm. `threads` mô tả số luồng WASM của runtime.

## Chạy bản có thêm lựa chọn Máy chủ

Dùng môi trường Python có torch, torchvision, onnx và các phụ thuộc dưới đây. Checkpoint nằm ở checkpoints/binocular/p06/best.pth và không đi kèm Git.

```powershell
uv pip install -r src/api/requirements.txt
uv pip install onnx pytest httpx playwright
python src/api/export_model.py
python -m pytest src/api -q
python -m uvicorn main:app --app-dir src/api --host 127.0.0.1 --port 8791 --no-access-log
```

Trong terminal khác, chạy các lệnh sau. Mở http://127.0.0.1:5173.

```powershell
Set-Location src/frontend
npm.cmd ci
npm.cmd run build
python -m http.server 5173 --bind 127.0.0.1 --directory dist
```

Kiểm thử bản có tùy chọn Máy chủ bằng camera và landmarks giả lập, với API cục bộ.

```powershell
python -m playwright install chromium
python src/frontend/check.py http://127.0.0.1:5173
```

## Vận hành home-server

Bản công khai dùng `gaze-board` trên 127.0.0.1 cổng 8792 và `gaze-board-tunnel`. Dịch vụ dùng Python, FastAPI, Uvicorn, websockets trong môi trường sẵn có và SQLite tích hợp. Biến `ORIGINS` trong `~/gaze-mvp/origins.env` cho phép trang chính thức. Cập nhật dịch vụ hiện có bằng các lệnh sau.

```powershell
ssh home-server-remote 'mkdir -p ~/gaze-mvp/leaderboard ~/.config/systemd/user'
scp src/leaderboard/board.py home-server-remote:gaze-mvp/leaderboard/
scp src/deploy/gaze-board.service src/deploy/gaze-board-tunnel.service home-server-remote:.config/systemd/user/
ssh home-server-remote 'systemctl --user daemon-reload && systemctl --user enable --now gaze-board gaze-board-tunnel && systemctl --user restart gaze-board'
```

Giữ an toàn cả `~/.local/share/gazelab/leaderboard.sqlite3` và `signing.key` cùng thư mục, quyền 0600. Khóa dùng chung cho dịch vụ, không đưa vào Git hoặc Vercel. Khi sao lưu, dùng SQLite backup để bảo toàn rowid và lưu khóa ở nơi riêng tư. Khi phục hồi, dừng dịch vụ và khôi phục đúng cặp tệp. Không tạo lại các dòng từ CSV, xóa người chơi thủ công hoặc đánh lại rowid vì mã hồ sơ gắn với rowid.

Quick Tunnel đổi địa chỉ khi tiến trình tunnel khởi động lại. Lúc đó chạy lệnh sau từ máy đã liên kết Vercel để lấy địa chỉ bảng xếp hạng mới, kiểm tra kết nối và phát hành lại bản chỉ suy luận trên trình duyệt. Thao tác này công khai tệp p06 gốc. Nếu tunnel gián đoạn, chế độ luyện tập vẫn hoạt động.

```powershell
./src/deploy/frontend.ps1
```

Để kiểm thử độc lập, đặt URL giả trong lúc build. Kịch bản Playwright chặn mọi yêu cầu bảng xếp hạng và trả kết quả từ SQLite tạm thời.

```powershell
$env:GAZE_BOARD='https://test-only.trycloudflare.com'
npm.cmd --prefix src/frontend run build:static
Remove-Item Env:GAZE_BOARD
python -m pytest tests/test_leaderboard.py -q
python tests/check_leaderboard.py
```

### Dịch vụ suy luận tùy chọn cho benchmark

Hai dịch vụ systemd user đã bật tự khởi động, sử dụng tài khoản systemd user có linger. Backend nằm ở ~/gaze-mvp. Biến ORIGINS trong origins.env chứa https://gaze-lab-mvp.vercel.app. Chỉ cập nhật model khi đã xuất và đối chiếu ONNX thành công.

```powershell
ssh home-server-remote 'systemctl --user status gaze-api gaze-tunnel --no-pager'
scp src/api/main.py src/api/p06.onnx src/api/requirements.txt home-server-remote:gaze-mvp/
scp src/deploy/gaze-api.service home-server-remote:.config/systemd/user/
ssh home-server-remote 'cd ~/gaze-mvp && ./uv pip install -r requirements.txt && systemctl --user daemon-reload && systemctl --user restart gaze-api'
```

Quick Tunnel thay tên miền khi tiến trình cloudflared khởi động lại. Sau khi khởi động lại máy chủ hoặc tunnel, chạy lệnh dưới đây từ máy đã liên kết Vercel để kiểm tra API và build lại frontend với URL mới.

```powershell
./src/deploy/frontend.ps1 -WithBackend
```

Dùng tunnel có tên và hostname cố định nếu cần hoạt động liên tục. Khi chuyển domain hãy cập nhật connect-src trong frontend/vercel.json và truyền GAZE_API khi build. Không triển khai thư mục gốc dự án lên Vercel.







## Thử nghiệm chấm đỏ

Dùng hai nút ‹ và › để chuyển giữa ảnh tĩnh và ảnh động. Chế độ ảnh động tắt vùng nhìn trực tiếp theo mặc định. Mỗi chấm có đường kính 28 px, giữ mặc định 1 giây. Thanh kéo cho phép đặt từ 0,2 đến 2 giây/chấm theo bước 0,1 giây. Phiên lưu thời gian mỗi chấm trong `intervalMs` và dùng lại khi chọn Thử lại. Chấm đầu xuất phát gần tâm. Khoảng cách ngẫu nhiên giữa hai vị trí phụ thuộc thời gian mỗi chấm, tối đa 10% đường chéo ở 0,2 giây, 18% ở 1 giây và 24% ở 2 giây. Đồng hồ đổi chấm chạy độc lập với phản hồi suy luận. Với phiên vô hạn, chọn **Kết thúc và lưu** để chấm điểm.

- Mỗi chấm hiện trên màn hình được tính một lần vào mẫu số, kể cả chấm cuối bị dừng sớm và chấm không có mẫu. Tử số là số chấm có ít nhất một chuỗi mẫu hợp lệ cách tâm chấm tối đa 5% đường chéo màn hình trong ít nhất 150 ms. Mẫu nằm ngoài vùng, mất nhận diện mắt hoặc khoảng cách giữa hai mẫu trên 300 ms sẽ ngắt chuỗi. Thời gian được tính từ lúc thu mẫu, trước khi gửi API.
- Tỉ lệ trúng (Hit Rate) phụ thuộc các ngưỡng trên, độ trễ phản ứng và chất lượng tín hiệu. Đây là thông số thử nghiệm, không thay thế sai số góc của model.
- JSON lưu mảng targets (tọa độ chuẩn hóa, thời gian bắt đầu và kết thúc, số mẫu, thời gian nhìn liên tục dài nhất và kết quả), missing (thời điểm mất mẫu) và score.rate trong khoảng 0–1. Ảnh PNG đánh số thứ tự mục tiêu trên bản đồ nhiệt hoặc đường nhìn.
- Tab **Video phát lại** dựng WebM VP8 ở 30 khung hình/giây từ dữ liệu phiên ngay trên thiết bị. Có thể tua và tải video trên trình duyệt hỗ trợ WebCodecs và VP8. Không quay webcam hay âm thanh. Tối ưu cho phiên ngắn vì tệp video được dựng trong RAM.
- Chạy kiểm thử bằng `node --test src/frontend/targets.test.js` và `python src/frontend/check.py http://127.0.0.1:5173 --dots` với bản có tùy chọn Máy chủ. Dữ liệu giả lập chỉ dùng để kiểm tra chức năng.
