# Dashboard Streamlit + FastAPI

## Kiến trúc

- `streamlit_app.py`: bộ lọc, quản lý danh mục và điều phối 5 tab cố định.
- `dashboard/client.py`: HTTP client riêng cho mỗi Streamlit session và xử lý lỗi API. Dashboard mở trực tiếp vào một không gian danh mục local dùng chung.
- `dashboard/refresh.py`: cache snapshot theo bộ lọc/phiên bản và đồng bộ lịch sử mỗi 5 phút; polling live không tạo thêm analysis run.
- `app/dashboard_market.py`: một bộ nhận giá IEX dùng chung, kết hợp WebSocket với cache latest-trade để khởi tạo, định giá và tính chỉ số tạm tính.
- `dashboard/views.py`: biểu đồ Plotly, chỉ số, bảng và xuất CSV. Các tính toán tài chính do backend thực hiện.
- `app/dashboard_api.py`: entry point FastAPI không phục vụ React; loại các route Studio, bố cục và gói dịch vụ.
- `run_dashboard.py`: launcher local, khởi tạo DB khi cần và quản lý hai tiến trình.

Mã React gốc vẫn nằm trong `web/` để tham khảo. Không có bước build hoặc chạy React trong luồng dashboard mới.

## Nội dung 5 tab

| Tab | Chỉ số, biểu đồ và thao tác |
|---|---|
| Danh mục | Lợi suất kỳ, CAGR, chênh lệch benchmark, Sharpe; tăng trưởng chuẩn hóa cùng ngày gốc; tỷ trọng hiện tại có tiền mặt; sổ mua/bán, giá vốn và lãi/lỗ; bảng lợi suất, tỷ trọng cuối kỳ, beta, momentum và biến động từng mã; CSV; chỉnh tỷ trọng/vốn/ngày mua, tạo danh mục và lưu phiên bản; xem lịch sử phiên bản. |
| Rủi ro | Biến động năm hóa, max drawdown, beta và Sharpe; drawdown so benchmark, biến động và beta cuốn chiếu 20 phiên; ma trận tương quan; phân phối lợi suất ngày; cảnh báo tài sản chiếm trên 40% giá trị cuối kỳ. |
| Tín hiệu | Trạng thái MA ngắn/dài của danh mục; đồ thị MA, trạng thái từng mã, lịch sử đổi trạng thái và tỷ lệ mã có MA ngắn trên MA dài. |
| Kiểm thử | Buy and hold hoặc MA crossover; vốn, phí, slippage và tái cân bằng tháng; equity, drawdown, giao dịch, chi phí, giả định; thử tỷ trọng Max Sharpe với trần mỗi mã. |
| Yếu tố | Beta với benchmark, CAPM alpha năm hóa và momentum 12–1 tháng theo mã. Tự tải mở rộng: beta riêng với SPY/QQQ/IWM/VIX, beta/alpha cuốn chiếu với SPY, hiệu suất tương đối, heatmap beta 60 phiên, nguồn và phương pháp. |

Bộ lọc chung: chọn nhiều danh mục (tối đa 10 mỗi nhóm), benchmark, ngày bắt đầu/kết thúc, lãi suất phi rủi ro và MA ngắn/dài. Sidebar chỉ chứa bộ lọc; phía trên trang là nhóm danh mục so sánh, danh mục xem chi tiết và phần quản lý/tạo mới. Bảng và biểu đồ so sánh hiệu suất, drawdown, tín hiệu, beta/alpha xuất hiện trước phần chi tiết của danh mục được chọn.

Không có nút Chạy phân tích. Khi mở trang hoặc thay bộ lọc/phiên bản, hệ thống tự tính. Streamlit fragment cập nhật mỗi 5 giây khi phiên trình duyệt hoạt động. Một WebSocket IEX dùng chung nhận tick; REST latest-trade bổ sung lúc khởi tạo, cache tối đa 30 giây. Lịch sử theo ngày đồng bộ mỗi 5 phút; snapshot được giữ trong session để không ghi analysis run sau mỗi tick.

