# AYCONTROL-MCP-PA (beta)

**MCP cho ayControl** (app hiển thị KNX trên điện thoại, máy tính bảng): cho AI (Claude, Codex, Google Antigravity, Cursor…) **dựng file dự án ayControl (`.a3z`) từ địa chỉ nhóm KNX**: phòng, đèn bật/tắt, đèn dim DALI, rèm, cảnh, hiển thị trạng thái, section (tầng), nút hồng ngoại, camera.

[English](README.md) · Copyright © 2026 Nguyễn Phương Anh - Sebeno · GPLv3 + [điều khoản bổ sung](ADDITIONAL-TERMS.md)

> **Dự án không chính thức**, không liên quan tới easyMOBIZ mobile IT solutions GmbH. ayControl là thương hiệu của chủ sở hữu.
> AYCONTROL-MCP-PA đọc/ghi định dạng `.a3z` / `.a3p` của ayControl Editor **không được hãng công bố**, có thể đổi khi nâng cấp Editor. Luôn giữ bản sao lưu file gốc.

MCP chỉ làm việc với file, **không** điều khiển thiết bị hay nói chuyện với bus KNX. Bạn mở file kết quả bằng **ayControl Editor** rồi chuyển lên điện thoại.

## Quy trình

1. Tạo hoặc mở dự án: *"tạo file ayControl mới E:\Cong trinh\NhaA.a3z, IP KNX 192.168.1.10"* hoặc *"mở E:\Cong trinh\NhaA.a3z"*.
2. Đưa AI danh sách địa chỉ nhóm (CSV từ ETS, hoặc lấy từ MCP khác như KNX-MCP / SVS-MCP-PA). `ayc_plan_from_ga` đề xuất control (ghép địa chỉ lệnh + trạng thái, dimmer 1 bit + 8 bit, tên tiếng Việt, phòng gợi ý) **mà không ghi gì**.
3. Bạn xác nhận xong, AI tạo các phòng (`ayc_create_rooms`), section theo tầng, địa chỉ kết nối (IP nội bộ + DDNS).
4. Mở file bằng **ayControl Editor**, kiểm tra, chuyển lên điện thoại (Transfer → Wi-Fi).

## Cài đặt

| AI | Cách cài | Trạng thái |
|---|---|---|
| **Claude Desktop** | Tải `AYCONTROL-MCP-PA-x.y.z.mcpb` ở [Releases](../../releases) → *Settings → Extensions → Install extension*. Tuỳ chọn: file `.a3z` mặc định, chế độ chỉ đọc | Đã test |
| **Codex** / **Google Antigravity** | Tải mã nguồn (zip), chạy `CAI-CHO-CODEX-ANTIGRAVITY.bat`: `1` Codex · `2` Antigravity · `3` cả hai · `4` gỡ. Sau đó thoát hẳn app rồi mở lại | Bộ cài đã chạy trên Windows |
| Cursor, Grok, AI khác | Thêm MCP server kiểu stdio: lệnh `python`, tham số `<thư mục>/server/aycontrol_mcp.py`, biến môi trường `PYTHONIOENCODING=utf-8` (tuỳ chọn `AYC_PROJECT`, `AYC_READONLY=true`) | Cài tay |

Cần **Python 3.8+**, không cần cài thêm thư viện. Chi tiết: [`tools/HUONG-DAN-CODEX-ANTIGRAVITY.md`](tools/HUONG-DAN-CODEX-ANTIGRAVITY.md). macOS / Linux: cài tay kiểu stdio (chưa test trên máy thật).

## Tool (26)

