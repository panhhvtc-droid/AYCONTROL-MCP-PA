# AYCONTROL-MCP-PA - Copyright (c) 2026 Nguyen Phuong Anh - Sebeno
# Giay phep: GPLv3 kem Dieu khoan bo sung (xem LICENSE va ADDITIONAL-TERMS.md).
# Cai AYCONTROL-MCP-PA (file giao dien ayControl .a3z) vao Codex (app ChatGPT desktop / Codex CLI) va Google Antigravity.
# Chay bang file CAI-CHO-CODEX-ANTIGRAVITY.bat (bam dup). Khong can quyen Administrator.
# MCP khong dung mat khau. Du lieu + backup: Documents\AYCONTROL-MCP-PA (dung chung voi Claude).
param(
  [ValidateSet('', 'codex', 'antigravity', 'both')] [string]$Target = '',
  [switch]$Uninstall,
  [switch]$ReadOnly,
  [string]$Project = '',
  [string]$ConfigRoot = $env:USERPROFILE,   # de test: tro sang thu muc tam
  [switch]$NoPause
)
$ErrorActionPreference = 'Stop'
$Utf8NoBom = New-Object System.Text.UTF8Encoding($false)
$Root = Split-Path -Parent $PSScriptRoot
$Server = Join-Path $Root 'server\aycontrol_mcp.py'
$Key = 'aycontrol'
$Stamp = Get-Date -Format 'yyyyMMdd-HHmmss'

function Say($msg, $color = 'Gray') { Write-Host $msg -ForegroundColor $color }
function Done($code) { if (-not $NoPause) { Write-Host ''; Read-Host 'Bam Enter de dong' | Out-Null }; exit $code }

Say '================================================================' Cyan
Say ' AYCONTROL-MCP-PA (ayControl) - cai cho Codex / Antigravity' Cyan
Say ' Copyright (c) 2026 Nguyen Phuong Anh - Sebeno - GPLv3' Cyan
Say '================================================================' Cyan

if (-not (Test-Path $Server)) { Say "Khong thay $Server. Giu nguyen cau truc thu muc (server\, tools\) roi chay lai." Red; Done 1 }

# ---------- menu ----------
$AskDevice = $false
if (-not $Target) {
  Say ''
  Say ' 1. Cai cho Codex (app ChatGPT desktop / Codex CLI)'
  Say ' 2. Cai cho Google Antigravity'
  Say ' 3. Cai cho ca hai'
  Say ' 4. Go bo khoi Codex va Antigravity'
  $c = Read-Host 'Chon (1-4)'
  switch ($c) { '1' { $Target = 'codex' } '2' { $Target = 'antigravity' } '3' { $Target = 'both' } '4' { $Target = 'both'; $Uninstall = $true } default { Say 'Huy.' Yellow; Done 0 } }
  if (-not $Uninstall) {
    $r = Read-Host 'Bat che do CHI DOC (AI chi xem, khong sua file .a3z)? Nen bat luc moi dung thu. (y/N)'
    if ($r -match '^[yYcC]') { $ReadOnly = $true }
    $AskDevice = $true
  }
}

# ---------- tim Python ----------
function Find-Python {
  foreach ($cand in @('py -3', 'python', 'python3')) {
    $parts = $cand.Split(' '); $exe = $parts[0]; $pre = @($parts | Select-Object -Skip 1)
    try {
      $out = & $exe @pre -c "import sys; print(sys.executable if sys.version_info >= (3, 8) else '')" 2>$null
      if ($LASTEXITCODE -eq 0 -and $out) {
        $p = ($out | Select-Object -Last 1).ToString().Trim()
        if ($p -and (Test-Path $p)) { return $p }
      }
    } catch { }
  }
  return $null
}