Giao dịch trong 120 giây và đúng ngày New York được dùng để tính lại điểm tạm tính của phiên hiện tại: lợi suất, CAGR, Sharpe, biến động, drawdown, beta/alpha, tương quan, tín hiệu MA, tỷ trọng và lợi suất từng mã. Mỗi tick thay điểm cùng ngày, không biến thành một phiên mới. Quote thiếu/già được đánh dấu; nếu không có quote mới, giữ kết quả lịch sử và hiển thị trạng thái rõ. Thời điểm giao dịch từng mã có trong phần giá mới nhất.

Các danh mục so sánh dùng đầu kỳ chung không sớm hơn ngày mua muộn nhất; biểu đồ căn cùng ngày và chuẩn hóa 100 trên các phiên giao nhau. Chỉ số phiên đang mở là tạm tính. Momentum 12–1 và proxy mở rộng sử dụng dữ liệu lịch sử theo phiên, tự cập nhật theo snapshot lịch sử. Backtest và tối ưu vẫn chạy theo bộ giả định khi người dùng yêu cầu; kết quả không được trình bày như tính toán live.

## Cấu hình

Launcher đọc `.env` nếu có. Không cần tạo `.env` để dùng SQLite local. Một số biến:

```dotenv
DOFIIN_API_PORT=8000
DOFIIN_UI_PORT=8501
```

Dashboard chỉ dùng nguồn Alpaca IEX; UI không có lựa chọn demo/Yahoo và API từ chối tạo phân tích bằng hai nguồn đó. Điền `ALPACA_API_KEY`, `ALPACA_API_SECRET` trong `.env` (file được Git bỏ qua), rồi khởi động lại backend. Không đưa khóa vào source hoặc Streamlit. Khi khóa sai hoặc nguồn lỗi, hiển thị lỗi và không tạo kết quả thay thế.

Luồng Alpaca chỉ dùng Alpaca. VIX không có trong IEX được ghi rõ là không có dữ liệu; không gọi Yahoo và không tạo VIX mô phỏng.

Dùng PostgreSQL bằng cách cấu hình `DATABASE_URL` và JWT secret riêng trong `.env`. Launcher không ghi đè `.env` hoặc tự chuyển dữ liệu giữa SQLite và PostgreSQL. File `.env.example` gốc có JWT placeholder cần thay trước khi dùng.

Có thể chạy riêng sau khi chuẩn bị DB bằng Alembic:

```bash
python -m uvicorn app.dashboard_api:create_app --factory --host 127.0.0.1 --port 8000
DOFIIN_API_URL=http://127.0.0.1:8000 streamlit run streamlit_app.py
```

## Phương pháp và giới hạn

