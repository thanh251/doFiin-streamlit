# Kiểm thử trực tiếp Google Chrome — 16/12/2026

Thao tác qua UI tại http://127.0.0.1:8501/, Google Chrome. Không tạo danh mục hoặc ghi giao dịch qua API/script. Backend dùng Alpaca IEX thật. Các giá khớp bên dưới là giá giả định do người kiểm thử nhập, không phải lịch sử giao dịch thật hoặc giao dịch gửi đến Alpaca. Mỗi danh mục bắt đầu 10.000 USD tiền mặt.

## Dữ liệu đã tạo và giữ lại

| Danh mục | Nhóm tài sản | Kịch bản đã thao tác | Phiên bản cuối |
|---|---|---|---|
| TEST 01 - Co phieu AAPL - Nam giu | Cổ phiếu AAPL | Mua 10 × 323,90 USD, phí 1 USD; giữ lại tiền mặt | 2 |
| TEST 02 - ETF QQQ - Mua tung dot | ETF cổ phiếu QQQ | Mua 2 × 630,08 rồi mua thêm 1 × 631; kiểm tra hai đợt và giá vốn | 3 |
| TEST 03 - Trai phieu TLT - Phong thu | ETF trái phiếu TLT | Mua 40 × 90; giữ phần lớn vốn bằng tiền mặt | 2 |
| TEST 04 - Vang GLD - Chot loi | ETF vàng GLD | Mua 5 × 400, bán 2 × 450; còn 3, tiền mặt 8.900, lãi đã chốt 100 USD | 3 |
| TEST 05 - Bat dong san VNQ - Can bang | ETF bất động sản VNQ | Mua 30 × 100; giữ tiền mặt | 2 |
| TEST 06 - Hang hoa DBC - Xoay vong | Quỹ hàng hóa DBC rồi cổ phiếu AAPL | Mua 100 DBC × 25, bán hết × 28; mua mới 2 AAPL × 323 | 4 |

Đã tìm QQQ/TLT/GLD/VNQ/DBC qua ô tìm Alpaca và chọn đúng mã. AAPL có sẵn trong danh sách đã xác minh. Sáu nhóm trên đều được tiếp cận bằng chứng khoán Mỹ do nguồn dữ liệu hiện tại hỗ trợ, không phải sáu thị trường giao dịch riêng.

## Chức năng đã xác nhận

- Tạo sáu danh mục, lưu và truy cập lại sau khi tải lại trang.
- Phiên mới mặc định chọn hai danh mục khi có đủ.
- Chọn toàn bộ, bỏ Default và so sánh đúng sáu TEST với Benchmark riêng.
- Chuyển chi tiết lần lượt cả sáu, đối chiếu tên và phiên bản cuối; không còn HTTP 500.
- Sổ giao dịch: NAV, tiền mặt, giá tham khảo/thời điểm Alpaca; xem trước không lưu, ghi giao dịch tạo phiên bản mới; mua thêm, bán một phần, bán hết và mua mã mới.
- Bán 101 DBC khi chỉ giữ 100: bị chặn với thông báo không đủ cổ phiếu. Sau đó bán đúng 100 thành công.
- Mua 999999 AAPL: bị chặn với thông báo không đủ tiền mặt. Không ghi giao dịch lỗi.
- Không cho sửa phân bổ đầu kỳ qua giao diện khi danh mục đã có giao dịch; mở xem lịch sử phiên bản.
- Tab Danh mục: so sánh, chi tiết vị thế; đổi biểu đồ so sánh sang 1 phút, giá AAPL sang 1 giây; biểu đồ hiệu suất riêng vẫn 1 ngày.
- Tab Rủi ro: mở các biểu đồ drawdown, biến động/beta 20 phiên, tương quan và phân phối; trường hợp một phiên báo thiếu dữ liệu.
- Tab Tín hiệu: trạng thái, MA, tín hiệu tài sản, lịch sử và độ rộng được hiển thị.
- Tab Yếu tố: beta/momentum, proxy, biểu đồ cuốn chiếu và heatmap được hiển thị khi có dữ liệu.
- Tab Kiểm thử: với TEST 02 chỉ một phiên, backtest bị chặn bằng thông báo chưa đủ lịch sử.
- Chọn riêng TEST 01 có 252 phiên: BUY_AND_HOLD chạy thành công (phí 10 bps, trượt giá 5 bps); MA_CROSSOVER chạy thành công (phí 15 bps, trượt giá 5 bps, tái cân bằng hàng tháng). Bảng kết quả xác nhận đúng tham số.
- Max Sharpe trên TEST 01 trả phương án với trần 80%; chưa áp dụng vào danh mục.

## Lỗi tìm thấy và đã sửa trong lượt này

1. HTTP 500 ở live comparison khi danh mục tiền mặt/mới có tập tín hiệu rỗng: trung bình rỗng tạo NaN không thể xuất JSON. Đã trả null khi chưa có tín hiệu và bảo vệ MA thiếu dữ liệu; kiểm tra lại trên sáu danh mục không còn lỗi. Có thêm regression test JSON strict cho danh mục tiền mặt một phiên.
2. Bỏ chọn danh mục đôi lúc không giữ trên Chrome: code ghi lại widget session state mỗi lần render. Đã chỉ cập nhật state khi thật sự cần loại ID không hợp lệ; xác nhận bỏ Default và chuyển sang kỳ 252 phiên của TEST 01 thành công.

## Chưa xác nhận hoặc giới hạn của lượt test

- Nút xuất sổ CSV được nhấn nhưng Chrome báo download canceled; chưa xác nhận tệp tải hoàn tất/nội dung CSV.
- Năm danh mục tạo hôm nay chỉ có một phiên. Khi so sánh sáu, kỳ chung chỉ một phiên: không đủ vẽ đường ngày nhiều điểm hoặc tính các chỉ số dài hạn. Đây không phải bộ lịch sử đa năm cho cả sáu cách đầu tư.
- Không chạy toàn bộ tổ hợp 6 danh mục × mọi tham số backtest/tối ưu; hai chiến lược thành công được kiểm tra trên TEST 01, thiếu dữ liệu trên TEST 02.
- Chưa kiểm tra mất mạng/Alpaca rate limit, tranh chấp giữa hai người ghi đồng thời, dữ liệu doanh nghiệp chia tách/cổ tức, hoặc mọi mức viewport.
- Các bảng và biểu đồ được kiểm tra qua UI, chưa đối soát độc lập toàn bộ công thức/chỉ số thị trường.
- Trong lúc thao tác có menu bị đóng/trạng thái cũ thoáng xuất hiện khi app đang rerun; chờ đúng trạng thái trước bước tiếp theo. Chưa kết luận nguyên nhân riêng cho mọi lần menu đóng.

Kết luận: đã đi qua các luồng chính và cả năm tab bằng Chrome, giữ lại sáu danh mục TEST để tiếp tục kiểm tra. Đây là báo cáo phạm vi đã thực hiện, không phải khẳng định mọi trường hợp của ứng dụng đều đạt.