| Nhóm | Tool |
|---|---|
| Dự án | `ayc_info`, `ayc_new`, `ayc_open`, `ayc_summary`, `ayc_set_connection`, `ayc_set_irtrans` |
| Đọc | `ayc_list_rooms`, `ayc_get_room`, `ayc_find`, `ayc_plan_from_ga` (không ghi) |
| Phòng | `ayc_create_room`, `ayc_create_rooms`, `ayc_replace_room`, `ayc_rename_room`, `ayc_delete_room`, `ayc_set_room_image`, `ayc_set_section`, `ayc_rename_section` |
| Control | `ayc_rename_control`, `ayc_set_address`, `ayc_delete_control` |
| An toàn | `ayc_backup`, `ayc_history`, `ayc_undo`, `ayc_diagnostics`, `ayc_fix_names` |

Loại control: `switch`, `dimmer` (DALI 1 bit + 8 bit), `blinds`, `scene`, `status` (hiển thị giá trị), `label`, `ir` (Irtrans), `camera` (RTSP / HTTP). Mỗi nhóm thành một trang điện thoại (tối đa 7 control kể cả dòng tiêu đề); bố cục máy tính bảng dọc / ngang tạo kèm.

## An toàn
- Mọi lần ghi đều sao lưu (`Documents/AYCONTROL-MCP-PA/backup/`) và hoàn tác được bằng `ayc_undo`. Tool ghi có `dry_run=true`; xoá cần `confirm=true`.
- `ayc_create_rooms` ghi tất cả phòng trong một lần: một phòng sai thì không ghi gì.
- `ayc_diagnostics` kiểm tra tham chiếu, ô vượt lưới, địa chỉ mồ côi và **tên địa chỉ trùng** (Editor không mở được file: *"Duplicate address name"*). `ayc_fix_names` sửa lỗi này; tên địa chỉ luôn kèm GA, vd `Đèn trần [1/0/3]`.
- Chế độ chỉ đọc ẩn mọi tool ghi.
- File `.a3z` chứa IP / DDNS của khách, đừng chia sẻ công khai.

## Đã test
- ayControl Editor **1.7.5.1** (định dạng profile phiên bản 9): file do MCP tạo mở được trong Editor; switch, dimmer, rèm, cảnh, hiển thị giá trị hiện đúng trên app Android.
- Bộ test giả lập: `python tests/test_mcp.py` (129 mục, JSON-RPC thật qua stdio, có ghi đồng thời và tên trùng) trên Python 3.8 và 3.13. Thử thêm trên file của bạn: `python tests/test_mcp.py a.a3z b.a3z`.
- Chưa test: gửi lệnh thật lên bus, công thức dimmer, bố cục máy tính bảng, IR / camera / section trên điện thoại (tính năng trả phí của ayControl).

## Giới hạn
- ayControl bản miễn phí chỉ cho 6 control (tiêu đề nhóm cũng tính) và giới hạn số profile; IR và camera cần gói trả phí.
- Chưa có trang điều hoà tự động (setpoint DPT 9, tốc độ gió).

## Phát triển
- Mã nguồn: `src/ayc.py` (định dạng file) + `src/mcp.py` (lớp MCP) → `python tools/build.py` ghép thành một file `server/aycontrol_mcp.py`.
- Đặt phiên bản: `python tools/dat-phien-ban.py <x.y.z> [dd/mm/yyyy]` (tự ghép lại). Đóng gói cho Claude: `npx @anthropic-ai/mcpb pack`.

## Góp ý
Báo lỗi, hỏi đáp: [Issues](../../issues). Ghi kèm phiên bản Editor / app, AI/model đang dùng và nội dung lỗi. **Không đính kèm file `.a3z` của khách** (có IP).
Lỗi bảo mật: xem [SECURITY.md](SECURITY.md). Liên hệ: panhhvtc@gmail.com

## Bản quyền
Copyright © 2026 Nguyễn Phương Anh - Sebeno. Phát hành theo **GNU GPLv3** ([LICENSE](LICENSE)) kèm [điều khoản bổ sung](ADDITIONAL-TERMS.md):
được dùng, sao chép, sửa đổi, phân phối lại theo GPLv3, nhưng **bắt buộc giữ nguyên dòng bản quyền**;
bản sửa đổi **không được mang tên AYCONTROL-MCP-PA** và phải ghi rõ là đã sửa đổi.
