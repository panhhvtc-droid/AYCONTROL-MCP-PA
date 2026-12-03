# AYCONTROL-MCP-PA (beta)

**MCP server for ayControl** (KNX visualization app for phones and tablets) – lets an AI assistant (Claude, Codex, Google Antigravity, Cursor, …) **build the ayControl project file (`.a3z`) from KNX group addresses**: rooms, lights, DALI dimmers, blinds, scenes, status displays, sections (floors), IR buttons and cameras.

[Tiếng Việt](README.vi.md) · Copyright © 2026 Nguyễn Phương Anh - Sebeno · GPLv3 + [additional terms](ADDITIONAL-TERMS.md)

> **Unofficial project.** Not affiliated with or endorsed by easyMOBIZ mobile IT solutions GmbH. ayControl is a trademark of its owner.
> AYCONTROL-MCP-PA reads and writes the **undocumented** `.a3z` / `.a3p` project format of the ayControl Editor, which may change with Editor updates. Always keep a backup of the original file.

It works on files only: it does **not** control devices or talk to the KNX bus. You open the result in **ayControl Editor** and transfer it to the phone.

## Workflow

1. Create or open a project: *"create a new ayControl file E:\Projects\NhaA.a3z, KNX IP 192.168.1.10"* or *"open E:\Projects\NhaA.a3z"*.
2. Give the AI your group-address list (ETS CSV, or from another MCP such as KNX-MCP / SVS-MCP-PA). `ayc_plan_from_ga` proposes controls (pairs command + status addresses, 1-bit + 8-bit dimmers, Vietnamese names, suggested rooms) **without writing anything**.
3. After you confirm, the AI creates the rooms (`ayc_create_rooms`), sections per floor, connection addresses (local IP + DDNS).
4. Open the file in **ayControl Editor**, check it, transfer to the phone (Transfer → Wi-Fi).

## Installation

| AI app | How to install | Status |
|---|---|---|
| **Claude Desktop** | Download `AYCONTROL-MCP-PA-x.y.z.mcpb` from [Releases](../../releases) → *Settings → Extensions → Install extension*. Options: default `.a3z` file, read-only mode | Tested |
| **Codex** / **Google Antigravity** | Download the source zip, run `CAI-CHO-CODEX-ANTIGRAVITY.bat`: `1` Codex · `2` Antigravity · `3` both · `4` uninstall. Then quit and reopen the app | Installer tested on Windows |
| Cursor, Grok, others | Add a stdio MCP server: command `python`, argument `<folder>/server/aycontrol_mcp.py`, env `PYTHONIOENCODING=utf-8` (optional `AYC_PROJECT`, `AYC_READONLY=true`) | Manual |

Requires **Python 3.8+**, standard library only. Details: [`tools/HUONG-DAN-CODEX-ANTIGRAVITY.md`](tools/HUONG-DAN-CODEX-ANTIGRAVITY.md). macOS / Linux: manual stdio setup (not tested on real machines).

## Tools (26)

| Group | Tools |
|---|---|
| Project | `ayc_info`, `ayc_new`, `ayc_open`, `ayc_summary`, `ayc_set_connection`, `ayc_set_irtrans` |
| Read | `ayc_list_rooms`, `ayc_get_room`, `ayc_find`, `ayc_plan_from_ga` (no write) |
| Rooms | `ayc_create_room`, `ayc_create_rooms`, `ayc_replace_room`, `ayc_rename_room`, `ayc_delete_room`, `ayc_set_room_image`, `ayc_set_section`, `ayc_rename_section` |
| Controls | `ayc_rename_control`, `ayc_set_address`, `ayc_delete_control` |
| Safety | `ayc_backup`, `ayc_history`, `ayc_undo`, `ayc_diagnostics`, `ayc_fix_names` |

Control types: `switch`, `dimmer` (DALI 1-bit + 8-bit), `blinds`, `scene`, `status` (value display), `label`, `ir` (Irtrans), `camera` (RTSP / HTTP). Each group becomes one phone page (max. 7 controls incl. the title); tablet portrait / landscape layouts are generated too.

## Safety
- Every write is backed up (`Documents/AYCONTROL-MCP-PA/backup/`) and can be undone with `ayc_undo`. Write tools accept `dry_run=true`; deletes need `confirm=true`.
- `ayc_create_rooms` writes all rooms in one step – if one room is invalid, nothing is written.
- `ayc_diagnostics` checks references, grid overflow, orphan addresses and **duplicate address names** (the Editor refuses such files: *"Duplicate address name"*). `ayc_fix_names` repairs them; address names always include the GA, e.g. `Ceiling light [1/0/3]`.
- Read-only mode hides every write tool.
- The `.a3z` file contains the customer's IP / DDNS addresses – do not share project files publicly.

## Tested
- ayControl Editor **1.7.5.1** (profile format version 9): files created by the MCP open in the Editor; switch, dimmer, blinds, scene and value-display controls shown correctly on the Android app.
- Simulator test suite: `python tests/test_mcp.py` (129 checks, real JSON-RPC over stdio, incl. concurrent writes and duplicate names) on Python 3.8 and 3.13. Optional regression on your own files: `python tests/test_mcp.py a.a3z b.a3z`.
- Not tested yet: sending commands to the bus, the dimmer formula, tablet layouts, IR / camera / sections on the phone (paid ayControl features).

## Known limitations
- The free ayControl version allows only 6 controls (group titles count too) and a limited number of profiles; IR and camera need a paid package.
- No automatic climate page yet (setpoint DPT 9, fan speed).

## Development
- Sources: `src/ayc.py` (file format) + `src/mcp.py` (MCP layer) → `python tools/build.py` builds the single-file `server/aycontrol_mcp.py`.
- Set version: `python tools/dat-phien-ban.py <x.y.z> [dd/mm/yyyy]` (also rebuilds). Pack for Claude: `npx @anthropic-ai/mcpb pack`.

## Feedback
Bug reports and questions: [Issues](../../issues). Please include the Editor / app version, AI app/model and the error text. **Do not attach customer `.a3z` files** (they contain IP addresses).
Security problems: see [SECURITY.md](SECURITY.md). Contact: panhhvtc@gmail.com

## License
Copyright © 2026 Nguyễn Phương Anh - Sebeno. Released under the **GNU GPLv3** ([LICENSE](LICENSE)) with [additional terms](ADDITIONAL-TERMS.md):
you may use, copy, modify and redistribute it under the GPLv3, but you **must keep the copyright notices**,
and modified versions **must not be called AYCONTROL-MCP-PA** and must be marked as modified.
