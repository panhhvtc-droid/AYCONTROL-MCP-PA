# -*- coding: utf-8 -*-
# AYCONTROL-MCP-PA - Copyright © 2026 Nguyễn Phương Anh - Sebeno
# Giay phep: GPLv3 kem Dieu khoan bo sung (xem LICENSE va ADDITIONAL-TERMS.md).
# Bat buoc giu nguyen dong ban quyen nay khi sao chep, sua doi hay bien dich lai.
"""Dat phien ban + ngay cho src/mcp.py va manifest.json, roi ghep lai server/aycontrol_mcp.py.
Dung: python tools/dat-phien-ban.py <x.y.z> [dd/mm/yyyy]
display_name dung dau CHAM cho ngay (Claude Desktop coi display_name la duong dan, co '/' -> loi "path escape")."""
import io
import json
import os
import re
import subprocess
import sys
import time

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
BAD = set('/\\:*?"<>|')


def main():
    if len(sys.argv) < 2 or not re.match(r"^\d+\.\d+\.\d+$", sys.argv[1]):
        sys.exit("Dung: python tools/dat-phien-ban.py <x.y.z> [dd/mm/yyyy]")
    ver = sys.argv[1]
    date = sys.argv[2] if len(sys.argv) > 2 else time.strftime("%d/%m/%Y")
    if not re.match(r"^\d{2}/\d{2}/\d{4}$", date):
        sys.exit("Ngay phai dang dd/mm/yyyy")
    sp = os.path.join(ROOT, "src", "mcp.py")
    with io.open(sp, "r", encoding="utf-8") as f:
        s = f.read()
    s = re.sub(r'SERVER_VERSION = "[^"]*"', 'SERVER_VERSION = "%s"' % ver, s, count=1)
    s = re.sub(r'SERVER_DATE = "[^"]*"', 'SERVER_DATE = "%s"' % date, s, count=1)
    with io.open(sp, "w", encoding="utf-8", newline="\n") as f:
        f.write(s)
    mp = os.path.join(ROOT, "manifest.json")
    with io.open(mp, "r", encoding="utf-8") as f:
        m = json.load(f)
    m["version"] = ver
    m["display_name"] = "AYCONTROL-MCP-PA (ayControl) v%s - %s" % (ver, date.replace("/", "."))
    if BAD & set(m["display_name"]):
        sys.exit("display_name co ky tu cam: %s" % m["display_name"])
    m["description"] = re.sub(r"^Phien ban [\d.]+ \(sua doi [\d/]+\)\.", "Phien ban %s (sua doi %s)." % (ver, date),
                              m["description"])
    with io.open(mp, "w", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(m, ensure_ascii=False, indent=2) + "\n")
    subprocess.check_call([sys.executable, os.path.join(ROOT, "tools", "build.py")])
    print("Da dat phien ban %s - %s" % (ver, date))


if __name__ == "__main__":
    main()