- Ghi nhận giao dịch đã khớp do người dùng nhập, không đồng bộ tài khoản hoặc gửi lệnh giao dịch thật. USD và cổ phiếu Mỹ; chưa có nguồn dữ liệu hay quy tắc thị trường Việt Nam.
- 252 phiên/năm; danh mục mô hình dùng giá điều chỉnh, danh mục có sổ giao dịch dùng giá raw cùng số lượng thực và tiền mặt không sinh lãi. Chưa tự hạch toán cổ tức/chia tách; các sự kiện đó có thể làm sai kết quả nếu không được xử lý riêng. Dữ liệu theo phiên giao dịch do Alpaca trả về.
- Phân tích dùng đầu kỳ chung với benchmark, không trước ngày mua của mỗi profile. CAGR năm hóa có thể nhạy với khoảng thời gian ngắn. Không có nạp/rút vốn bên ngoài hoặc báo cáo TWR/MWR.
- Momentum 12–1 cần ít nhất 253 phiên lịch sử; thiếu dữ liệu hiển thị trống thay vì 0. Beta/alpha phụ thuộc benchmark và khoảng phân tích.
- Các beta proxy được tính riêng, không phải mô hình hồi quy đa yếu tố hoặc đóng góp nhân quả. VIX là thay đổi chỉ số biến động, không phải lợi suất một tài sản giao dịch. VIX không có từ Alpaca IEX nên để trống, không thay bằng nguồn khác.
- Backtest dùng tín hiệu phiên trước tại lần khớp giả lập tiếp theo; phí và slippage trên giá trị giao dịch, benchmark chưa trừ phí. Với sổ giao dịch, backtest/tối ưu là kịch bản trên phân bổ đang nắm giữ tại cuối kỳ, không phải báo cáo hiệu suất giao dịch thực.
- Max Sharpe chỉ là phương án cùng mẫu dựa trên dữ liệu quá khứ, không tự lưu hay áp dụng. Có thể vô nghiệm nếu tổng trần tỷ trọng không đủ vốn đã phân bổ; lỗi sẽ hiển thị. Nhập phương án vào bảng quản lý và lưu phiên bản mới nếu muốn sử dụng.
- API giới hạn 12 tài sản và 5 năm mỗi lần phân tích. Có giá giao dịch IEX live và chỉ số tạm tính trên chuỗi ngày; chưa có biểu đồ nến phút, stress test, VaR/CVaR hoặc hồi quy yếu tố cơ bản. Live và biểu đồ giây/phút hỗ trợ cả sổ giao dịch; số lượng và tiền mặt được phát lại theo thời điểm khớp. Live stream Basic giới hạn tối đa 30 mã cho tổng các danh mục đang theo dõi.
- Bản local không yêu cầu đăng nhập/tạo tài khoản. Mọi phiên trình duyệt dùng chung một workspace lưu trong DB, tách với tài khoản đã tạo trước đây. Entry point dashboard không cung cấp các route auth và từ chối chạy trong production. API gốc `app.main` vẫn giữ cơ chế tài khoản riêng.

## Kiểm tra

```bash
python -m pip install -e '.[dashboard,dev]'
python -m pytest
ruff check dashboard app/dashboard_api.py app/main.py streamlit_app.py run_dashboard.py tests/test_streamlit_dashboard.py
```

AppTest chạy giao diện Streamlit với FastAPI và DB test thực: mở trực tiếp không cần tài khoản, 5 tab, phân tích với provider được mock trong test, backtest, yếu tố, tối ưu tạo thêm danh mục, so sánh nhiều danh mục và đổi phiên bản tự cập nhật. Test live kiểm tra số liệu đổi theo quote, quote cũ/future không được gắn live, quote thiếu có nhãn partial, mỗi ngày chỉ có một điểm và cache không tạo run mới sau mỗi tick. Có kiểm tra refresh token và lỗi kết nối. Các test riêng PostgreSQL cần `TEST_DATABASE_URL` trỏ DB test.

## Tạo danh mục từ nguồn Alpaca

Workspace mới không tự tạo Default/Benchmark hoặc tỷ trọng mẫu. Launcher không chạy `app.seed`. Danh mục đã lưu từ trước được giữ nguyên như dữ liệu người dùng.

Form tạo/chỉnh danh mục dùng ô tìm mã/tên trên `/instruments/alpaca`, lấy master assets từ Alpaca và xác minh có giá IEX. Chọn tối đa 12 tài sản, xem tên/sàn/class do provider trả về và bảng giá tự cập nhật mỗi 5 giây ngay trước khi lưu. Danh mục chỉ lưu được khi backend xác minh tài sản trên Alpaca; không giới hạn vào danh sách mã mẫu.

`POST /dashboard/asset-quotes` cung cấp metadata Alpaca, giao dịch gần nhất, timestamp và trạng thái cũ/thiếu. Không có quote thì trả `null`, không điền 0, không tạo giá mẫu. Master assets và kiểm tra khả dụng có cache; giá nhận qua WebSocket IEX và REST latest-trade như phần trên. Tài sản không có giao dịch mới được đánh dấu, không thể cam kết mọi mã luôn có tick mới.

