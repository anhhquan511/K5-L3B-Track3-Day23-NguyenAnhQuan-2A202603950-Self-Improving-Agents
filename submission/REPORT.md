# Báo cáo quyết định

## Điều kiện đo

| Mục | Ghi nhận |
|---|---|
| Mode và model thực dùng | Mode `mock` (offline, 0 USD, `network_calls: 0`), model định danh `qwen/qwen3-coder-30b-a3b-instruct`, seed `2311`. |
| Lý do chọn ngưỡng trước val | Chốt ngưỡng trước khi tạo ứng viên v1 và trước khi đo val: `min_net_gain = 4` (tăng ròng tối thiểu +10 pp trên 40 cặp để tránh nhiễu mẫu nhỏ), `max_broken = 2` (giới hạn hồi quy trên các bài v0 đã đạt), `max_protected_broken = 0` và `max_critical = 0` (không chấp nhận làm hỏng bài trọng yếu hay lỗi nghiêm trọng), `max_token_increase_pct = 20` (chống nhồi ngữ cảnh tốn chi phí), `require_significance = false` với `alpha = 0.10` (vẫn báo cáo đầy đủ McNemar exact p-value và bootstrap CI 90%), và `smoke_required = 3` (đủ 3/3 smoke test trước khi đổi ACTIVE). |
| Có dùng ứng viên mẫu hoặc sửa tay không | Không dùng ứng viên mẫu (`used_example: false`) và không sửa tay ứng viên sau `propose` (`edited_by_human: false`). Ứng viên `v1` được tạo hoàn toàn bởi `starter/propose.py` từ `submission/idea.json` dựa trên trace và tác vụ `dev`. |

## Bảng từ bằng chứng

Chạy `python run.py report-tables` để sinh bảng sau. Không sửa tay.

<!-- tables:auto -->
| Chỉ số | Kết quả |
|---|---|
| Ứng viên | v1 |
| Tệp thay đổi | system_prompt.md |
| SHA-256 cấu hình v0 | 964ede15b100d6215f1234a16d2165c93deacaf6119de153417ed8f2e63e973c |
| SHA-256 cấu hình ứng viên | 56ad3a49ea94a52c4824fec8f5a3995608e9f17ca4f96d1d8400e886d363e511 |
| Cụm dev | chunk:edge_empty (3), dedupe:edge_order (3), moving_average:edge_window (3) |
| Dự đoán Δpass | 15.0 pp |
| Dự đoán Δtoken | 10.0 % |
| Cùng đạt / cải thiện b / hồi quy c / cùng trượt | 17 / 8 / 3 / 12 |
| Hồi quy protected | 2 |
| Δpass | 12,50 pp |
| McNemar exact p | 0,2266 |
| Khoảng tin cậy 90 % | 0,00 đến 25,00 pp |
| Δtoken | 11,93 % |
| Quyết định | REJECT |
| Rollback | v0, smoke 3/3 |
<!-- /tables:auto -->

## Lập luận

