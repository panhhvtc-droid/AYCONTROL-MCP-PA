# AYCONTROL-MCP-PA - Copyright © 2026 Nguyễn Phương Anh - Sebeno
# Giay phep: GPLv3 kem Dieu khoan bo sung (xem LICENSE va ADDITIONAL-TERMS.md).
# Bat buoc giu nguyen dong ban quyen nay khi sao chep, sua doi hay bien dich lai.
# Ghep src/ayc.py + src/mcp.py thanh server/aycontrol_mcp.py. Chay: python tools/build.py (mot file, chi thu vien chuan)
import os,re
here=os.path.join(os.path.dirname(os.path.abspath(__file__)),'..','src')
root=os.path.join(here,'..')
tile=open(os.path.join(here,'tile_b64.txt')).read().strip()
a=open(os.path.join(here,'ayc.py'),encoding='utf-8').read()
m=open(os.path.join(here,'mcp.py'),encoding='utf-8').read().replace('__TILE_B64__',tile)
head='# -*- coding: utf-8 -*-\nimport base64\n'
out=a.replace('# -*- coding: utf-8 -*-\n','',1)+'\n'+m
out=out.replace('import json, os, random','import json, os, random',1)
os.makedirs(os.path.join(root,'server'),exist_ok=True)
open(os.path.join(root,'server','aycontrol_mcp.py'),'w',encoding='utf-8',newline='\n').write(head+out)
print('built',len((head+out)))