Tên danh mục, tỷ trọng, vốn, phí, lãi suất phi rủi ro và cửa sổ MA là đầu vào của người dùng/cấu hình phương pháp, không phải số liệu thị trường lấy từ Alpaca. Danh mục là mô hình do người dùng thiết kế, không tự nhập danh mục từ tài khoản môi giới. Các mã proxy của phương pháp yếu tố là cấu hình phân tích; giá dùng cho chúng vẫn lấy từ Alpaca.

## Độ chi tiết biểu đồ

Mỗi biểu đồ phù hợp có bộ chọn độc lập ngay tại biểu đồ, không có bộ chọn độ chi tiết chung:

| Biểu đồ | Lựa chọn | Mặc định |
|---|---|---|
| So sánh hiệu suất các danh mục | 1 ngày / 1 phút / 1 giây | 1 ngày |
| Hiệu suất danh mục đang xem | 1 ngày / 1 phút / 1 giây | 1 ngày |
| Giá tài sản đang chọn | 1 phút / 1 giây | 1 phút |
| So sánh drawdown các danh mục | 1 ngày / 1 phút / 1 giây | 1 ngày |
| Drawdown danh mục đang xem | 1 ngày / 1 phút / 1 giây | 1 ngày |

Lựa chọn được giữ riêng theo biểu đồ, kể cả khi đổi tab hoặc dữ liệu tự làm mới. Có thể đồng thời xem giá tài sản theo giây, hiệu suất theo phút và drawdown theo ngày. MA, biến động, beta cuốn chiếu, yếu tố và backtest giữ đơn vị phiên/ngày và giả định hiện có; không áp mốc giây lên chúng.

`dashboard/chart_controls.py` giữ trạng thái từng biểu đồ bằng khóa riêng và dùng chung dữ liệu cùng độ chi tiết trong một lượt cập nhật. Biểu đồ giá tài sản chỉ yêu cầu dữ liệu danh mục đang xem; các biểu đồ so sánh yêu cầu nhóm đã chọn. Lỗi tải dữ liệu một độ chi tiết không làm thay đổi lựa chọn hoặc dữ liệu ngày của biểu đồ khác.

- 1 giây: cửa sổ 15 phút gần nhất, từ historical trades IEX và buffer giao dịch WebSocket thật. Gom theo giây, nhãn cuối giây để không sử dụng giao dịch tương lai. Giây không có tick giữ giá đã biết tối đa 60 giây; thiếu sau đó để trống. Không nội suy giá ngày/phút thành giá giây.
- 1 phút: giá đóng cửa phút điều chỉnh, cửa sổ một ngày tính đến phiên mới nhất có dữ liệu; phút thiếu để trống. Ngoài phiên vẫn ghi rõ dữ liệu cũ.
- Tần suất cập nhật giao diện giữ 5 giây; đây là bộ chọn khoảng cách điểm dữ liệu, không phải tần suất redraw. Các thẻ chỉ số giữ kỳ phân tích ngày. Drawdown trong biểu đồ giây/phút tính từ đỉnh trong cửa sổ đó.

`POST /dashboard/chart-series` xác minh chủ sở hữu và nguồn Alpaca, lấy giá chung một lần cho các danh mục. Cache historical trades 30 giây, cộng tick WebSocket mới mỗi lần xem; cache phút 60 giây. Không gọi nguồn demo khi lỗi. Giới hạn hiện tại: giây/phút hỗ trợ mô hình tỷ trọng, chưa phát lại sổ giao dịch từ client khác.

## Danh mục thay đổi theo giao dịch