$Py = $null
if (-not $Uninstall) {
  $Py = Find-Python
  if (-not $Py) { Say 'Khong tim thay Python 3.8+. Cai Python tu python.org (tick "Add python.exe to PATH") roi chay lai.' Red; Done 1 }
  Say "Python : $Py" Green
  Say "Server : $Server" Green

  # ---------- file .a3z mac dinh (khong bat buoc) ----------
  if ($AskDevice -and -not $Project) {
    $p = Read-Host 'Duong dan file .a3z mac dinh (Enter = bo qua, sau nay noi voi AI "mo file ...")'
    $p = $p.Trim().Trim('"')
    if ($p) {
      if (Test-Path $p) { $Project = (Resolve-Path $p).Path } else { Say "  Khong thay file $p - bo qua." Yellow }
    }
  }
  if ($Project -and ($Project.Contains("'") -or $Project.Contains('"'))) { Say '  Duong dan co dau nhay - bo qua file mac dinh.' Yellow; $Project = '' }

  # ---------- tu kiem tra server ----------
  $req = '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{}}' + "`n" + '{"jsonrpc":"2.0","id":2,"method":"tools/list"}' + "`n"
  $eap = $ErrorActionPreference; $ErrorActionPreference = 'Continue'   # PS 5.1 coi dong stderr cua server la loi
  try {
    if ($ReadOnly) { $env:AYC_READONLY = '1' }
    if ($Project) { $env:AYC_PROJECT = $Project }
    $lines = $req | & $Py $Server 2>$null | Where-Object { $_ -is [string] }
    Remove-Item Env:AYC_READONLY -ErrorAction SilentlyContinue
    Remove-Item Env:AYC_PROJECT -ErrorAction SilentlyContinue
    $n = 0; $svs = ''
    foreach ($l in $lines) {
      try { $o = $l | ConvertFrom-Json } catch { continue }
      if ($o.id -eq 2) { $n = @($o.result.tools).Count }
      if ($o.id -eq 1 -and $o.result.serverInfo.title) { $svs = $o.result.serverInfo.title }
    }
    if ($n -gt 0) { Say "Kiem tra server: OK, $n tool. $svs" Green }
    else { Say 'Canh bao: server khong tra ve danh sach tool. Van tiep tuc cai.' Yellow }
  } catch { Say "Canh bao: khong chay thu duoc server ($($_.Exception.Message)). Van tiep tuc cai." Yellow }
  $ErrorActionPreference = $eap
}

function Backup($file) {
  if (Test-Path $file) { $b = "$file.bak-$Stamp"; Copy-Item $file $b; Say "  Sao luu: $b" DarkGray }
}

