# doFiin · Dashboard danh mục đầu tư

Dashboard Streamlit + FastAPI để quản lý nhiều danh mục cổ phiếu Mỹ, ghi nhận giao dịch mua/bán và so sánh hiệu suất, rủi ro, tín hiệu, chiến lược và yếu tố thị trường. Giá được lấy từ Alpaca IEX; giao diện và các chỉ số phù hợp tự cập nhật mỗi 5 giây khi có dữ liệu mới.

Bản dashboard local mở trực tiếp, không cần đăng nhập. Các phiên trình duyệt dùng chung một workspace lưu trong database; đây không phải dịch vụ nhiều người dùng có phân quyền hay ứng dụng gửi lệnh đến môi giới.

## Mục lục

- [Chức năng](#chức-năng)
- [Công nghệ và yêu cầu](#công-nghệ-và-yêu-cầu)
- [Chạy local](#chạy-local)
- [Quy trình sử dụng](#quy-trình-sử-dụng)
- [Dữ liệu và thời gian biểu đồ](#dữ-liệu-và-thời-gian-biểu-đồ)
- [Kiến trúc](#kiến-trúc)
- [Cấu hình](#cấu-hình)
- [Kiểm thử](#kiểm-thử)
- [Phương pháp và giới hạn](#phương-pháp-và-giới-hạn)
- [Xử lý sự cố](#xử-lý-sự-cố)
- [Các phiên bản khác và triển khai](#các-phiên-bản-khác-và-triển-khai)
- [Đóng góp và giấy phép](#đóng-góp-và-giấy-phép)

## Chức năng

- Tạo nhiều danh mục, sửa tên/mô tả, cấu hình vốn và xem lịch sử phiên bản; tạo mới bằng popup.
- Tìm mã hoặc tên công ty qua autocomplete lấy từ Alpaca, không dùng danh sách mã demo cố định.
- Ghi nhận mua/bán theo thời điểm khớp, số lượng, giá và phí; tính tiền mặt, giá vốn bình quân và lãi/lỗ đã chốt/chưa chốt.
- So sánh số lượng danh mục tùy chọn, mặc định hai danh mục nếu có đủ; benchmark được chọn riêng.
- Theo dõi lợi suất, CAGR, Sharpe, biến động, drawdown, beta/alpha, tương quan và tín hiệu MA.
- Backtest buy-and-hold hoặc MA crossover với phí/slippage; xem trước phương án phân bổ Max Sharpe.
- Chọn độ chi tiết riêng cho từng biểu đồ và màu riêng cho từng danh mục trong phiên.
- Xuất các bảng phân tích và sổ giao dịch CSV.

### Các trang

| Trang sidebar | Nội dung | Phạm vi danh mục |
| --- | --- | --- |
| **Quản lý danh mục** | Tạo/sửa, phân bổ đầu kỳ, mua/bán, vị thế và phiên bản | Một danh mục đang chọn |
| **Hiệu suất** | So sánh tăng trưởng, chỉ số tổng hợp, phân bổ và giá tài sản | Nhiều danh mục + chi tiết một danh mục |
| **Rủi ro** | So sánh drawdown, biến động, tương quan và các biểu đồ rủi ro | Nhiều danh mục + chi tiết một danh mục |
| **Tín hiệu** | Trạng thái tín hiệu các danh mục và đường MA | Nhiều danh mục + chi tiết một danh mục |
| **Kiểm thử** | Backtest theo giả định và xem trước Max Sharpe | Một danh mục đang chọn |
| **Yếu tố** | So sánh beta/alpha và phân tích proxy yếu tố | Nhiều danh mục + chi tiết một danh mục |

Sidebar thu gọn còn icon; bộ lọc, màu và lựa chọn biểu đồ được giữ khi chuyển trang trong phiên. Giao diện cố định phục vụ phân tích, không có Studio kéo thả trong luồng Streamlit.

## Công nghệ và yêu cầu

| Thành phần | Công nghệ |
| --- | --- |
| Runtime | Python 3.12+ |
| Dashboard | Streamlit, Plotly, pandas, streamlit-searchbox |
| Backend | FastAPI, Uvicorn, Pydantic |
| Dữ liệu ứng dụng | SQLAlchemy, Alembic; SQLite local hoặc PostgreSQL đã cấu hình |
| Phân tích | NumPy, pandas, SciPy |
| Dữ liệu thị trường | Alpaca REST và WebSocket IEX |
| Kiểm thử | pytest, FastAPI TestClient, Streamlit AppTest, Ruff |

Để dùng dashboard cần Python 3.12+, `pip`, `venv`, kết nối Internet và API key/secret Alpaca có quyền dữ liệu tương ứng. Node.js, Docker và PostgreSQL không bắt buộc nếu dùng launcher với SQLite local.

## Chạy local

### 1. Clone và cài thư viện

```bash
git clone https://github.com/thanh251/doFiin-streamlit.git
cd doFiin-streamlit
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-dashboard.lock
```

Trên Windows PowerShell, dùng `py -3.12 -m venv .venv` và `.venv\Scripts\Activate.ps1` thay cho hai lệnh tạo/kích hoạt môi trường. Có thể gọi trực tiếp `.venv\Scripts\python.exe` nếu không kích hoạt môi trường.

### 2. Cấu hình Alpaca

Tạo hoặc chỉnh `.env` tại thư mục gốc, điền hai giá trị của bạn:

```dotenv
ALPACA_API_KEY=<your-alpaca-api-key>
ALPACA_API_SECRET=<your-alpaca-api-secret>
```

Giữ `.env` ngoài Git. Chỉ backend đọc key; không đưa key vào Streamlit, trình duyệt hoặc frontend React.

Với workspace SQLite mới, hai biến trên là đủ cho luồng launcher. Không cần chép toàn bộ `.env.example`: tệp ví dụ đặt sẵn PostgreSQL và JWT placeholder dành cho cấu hình backend đầy đủ. Nếu `.env` đã có `DATABASE_URL` hoặc `JWT_SECRET`, launcher tôn trọng chúng; database phải truy cập được và JWT secret phải hợp lệ, dài ít nhất 32 ký tự, không bắt đầu bằng `CHANGE_ME`.

### 3. Khởi động

```bash
python run_dashboard.py
```

- Dashboard: [http://127.0.0.1:8501](http://127.0.0.1:8501).
- API docs: [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs).
- Health/readiness: `/health` và `/ready` trên API.
- `Ctrl+C` dừng cả Streamlit và FastAPI do launcher tạo.

Launcher kiểm tra cổng, đọc `.env`, chạy `alembic upgrade head`, khởi động FastAPI rồi đợi `/ready` trước khi mở Streamlit. Khi chưa có cấu hình database/JWT, nó tạo SQLite và secret riêng trong `.local-runtime/dashboard/`; dữ liệu được giữ qua các lần khởi động. Nếu đã chỉ định database, migrations được áp dụng lên database đó: kiểm tra đúng đích và sao lưu dữ liệu quan trọng trước khi chạy.

Workspace mới trống, không tự seed danh mục hay tài sản. Khi chưa có key Alpaca hợp lệ, giao diện có thể mở nhưng các thao tác cần dữ liệu thị trường sẽ báo lỗi.

## Quy trình sử dụng

1. Vào **Quản lý danh mục → ＋ Tạo danh mục**. Chọn mô hình tỷ trọng hoặc sổ giao dịch với tiền mặt; nhập tên, vốn và ngày khởi tạo.
2. Với mô hình tỷ trọng, tìm tài sản bằng dropdown Alpaca, chọn mã và nhập phân bổ. Giá mới nhất được hiển thị trước khi lưu.
3. Với sổ giao dịch, ghi **Mua/Bán**, thời điểm khớp theo giờ Việt Nam, số lượng, giá khớp và phí. Giá Alpaca cạnh biểu mẫu là giá tham khảo, không tự thay giá khớp lịch sử.
4. Backend kiểm tra trình tự giao dịch, tiền mặt và số lượng. Nút **Bán** bị khóa khi chưa nắm giữ mã; không cho bán vượt vị thế hoặc để âm tiền. Mỗi lần lưu tạo phiên bản mới.
5. Tạo thêm danh mục và chọn benchmark. Mở các trang phân tích, chọn nhóm so sánh, danh mục chi tiết, kỳ phân tích và tham số trong sidebar.
6. Đổi màu hoặc độ chi tiết ngay ở biểu đồ cần xem; tải CSV từ bảng tương ứng.

Hiệu suất/rủi ro/tín hiệu/yếu tố cập nhật theo dữ liệu đủ điều kiện. Backtest và tối ưu vẫn cần thao tác chạy theo giả định; chúng không được trình bày như kết quả giao dịch live. Để áp dụng phương án Max Sharpe, nhập lại tỷ trọng tại quản lý và lưu phiên bản mới.

## Dữ liệu và thời gian biểu đồ

Dashboard chỉ chấp nhận nguồn **Alpaca IEX**, không chuyển sang Yahoo hoặc giá mô phỏng khi lỗi. IEX phản ánh giao dịch trên IEX, không phải dữ liệu hợp nhất toàn bộ thị trường Mỹ. Trạng thái thiếu/cũ và thời điểm giao dịch được hiển thị; ngoài phiên không cam kết luôn có tick mới.

| Cấp xem | Độ chi tiết mỗi điểm | Khoảng xem |
| --- | --- | --- |
| **Phút** | 1s, 3s, 10s, 30s, 60s | 1, 5 hoặc 15 phút gần nhất |
| **Giờ** | 1p, 5p, 15p, 30p, 60p | 1 giờ, 4 giờ hoặc phiên gần nhất |
| **Ngày** | 1 ngày | Kỳ phân tích đã chọn |
| **Tháng** | Quan sát thực cuối tháng | Kỳ phân tích đã chọn |
| **Quý** | Quan sát thực cuối quý | Kỳ phân tích đã chọn |

Giá tài sản, hiệu suất và drawdown hỗ trợ các cấp xem phù hợp. MA, beta cuốn chiếu, biến động, yếu tố và backtest chỉ đổi hiển thị ngày/tháng/quý; cửa sổ tính toán vẫn theo phiên gốc. Mỗi biểu đồ có trạng thái riêng; chọn điểm 1 giây không làm tốc độ cập nhật giao diện nhanh hơn nhịp 5 giây.

Giá giây lấy từ trades lịch sử và buffer WebSocket thật, không nội suy từ giá ngày. Dữ liệu thiếu giữ trạng thái thiếu; quy tắc giữ giá tạm thời và cách lấy mẫu được mô tả trong [hướng dẫn Streamlit](docs/STREAMLIT.md). Định giá và drawdown tính trên chuỗi gốc trước khi lấy mẫu để giữ tác động giao dịch và đỉnh nằm giữa hai mốc.

Màu danh mục gắn với ID, giữ nhất quán giữa các biểu đồ trong phiên; chưa được lưu vào hồ sơ trong database. Dữ liệu lịch sử có cache riêng, nên nhịp làm mới giao diện không đồng nghĩa tạo analysis run mới sau mỗi tick.

## Kiến trúc

```text
Streamlit → FastAPI dashboard API → Database: danh mục, phiên bản, giao dịch, analysis run
                         ↓
                Alpaca REST / WebSocket IEX
                         ↓
             Phân tích lịch sử + định giá tạm tính
                         ↓
                 Biểu đồ / bảng / CSV
```

| Đường dẫn | Vai trò |
| --- | --- |
| `run_dashboard.py` | Launcher, SQLite/JWT local, migrations và quản lý hai tiến trình |
| `streamlit_app.py` | Trang quản lý và điều phối năm trang phân tích |
| `dashboard/` | API client, view, autocomplete, giao dịch, thời gian/màu biểu đồ, theme |
| `app/dashboard_api.py` | Entry point API cho workspace local dùng chung |
| `app/analytics/` | Dữ liệu giá, công thức, backtest, proxy yếu tố và live feed |
| `app/ledger*.py` | Sổ giao dịch, định giá và phân tích theo lịch sử vị thế |
| `app/chart_sampling.py` | Lấy mẫu các mốc thời gian từ quan sát thực |
| `app/models.py`, `migrations/` | Model database và Alembic |
| `tests/` | Kiểm thử phân tích, API, ledger và dashboard |
| `docs/` | Phương pháp, hướng dẫn và tài liệu bàn giao |
| `web/`, `edge/` | Frontend React và bản Cloudflare cũ; không cần cho dashboard Streamlit |

API dùng prefix `/api/v1`; các route dashboard bổ sung gồm `POST /api/v1/dashboard/live`, `/dashboard/asset-quotes` và `/dashboard/chart-series` dưới cùng prefix. Các route danh mục/sổ giao dịch nằm trong `/api/v1/portfolios`. Xem contract khi chạy tại `/docs` hoặc [OpenAPI trong repo](docs/openapi.json); các route dashboard mới nên đối chiếu với API đang chạy.

## Cấu hình

| Biến | Vai trò / mặc định trong launcher |
| --- | --- |
| `ALPACA_API_KEY`, `ALPACA_API_SECRET` | Bắt buộc cho dữ liệu thị trường; không có giá thay thế khi xác thực thất bại |
| `DOFIIN_API_PORT` | Cổng FastAPI, mặc định `8000` |
| `DOFIIN_UI_PORT` | Cổng Streamlit, mặc định `8501`; phải khác cổng API |
| `DATABASE_URL` | Nếu thiếu, launcher dùng `.local-runtime/dashboard/dashboard.db`; có thể chỉ định PostgreSQL |
| `JWT_SECRET` | Nếu thiếu, launcher tạo và giữ secret local; cấu hình thủ công phải đạt yêu cầu validator |
| `COOKIE_SECURE` | Launcher mặc định `false` khi biến chưa được đặt; phù hợp HTTP local |
| `APP_ENV` | Mặc định `development`; entry point dashboard từ chối `production` |
| `DOFIIN_API_URL` | Khi chạy Streamlit riêng, trỏ tới URL gốc API; launcher tự đặt theo cổng API |

Ví dụ chạy hai dự án cùng lúc: đặt `DOFIIN_UI_PORT=8504` trong `.env` nếu 8501 đã có ứng dụng khác sử dụng. Đổi key/cấu hình backend cần khởi động lại để áp dụng.

## Kiểm thử

Cài phần phát triển trong môi trường ảo, rồi chạy tại root:

```bash
python -m pip install -e '.[dashboard,dev]'
python -m pytest
python -m ruff check dashboard app/dashboard_api.py app/main.py streamlit_app.py run_dashboard.py tests/test_streamlit_dashboard.py
```

Tests bao gồm công thức, API, phiên bản/concurrency, sổ mua/bán, giá live cũ/thiếu, lấy mẫu biểu đồ, màu, điều hướng và trạng thái Streamlit. Các test dùng provider giả lập để xác minh hành vi; không thay thế kiểm tra quyền truy cập dữ liệu Alpaca thật.

Test PostgreSQL cần `TEST_DATABASE_URL` trỏ đến **database test riêng**, không dùng database đang chứa danh mục: fixture tạo rồi xóa schema test. Các test còn lại có thể chạy với SQLite. Cấu hình [GitHub Actions](.github/workflows/tests.yml) có job PostgreSQL và build frontend React; đây là cấu hình CI trong repo, không phải xác nhận lần chạy mới nhất đã thành công.

## Phương pháp và giới hạn

- Cổ phiếu Mỹ, đơn vị USD; không có nguồn giá/quy tắc thị trường Việt Nam và không gửi lệnh giao dịch thật.
- Mỗi lần phân tích tối đa 12 tài sản, khoảng dữ liệu tối đa 5 năm. Không giới hạn số danh mục so sánh ở giao diện, nhưng giới hạn tài nguyên và nguồn vẫn áp dụng; live feed được thiết kế theo giới hạn Basic tối đa 30 mã.
- Các chỉ số năm hóa dùng 252 phiên/năm. So sánh căn kỳ chung không trước ngày khởi tạo muộn nhất và dùng benchmark tương ứng.
- Danh mục tỷ trọng dùng giá điều chỉnh; sổ giao dịch định giá bằng giá raw, số lượng và tiền mặt thực theo các giao dịch đã nhập. Tiền mặt không sinh lãi; chưa tự hạch toán cổ tức/chia tách.
- Chưa hỗ trợ nạp/rút vốn ngoài, báo cáo TWR/MWR, VaR/CVaR hay stress test. Các proxy yếu tố không phải hồi quy đa yếu tố hoặc giải thích nhân quả; VIX không có từ IEX được để thiếu.
- Backtest/tối ưu của danh mục có sổ là kịch bản theo phân bổ hiện tại, không phát lại hiệu suất của toàn bộ lịch sử giao dịch. Max Sharpe là ước lượng cùng mẫu, có thể vô nghiệm và chưa kiểm định ngoài mẫu.
- Workspace local dùng chung và không xác thực; không mở entry point này công khai. Các tài khoản/luồng auth cũ thuộc `app.main`, không phải cơ chế bảo vệ bản dashboard.

Chi tiết công thức, thời điểm định giá và giới hạn dữ liệu: [docs/STREAMLIT.md](docs/STREAMLIT.md).

## Xử lý sự cố

| Hiện tượng | Cách kiểm tra |
| --- | --- |
| Cổng đang được sử dụng | Đổi `DOFIIN_API_PORT` / `DOFIIN_UI_PORT`; hai cổng không được trùng nhau |
| Lỗi database khi khởi động | Kiểm tra `DATABASE_URL` đang được đặt; launcher sẽ dùng DB đó thay vì SQLite mặc định |
| JWT placeholder không hợp lệ | Thay giá trị placeholder bằng secret riêng đủ dài; không commit secret |
| Không tìm được tài sản / không có giá | Kiểm tra key/secret, kết nối và quyền dữ liệu Alpaca; xem trạng thái lỗi thay vì chờ dữ liệu demo |
| Giá không thay đổi | Kiểm tra thời điểm giao dịch, phiên giao dịch và trạng thái cũ/thiếu; IEX không luôn có tick cho mọi mã |
| Chưa thấy so sánh | Tạo danh mục/benchmark, chọn danh mục cần xem và kỳ có đủ dữ liệu chung |
| Số liệu giây khác thẻ chỉ số | Biểu đồ dùng cửa sổ đang chọn; thẻ chỉ số vẫn theo kỳ phân tích ngày |
| Bán bị khóa | Mua/ghi nhận vị thế của đúng mã trước; backend còn kiểm tra thời điểm và số lượng bán |

## Các phiên bản khác và triển khai

Repo còn có `app.main`, `web/`, `edge/`, `Dockerfile`, `compose.yaml` và các launcher Windows của phiên bản web trước. Chúng không phải đường chạy dashboard hiện tại; đặc biệt Docker/Compose khởi động `app.main` và có cấu hình seed, không khởi chạy Streamlit.

- [Tài liệu React/Cloudflare lưu từ README cũ](docs/LEGACY_WEB.md): giữ thông tin setup và cấu hình lịch sử, cần kiểm tra lại trước khi dùng.
- [Hướng dẫn Windows của phiên bản web](docs/LOCAL_WINDOWS.md).
- [Phạm vi demo web](docs/DEMO_1.md) và [hướng dẫn frontend](docs/FRONTEND_HANDOFF.md).
- [Quy tắc thời gian biểu đồ](docs/CHART_WINDOWS.md) và [ghi chép kiểm thử tay](docs/qa/MANUAL-CHROME-2026-12-16.md).

Chưa có cấu hình triển khai production được xác nhận cho entry point dashboard Streamlit dùng chung; không xem cấu hình Docker/Cloudflare cũ là bằng chứng bản này đã triển khai đầy đủ.

## Đóng góp và giấy phép

Khi thay đổi phương pháp tính hoặc dữ liệu, cập nhật test và tài liệu tương ứng. Không commit `.env`, API key, database, `.local-runtime/`, venv, model/cache hoặc dữ liệu người dùng.

Repo chưa có tệp giấy phép chung cho mã nguồn. Giấy phép font Geist và Space Grotesk nằm trong [dashboard/assets/fonts](dashboard/assets/fonts); các dependency có điều khoản riêng.
