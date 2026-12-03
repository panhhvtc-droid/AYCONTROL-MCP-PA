# Changelog – AYCONTROL-MCP-PA

Dates are dd/mm/yyyy.

## 0.2.2 – 03/12/2026 – first public release (beta)
- Prepared for GitHub: sources split into `src/` + `tools/build.py`, `tools/dat-phien-ban.py`, copyright header in every file,
  repository / support links in `manifest.json`, version test reads the server version.
- No functional change compared with 0.2.1.

## 0.2.1 – 03/12/2026
- Fixed: duplicate address names made ayControl Editor refuse the file ("Duplicate address name"). Address names now include
  the GA and are always unique; `ayc_set_address` renames them. New tool `ayc_fix_names`; `ayc_diagnostics` reports duplicates;
  every write repairs duplicates in older files.

## Before 0.2.1 (01–02/12/2026, private development)
- 0.2.0: sections per floor, IR (Irtrans) buttons, cameras, multi-room `ayc_create_rooms`, `ayc_plan_from_ga`.
- 0.1.x: create / read / edit `.a3z` projects (switch, dimmer, blinds, scene, status, label), backups, history, undo,
  Codex / Antigravity installer.