1. Chọn **Tạo danh mục → Sổ giao dịch (tiền mặt)**, nhập vốn và ngày khởi tạo theo New York.
2. Mở **Sổ giao dịch · Mua, bán và vị thế hiện tại**, tìm tài sản từ Alpaca. Có thể mua mã chưa từng có trong danh mục.
3. Nhập Mua/Bán, thời điểm khớp theo giờ Việt Nam, số lượng, giá khớp thực tế và phí. Giá Alpaca bên cạnh chỉ là tham khảo; không thay giá giao dịch quá khứ bằng giá hiện tại.
4. Xem trước rồi ghi giao dịch. Backend kiểm tra toàn bộ trình tự theo thời gian, không cho âm tiền hoặc bán quá số lượng. Mỗi lần lưu tạo phiên bản mới; phiên bản cũ vẫn giữ nguyên.
5. Tiền mặt, giá vốn bình quân gồm phí mua, lãi/lỗ đã chốt/chưa chốt và tỷ trọng cập nhật theo sổ. Báo cáo nhiều danh mục sử dụng từng đường nắm giữ riêng; tài sản mua sau không ảnh hưởng lịch sử trước lúc mua. Có xuất CSV.

Danh mục mô hình cũ được giữ lại với các vị thế đầu kỳ quy đổi từ phân bổ và giá raw Alpaca đầu tiên kể từ ngày khởi tạo. Giao dịch cũ chỉ có ngày được giả định khớp lúc 16:00 New York; giao dịch mới lưu thời điểm có múi giờ. Sau khi có sổ giao dịch, thay đổi vị thế qua mua/bán thay vì sửa phân bổ đầu kỳ. Chưa hỗ trợ nạp/rút vốn ngoài và TWR/MWR.

API: `GET /api/v1/portfolios/{id}/ledger`, `POST .../transactions/preview`, `PUT .../transactions` với `expected_version`. Trường `executed_at` xác định thời điểm áp dụng, `date` là ngày tương ứng tại New York. Giá thiếu được để trống, không tạo dữ liệu demo thay thế.

Phần so sánh mặc định chọn 2 danh mục nếu có đủ, benchmark chọn riêng. Có thể thêm/bớt mọi danh mục đã tạo, không giới hạn số danh mục ở giao diện/API; lựa chọn được giữ trong phiên khi tạo thêm danh mục. Giới hạn nguồn Alpaca (như số mã WebSocket) vẫn áp dụng.

## Thiết kế giao diện

Giao diện tham khảo bố cục investor của doFiin 2.0: nền trắng, thanh bên xám nhạt, chữ xanh đậm và tab chọn màu vàng kem. Bản này vẫn dùng Streamlit + FastAPI, giữ năm tab và các điều khiển danh mục/sổ giao dịch đang có. Style nằm tại `dashboard/theme.py` và `dashboard/assets/dashboard.css`; màu biểu đồ dùng chung một palette. Các trạng thái live/thiếu dữ liệu vẫn lấy từ backend.

Font Geist và Space Grotesk được đóng gói local (có subset tiếng Việt), không gọi dịch vụ font bên ngoài. Giấy phép font đi kèm trong `dashboard/assets/fonts/`. Bố cục có điều chỉnh cho màn hình hẹp và giữ focus bàn phím.

## Điều hướng và quản lý danh mục

Sidebar có sáu trang: **Quản lý danh mục / Hiệu suất / Rủi ro / Tín hiệu / Kiểm thử / Yếu tố**. Không còn hàng tab phân tích nằm ngang. Trang quản lý có tìm kiếm/chọn danh mục trong sidebar; nội dung chính chứa tạo/chỉnh phân bổ đầu kỳ, sổ giao dịch và sửa tên/mô tả, xem phiên bản. Các thao tác quản lý không xuất hiện trên trang phân tích.

Năm trang phân tích dùng chung bộ lọc tại sidebar: khoảng thời gian, benchmark, các danh mục so sánh, danh mục xem chi tiết và tham số nâng cao. Lựa chọn được giữ khi chuyển trang, kể cả đi qua trang quản lý. Mỗi trang chỉ dựng biểu đồ/chức năng của chính nó; các trang Hiệu suất/Rủi ro/Tín hiệu/Yếu tố tự cập nhật theo nhịp giá, Kiểm thử giữ thao tác chạy theo giả định. Workspace mới mở trang quản lý để tạo danh mục trước.