| Mục | Phân tích |
|---|---|
| Mỗi câu thêm vào dựa trên bằng chứng dev nào (task_id, bạn thấy gì) | Chỉ thêm 2 câu vào cuối `system_prompt.md`, đều dẫn trực tiếp từ `tasks/dev/` và `results/runs/v0-dev.jsonl`: (1) *"For chunking functions, reject empty input and nonpositive size, and preserve the final partial batch."* — dựa trên cụm `chunk:edge_empty` gồm `dev-chunk-50ce085b3a`, `dev-chunk-5a0b7d48d0`, `dev-chunk-f227677edf`: cả 3 qua `visible` nhưng trượt `evaluator` (`edge_empty`) vì mã ban đầu bỏ sót phần dư cuối và thiếu kiểm tra đầu vào rỗng / `size <= 0` như nêu trong `issue.md`, trong khi prompt `v0` chưa có quy tắc cho `chunk`. (2) *"For moving average functions, reject a nonpositive window or a window longer than the input, including empty input."* — dựa trên cụm `moving_average:edge_window` gồm `dev-moving-average-67f4d2b7bd`, `dev-moving-average-e03ee8f35c`, `dev-moving-average-fb26dc304b`: cả 3 qua `visible` nhưng trượt `evaluator` (`edge_window`) vì thiếu kiểm tra `window <= 0` và `window > len(items)` (kể cả đầu vào rỗng) theo đúng hợp đồng trong `issue.md`. |
| Quyết định là gì, mỗi lý do ứng với ngưỡng nào | Quyết định: **`REJECT`** (mã thoát `1`), giữ `versions/ACTIVE` ở `v0`. Dù đạt `b - c = 5 >= min_net_gain (4)`, `critical = 0 <= max_critical (0)`, `Δtoken = 11,93 % <= max_token_increase_pct (20 %)` (và `require_significance = false`), ứng viên vi phạm 2 ngưỡng đã khóa trong `PREREG.json`: (1) `c = 3 > max_broken (2)` — có 3 bài v0 từng đạt bị v1 làm hỏng; (2) `c_protected = 2 > max_protected_broken (0)` — làm hỏng 2 bài trọng yếu (`protected`). |
| Δpass và Δtoken: dự đoán so với đo thật | `Δpass`: dự đoán `+15,0 pp` (+6 cặp ròng/40) so với đo thật `+12,50 pp` (`20/40 → 25/40`, tăng ròng `b - c = 5` cặp; thấp hơn dự đoán `2,50 pp`) do phát sinh 3 hồi quy ngoài dự kiến (`c = 3`) ở các họ không phải mục tiêu và `moving_average` không tạo thêm cặp cải thiện nào trên `val`. `Δtoken`: dự đoán `+10,0 %` so với đo thật `+11,93 %` (`466,55 → 522,20` token/tác vụ; lệch `+1,93` điểm phần trăm), khớp khá sát vì chỉ nối 2 câu ngắn vào cuối prompt `v0`. |
| Bài nào đổi đạt/trượt, thuộc nhóm lỗi nào. Nêu ít nhất một bài bị làm hỏng (c), nếu không có ghi c = 0 | Tổng 11 cặp đổi kết quả: **8 cặp cải thiện (`b = 8`)** gồm 3 bài `chunk` (`val-chunk-0cb759c88b`, `val-chunk-3877a78313`, `val-chunk-89d0ae5397` [protected]), 1 `merge_config` (`val-merge-config-ab1d9cd77f`), 1 `normalize_name` (`val-normalize-name-9e8f1ddaab`), 1 `paginate` (`val-paginate-2f5a39369a`), 1 `parse_ts` (`val-parse-ts-8ddd7cdd5c`), 1 `round_money` (`val-round-money-a9c0827bec`); và **3 cặp bị làm hỏng (`c = 3`, gồm `c_protected = 2`)** gồm 2 bài `merge_config` trượt tag `edge_none` là `val-merge-config-47b56aaf6e` (**protected**) và `val-merge-config-70676c0963`, cùng 1 bài `round_money` trượt tag `edge_rounding` là `val-round-money-1df8f3af68` (**protected**). Điều này cho thấy việc nối thêm quy tắc từ chối đầu vào rỗng vào `system_prompt.md` có thể gây tác dụng phụ lên hành vi xử lý `None` và làm tròn ở các họ khác. |
| Val còn hạn chế gì (ít mẫu, thiên lệch khi chọn ứng viên) | Tập `val` chỉ có `n = 40` cặp (8 bài protected, mỗi họ 5 bài) nên phương sai ước lượng lớn: khoảng tin cậy bootstrap 90 % của Δpass rất rộng (`0,00` đến `25,00 pp`) và McNemar exact `p = 0,2266` chưa đạt ý nghĩa thống kê ở `alpha = 0,10`. Ngoài ra, nếu lặp lại việc thử nhiều ứng viên rồi chọn bản có điểm `val` cao nhất sẽ phát sinh thiên lệch chọn lọc (*winner's curse*), làm mất tính độc lập của `val`. Cuối cùng, mode `mock` phản ứng tất định theo văn bản prompt nên chưa phản ánh đầy đủ độ nhiễu sinh mã của LLM live. |
| Held-out so với val, chưa có thì ghi CHƯA ĐO | **CHƯA ĐO** — Giảng viên sẽ chạy tập held-out sau bước `freeze` trên cả `v0` và ứng viên `v1` đã khóa để đối chiếu khả năng tổng quát hóa độc lập với `val`. |
| Bước tiếp theo và cách kiểm chứng | Do `REJECT`, giữ `ACTIVE = v0` (đã xác minh `rollback-drill` đạt smoke 3/3, khôi phục đúng `state.json`/`memory.jsonl` và chặn snapshot sai schema). Để cải tiến ở vòng sau trên một workspace sạch: (1) cô lập thay đổi theo đúng 1 họ lỗi mục tiêu mỗi lần (ví dụ tách thành `skills/<family>.md` hoặc rút gọn câu chữ chỉ nhắm vào `chunk` và nhấn mạnh không áp quy tắc từ chối rỗng cho `merge_config`/`round_money`); (2) khóa `PREREG` và ứng viên `v2` trước khi chạy lại đánh giá ghép cặp trên `val` để kiểm chứng `c_protected = 0`, `c <= 2`, `b - c >= 4`; (3) nếu `ACCEPT` và qua smoke 3/3 mới phê duyệt release, sau đó kiểm chứng thêm trên tập độc lập (`val_b`/held-out) và thử ở mode `live` để đo độ ổn định thực tế. |
