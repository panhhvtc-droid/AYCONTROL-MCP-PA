# Cài AYCONTROL-MCP-PA cho Codex và Google Antigravity

Copyright © 2026 Nguyễn Phương Anh - Sebeno · GPLv3 + điều khoản bổ sung

Claude Desktop cài bằng file `.mcpb`. Codex (trong app ChatGPT desktop, Codex CLI) và Google Antigravity
không đọc được `.mcpb`, nên dùng file cài `CAI-CHO-CODEX-ANTIGRAVITY.bat`.

## Cần có
- Windows, **Python 3.8+** (python.org, nhớ tick "Add python.exe to PATH"). Không cần cài thêm thư viện.
- Không cần mạng LAN hay thiết bị KNX: MCP chỉ tạo và sửa file `.a3z` trên máy.
- Giữ nguyên cấu trúc thư mục:
  ```
  AYCONTROL-MCP-PA\
    CAI-CHO-CODEX-ANTIGRAVITY.bat
    server\aycontrol_mcp.py
    tools\cai-dat-ai-khac.ps1
  ```

## Cài
1. Bấm đúp `CAI-CHO-CODEX-ANTIGRAVITY.bat`.
2. Chọn: `1` Codex · `2` Antigravity · `3` cả hai · `4` gỡ bỏ.
3. Chọn có bật **chế độ chỉ đọc** không (AI chỉ xem file, không ghi; nên bật khi mới dùng thử).
4. Nhập đường dẫn file `.a3z` mặc định (có thể bỏ trống, sau này nói với AI "mở file ...").
5. Script tự: tìm Python, chạy thử server, sao lưu file cấu hình cũ (`.bak-ngày-giờ`), thêm mục `aycontrol`.
6. Tắt hẳn Codex / Antigravity rồi mở lại. Hỏi: *"gọi ayc_info"*.

File cấu hình được sửa:
- Codex: `%USERPROFILE%\.codex\config.toml` (mục `[mcp_servers.aycontrol]`)
- Antigravity: `%USERPROFILE%\.gemini\config\mcp_config.json` (mục `mcpServers.aycontrol`)

## Cursor / Grok / AI khác
Thêm MCP stdio: lệnh `python`, tham số `<thư mục>\server\aycontrol_mcp.py`, biến môi trường `PYTHONIOENCODING=utf-8`
(tuỳ chọn `AYC_PROJECT=<file .a3z>`, `AYC_READONLY=1`). Mac/Linux: dùng `python3`.

## Dữ liệu
Sao lưu, nhật ký và danh sách file nằm ở `Documents\AYCONTROL-MCP-PA` (dùng chung với Claude).
Mỗi lần ghi đều có bản sao lưu và hoàn tác được bằng `ayc_undo`.

## Lưu ý
- Mới test kỹ với Claude. AI khác có thể gọi công cụ kém chính xác hơn: cho chạy khô (`dry_run`) trước khi ghi.
- Chạy bằng tay: `powershell -ExecutionPolicy Bypass -File tools\cai-dat-ai-khac.ps1 -Target codex -ReadOnly -NoPause`