Nút **＋ Tạo danh mục** mở popup ngay trên trang quản lý (cả khi workspace trống). Tạo thành công đóng popup và chọn danh mục vừa tạo; Hủy hoặc nút đóng không tạo danh mục hay chuyển trang. Biểu mẫu tạo không hiển thị cố định trên trang.

## Tìm mã tài sản

Các ô tìm mã trong tạo/chỉnh danh mục và sổ giao dịch dùng dropdown autocomplete: gõ mã hoặc tên công ty, chờ gợi ý từ Alpaca rồi chọn kết quả. Không cần Apply/Enter để bắt đầu tìm. Trong popup tạo danh mục, mã được chọn tự thêm vào danh sách tài sản; trong sổ giao dịch, mã được chọn tự đặt làm tài sản giao dịch. Không có kết quả hoặc lỗi nguồn được hiển thị ngay dưới ô tìm kiếm.

Autocomplete dùng [streamlit-searchbox](https://github.com/m-wrzr/streamlit-searchbox), trễ 350 ms sau khi gõ để giảm số lần gọi; mỗi lượt hiển thị tối đa 20 kết quả. Tra cứu và API key ở backend, frontend chỉ nhận nhãn/mã định danh tài sản.

Nút **Bán** chỉ bật khi danh mục đang giữ số lượng dương của đúng mã được chọn. Chưa mua mã đó, đã bán hết hoặc chưa tải được vị thế thì nút Bán bị khóa và giao diện chuyển về Mua. Backend vẫn kiểm tra toàn bộ trình tự giao dịch để ngăn bán vượt số lượng.

Sidebar có nút **Thu gọn thanh bên / Mở rộng thanh bên**. Chế độ thu gọn giữ thanh icon 76px ở mép trái, ẩn tên mục và bộ lọc; vẫn chuyển trang bằng icon, tên trang hiển thị khi rê chuột. Mở rộng hiện lại bộ lọc và giữ nguyên lựa chọn. Trạng thái gọn/mở rộng được giữ khi chuyển trang trong phiên.


## Thời gian và màu biểu đồ

Mỗi biểu đồ có bộ chọn và trạng thái riêng, được giữ khi chuyển trang trong cùng phiên:

- Phút: mỗi điểm 1s, 3s, 10s, 30s hoặc 60s; khoảng xem 1/5/15 phút gần nhất.
- Giờ: mỗi điểm 1p, 5p, 15p, 30p hoặc 60p; khoảng xem 1 giờ, 4 giờ hoặc phiên gần nhất.
- Ngày, Tháng, Quý: lấy quan sát thực cuối mỗi kỳ trong khoảng phân tích chung. Kỳ hiện tại có thể chưa hoàn thành; không tạo timestamp tương lai.
- Giá tài sản, hiệu suất, so sánh hiệu suất và drawdown hỗ trợ đầy đủ. Chuỗi MA, beta, biến động, yếu tố và kiểm thử chỉ đổi cách hiển thị ngày/tháng/quý; cửa sổ tính toán vẫn theo phiên gốc.

Định giá danh mục thực hiện trên chuỗi gốc trước khi lấy mẫu, giữ tác động của các giao dịch nằm giữa hai mốc. Drawdown lấy từ đỉnh của chuỗi gốc, không bỏ qua đỉnh chỉ vì đổi độ chi tiết. Các điểm thiếu vẫn để trống. Chuỗi ngày/tháng/quý lấy từ snapshot Alpaca đã lưu và điểm chỉ số tạm tính mới nhất; giá tài sản theo ngày là lịch sử snapshot. Tốc độ cập nhật giao diện vẫn 5 giây, độc lập với độ chi tiết 1 giây.

Mở **Màu danh mục** trên trang phân tích để chọn màu bằng color picker. Màu gắn với ID danh mục (kể cả benchmark), áp dụng nhất quán cho đường danh mục ở hiệu suất, rủi ro và các biểu đồ chi tiết, giữ khi đổi trang hoặc đổi thứ tự so sánh. Tùy chọn này thuộc phiên Streamlit hiện tại; chưa lưu vào hồ sơ danh mục trong DB.
