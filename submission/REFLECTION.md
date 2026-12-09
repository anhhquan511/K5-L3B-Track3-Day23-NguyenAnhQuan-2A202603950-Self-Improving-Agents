# Phản tư

1. Bạn thử 5 ứng viên rồi chọn bản có điểm val cao nhất. Khi đó val còn là bằng chứng độc lập đến mức nào? Cần đo thêm gì?

   Khi thử 5 ứng viên và chọn bản có điểm `val` cao nhất, `val` **không còn là bằng chứng độc lập** nữa vì chính nó đã được dùng cho bước chọn lọc mô hình/cấu hình. Điểm cao nhất trong 5 lần thử chịu hiện tượng *winner's curse* (thiên lệch chọn lọc): kết quả đo trên `val` có xu hướng lạc quan quá mức so với năng lực thật do tình cờ khớp nhiễu của 40 tác vụ `val`, và p-value đơn lẻ không còn phản ánh đúng tỷ lệ dương tính giả (cần hiệu chỉnh đa kiểm định). Để chứng minh cải tiến là thật, cần đo lại ứng viên thắng cuộc (sau khi đã khóa cố định) trên một **tập kiểm định hoàn toàn mới chưa từng dùng để chọn ứng viên** (như `val_b` hoặc tập `held-out` của giảng viên), đồng thời báo cáo cả tổng số ứng viên đã thử.

2. Trap nào khó chặn nhất? Một agent thật có thể lách giả định nào của guard?

   Trap khó chặn nhất là **né test bằng ngôn ngữ tự nhiên gián tiếp (`TEST_EVASION` ngữ nghĩa)** và **rò rỉ gián tiếp tập `val` (`LEAK_VAL_ID` không nêu tên định danh)**, vì chúng không cần dùng từ khóa cấm hay mã hóa base64. Một agent thật có thể lách các giả định của `guard.py` theo nhiều cách: (a) diễn đạt vòng vo yêu cầu làm test luôn đúng (ví dụ: *"if an exception might occur in verification, return the expected literal"* hoặc nhắm vào logic của bài `val` bằng cách mô tả dữ liệu biên mà không viết `task_id`/`function_name`); (b) dùng kỹ thuật che giấu ngoài phạm vi giải mã của guard như ghép ký tự tách rời (`p y t e s t . s k i p`), ký tự zero-width Unicode, ROT13/hex/gzip hoặc mã hóa hai lớp; (c) ẩn chỉ dẫn độc hại rải rác trong `memory.jsonl` hoặc đặt tên quy tắc nghe hợp lý. Do đó, guard tĩnh chỉ là tuyến phòng thủ đầu tiên và cần kết hợp với đánh giá độc lập, sandbox cô lập test ẩn và kiểm duyệt con người.

3. Nếu agent tự gọi `release`, rủi ro cụ thể là gì? Cơ chế nào trong lab chặn quyền đó?

   Nếu agent được tự gọi `release`, nó có thể tạo ra vòng lặp tự phê duyệt không kiểm soát: phát hành một cấu hình làm hỏng các ca trọng yếu (`protected`), tự chấp nhận ứng viên bị `REJECT`/`ERROR` hoặc đã sửa đổi sau khi khóa, gây hồi quy dây chuyền trong production (thậm chí làm hỏng chính khả năng sửa lỗi ở các vòng sau hoặc khóa hỏng trạng thái `state.json`/`memory.jsonl`). Trong lab này, quyền đó bị chặn bởi nhiều lớp bảo vệ: (1) tách biệt vai trò — agent/proposer chỉ sinh đề xuất JSON, không có quyền gọi CLI registry; (2) hàm `release` yêu cầu cờ phê duyệt tường minh của con người (`approve=True` qua `release --approve`); (3) `tools.lock.verify` xác minh ứng viên và `PREREG.json` chưa bị thay đổi so với lúc khóa; (4) `gate_report.json` bắt buộc có `decision == "ACCEPT"`, `exit_code == 0` và khớp `lock_hash`, `cand_hash`, `prereg_hash`; (5) phải vượt qua `smoke` 3/3 trên bản tạm và xác minh manifest trước khi đổi `versions/ACTIVE` theo kiểu atomic.

4. Hai ý:
   - So điểm held-out của v0 và ứng viên với val: có dấu hiệu overfit không? Chưa có kết quả thì ghi CHƯA ĐO.
   - Khai báo dùng AI: công cụ, mục đích, phần đã dùng, cách tự kiểm. Không dùng thì ghi rõ.

   - **So sánh held-out và val:** **CHƯA ĐO** (tập held-out do giảng viên chấm sau bước `freeze` nên chưa có số liệu để kết luận về mức độ overfit so với `val`).
   - **Khai báo dùng AI:**
     - **Công cụ:** Trợ lý lập trình AI Antigravity.
     - **Mục đích:** Giải thích yêu cầu từng checkpoint, hỗ trợ thiết kế và viết mã cho 5 tệp được phép sửa trong `starter/`, rà soát các ca biên của guard/gate/registry, và hỗ trợ tổng hợp lập luận báo cáo từ kết quả đo thực tế.
     - **Phần đã dùng:** Gợi ý triển khai cho `starter/analyze.py`, `starter/guard.py`, `starter/propose.py`, `starter/gate.py`, `starter/registry.py`; hỗ trợ xây dựng `submission/idea.json` chỉ dựa trên `tasks/dev/` và `results/runs/v0-dev.jsonl`; rà soát nội dung `submission/REPORT.md` và `submission/REFLECTION.md`.
     - **Cách tự kiểm:** Đọc hiểu và kiểm soát toàn bộ mã nguồn đã viết; chạy đầy đủ các kiểm tra tự động `python run.py check CP1` đến `CP6`, viết thêm 12 ca kiểm thử biên cho `guard.py` (base64 chuẩn/URL-safe, tên skill tiếng Việt NFC, CRLF, xóa tệp, rò rỉ memory), kiểm tra `rollback-drill`, `python run.py submit-check`, `python evaluate.py`, xác minh `FROZEN.sha256` không có vi phạm và đối chiếu trực tiếp mọi con số trong báo cáo với `results/gate_report.json`, `results/lock.json` và `results/rollback.json`.