# ---------- Codex: ~/.codex/config.toml ----------
function Do-Codex {
  $dir = Join-Path $ConfigRoot '.codex'; $f = Join-Path $dir 'config.toml'
  Say ''; Say "[Codex] $f" Cyan
  $txt = ''
  if (Test-Path $f) { $txt = [IO.File]::ReadAllText($f) }
  # bo khoi cu [mcp_servers.aycontrol] va [mcp_servers.aycontrol.*] (neu co)
  $clean = [regex]::Replace($txt, '(?m)^# AYCONTROL-MCP-PA - Copyright[^\r\n]*\r?\n', '')
  $clean = [regex]::Replace($clean, '(?ms)^[ \t]*\[mcp_servers\.aycontrol(\.[^\]\r\n]*)?\][^\r\n]*(\r?\n|\z).*?(?=^[ \t]*\[|\z)', '')
  $had = ($clean -ne $txt) -and ($txt -match '(?m)^[ \t]*\[mcp_servers\.aycontrol[\].]')
  if ($Uninstall) {
    if (-not $had) { Say '  Chua cai, khong co gi de go.' Yellow; return }
    Backup $f; [IO.File]::WriteAllText($f, $clean, $Utf8NoBom); Say '  Da go AYCONTROL-MCP-PA khoi Codex.' Green; return
  }
  if ($Py.Contains("'") -or $Server.Contains("'")) { throw "Duong dan co dau nhay don ('), khong ghi duoc vao TOML: $Py / $Server" }
  $block = @"

# AYCONTROL-MCP-PA - Copyright (c) 2026 Nguyen Phuong Anh - Sebeno (GPLv3)
[mcp_servers.aycontrol]
command = '$Py'
args = ['$Server']
startup_timeout_sec = 30
tool_timeout_sec = 360

[mcp_servers.aycontrol.env]
PYTHONIOENCODING = "utf-8"
"@
  if ($Project) { $block += "`nAYC_PROJECT = '$Project'" }
  if ($ReadOnly) { $block += "`nAYC_READONLY = `"1`"" }
  $new = $clean.TrimEnd() + "`n" + $block + "`n"
  if (-not (Test-Path $dir)) { New-Item -ItemType Directory -Path $dir | Out-Null }
  Backup $f
  [IO.File]::WriteAllText($f, $new, $Utf8NoBom)
  Say ("  Da " + $(if ($had) { 'cap nhat' } else { 'them' }) + " AYCONTROL-MCP-PA vao Codex." + $(if ($ReadOnly) { ' (CHI DOC)' } else { '' })) Green
}

# ---------- Antigravity: ~/.gemini/config/mcp_config.json ----------
function Do-Antigravity {
  $dir = Join-Path $ConfigRoot '.gemini\config'; $f = Join-Path $dir 'mcp_config.json'
  Say ''; Say "[Antigravity] $f" Cyan
  $j = $null
  if ((Test-Path $f) -and ([IO.File]::ReadAllText($f).Trim())) {
    try { $j = [IO.File]::ReadAllText($f) | ConvertFrom-Json }
    catch { throw "File $f khong phai JSON hop le (co the co chu thich). Sua tay hoac xoa file roi chay lai." }
  }
  if (-not $j) { $j = [pscustomobject]@{} }
  if (-not $j.PSObject.Properties['mcpServers'] -or -not $j.mcpServers) {
    $j | Add-Member -Force -NotePropertyName mcpServers -NotePropertyValue ([pscustomobject]@{})
  }
  $had = [bool]$j.mcpServers.PSObject.Properties[$Key]
  if ($had) { $j.mcpServers.PSObject.Properties.Remove($Key) }
  if ($Uninstall) {
    if (-not $had) { Say '  Chua cai, khong co gi de go.' Yellow; return }
    Backup $f; [IO.File]::WriteAllText($f, (ConvertTo-Json -InputObject $j -Depth 30), $Utf8NoBom); Say '  Da go AYCONTROL-MCP-PA khoi Antigravity.' Green; return
  }
  $envs = [ordered]@{ PYTHONIOENCODING = 'utf-8' }
  if ($Project) { $envs['AYC_PROJECT'] = $Project }
  if ($ReadOnly) { $envs['AYC_READONLY'] = '1' }
  $entry = [ordered]@{ command = $Py; args = @($Server); timeoutSeconds = 360; env = $envs }
  $j.mcpServers | Add-Member -NotePropertyName $Key -NotePropertyValue ([pscustomobject]$entry)
  if (-not (Test-Path $dir)) { New-Item -ItemType Directory -Path $dir -Force | Out-Null }
  Backup $f
  [IO.File]::WriteAllText($f, (ConvertTo-Json -InputObject $j -Depth 30), $Utf8NoBom)
  Say ("  Da " + $(if ($had) { 'cap nhat' } else { 'them' }) + " AYCONTROL-MCP-PA vao Antigravity." + $(if ($ReadOnly) { ' (CHI DOC)' } else { '' })) Green
}

$ok = $true
foreach ($t in @('codex', 'antigravity')) {
  if ($Target -ne 'both' -and $Target -ne $t) { continue }
  try { if ($t -eq 'codex') { Do-Codex } else { Do-Antigravity } }
  catch { $ok = $false; Say "  LOI: $($_.Exception.Message)" Red }
}

Say ''
if ($Uninstall) { Say 'Xong. Khoi dong lai Codex / Antigravity de ap dung. Backup va nhat ky van giu trong Documents\AYCONTROL-MCP-PA.' Cyan }
else {
  Say 'Xong. Viec tiep theo:' Cyan
  Say ' - Tat han Codex / Antigravity roi mo lai (Antigravity: co the go /mcp de xem trang thai).'
  Say ' - Hoi thu: "ayc_info" hoac "mo file E:\...\ten.a3z va liet ke cac phong".'
  Say ' - Tao file moi: noi voi AI "tao file .a3z moi ten ..., IP KNX ..., phong ... voi cac dia chi ...".'
  Say ' - Du lieu, backup, nhat ky (dung chung voi Claude): Documents\AYCONTROL-MCP-PA'
  Say ' - Cursor / Grok: them MCP stdio: lenh python, tham so server\aycontrol_mcp.py, env PYTHONIOENCODING=utf-8.'
}
Done $(if ($ok) { 0 } else { 1 })
