# -*- coding: utf-8 -*-
import base64
# Copyright © 2026 Nguyễn Phương Anh - Sebeno
# Lõi đọc/ghi file giao diện ayControl (.a3z = zip store, profile.a3p = JSON). Chỉ dùng thư viện chuẩn (Python >= 3.8).
import json, os, random, re, shutil, string, time, zipfile, copy, math

ALNUM = string.ascii_letters + string.digits
ADDR_TYPES = ("BOOLEAN", "UNSIGNED_8", "UNSIGNED_16", "FLOAT_16", "CONTROLLED_3")
GA_RE = re.compile(r"^\d{1,2}/\d{1,2}/\d{1,3}$")


class AycError(Exception):
    pass


def new_id(prefix, used):
    while True:
        i = prefix + "_" + "".join(random.choice(ALNUM) for _ in range(11))
        if i not in used:
            used.add(i)
            return i


class Project:
    def __init__(self, path):
        self.path = path
        with zipfile.ZipFile(path) as z:
            self.entries = []  # (ZipInfo, bytes) giữ thứ tự và ngày
            for info in z.infolist():
                self.entries.append([info, z.read(info.filename)])
        names = [e[0].filename for e in self.entries]
        if "profile.a3p" not in names:
            raise AycError("File .a3z khong co profile.a3p")
        raw = self.entry("profile.a3p")
        self.data = json.loads(raw.decode("utf-8"))
        self.p = self.data["profile"]
        self._used = set()
        for k in ("rooms", "pages", "controls", "addresses", "connections", "sections"):
            for x in self.p.get(k, []):
                self._used.add(x["id"])

    # ---- zip ----
    def entry(self, name):
        for info, b in self.entries:
            if info.filename == name:
                return b
        return None

    def set_entry(self, name, data):
        for e in self.entries:
            if e[0].filename == name:
                e[1] = data
                return
        info = zipfile.ZipInfo(name, time.localtime()[:6])
        info.compress_type = zipfile.ZIP_STORED
        self.entries.append([info, data])

    def save(self, out, touch=True):
        if touch:
            m = self.data["meta"]
            m["revision"] = int(m.get("revision", 0)) + 1
            m["lastModified"] = int(time.time() * 1000)
        self.set_entry("profile.a3p", json.dumps(self.data, ensure_ascii=False, indent=3).encode("utf-8"))
        # INDEX = các file trong res/ (không gồm thư mục, không gồm INDEX)
        files = sorted(e[0].filename[4:] for e in self.entries
                       if e[0].filename.startswith("res/") and not e[0].filename.endswith("/")
                       and e[0].filename != "res/INDEX")
        old = (self.entry("res/INDEX") or b"").decode("utf-8").splitlines()
        # giữ thứ tự cũ cho file đã có, thêm file mới ở cuối
        order = [x for x in old if x in set(files)] + [x for x in files if x not in set(old)]
        self.set_entry("res/INDEX", ("\n".join(order) + "\n").encode("utf-8"))
        tmp = out + ".tmp"
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_STORED) as z:
            for info, b in self.entries:
                zi = zipfile.ZipInfo(info.filename, info.date_time)
                zi.compress_type = zipfile.ZIP_STORED
                zi.external_attr = info.external_attr
                z.writestr(zi, b)
        os.replace(tmp, out)

    # ---- tra cứu ----
    def room(self, key):
        for r in self.p["rooms"]:
            if r["id"] == key or r["label"].get("en") == key:
                return r
        raise AycError("Khong thay phong '%s'. Phong co: %s" % (key, [r["label"].get("en") for r in self.p["rooms"]]))

    def control(self, cid):
        for c in self.p["controls"]:
            if c["id"] == cid:
                return c
        raise AycError("Khong thay control %s" % cid)

    def address(self, aid):
        for a in self.p["addresses"]:
            if a["id"] == aid:
                return a
        return None

    def knx_conn(self):
        for c in self.p["connections"]:
            if c.get("protocol") == "KNX":
                return c["id"]
        raise AycError("Du an chua co ket noi KNX")

    def find_address(self, write=None, read=None):
        for a in self.p["addresses"]:
            if (write is None or a.get("writeAddress") == write) and (read is None or a.get("readAddress") == read):
                return a
        return None

    # ---- tên địa chỉ: Editor bắt buộc tên DUY NHẤT (lỗi "Duplicate address name") ----
    @staticmethod
    def addr_label(name, ga):
        name = (name or "").strip() or "Dia chi"
        if ga and not name.endswith("[%s]" % ga):
            name = "%s [%s]" % (name, ga)
        return name

    def unique_addr_name(self, name, skip_id=None):
        taken = {a.get("name") for a in self.p["addresses"] if a.get("id") != skip_id}
        if name not in taken:
            return name
        i = 2
        while "%s (%d)" % (name, i) in taken:
            i += 1
        return "%s (%d)" % (name, i)

    def dup_address_names(self):
        seen, dup = set(), []
        for a in self.p["addresses"]:
            n = a.get("name")
            if n in seen and n not in dup:
                dup.append(n)
            seen.add(n)
        return dup

    def fix_address_names(self):
        """Doi ten dia chi bi trung: them [GA], van trung thi them (2), (3)... Tra ve [(id, ten_cu, ten_moi)]."""
        dup = set(self.dup_address_names())
        changed = []
        if not dup:
            return changed
        for a in self.p["addresses"]:
            if a.get("name") in dup:
                old = a.get("name")
                ga = a.get("writeAddress") or a.get("readAddress")
                a["name"] = self.unique_addr_name(self.addr_label(old, ga), skip_id=a["id"])
                if a["name"] != old:
                    changed.append((a["id"], old, a["name"]))
        return changed

    # ---- tạo địa chỉ ----
    def add_address(self, name, atype, write, read=None, reuse=True):
        if atype not in ADDR_TYPES:
            raise AycError("Kieu dia chi khong hop le: %s (dung %s)" % (atype, ADDR_TYPES))
        for g in (write, read):
            if g and not GA_RE.match(g):
                raise AycError("Dia chi nhom sai dinh dang x/y/z: %s" % g)
        if reuse:
            for a in self.p["addresses"]:
                if (a.get("type") == atype and a.get("writeAddress") == write
                        and a.get("readAddress") == (read or None) and a.get("connectionId") == self.knx_conn()):
                    return a["id"]
        a = {"id": new_id("ad", self._used), "name": self.unique_addr_name(self.addr_label(name, write or read)),
             "connectionId": self.knx_conn(), "type": atype}
        if read:
            a["readAddress"] = read
        a["writeAddress"] = write
        self.p["addresses"].append(a)
        return a["id"]

    # ---- tạo control ----
    def _ctl(self, c):
        c["id"] = new_id("ct", self._used)
        c2 = {"id": c.pop("id")}
        c2.update(c)
        self.p["controls"].append(c2)
        return c2["id"]

    def mk_label(self, text):
        return self._ctl({"type": "label", "label": {"en": text},
                          "style": {"size": "LARGE", "horizontalAlignment": "CENTER",
                                    "verticalAlignment": "CENTER", "bold": True, "italic": False}})

    def mk_switch(self, text, write, read=None):
        a = self.add_address(text, "BOOLEAN", write, read)
        return self._ctl({"type": "switch", "label": {"en": text},
                          "switchSequence": [{"action": "write", "addressId": a, "expression": "ctrl:switch"}],
                          "switchExpression": "addr:" + a})

    def mk_dimmer(self, text, sw_write, val_write, sw_read=None, val_read=None):
        s = self.add_address(text + " (bat/tat)", "BOOLEAN", sw_write, sw_read)
        v = self.add_address(text + " (do sang)", "UNSIGNED_8", val_write, val_read)
        return self._ctl({"type": "slider switch", "label": {"en": text}, "symbols": "LIGHT",
                          "sliderSequence": [{"action": "write", "addressId": v, "expression": "ctrl:slider 255 *"}],
                          "sliderExpression": "addr:%s 255 /" % v, "sliderSendInterval": 200,
                          "switchSequence": [{"action": "write", "addressId": s, "expression": "ctrl:switch"}],
                          "switchExpression": "addr:" + s})

    def mk_blinds(self, text, move_write):
        a = self.add_address(text, "BOOLEAN", move_write)
        seq = lambda v: [{"action": "write", "addressId": a, "expression": v}]
        return self._ctl({"type": "blinds", "label": {"en": text}, "useSingleLabel": True, "symbols": "ARROW",
                          "downLabel": {"en": ""}, "downClickSequence": seq("TRUE"), "downLongPressSequence": seq("TRUE"),
                          "upLabel": {"en": ""}, "upClickSequence": seq("FALSE"), "upLongPressSequence": seq("FALSE")})

    def mk_scene(self, text, write, value):
        if not isinstance(value, int) or not 0 <= value <= 255:
            raise AycError("Gia tri scene phai la so nguyen 0-255")
        a = self.add_address(text, "UNSIGNED_8", write)
        return self._ctl({"type": "button", "label": {"en": text},
                          "releaseButtonSequence": [{"action": "write", "addressId": a, "expression": str(value)}],
                          "pressButtonSequence": []})

    def mk_value(self, text, read, atype="BOOLEAN", texts=None, unit="", precision=0):
        a = self.add_address(text, atype, read, read)
        disp = [{"expression": "ctrl:value %s ==" % k, "label": {"en": v}} for k, v in (texts or {}).items()]
        return self._ctl({"type": "value display", "label": {"en": text}, "visibleLabel": True,
                          "valueExpression": "addr:" + a, "valueDescription": {"en": ""},
                          "unitString": {"en": unit}, "precision": precision, "displayTexts": disp})

    # ---- hong ngoai (Irtrans HTTP) + camera ----
    IR_ICONS = ("POWER", "UP", "DOWN", "LEFT", "RIGHT", "OKAY", "BACK", "MENU", "MUTE", "VOLUME_UP", "VOLUME_DOWN")
    ICON_SIZES = (("", 70), ("-mdpi", 100), ("-hdpi", 150), ("-xhdpi", 200), ("-xxhdpi", 300))

    def http_conn(self, name=None):
        cs = [c for c in self.p["connections"] if c.get("protocol") == "HTTP"]
        if not cs:
            raise AycError("Du an chua co ket noi Irtrans (HTTP). Goi ayc_set_irtrans truoc.")
        if name:
            for c in cs:
                if c.get("name") == name:
                    return c
            raise AycError("Khong thay ket noi Irtrans '%s'. Co: %s" % (name, [c.get("name") for c in cs]))
        return cs[0]

    def set_http_connection(self, name, url):
        if not re.match(r"^https?://[^\s\"]+$", url or ""):
            raise AycError("URL Irtrans phai co dang http://ip[:cong]/send.htm?remote= : %r" % url)
        for c in self.p["connections"]:
            if c.get("protocol") == "HTTP" and c.get("name") == name:
                c["url"] = url
                return c, False
        c = {"id": new_id("cx", self._used), "name": name, "protocol": "HTTP", "url": url}
        self.p["connections"].append(c)
        return c, True

    def _ir_address(self, cx):
        for a in self.p["addresses"]:
            if a.get("connectionId") == cx["id"] and "writeAddress" not in a and "readAddress" not in a:
                return a["id"]
        a = {"id": new_id("ad", self._used), "name": self.unique_addr_name(cx["name"]), "connectionId": cx["id"]}
        self.p["addresses"].append(a)
        return a["id"]

    def mk_ir(self, label, code, conn=None, icon="CUSTOM", icon_png=None, note=None):
        cx = self.http_conn(conn)
        code = str(code or "").strip()
        if not code or any(ch in code for ch in '"\n\r'):
            raise AycError("Ma IR (code) khong duoc rong/co dau nhay kep, vi du 'TV_sony&command=6'")
        icon = (icon or "CUSTOM").upper()
        if icon != "CUSTOM" and icon not in self.IR_ICONS:
            raise AycError("icon '%s' khong hop le. Dung %s hoac CUSTOM (kem label/icon_png)" % (icon, ", ".join(self.IR_ICONS)))
        if icon == "CUSTOM" and not label and not icon_png:
            raise AycError("Nut IR tuy chinh can 'label' hoac 'icon_png'")
        if icon_png is not None and icon_png[:8] != b"\x89PNG\r\n\x1a\n":
            raise AycError("icon_png phai la file PNG")
        c = {"type": "media button", "label": {"en": label or ""}}
        if note:
            c["note"] = note
        c["buttonType"] = icon
        c["buttonSequence"] = [{"action": "write", "addressId": self._ir_address(cx), "expression": '"%s"' % code}]
        cid = self._ctl(c)
        if icon_png is not None:
            self._set_icon(cid, icon_png)
        return cid

    def _set_icon(self, cid, png):
        try:
            from PIL import Image
            import io
            im = Image.open(io.BytesIO(png)).convert("RGBA")
        except Exception:
            im = None
        for suf, px in self.ICON_SIZES:
            data = png
            if im is not None:
                w, h = im.size
                k = px / float(max(w, h))
                import io as _io
                buf = _io.BytesIO()
                im.resize((max(1, int(w * k)), max(1, int(h * k)))).save(buf, "PNG")
                data = buf.getvalue()
            d = "res/control-%s%s/" % (cid, suf)
            self._add_dir(d)
            self.set_entry(d + "icon.png", data)

    def mk_webcam(self, label, url, motion=False, refresh=0):
        if not re.match(r"^(rtsp|rtmp|http|https)://[^\s]+$", url or ""):
            raise AycError("URL camera phai bat dau rtsp:// hoac http(s)://")
        return self._ctl({"type": "webcam", "note": label, "url": url, "refreshInterval": int(refresh), "motionJpeg": bool(motion)})

    # ---- section (nhom phong, thuong theo tang) ----
    def section(self, name, create=False):
        for s in self.p["sections"]:
            if s["label"].get("en") == name or s["id"] == name:
                return s
        if not create:
            raise AycError("Khong thay section '%s'. Co: %s" % (name, [s["label"].get("en") for s in self.p["sections"]]))
        if not str(name).strip():
            raise AycError("Ten section khong duoc rong")
        s = {"id": new_id("sc", self._used), "label": {"en": str(name).strip()}, "roomIds": []}
        self.p["sections"].append(s)
        return s

    def section_of(self, rid):
        for s in self.p["sections"]:
            if rid in s["roomIds"]:
                return s
        return None

    def set_room_section(self, key, name):
        r = self.room(key)
        tgt = self.section(name, create=True)
        for s in self.p["sections"]:
            if r["id"] in s["roomIds"]:
                s["roomIds"].remove(r["id"])
        tgt["roomIds"].append(r["id"])
        self.drop_empty_sections()
        return tgt

    def rename_section(self, name, new):
        s = self.section(name)
        if not str(new).strip():
            raise AycError("Ten moi khong duoc rong")
        s["label"] = {"en": str(new).strip()}
        return s

    def drop_empty_sections(self):
        keep = [s for s in self.p["sections"] if s["roomIds"]]
        if keep:
            self.p["sections"] = keep
        return len(self.p["sections"])

    # ---- phòng + trang ----
    @staticmethod
    def _grid(rows, cols, items, spacing=2, frame=True, colspace=None):
        params = {"name": "Grid", "rows": rows, "columns": cols, "rowSpacing": spacing}
        if colspace is not None:
            params["colSpacing"] = colspace
        g = {"type": "grid", "params": params, "components": items}
        if frame:
            g = {"type": "grid", "backgroundStyle": "MEDIA_CONTROL_FRAME", "params": params, "components": items}
        return g

    ROWS_WEBCAM = 4

    def _cost(self, cid):
        return self.ROWS_WEBCAM if self.control(cid)["type"] == "webcam" else 1

    def _flow(self, cids, cols, row0=0):
        """Xep control vao luoi `cols` cot tu hang row0. Camera chiem ca hang va 4 hang. Tra (items, so_hang_da_dung)."""
        items, row, col = [], row0, 0
        for cid in cids:
            if self.control(cid)["type"] == "webcam":
                if col:
                    row, col = row + 1, 0
                e = {"row": row, "col": 0, "rowSpan": self.ROWS_WEBCAM}
                if cols > 1:
                    e["colSpan"] = cols
                items.append({"extent": e, "component": {"type": "control", "controlId": cid}})
                row += self.ROWS_WEBCAM
                continue
            items.append({"extent": {"row": row, "col": col}, "component": {"type": "control", "controlId": cid}})
            col += 1
            if col == cols:
                row, col = row + 1, 0
        return items, (row + (1 if col else 0)) - row0

    def _group_cols(self, s, default=1):
        """Cot cua nhom: s['columns'] neu co; nhom toan nut IR thi 3 cot (nhu remote tivi trong file mau)."""
        if s.get("columns"):
            return max(1, min(int(s["columns"]), 4))
        real = [c for c in s["controls"] if self.control(c)["type"] != "label"]
        if real and all(self.control(c)["type"] == "media button" for c in real):
            return 3
        return default

    def _chunks(self, cids, cols, budget=7):
        """Chia control thanh cac trang dien thoai: toi da `budget` hang (khong tinh nhan tieu de)."""
        out, cur = [], []
        row = col = 0
        for cid in cids:
            cost = self._cost(cid)
            end = (row + (1 if col else 0) + cost) if cost > 1 else (row + 1)
            if end > budget and cur:
                out.append(cur)
                cur, row, col = [], 0, 0
            if cost > 1:
                row, col = row + (1 if col else 0) + cost, 0
            else:
                col += 1
                if col == cols:
                    row, col = row + 1, 0
            cur.append(cid)
        if cur or not out:
            out.append(cur)
        return out

    def _section_items(self, sec, cols):
        """sec = {'title','controls':[id...],'label':id|None}; tra (so hang, items). Co 'label' thi hang dau la nhan tieu de."""
        items = []
        off = 0
        if sec.get("label"):
            off = 1
            items.append({"extent": dict(row=0, col=0, **({"colSpan": cols} if cols > 1 else {})),
                          "component": {"type": "control", "controlId": sec["label"]}})
        its, n = self._flow(sec["controls"], cols, off)
        items += its
        return max(off + n, 1), items

    def add_room(self, label, sections, symbol="DOOR", tile_from=None, section_id=None, titles=True, phone_rows=8, section=None):
        """sections = [{'title': 'Chieu sang', 'controls': [ct_id,...]}]; moi muc <= 7 control tren dien thoai."""
        for s in sections:
            for cid in s["controls"]:
                self.control(cid)
        rid = new_id("rm", self._used)
        layouts = []
        sections = [dict(s, label=(self.mk_label(s["title"]) if titles and not (s["controls"] and self.control(s["controls"][0])["type"] == "label") else None))
                    for s in sections]  # 1 nhan dung chung cho ca 3 bo cuc; nhom da bat dau bang control label thi khong them nhan nua
        # điện thoại: mỗi section 1 trang (tối đa 7 control; dư thì tách trang)
        pages = []
        for s in sections:
            gc = self._group_cols(s)
            chunks = self._chunks(s["controls"], gc, 7 if s["label"] else 8)
            for k, ch in enumerate(chunks):
                rows, items = self._section_items({"title": s["title"], "controls": ch, "label": s["label"] if k == 0 else None}, gc)
                pid = new_id("pg", self._used)
                self.p["pages"].append({"id": pid, "name": s["title"],
                                        "margins": {"top": 6, "right": 6, "bottom": 6, "left": 6},
                                        "component": self._grid(max(rows, phone_rows), gc, items, frame=True)})
                pages.append(pid)
        cfgs = self.p.get("layoutConfigurations") or [
            {"displaySize": "HANDSET_16_9", "orientation": "PORTRAIT"}, {"displaySize": "TABLET_10IN_16_9", "orientation": "PORTRAIT"},
            {"displaySize": "TABLET_10IN_16_9", "orientation": "LANDSCAPE"}]

        def rank(c):
            return (0 if c["displaySize"].startswith("HANDSET") and c["orientation"] == "PORTRAIT" else 1 if c["orientation"] == "PORTRAIT" else 2)
        for cfg in sorted(cfgs, key=rank):
            comp = {"orientation": cfg["orientation"], "displaySize": cfg["displaySize"]}
            if rank(cfg) == 0:
                layouts.append({"compatibility": comp, "pageIds": list(pages)})
                continue
            cols = 2 if cfg["orientation"] == "PORTRAIT" else 3
            margins = ({"top": 56, "right": 40, "bottom": 56, "left": 40} if cols == 2 else {"top": 40, "right": 56, "bottom": 40, "left": 56})
            top, row = [], 0
            for s in sections:
                gc = self._group_cols(s, 0)
                ncols = gc if gc > 1 else cols
                rows, items = self._section_items(s, ncols)
                top.append({"extent": {"row": row, "col": 0, "rowSpan": rows, "colSpan": cols},
                            "component": self._grid(rows, ncols, items, spacing=8, colspace=8)})
                row += rows
            pid = new_id("pg", self._used)
            self.p["pages"].append({"id": pid, "name": "Page", "margins": margins,
                                    "component": self._grid(max(row, 1), cols, top, spacing=8, frame=False, colspace=8)})
            layouts.append({"compatibility": comp, "pageIds": [pid]})
        self.p["rooms"].append({"id": rid, "label": {"en": label}, "symbol": symbol, "layouts": layouts})
        secs = self.p["sections"]
        if section:
            tgt = self.section(section, create=True)
        else:
            tgt = next((s for s in secs if s["id"] == section_id), secs[0]) if secs else None
        if tgt is not None:
            tgt["roomIds"].append(rid)
        if section:
            self.drop_empty_sections()
        if tile_from:
            src = "res/room-%s-nodpi/tile.jpg" % self.room(tile_from)["id"]
            b = self.entry(src)
            if b:
                self.set_entry("res/room-%s-nodpi/" % rid, b"") if False else None
                self._add_dir("res/room-%s-nodpi/" % rid)
                self.set_entry("res/room-%s-nodpi/tile.jpg" % rid, b)
        elif self.default_tile:
            self.set_room_image(rid, self.default_tile)
        return rid

    def _add_dir(self, name):
        if any(e[0].filename == name for e in self.entries):
            return
        info = zipfile.ZipInfo(name, time.localtime()[:6])
        info.compress_type = zipfile.ZIP_STORED
        info.external_attr = 0x10
        self.entries.append([info, b""])

    # ---- sửa/xoá ----
    def rename_control(self, cid, text):
        c = self.control(cid)
        c["label"] = {"en": text}
        return c

    def delete_control(self, cid):
        self.control(cid)
        n = 0

        def prune(comp):
            nonlocal n
            if comp["type"] == "grid":
                keep = []
                for x in comp["components"]:
                    if x["component"].get("type") == "control" and x["component"].get("controlId") == cid:
                        n += 1
                        continue
                    prune(x["component"])
                    keep.append(x)
                comp["components"] = keep
        for p in self.p["pages"]:
            prune(p["component"])
        self.p["controls"] = [c for c in self.p["controls"] if c["id"] != cid]
        return n

    def delete_room(self, key):
        r = self.room(key)
        pids = {pid for l in r["layouts"] for pid in l["pageIds"]}
        cids, still = set(), set()

        def collect(comp, target):
            if comp["type"] == "grid":
                for x in comp["components"]:
                    collect(x["component"], target)
            elif comp.get("controlId"):
                target.add(comp["controlId"])
        for p in self.p["pages"]:
            if p["id"] in pids:
                collect(p["component"], cids)
        self.p["pages"] = [p for p in self.p["pages"] if p["id"] not in pids]
        self.p["rooms"] = [x for x in self.p["rooms"] if x["id"] != r["id"]]
        for s in self.p["sections"]:
            s["roomIds"] = [i for i in s["roomIds"] if i != r["id"]]
        for p in self.p["pages"]:
            collect(p["component"], still)
        gone = cids - still
        self.p["controls"] = [c for c in self.p["controls"] if c["id"] not in gone]
        d = "res/room-%s-nodpi/" % r["id"]
        self.entries = [e for e in self.entries if not e[0].filename.startswith(d)]
        return len(pids), len(gone)

    # ---- kiểm tra ----
    def validate(self):
        errs = []
        ids = {k: {x["id"] for x in self.p[k]} for k in ("rooms", "pages", "controls", "addresses", "connections")}
        allids = [x["id"] for k in ids for x in self.p[k]]
        if len(allids) != len(set(allids)):
            errs.append("id trung nhau")
        for r in self.p["rooms"]:
            for l in r["layouts"]:
                for pid in l["pageIds"]:
                    if pid not in ids["pages"]:
                        errs.append("phong %s tro toi trang khong ton tai %s" % (r["id"], pid))
        for s in self.p["sections"]:
            for rid in s["roomIds"]:
                if rid not in ids["rooms"]:
                    errs.append("section %s tro toi phong khong ton tai %s" % (s["id"], rid))

        def walk(comp, pid):
            if comp["type"] == "grid":
                rows, cols = comp["params"]["rows"], comp["params"]["columns"]
                for x in comp["components"]:
                    e = x["extent"]
                    if e["row"] + e.get("rowSpan", 1) > rows or e["col"] + e.get("colSpan", 1) > cols:
                        errs.append("trang %s: o vuot luoi %s" % (pid, e))
                    walk(x["component"], pid)
            elif comp.get("controlId") not in ids["controls"]:
                errs.append("trang %s tro toi control khong ton tai %s" % (pid, comp.get("controlId")))
        for p in self.p["pages"]:
            walk(p["component"], p["id"])

        def refs(o):
            if isinstance(o, dict):
                if "addressId" in o:
                    yield o["addressId"]
                for v in o.values():
                    for r in refs(v):
                        yield r
            elif isinstance(o, list):
                for v in o:
                    for r in refs(v):
                        yield r
            elif isinstance(o, str):
                for m in re.finditer(r"addr:(ad_\w+)", o):
                    yield m.group(1)
        for c in self.p["controls"]:
            for a in refs(c):
                if a not in ids["addresses"]:
                    errs.append("control %s tro toi dia chi khong ton tai %s" % (c["id"], a))
        for a in self.p["addresses"]:
            if a["connectionId"] not in ids["connections"]:
                errs.append("dia chi %s tro toi ket noi khong ton tai" % a["id"])
        dup = self.dup_address_names()
        if dup:
            errs.append("ten dia chi trung %d ten (Editor bao 'Duplicate address name', khong mo duoc file): %s - sua bang ayc_fix_names"
                        % (len(dup), ", ".join(dup[:5])))
        names = {e[0].filename for e in self.entries}
        for r in self.p["rooms"]:
            if "res/room-%s-nodpi/tile.jpg" % r["id"] not in names:
                pass  # phong khong co anh nen: chua biet co hop le khong
        return errs

    # ---- dọn dẹp ----
    def cleanup(self):
        """Xoa dia chi khong control nao dung, ket noi khong dia chi nao dung (tru KNX), icon/anh nen cua doi tuong da xoa."""
        used = set()

        def refs(o):
            if isinstance(o, dict):
                if "addressId" in o:
                    used.add(o["addressId"])
                for v in o.values():
                    refs(v)
            elif isinstance(o, list):
                for v in o:
                    refs(v)
            elif isinstance(o, str):
                for m in re.finditer(r"addr:(ad_\w+)", o):
                    used.add(m.group(1))
        for c in self.p["controls"]:
            refs(c)
        n_ad = len(self.p["addresses"])
        self.p["addresses"] = [a for a in self.p["addresses"] if a["id"] in used]
        cx = {a["connectionId"] for a in self.p["addresses"]}
        self.p["connections"] = [c for c in self.p["connections"] if c["id"] in cx or c.get("protocol") == "KNX"]
        cids = {c["id"] for c in self.p["controls"]}
        rids = {r["id"] for r in self.p["rooms"]}

        def keep(name):
            m = re.match(r"res/control-(ct_\w+?)(?:-[a-z]*dpi)?/", name)
            if m:
                return m.group(1) in cids
            m = re.match(r"res/room-(rm_\w+?)-nodpi/", name)
            if m:
                return m.group(1) in rids
            return True
        before = len(self.entries)
        self.entries = [e for e in self.entries if keep(e[0].filename)]
        return n_ad - len(self.p["addresses"]), before - len(self.entries)

    # ---- bổ sung cho MCP ----
    @classmethod
    def blank(cls, path, name, knx_ip, tile_jpg=None, port=3671):
        """Tao du an ayControl rong (1 ket noi KNX). tile_jpg: bytes anh nen phong mac dinh (khong bat buoc)."""
        if not re.match(r"^\d{1,3}(\.\d{1,3}){3}$", knx_ip or ""):
            raise AycError("Dia chi IP KNX khong hop le: %r (vi du 192.168.1.100)" % knx_ip)
        used = set()
        pid = "".join(random.choice(string.ascii_lowercase + string.digits) for _ in range(32))
        data = {"meta": {"version": 9, "editorVersion": "1.7.5.1", "lastModified": int(time.time() * 1000), "revision": 1},
                "profile": {"id": pid, "defaultLanguage": "en",
                            "layoutConfigurations": [{"displaySize": "TABLET_10IN_16_9", "orientation": "LANDSCAPE"},
                                                     {"displaySize": "HANDSET_16_9", "orientation": "PORTRAIT"},
                                                     {"displaySize": "TABLET_10IN_16_9", "orientation": "PORTRAIT"}],
                            "label": {"en": name}, "navigationMode": "TILES", "defaultTheme": "BROWN",
                            "sections": [{"id": "sc_default", "label": {"en": "Main section"}, "roomIds": []}],
                            "rooms": [], "pages": [], "controls": [], "addresses": [],
                            "connections": [{"id": new_id("cx", used), "name": "KNX IP", "protocol": "KNX",
                                             "addresses": [{"address": knx_ip, "port": port}]}]}}
        tmp = path + ".tmp"
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_STORED) as z:
            for n, b in (("res/", b""), ("res/INDEX", b""), ("profile.a3p", json.dumps(data, ensure_ascii=False, indent=3).encode("utf-8"))):
                zi = zipfile.ZipInfo(n, time.localtime()[:6])
                zi.compress_type = zipfile.ZIP_STORED
                if n.endswith("/"):
                    zi.external_attr = 0x10
                z.writestr(zi, b)
        os.replace(tmp, path)
        p = cls(path)
        p.default_tile = tile_jpg
        return p

    default_tile = None

    def set_room_image(self, key, jpg_bytes):
        if not jpg_bytes or jpg_bytes[:2] != b"\xff\xd8":
            raise AycError("Anh nen phong phai la file JPEG (.jpg)")
        rid = self.room(key)["id"]
        self._add_dir("res/room-%s-nodpi/" % rid)
        self.set_entry("res/room-%s-nodpi/tile.jpg" % rid, jpg_bytes)

    def room_image(self, key):
        return self.entry("res/room-%s-nodpi/tile.jpg" % self.room(key)["id"])

    def rename_room(self, key, text):
        r = self.room(key)
        r["label"] = {"en": text}
        return r

    def set_address(self, aid, write=None, read=None):
        a = self.address(aid)
        if not a:
            raise AycError("Khong thay dia chi %s (xem ayc_get_room)" % aid)
        for g in (write, read):
            if g and not GA_RE.match(g):
                raise AycError("Dia chi nhom sai dinh dang x/y/z: %s" % g)
        oldga = a.get("writeAddress") or a.get("readAddress")
        if write:
            a["writeAddress"] = write
        if read:
            a["readAddress"] = read
        newga = a.get("writeAddress") or a.get("readAddress")
        n = a.get("name") or ""
        if oldga and newga != oldga and n.endswith("[%s]" % oldga):
            a["name"] = self.unique_addr_name(n[:-len("[%s]" % oldga)] + "[%s]" % newga, skip_id=a["id"])
        return a

    @staticmethod
    def _host_ok(h):
        h = h or ""
        if re.match(r"^[0-9.]+$", h):
            parts = h.split(".")
            return len(parts) == 4 and all(p.isdigit() and 0 <= int(p) <= 255 for p in parts)
        return bool(re.match(r"^[A-Za-z0-9]([A-Za-z0-9\-]*[A-Za-z0-9])?(\.[A-Za-z0-9]([A-Za-z0-9\-]*[A-Za-z0-9])?)+$", h)) and len(h) <= 253

    def set_knx_addresses(self, items):
        """items: list of {address, port} (thu tu = thu tu app thu ket noi)."""
        if not items:
            raise AycError("Can it nhat 1 dia chi")
        out = []
        for it in items:
            host = str(it.get("address", "")).strip()
            if not self._host_ok(host):
                raise AycError("Dia chi khong hop le (IP hoac ten mien): %r" % host)
            port = int(it.get("port", 3671))
            if not 1 <= port <= 65535:
                raise AycError("Cong khong hop le: %r" % port)
            if {"address": host, "port": port} not in out:
                out.append({"address": host, "port": port})
        for c in self.p["connections"]:
            if c.get("protocol") == "KNX":
                c["addresses"] = out
                return c
        raise AycError("Du an chua co ket noi KNX")

    def set_knx_address(self, ip, port=3671):
        return self.set_knx_addresses([{"address": ip, "port": port}])

    def refs_of(self, c):
        out = []

        def walk(o):
            if isinstance(o, dict):
                if "addressId" in o:
                    out.append(o["addressId"])
                for v in o.values():
                    walk(v)
            elif isinstance(o, list):
                for v in o:
                    walk(v)
            elif isinstance(o, str):
                for m in re.finditer(r"addr:(ad_\w+)", o):
                    out.append(m.group(1))
        walk(c)
        seen = []
        for x in out:
            if x not in seen:
                seen.append(x)
        return seen

    def describe_control(self, c):
        d = {"id": c["id"], "type": c["type"], "label": (c.get("label") or {}).get("en", "")}
        role = {}
        for k, v in c.items():
            if k in ("id", "type", "label"):
                continue
            r = ("do_sang" if k.startswith("slider") else "bat_tat" if k.startswith("switch")
                 else "len_xuong" if k.startswith(("up", "down")) else "nut" if "utton" in k
                 else "trang_thai" if k == "valueExpression" else None)
            if r:
                for aid in self.refs_of(v):
                    role.setdefault(aid, r)
        ads = []
        for aid in self.refs_of(c):
            a = self.address(aid)
            if a:
                ads.append({"vai_tro": role.get(aid), "address_id": aid, "name": a.get("name"), "type": a.get("type"),
                            "write": a.get("writeAddress"), "read": a.get("readAddress")})
        if ads:
            d["addresses"] = ads
        if c["type"] == "button" and c.get("releaseButtonSequence"):
            d["value"] = c["releaseButtonSequence"][0].get("expression")
        if c["type"] == "media button":
            seq = c.get("buttonSequence") or [{}]
            d["code"] = str(seq[0].get("expression", "")).strip('"')
            d["icon"] = c.get("buttonType")
            cx = next((x for x in self.p["connections"] if x["id"] == (self.address(seq[0].get("addressId")) or {}).get("connectionId")), None)
            d["ket_noi"] = cx.get("name") if cx else None
            d.pop("addresses", None)
        if c["type"] == "webcam":
            d["label"] = c.get("note", "")
            d["url"] = re.sub(r"(://[^:/@\s]+):[^@/\s]*@", r"\1:***@", c.get("url", ""))
        return d

    def room_groups(self, key):
        """Tra cac nhom (theo trang dien thoai) cua phong: [{'title','controls':[describe...]}]."""
        r = self.room(key)
        pg = {x["id"]: x for x in self.p["pages"]}
        ct = {c["id"]: c for c in self.p["controls"]}
        out = []
        for l in r["layouts"]:
            if not (l["compatibility"]["displaySize"].startswith("HANDSET") and l["compatibility"]["orientation"] == "PORTRAIT"):
                continue
            for pid in l["pageIds"]:
                page = pg[pid]
                items = []

                def walk(comp, acc):
                    if comp["type"] == "grid":
                        for x in comp["components"]:
                            e = x["extent"]
                            acc.append((e.get("row", 0), e.get("col", 0), x["component"]))
                    return acc
                cells = sorted(walk(page["component"], []), key=lambda t: (t[0], t[1]))
                for _, _, comp in cells:
                    if comp.get("type") == "control" and comp["controlId"] in ct:
                        items.append(self.describe_control(ct[comp["controlId"]]))
                out.append({"title": page["name"], "page_id": pid, "controls": items})
        return out

    def move_room(self, rid, index):
        r = next(x for x in self.p["rooms"] if x["id"] == rid)
        self.p["rooms"].remove(r)
        self.p["rooms"].insert(max(0, min(index, len(self.p["rooms"]))), r)
        for s in self.p["sections"]:
            if rid in s["roomIds"]:
                s["roomIds"].remove(rid)
                s["roomIds"].insert(max(0, min(index, len(s["roomIds"]))), rid)

    def replace_room(self, key, sections, **kw):
        """Dung lai phong theo cau truc moi; giu vi tri, ten (neu khong doi), anh nen. Control co san dung lai bang id."""
        old = self.room(key)
        oid, idx = old["id"], self.p["rooms"].index(old)
        label = kw.pop("label", None) or old["label"]["en"]
        symbol = old.get("symbol", "DOOR")
        img = self.room_image(oid)
        rid = self.add_room(label, sections, symbol=symbol, **kw)
        self.delete_room(oid)
        self.move_room(rid, idx)
        if img:
            self.set_room_image(rid, img)
        elif self.default_tile:
            self.set_room_image(rid, self.default_tile)
        return rid

    def prune_addresses(self, candidates):
        """Xoa dia chi trong 'candidates' ma khong control nao con dung (khong dong vao dia chi mo coi co san)."""
        used = set()
        for c in self.p["controls"]:
            used.update(self.refs_of(c))
        n = len(self.p["addresses"])
        self.p["addresses"] = [x for x in self.p["addresses"] if x["id"] not in candidates or x["id"] in used]
        return n - len(self.p["addresses"])

    def prune_res(self):
        """Xoa icon/anh nen cua control/phong da khong con."""
        cids = {c["id"] for c in self.p["controls"]}
        rids = {r["id"] for r in self.p["rooms"]}

        def keep(name):
            m = re.match(r"res/control-(ct_\w+?)(?:-[a-z]*dpi)?/", name)
            if m:
                return m.group(1) in cids
            m = re.match(r"res/room-(rm_\w+?)-nodpi/", name)
            if m:
                return m.group(1) in rids
            return True
        n = len(self.entries)
        self.entries = [e for e in self.entries if keep(e[0].filename)]
        return n - len(self.entries)

    def all_refs(self):
        s = set()
        for c in self.p["controls"]:
            s.update(self.refs_of(c))
        return s

    def room_control_ids(self, key):
        """Tat ca control xuat hien o BAT KY bo cuc nao cua phong."""
        r = self.room(key)
        pids = {pid for l in r["layouts"] for pid in l["pageIds"]}
        out = set()

        def walk(comp):
            if comp["type"] == "grid":
                for x in comp["components"]:
                    walk(x["component"])
            elif comp.get("controlId"):
                out.add(comp["controlId"])
        for pg in self.p["pages"]:
            if pg["id"] in pids:
                walk(pg["component"])
        return out

# AYCONTROL-MCP-PA - Copyright © 2026 Nguyễn Phương Anh - Sebeno
# Giay phep: GPLv3 kem Dieu khoan bo sung (xem LICENSE va ADDITIONAL-TERMS.md).
# Bat buoc giu nguyen dong ban quyen nay khi sao chep, sua doi hay bien dich lai.

# ======================================================================================
# Lop MCP (stdio, JSON-RPC 2.0, dong JSON phan cach bang xuong dong). Khong import ayc: build.py ghep 2 phan vao 1 file.
# ======================================================================================
import sys, datetime, unicodedata

NAME = "AYCONTROL-MCP-PA"
SERVER_VERSION = "0.2.2"
SERVER_DATE = "03/12/2026"
TITLE = "%s (ayControl) v%s - %s" % (NAME, SERVER_VERSION, SERVER_DATE.replace("/", "."))
FREE_LIMIT = 6
DEFAULT_TILE = base64.b64decode("/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAA0JCgsKCA0LCgsODg0PEyAVExISEyccHhcgLikxMC4pLSwzOko+MzZGNywtQFdBRkxOUlNSMj5aYVpQYEpRUk//2wBDAQ4ODhMREyYVFSZPNS01T09PT09PT09PT09PT09PT09PT09PT09PT09PT09PT09PT09PT09PT09PT09PT09PT0//wAARCAC0AUADASIAAhEBAxEB/8QAHwAAAQUBAQEBAQEAAAAAAAAAAAECAwQFBgcICQoL/8QAtRAAAgEDAwIEAwUFBAQAAAF9AQIDAAQRBRIhMUEGE1FhByJxFDKBkaEII0KxwRVS0fAkM2JyggkKFhcYGRolJicoKSo0NTY3ODk6Q0RFRkdISUpTVFVWV1hZWmNkZWZnaGlqc3R1dnd4eXqDhIWGh4iJipKTlJWWl5iZmqKjpKWmp6ipqrKztLW2t7i5usLDxMXGx8jJytLT1NXW19jZ2uHi4+Tl5ufo6erx8vP09fb3+Pn6/8QAHwEAAwEBAQEBAQEBAQAAAAAAAAECAwQFBgcICQoL/8QAtREAAgECBAQDBAcFBAQAAQJ3AAECAxEEBSExBhJBUQdhcRMiMoEIFEKRobHBCSMzUvAVYnLRChYkNOEl8RcYGRomJygpKjU2Nzg5OkNERUZHSElKU1RVVldYWVpjZGVmZ2hpanN0dXZ3eHl6goOEhYaHiImKkpOUlZaXmJmaoqOkpaanqKmqsrO0tba3uLm6wsPExcbHyMnK0tPU1dbX2Nna4uPk5ebn6Onq8vP09fb3+Pn6/9oADAMBAAIRAxEAPwDLopM0ZrlOkWikzRmgBaKTNGaAFopM0ZoAWikzRmgBaKTNGaAFopM0ZoAWikzRmgBaKTNGaAFopM0ZoAWikzRmgBaKTNGaAFopM0ZoAWikzRmgBaKTNGaAFopM0ZoAWikzRmgBaKTNGaAFopM0ZoAWikzRmgBuaM0maM0ALmjNJmjNAC5ozSZozQAuaM0maM0ALmjNJmjNAC5ozSZozQAuaM0maM0ALmjNJmjNAC5ozSZozQAuaM0maM0ALmjNJmjNAC5ozSZozQAuaM0maM0ALmjNJmjNAC5ozSZozQAuaM0maM0ALmjNJmjNAC5ozSZozQAuaM0maM0ALmjNJmjNACUU3NGaYDqKbmjNADqKbmjNADqKbmjNADqKbmjNADqKbmjNADqKbmjNADqKbmjNADqKbmjNADqKbmjNADqKbmjNADqKbmjNADqKbmjNADqKbmjNADqKbmjNADqKbmjNADqKbmjNADqKbmjNADqKbmjNADqKbmjNACUU3NGaBDqKbmjNADqKbmjNADqKbmjNADqKbmjNADqKbmjNADqKbmjNADqKbmjNADqKbmjNADqKbmjNADqKbmjNADqKbmjNADqKbmjNADqKbmjNADqKbmjNADqKbmjNADqKbmjNADqKbmjNADqKbmjNADqKbmjNACUUmaM0ALRSZozQAtFJmjNAC0UmaM0ALRSZozQAtFJmjNAC0UmaM0ALRSZozQAtFJmjNAC0UmaM0ALRSZozQAtFJmjNAC0UmaM0ALRSZozQAtFJmjNAC0UmaM0ALRSZozQAtFJmjNAC0UmaM0ALRSZozQA3NGabRTAdmjNNooAdmjNNooAdmjNNooAdmjNNooAdmjNNooAdmjNNooAdmjNNooAdmjNNooAdmjNNooAdmjNNooAdmjNNooAdmjNNooAdmjNNooAdmjNNooAdmjNNooAdmjNNooAdmjNNooAdmjNNooAdmjNNooATNGaTNGaBC5ozSZozQAuaM0maM0ALmjNJmjNAC5ozSZozQAuaM0maM0ALmjNJmjNAC5ozSZozQAuaM0maM0ALmjNJmjNAC5ozSZozQAuaM0maM0ALmjNJmjNAC5ozSZozQAuaM0maM0ALmjNJmjNAC5ozSZozQAuaM0maM0ALmjNJmjNAC5ozSZozQA3NGaSigBc0ZpKKAFzRmkooAXNGaSigBc0ZpKKAFzRmkooAXNGaSigBc0ZpKKAFzRmkooAXNGaSigBc0ZpKKAFzRmkooAXNGaSigBc0ZpKKAFzRmkooAXNGaSigBc0ZpKKAFzRmkooAXNGaSigBc0ZpKKAEzRmm0UwHZozTaKAHZozTaKAHZozTaKAHZozTaKAHZozTaKAHZozTaKAHZozTaKAHZozTaKAHZozTaKAHZozTaKAHZozTaKAHZozTaKAHZozTaKAHZozTaKAHZozTaKAHZozTaKAHZozTaKAHZozTaKAHZozTaKAEzRmm0UCHZozTaKAHZozTaKAHZozTaKAHZozTaKAHZozTaKAHZozTaKAHZozTaKAHZozTaKAHZozTaKAHZozTaKAHZozTaKAHZozTaKAHZozTaKAHZozTaKAHZozTaKAHZozTaKAHZozTaKAHZozTaKAHZozTaKAEzRmkzRmgBc0ZpM0ZoAXNGaTNGaAFzRmkzRmgBc0ZpM0ZoAXNGaTNGaAFzRmkzRmgBc0ZpM0ZoAXNGaTNGaAFzRmkzRmgBc0ZpM0ZoAXNGaTNGaAFzRmkzRmgBc0ZpM0ZoAXNGaTNGaAFzRmkzRmgBc0ZpM0ZoAXNGaTNGaAFzRmkzRmgBc0ZpM0ZoASiiimAUUUUAFFFFABRRRQAUUUUAFFFFABRRRQAUUUUAFFFFABRRRQAUUUUAFFFFABRRRQAUUUUAFFFFABRRRQAUUUUAFFFFABRRRQAUUUUAf/Z")
READONLY = os.environ.get("AYC_READONLY", "").strip().lower() in ("1", "true", "yes")


class ToolError(Exception):
    pass


def _data_dir():
    d = os.environ.get("AYC_DATA_DIR", "")
    if not d or d.startswith("${"):
        d = os.path.join(os.path.expanduser("~"), "Documents", "AYCONTROL-MCP-PA")
    os.makedirs(d, exist_ok=True)
    return d


def _state_file():
    return os.path.join(_data_dir(), "trang-thai.json")


def _read_state():
    try:
        with open(_state_file(), "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def _write_state(st):
    tmp = _state_file() + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(st, f, ensure_ascii=False, indent=1)
    _replace(tmp, _state_file())


def _replace(src, dst):
    for i in range(8):
        try:
            os.replace(src, dst)
            return
        except PermissionError:
            time.sleep(0.15 * (i + 1))
    os.replace(src, dst)


def _current_path():
    p = os.environ.get("AYC_PROJECT", "")
    if p and not p.startswith("${"):
        return os.path.expanduser(p)
    return _read_state().get("project")


def _norm_path(p):
    if not isinstance(p, str) or not p.strip():
        raise ToolError("Thieu 'path' (duong dan day du toi file .a3z, vi du E:\\AI\\Claude\\nha-A.a3z)")
    p = os.path.abspath(os.path.expanduser(p.strip()))
    if not p.lower().endswith(".a3z"):
        raise ToolError("File phai co duoi .a3z: %s" % p)
    return p


def _proj(path=None):
    path = path or _current_path()
    if not path:
        raise ToolError("Chua mo du an. Dung ayc_open(path) de mo file .a3z co san, hoac ayc_new(path, name, knx_ip) de tao moi.")
    if not os.path.isfile(path):
        raise ToolError("Khong thay file: %s. Kiem tra duong dan, hoac dung ayc_new de tao file moi." % path)
    try:
        p = Project(path)
    except (zipfile.BadZipFile, KeyError, ValueError, AycError) as e:
        raise ToolError("Khong doc duoc %s: %s. Day khong phai file .a3z cua ayControl Editor?" % (path, e))
    p.default_tile = DEFAULT_TILE
    return p


# ---------- nhat ky, sao luu, undo ----------
def _hist_file():
    return os.path.join(_data_dir(), "lich-su.jsonl")


def _hist_add(entry):
    entry["ts"] = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with open(_hist_file(), "a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")


def _hist_read():
    out = []
    try:
        with open(_hist_file(), "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line:
                    try:
                        out.append(json.loads(line))
                    except ValueError:
                        pass
    except IOError:
        pass
    return out


def _backup(path, op):
    stem = os.path.splitext(os.path.basename(path))[0]
    d = os.path.join(_data_dir(), "backup", stem)
    os.makedirs(d, exist_ok=True)
    dst = os.path.join(d, "%s-%s.a3z" % (datetime.datetime.now().strftime("%Y%m%d-%H%M%S-%f"), re.sub(r"\W+", "_", op)[:30]))
    shutil.copy2(path, dst)
    files = sorted(os.listdir(d))
    for old in files[:-40]:
        try:
            os.remove(os.path.join(d, old))
        except OSError:
            pass
    return dst


def _counts(p):
    return {"phong": len(p.p["rooms"]), "trang": len(p.p["pages"]), "control": len(p.p["controls"]), "dia_chi": len(p.p["addresses"])}


class _Lock:
    """Khoa file don gian (nhieu AI cung ghi 1 du an): tao <file>.mcp.lock doc quyen, doi toi da ~10 giay, khoa cu > 60 giay thi bo."""
    def __init__(self, path):
        self.lp = path + ".mcp.lock"
        self.fd = None

    def __enter__(self):
        for _ in range(100):
            try:
                self.fd = os.open(self.lp, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                return self
            except FileExistsError:
                try:
                    if time.time() - os.path.getmtime(self.lp) > 60:
                        os.remove(self.lp)
                        continue
                except OSError:
                    pass
                time.sleep(0.1)
        raise ToolError("Du an dang duoc ghi boi tien trinh khac (khoa %s). Thu lai sau it giay." % self.lp)

    def __exit__(self, *a):
        try:
            if self.fd is not None:
                os.close(self.fd)
            os.remove(self.lp)
        except OSError:
            pass


def _commit(op, summary, mutate, dry_run=False, path=None):
    path = path or _current_path()
    if dry_run or not path:
        return _commit_inner(op, summary, mutate, dry_run, path)
    with _Lock(path):
        return _commit_inner(op, summary, mutate, dry_run, path)


def _commit_inner(op, summary, mutate, dry_run=False, path=None):
    """Mot duong ghi duy nhat: doc -> sua -> kiem tra -> (dry_run thi dung) -> sao luu -> ghi -> doc lai -> nhat ky."""
    if READONLY:
        raise ToolError("Che do chi doc (AYC_READONLY) dang bat: khong ghi duoc.")
    path = path or _current_path()
    p = _proj(path)
    before = _counts(p)
    result = mutate(p) or {}
    fixed = p.fix_address_names()  # file cu (<=0.2.0) co the co ten dia chi trung -> tu sua khi ghi
    if fixed:
        result["da_sua_ten_dia_chi_trung"] = len(fixed)
    errs = p.validate()
    if errs:
        raise ToolError("Ket qua se bi loi tham chieu, khong ghi gi ca: %s" % "; ".join(errs[:5]))
    after = _counts(p)
    result["thay_doi"] = {k: "%d -> %d" % (before[k], after[k]) for k in before if before[k] != after[k]} or "khong doi so luong"
    if after["control"] > FREE_LIMIT:
        result["canh_bao"] = "Du an co %d control. Ban mien phi cua ayControl chi cho %d control." % (after["control"], FREE_LIMIT)
    if dry_run:
        result["dry_run"] = True
        result["ghi_chu"] = "Chua ghi gi. Chay lai khong co dry_run de ghi."
        return result
    bk = _backup(path, op)
    tmp = path + ".mcp.tmp"
    p.save(tmp)
    _replace(tmp, path)
    q = _proj(path)  # doc lai de xac nhan
    if q.validate():
        raise ToolError("Doc lai sau khi ghi thay loi, hay dung ayc_undo.")
    _hist_add({"op": op, "file": path, "summary": summary, "backup": bk, "after": _counts(q)})
    result["da_ghi"] = path
    result["sao_luu_truoc_khi_ghi"] = bk
    return result


# ---------- tien ich ----------
def _fold(s):
    s = unicodedata.normalize("NFD", str(s).replace("đ", "d").replace("Đ", "D"))
    return "".join(c for c in s if unicodedata.category(c) != "Mn").lower()


def _req(args, key, what=None):
    v = args.get(key)
    if v is None or (isinstance(v, str) and not v.strip()):
        raise ToolError("Thieu tham so '%s'%s" % (key, (" (%s)" % what) if what else ""))
    return v


def _control_rooms(p):
    pg_room = {}
    for r in p.p["rooms"]:
        for l in r["layouts"]:
            for pid in l["pageIds"]:
                pg_room[pid] = r
    cr = {}

    def walk(comp, room):
        if comp["type"] == "grid":
            for x in comp["components"]:
                walk(x["component"], room)
        elif comp.get("controlId"):
            cr.setdefault(comp["controlId"], room)
    for pg in p.p["pages"]:
        if pg["id"] in pg_room:
            walk(pg["component"], pg_room[pg["id"]])
    return cr


CTRL_HELP = (
    "Moi control la 1 dict co 'type'. Cac loai: "
    "switch{label,ga[,status_ga]} bat/tat 1 bit; "
    "dimmer{label,switch_ga,value_ga[,switch_status_ga,value_status_ga]} den dim (DALI cung dung loai nay: bat/tat 1 bit + do sang 8 bit 0-255); "
    "blinds{label,ga} rem len/xuong 1 bit; "
    "scene{label,ga,value} nut canh (value 0-255 ghi vao ga 1 byte); "
    "status{label,ga[,texts:{'0':'Dong','1':'Mo'}]} hien trang thai 1 bit (cua, bao dong...); "
    "status so: {label,ga,dpt:'FLOAT_16'|'UNSIGNED_8'|'UNSIGNED_16',unit:'C',precision:1}; "
    "label{label} dong chu tieu de; "
    "ir{code,label?,icon?,connection?,icon_png?} nut hong ngoai Irtrans (can ayc_set_irtrans truoc; code vd 'TV_sony&command=6'; icon: POWER|UP|DOWN|LEFT|RIGHT|OKAY|BACK|MENU|MUTE|VOLUME_UP|VOLUME_DOWN hoac CUSTOM kem label/icon_png); nhom toan nut ir tu xep 3 cot nhu remote; "
    "camera{label,url[,motion_jpeg,refresh_s]} camera rtsp:// hoac http(s):// (chiem 4 hang); "
    "{id:'ct_...'} dung lai control co san. ga dang 'x/y/z'. Moi nhom co the them 'columns' (so cot tren dien thoai, mac dinh 1)."
)


def _build_control(p, spec, where):
    if not isinstance(spec, dict):
        raise ToolError("%s: moi control phai la object, vi du {\"type\":\"switch\",\"label\":\"Đèn trần\",\"ga\":\"1/0/1\"}" % where)
    if spec.get("id"):
        p.control(spec["id"])
        return spec["id"]
    t = str(spec.get("type", "")).lower().strip()
    t = {"dim": "dimmer", "dali": "dimmer", "light": "switch", "den": "switch", "rem": "blinds", "canh": "scene",
         "state": "status", "trang_thai": "status", "value": "status", "hong_ngoai": "ir", "media": "ir", "remote": "ir",
         "webcam": "camera", "cam": "camera"}.get(t, t)
    label = spec.get("label")
    if t not in ("switch", "dimmer", "blinds", "scene", "status", "label", "ir", "camera"):
        raise ToolError("%s: type '%s' khong hop le. %s" % (where, spec.get("type"), CTRL_HELP))
    if t == "ir":
        label = label if isinstance(label, str) else ""
    elif not isinstance(label, str) or not label.strip():
        raise ToolError("%s: thieu 'label' (ten hien tren man hinh, co dau duoc)" % where)

    def need(*keys):
        for k in keys:
            if not spec.get(k):
                raise ToolError("%s (%s '%s'): thieu '%s'" % (where, t, label, k))
    try:
        if t == "switch":
            need("ga")
            return p.mk_switch(label, spec["ga"], spec.get("status_ga"))
        if t == "dimmer":
            need("switch_ga", "value_ga")
            return p.mk_dimmer(label, spec["switch_ga"], spec["value_ga"], spec.get("switch_status_ga"), spec.get("value_status_ga"))
        if t == "blinds":
            need("ga")
            return p.mk_blinds(label, spec["ga"])
        if t == "scene":
            need("ga")
            if "value" not in spec:
                raise ToolError("%s (scene '%s'): thieu 'value' 0-255" % (where, label))
            return p.mk_scene(label, spec["ga"], int(spec["value"]))
        if t == "status":
            need("ga")
            texts = {str(k): str(v) for k, v in (spec.get("texts") or {}).items()}
            return p.mk_value(label, spec["ga"], spec.get("dpt", "BOOLEAN"), texts or None, spec.get("unit", ""), int(spec.get("precision", 0)))
        if t == "ir":
            need("code")
            png = None
            if spec.get("icon_png"):
                png = _read_file(spec["icon_png"], "icon_png")
            return p.mk_ir(label, spec["code"], spec.get("connection"), spec.get("icon", "CUSTOM"), png, spec.get("note"))
        if t == "camera":
            need("url")
            return p.mk_webcam(label, spec["url"], bool(spec.get("motion_jpeg")), int(spec.get("refresh_s", 0)))
        return p.mk_label(label)
    except (AycError, ValueError) as e:
        raise ToolError("%s ('%s'): %s" % (where, label, e))


def _build_groups(p, groups):
    if not isinstance(groups, list) or not groups:
        raise ToolError("'groups' phai la danh sach khong rong, vi du [{\"title\":\"Chiếu sáng\",\"controls\":[{...}]}]. " + CTRL_HELP)
    out = []
    for gi, g in enumerate(groups):
        if not isinstance(g, dict) or not isinstance(g.get("controls"), list):
            raise ToolError("groups[%d]: can {\"title\":..., \"controls\":[...]}" % gi)
        ids = [_build_control(p, c, "groups[%d].controls[%d]" % (gi, ci)) for ci, c in enumerate(g["controls"])]
        grp = {"title": str(g.get("title") or "Nhóm %d" % (gi + 1)), "controls": ids}
        if g.get("columns"):
            grp["columns"] = int(g["columns"])
        out.append(grp)
    return out


def _read_file(path, what):
    path = os.path.expanduser(str(path))
    if not os.path.isfile(path):
        raise ToolError("Khong thay file %s: %s" % (what, path))
    with open(path, "rb") as f:
        return f.read()


def _read_jpg(path):
    path = os.path.expanduser(str(path))
    if not os.path.isfile(path):
        raise ToolError("Khong thay file anh: %s" % path)
    with open(path, "rb") as f:
        b = f.read()
    if b[:2] != b"\xff\xd8":
        raise ToolError("Anh nen phai la JPEG (.jpg): %s" % path)
    return b


# ---------- cac tool ----------
TOOLS = []


def tool(name, desc, props=None, required=None, write=False):
    def deco(fn):
        TOOLS.append({"name": name, "description": desc, "write": write, "fn": fn,
                      "schema": {"type": "object", "properties": props or {}, "required": required or [], "additionalProperties": False}})
        return fn
    return deco


S = {"type": "string"}
B = {"type": "boolean"}
DRY = {"type": "boolean", "description": "true = chi xem truoc, khong ghi file"}
GROUPS = {"type": "array", "description": "Cac nhom control. " + CTRL_HELP, "items": {"type": "object"}}


@tool("ayc_info", "Phien ban MCP, du an dang mo, thu muc du lieu, che do chi doc. Goi dau tien.")
def t_info(a):
    path = _current_path()
    d = {"mcp": TITLE, "che_do_chi_doc": READONLY, "thu_muc_du_lieu": _data_dir(), "du_an_dang_mo": path,
         "python": sys.version.split()[0], "so_tool": len([t for t in TOOLS if not (READONLY and t["write"])])}
    if path and os.path.isfile(path):
        p = _proj(path)
        d["tong_quan"] = _counts(p)
        d["ten_du_an"] = p.p["label"].get("en")
    return d


@tool("ayc_open", "Mo (chon) file .a3z co san lam du an hien tai. Khong sua file.", {"path": S}, ["path"])
def t_open(a):
    path = _norm_path(a.get("path"))
    p = _proj(path)
    st = _read_state()
    st["project"] = path
    _write_state(st)
    _write_connect_file()
    return {"da_mo": path, "ten_du_an": p.p["label"].get("en"), "tong_quan": _counts(p)}


@tool("ayc_new", "Tao file .a3z moi (du an rong, 1 ket noi KNX IP) va chon lam du an hien tai. Sau do dung ayc_create_room de dung phong.",
      {"path": S, "name": {"type": "string", "description": "Ten du an hien tren app"}, "knx_ip": {"type": "string", "description": "IP KNX router/interface, vd 192.168.1.100"},
       "overwrite": B}, ["path", "name"], write=True)
def t_new(a):
    if READONLY:
        raise ToolError("Che do chi doc: khong tao file duoc.")
    path = _norm_path(a.get("path"))
    if os.path.exists(path) and not a.get("overwrite"):
        raise ToolError("File da ton tai: %s. Dat overwrite=true neu muon ghi de (se sao luu ban cu), hoac chon ten khac." % path)
    if os.path.exists(path):
        _backup(path, "new-overwrite")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    try:
        p = Project.blank(path, str(_req(a, "name")), a.get("knx_ip") or "192.168.1.100", DEFAULT_TILE)
    except AycError as e:
        raise ToolError(str(e))
    st = _read_state()
    st["project"] = path
    _write_state(st)
    _write_connect_file()
    _hist_add({"op": "new", "file": path, "summary": "tao du an %s" % a.get("name")})
    return {"da_tao": path, "tong_quan": _counts(p), "buoc_tiep": "Dung ayc_create_room(label, groups) de dung phong, roi mo file trong ayControl Editor."}


@tool("ayc_summary", "Tong quan du an dang mo: ten, ket noi KNX, danh sach phong va so control.")
def t_summary(a):
    p = _proj()
    cr = _control_rooms(p)
    n = {}
    for cid, r in cr.items():
        n[r["id"]] = n.get(r["id"], 0) + 1
    knx = [c for c in p.p["connections"] if c.get("protocol") == "KNX"]
    return {"file": p.path, "ten_du_an": p.p["label"].get("en"), "tong_quan": _counts(p),
            "ket_noi": [{"id": c["id"], "ten": c["name"], "giao_thuc": c["protocol"],
                         "dia_chi": c.get("addresses") or c.get("url")} for c in p.p["connections"]],
            "co_ket_noi_knx": bool(knx),
            "section": [{"ten": x["label"].get("en"), "so_phong": len(x["roomIds"])} for x in p.p["sections"]],
            "phong": [{"id": r["id"], "ten": r["label"].get("en"), "section": (p.section_of(r["id"]) or {"label": {}})["label"].get("en"),
                       "so_control": n.get(r["id"], 0)} for r in p.p["rooms"]]}


@tool("ayc_list_rooms", "Danh sach phong (id, ten, bieu tuong, so trang, so control).")
def t_list_rooms(a):
    p = _proj()
    cr = _control_rooms(p)
    cnt = {}
    for cid, r in cr.items():
        cnt[r["id"]] = cnt.get(r["id"], 0) + 1
    return {"phong": [{"id": r["id"], "ten": r["label"].get("en"), "section": (p.section_of(r["id"]) or {"label": {}})["label"].get("en"), "bieu_tuong": r.get("symbol"),
                       "so_trang": sum(len(l["pageIds"]) for l in r["layouts"]), "so_control": cnt.get(r["id"], 0)} for r in p.p["rooms"]]}


@tool("ayc_get_room", "Xem 1 phong: cac nhom (theo trang dien thoai) va control, kem dia chi nhom (GA) va address_id. Cau truc tra ve dung lam 'groups' cho ayc_replace_room.",
      {"room": {"type": "string", "description": "id (rm_...) hoac ten phong"}}, ["room"])
def t_get_room(a):
    p = _proj()
    try:
        r = p.room(_req(a, "room"))
    except AycError as e:
        raise ToolError(str(e))
    groups = p.room_groups(r["id"])
    shown = {c["id"] for g in groups for c in g["controls"]}
    only_other = p.room_control_ids(r["id"]) - shown
    d = {"id": r["id"], "ten": r["label"].get("en"), "bieu_tuong": r.get("symbol"), "nhom": groups}
    if only_other:
        d["luu_y"] = "%d control chi co o bo cuc khac (tablet), khong nam trong 'nhom'. Neu dung ayc_replace_room, phai them chung vao hoac dat remove_missing=true." % len(only_other)
    return d


@tool("ayc_find", "Tim control theo ten (khong phan biet dau/hoa thuong) hoac theo dia chi nhom (vd '1/0/3'). Tra phong chua control.",
      {"text": S}, ["text"])
def t_find(a):
    p = _proj()
    q = str(_req(a, "text")).strip()
    qf = _fold(q)
    cr = _control_rooms(p)
    res = []
    for c in p.p["controls"]:
        d = p.describe_control(c)
        hit = qf in _fold(d["label"])
        if not hit:
            for ad in d.get("addresses", []):
                if q in (ad.get("write"), ad.get("read")):
                    hit = True
        if hit:
            r = cr.get(c["id"])
            d["phong"] = r["label"].get("en") if r else None
            res.append(d)
    return {"tim": q, "so_ket_qua": len(res), "ket_qua": res[:50]}


@tool("ayc_create_room", "Tao phong moi voi cac nhom control; tu dung 3 bo cuc (dien thoai, tablet doc, tablet ngang). "
      "Moi nhom = 1 trang dien thoai (toi da 7 control/trang). Luu y: dong chu tieu de nhom cung la 1 control; dat titles=false de tiet kiem (ban mien phi chi 6 control).",
      {"label": {"type": "string", "description": "Ten phong, co dau duoc"}, "groups": GROUPS, "section": {"type": "string", "description": "Ten section (thuong la tang, vd 'Tầng 7'); chua co thi tu tao"}, "symbol": S, "titles": B, "image_path": S, "dry_run": DRY},
      ["label", "groups"], write=True)
def t_create_room(a):
    label = str(_req(a, "label"))

    def mutate(p):
        groups = _build_groups(p, a.get("groups"))
        kw = {"titles": a.get("titles", True) is not False}
        if a.get("section"):
            kw["section"] = str(a["section"])
        try:
            rid = p.add_room(label, groups, symbol=a.get("symbol") or "DOOR", **kw)
        except AycError as e:
            raise ToolError(str(e))
        if a.get("image_path"):
            p.set_room_image(rid, _read_jpg(a["image_path"]))
        return {"phong_moi": rid, "ten": label, "so_nhom": len(groups)}
    return _commit("create_room", "tao phong %s" % label, mutate, a.get("dry_run", False))


@tool("ayc_replace_room", "Dung lai noi dung 1 phong theo cau truc moi (giu vi tri, anh nen, bieu tuong). Dung de them/bot/doi thu tu control: "
      "lay cau truc bang ayc_get_room, sua, roi truyen lai. Control co san truyen {\"id\":\"ct_...\"}. "
      "An toan: tu choi neu phong co control khong nam trong groups (tru khi remove_missing=true).",
      {"room": S, "groups": GROUPS, "label": S, "titles": B, "remove_missing": B, "dry_run": DRY}, ["room", "groups"], write=True)
def t_replace_room(a):
    def mutate(p):
        try:
            p.room(_req(a, "room"))
        except AycError as e:
            raise ToolError(str(e))
        cand = p.all_refs()
        old_ids = p.room_control_ids(a["room"])
        groups = _build_groups(p, a.get("groups"))
        keep_ids = {cid for g in groups for cid in g["controls"]}
        missing = old_ids - keep_ids
        if missing and not a.get("remove_missing"):
            ct = {c["id"]: c for c in p.p["controls"]}
            sample = ["%s '%s'" % (ct[i]["type"], (ct[i].get("label") or {}).get("en", "")) for i in sorted(missing) if i in ct][:8]
            raise ToolError("Phong dang co %d control khong nam trong 'groups' (vd: %s). Co the chung chi nam o bo cuc tablet hoac ban bo sot. "
                            "Them {\"id\":...} cua chung vao groups, hoac dat remove_missing=true neu that su muon bo." % (len(missing), "; ".join(sample)))
        rid = p.replace_room(a["room"], groups, label=a.get("label"), titles=a.get("titles", True) is not False)
        p.prune_res()
        return {"phong": rid, "so_nhom": len(groups), "da_don_dia_chi": p.prune_addresses(cand)}
    return _commit("replace_room", "dung lai phong %s" % a.get("room"), mutate, a.get("dry_run", False))


@tool("ayc_rename_room", "Doi ten phong.", {"room": S, "label": S, "dry_run": DRY}, ["room", "label"], write=True)
def t_rename_room(a):
    def mutate(p):
        try:
            r = p.rename_room(_req(a, "room"), str(_req(a, "label")))
        except AycError as e:
            raise ToolError(str(e))
        return {"phong": r["id"], "ten_moi": a["label"]}
    return _commit("rename_room", "doi ten phong", mutate, a.get("dry_run", False))


@tool("ayc_delete_room", "Xoa phong cung cac trang va control chi thuoc phong do. Bat buoc confirm=true. Co the hoan tac bang ayc_undo.",
      {"room": S, "confirm": B, "dry_run": DRY}, ["room"], write=True)
def t_delete_room(a):
    if not a.get("confirm") and not a.get("dry_run"):
        raise ToolError("Xoa phong can confirm=true (hoac dry_run=true de xem truoc).")

    def mutate(p):
        cand = p.all_refs()
        try:
            np_, nc = p.delete_room(_req(a, "room"))
        except AycError as e:
            raise ToolError(str(e))
        p.prune_res()
        return {"da_xoa_trang": np_, "da_xoa_control": nc, "da_don_dia_chi": p.prune_addresses(cand)}
    return _commit("delete_room", "xoa phong %s" % a.get("room"), mutate, a.get("dry_run", False))


@tool("ayc_rename_control", "Doi ten (nhan) cua 1 control.", {"control_id": S, "label": S, "dry_run": DRY}, ["control_id", "label"], write=True)
def t_rename_control(a):
    def mutate(p):
        try:
            c = p.rename_control(_req(a, "control_id"), str(_req(a, "label")))
        except AycError as e:
            raise ToolError(str(e))
        return {"control": c["id"], "ten_moi": a["label"]}
    return _commit("rename_control", "doi ten control", mutate, a.get("dry_run", False))


@tool("ayc_set_address", "Doi dia chi nhom (GA) cua 1 dia chi da co. Lay address_id tu ayc_get_room / ayc_find.",
      {"address_id": S, "write_ga": {"type": "string", "description": "GA gui lenh x/y/z"}, "read_ga": {"type": "string", "description": "GA doc trang thai x/y/z"}, "dry_run": DRY},
      ["address_id"], write=True)
def t_set_address(a):
    if not a.get("write_ga") and not a.get("read_ga"):
        raise ToolError("Can it nhat 1 trong write_ga / read_ga")

    def mutate(p):
        try:
            ad = p.set_address(_req(a, "address_id"), a.get("write_ga"), a.get("read_ga"))
        except AycError as e:
            raise ToolError(str(e))
        return {"dia_chi": ad["id"], "write": ad.get("writeAddress"), "read": ad.get("readAddress")}
    return _commit("set_address", "doi GA", mutate, a.get("dry_run", False))


@tool("ayc_delete_control", "Xoa 1 control khoi moi trang. Bat buoc confirm=true. Hoan tac duoc bang ayc_undo.",
      {"control_id": S, "confirm": B, "dry_run": DRY}, ["control_id"], write=True)
def t_delete_control(a):
    if not a.get("confirm") and not a.get("dry_run"):
        raise ToolError("Xoa control can confirm=true (hoac dry_run=true de xem truoc).")

    def mutate(p):
        cand = p.all_refs()
        try:
            n = p.delete_control(_req(a, "control_id"))
        except AycError as e:
            raise ToolError(str(e))
        p.prune_res()
        return {"da_go_khoi_trang": n, "da_don_dia_chi": p.prune_addresses(cand),
                "luu_y": "Cac o trong luoi con lai khong tu don lai; dung ayc_replace_room de sap xep lai neu can."}
    return _commit("delete_control", "xoa control %s" % a.get("control_id"), mutate, a.get("dry_run", False))


@tool("ayc_set_connection", "Dat danh sach dia chi ket noi KNX (thu tu = thu tu app thu). Dung 'addresses' de ghi nhieu dia chi, vd [{'address':'192.168.1.10','port':3671},{'address':'ten.ddns.net','port':3671}] (IP trong nha truoc, dia chi tu xa sau). Hoac knx_ip + port cho 1 dia chi. Ghi de toan bo danh sach cu.",
      {"knx_ip": S, "port": {"type": "integer"},
       "addresses": {"type": "array", "description": "Danh sach {address (IP hoac ten mien), port (mac dinh 3671)}",
                     "items": {"type": "object"}},
       "dry_run": DRY}, [], write=True)
def t_set_connection(a):
    items = a.get("addresses")
    if not items:
        if not a.get("knx_ip"):
            raise ToolError("Can 'addresses' hoac 'knx_ip'")
        items = [{"address": a["knx_ip"], "port": a.get("port", 3671)}]
    if not isinstance(items, list) or not all(isinstance(i, dict) for i in items):
        raise ToolError("'addresses' phai la danh sach {address, port}")

    def mutate(p):
        try:
            c = p.set_knx_addresses(items)
        except (AycError, ValueError, TypeError) as e:
            raise ToolError(str(e))
        return {"ket_noi": c["id"], "dia_chi": c["addresses"]}
    return _commit("set_connection", "doi dia chi KNX", mutate, a.get("dry_run", False))


@tool("ayc_set_section", "Chuyen 1 phong vao 1 section (nhom phong, thuong la tang: 'Tầng 6', 'Ngoài nhà'...). Chua co section thi tu tao; section rong tu bi bo. Xem ayc_summary de biet section hien co.",
      {"room": S, "section": S, "dry_run": DRY}, ["room", "section"], write=True)
def t_set_section(a):
    def mutate(p):
        try:
            sec = p.set_room_section(_req(a, "room"), str(_req(a, "section")))
        except AycError as e:
            raise ToolError(str(e))
        return {"phong": a["room"], "section": sec["label"].get("en"),
                "cac_section": [{"ten": x["label"].get("en"), "so_phong": len(x["roomIds"])} for x in p.p["sections"]]}
    return _commit("set_section", "dua phong %s vao section %s" % (a.get("room"), a.get("section")), mutate, a.get("dry_run", False))


@tool("ayc_rename_section", "Doi ten 1 section.", {"section": S, "new_name": S, "dry_run": DRY}, ["section", "new_name"], write=True)
def t_rename_section(a):
    def mutate(p):
        try:
            sec = p.rename_section(_req(a, "section"), _req(a, "new_name"))
        except AycError as e:
            raise ToolError(str(e))
        return {"section": sec["label"].get("en")}
    return _commit("rename_section", "doi ten section %s" % a.get("section"), mutate, a.get("dry_run", False))


@tool("ayc_set_irtrans", "Them/sua ket noi hong ngoai Irtrans (HTTP) de dung nut 'ir'. Dung host (vd '192.168.1.50' hoac '192.168.1.50:9008' hoac ten mien) "
      "hoac url day du 'http://host:cong/send.htm?remote='. Moi thiet bi Irtrans 1 'name' (mac dinh 'Irtrans'); trung ten thi sua url.",
      {"host": S, "url": S, "name": S, "dry_run": DRY}, [], write=True)
def t_set_irtrans(a):
    url = a.get("url")
    if not url:
        host = str(_req(a, "host", "hoac 'url'")).strip()
        h, _, port = host.partition(":")
        if not Project._host_ok(h) or (port and not (port.isdigit() and 1 <= int(port) <= 65535)):
            raise ToolError("host khong hop le: %r (vi du 192.168.1.50 hoac 192.168.1.50:9008)" % host)
        url = "http://%s/send.htm?remote=" % host

    def mutate(p):
        try:
            c, created = p.set_http_connection(str(a.get("name") or "Irtrans"), url)
        except AycError as e:
            raise ToolError(str(e))
        return {"ket_noi": c["id"], "ten": c["name"], "url": c["url"], "da_tao_moi": created}
    return _commit("set_irtrans", "ket noi Irtrans %s" % url, mutate, a.get("dry_run", False))


@tool("ayc_create_rooms", "Tao NHIEU phong 1 lan (1 lan ghi, 1 ban sao luu, hoan tac 1 buoc). rooms=[{label, section?, symbol?, titles?, groups:[...]}]; "
      "'groups' giong ayc_create_room. Loi o phong nao thi khong ghi gi ca. Dung dry_run=true de xem truoc.",
      {"rooms": {"type": "array", "description": "Danh sach phong: {label, groups, section?, symbol?, titles?}. " + CTRL_HELP, "items": {"type": "object"}},
       "dry_run": DRY}, ["rooms"], write=True)
def t_create_rooms(a):
    rooms = a.get("rooms")
    if not isinstance(rooms, list) or not rooms:
        raise ToolError("'rooms' phai la danh sach khong rong, moi phan tu {label, groups, section?}")
    if len(rooms) > 60:
        raise ToolError("Toi da 60 phong moi lan (hien %d). Chia lam nhieu lan." % len(rooms))

    def mutate(p):
        made = []
        for i, r in enumerate(rooms):
            if not isinstance(r, dict) or not str(r.get("label", "")).strip():
                raise ToolError("rooms[%d]: thieu 'label'" % i)
            label = str(r["label"]).strip()
            try:
                groups = _build_groups(p, r.get("groups"))
            except ToolError as e:
                raise ToolError("rooms[%d] '%s': %s" % (i, label, e))
            kw = {"titles": r.get("titles", True) is not False}
            if r.get("section"):
                kw["section"] = str(r["section"])
            try:
                rid = p.add_room(label, groups, symbol=r.get("symbol") or "DOOR", **kw)
            except AycError as e:
                raise ToolError("rooms[%d] '%s': %s" % (i, label, e))
            made.append({"id": rid, "ten": label, "so_nhom": len(groups), "section": r.get("section")})
        return {"da_tao": made}
    return _commit("create_rooms", "tao %d phong" % len(rooms), mutate, a.get("dry_run", False))


# ---------- goi y tu danh sach GA ----------
_VI_WORDS = {
    "den": "đèn", "tran": "trần", "hat": "hắt", "roi": "rọi", "tuong": "tường", "tha": "thả", "cay": "cây", "ban": "bàn",
    "tu": "tủ", "bep": "bếp", "phu": "phụ", "chinh": "chính", "ruou": "rượu", "khach": "khách", "sanh": "sảnh", "vao": "vào",
    "cua": "cửa", "rem": "rèm", "quat": "quạt", "hut": "hút", "nuoc": "nước", "phong": "phòng", "giup": "giúp", "viec": "việc",
    "tho": "thờ", "hoc": "hộc", "be": "bệ", "xi": "xí", "ngoai": "ngoài", "hanh": "hành", "lang": "lang", "ngu": "ngủ",
    "giuong": "giường", "dau": "đầu", "gop": "gộp", "chum": "chùm", "tam": "tắm", "lam": "làm", "ngoi": "ngồi",
    "pk": "phòng khách", "pgv": "phòng giúp việc", "hl": "hành lang", "wc": "WC", "p": "phòng", "dl": "DL", "ninh": "ninh",
    "bao": "báo", "dong": "động", "tran_nuoc": "tràn nước", "an": "ăn", "may": "máy", "lanh": "lạnh", "gieng": "giếng",
    "troi": "trời", "san": "sân", "vuon": "vườn", "gara": "gara", "cong": "cổng", "khu": "khu", "tang": "tầng",
}
_ROOM_TOKENS = [("pk", "Phòng khách"), ("khach", "Phòng khách"), ("ruou", "Phòng rượu"), ("bep", "Phòng bếp"), ("wc", "WC"),
                ("ngu", "Phòng ngủ"), ("pn", "Phòng ngủ"), ("pgv", "Phòng giúp việc"), ("giup", "Phòng giúp việc"),
                ("hl", "Hành lang"), ("hanh", "Hành lang"), ("worship", "Phòng thờ"), ("tho", "Phòng thờ"),
                ("sanh", "Sảnh"), ("lam", "Phòng làm việc"), ("karaoke", "Phòng karaoke"), ("gym", "Phòng gym"),
                ("san", "Sân vườn"), ("vuon", "Sân vườn")]
_STATUS_PFX = re.compile(r"^\s*(status|stat|trang\s*thai|tt)\s*[_:\-\s]+\s*", re.I)
_BIT_SFX = re.compile(r"\s*\b(1|8)\s*bit\b\s*$", re.I)
_CODE_SFX = re.compile(r"\s*[-–]\s*[A-Za-z]{1,5}\s*\d[\w.\']*\s*(\([^)]*\))?\s*(ok)?\s*$", re.I)
_PAREN = re.compile(r"\s*\([^)]*\)\s*$")


def _ga_length(item):
    v = str(item.get("length") or item.get("do_dai") or item.get("dpt") or item.get("datapoint_type") or "").lower().replace(" ", "")
    m = re.match(r"^dp(?:s)?t-?(\d+)", v)
    if m:
        return {1: "bit", 5: "byte", 6: "byte", 9: "2byte"}.get(int(m.group(1)), "other")
    if v in ("1bit", "1"):
        return "bit"
    if v in ("1byte", "8bit"):
        return "byte"
    if v in ("2byte", "2bytes", "16bit"):
        return "2byte"
    return ""


def _parse_gas(a):
    out = []
    if a.get("csv_path"):
        path = os.path.expanduser(str(a["csv_path"]))
        if not os.path.isfile(path):
            raise ToolError("Khong thay file CSV: %s" % path)
        import csv
        with open(path, "rb") as f:
            raw = f.read()
        for enc in ("utf-8-sig", "utf-16", "cp1258", "latin-1"):
            try:
                text = raw.decode(enc)
                break
            except (UnicodeDecodeError, UnicodeError):
                continue
        head = text.splitlines()[0] if text.strip() else ""
        delim = max(";,\t", key=head.count)
        rows = list(csv.reader(text.splitlines(), delimiter=delim))
        if not rows:
            raise ToolError("File CSV rong")
        hdr = [_fold(h).strip() for h in rows[0]]

        def col(names):
            for i, h in enumerate(hdr):
                if h in names:
                    return i
            return None
        ia = col(("address", "dia chi", "ga", "group address", "dia chi nhom"))
        iname = col(("group name", "name", "ten", "ten ga"))
        if iname is None:
            iname = col(("description",))
        idpt = col(("datapointtype", "datapoint type", "dpt", "kieu", "do dai"))
        if ia is None:
            ia, iname = 0, 1
        for r in rows[1:]:
            if ia < len(r) and GA_RE.match(r[ia].strip()):
                out.append({"ga": r[ia].strip(), "name": (r[iname].strip() if iname is not None and iname < len(r) else ""),
                            "dpt": (r[idpt].strip() if idpt is not None and idpt < len(r) else "")})
    for g in (a.get("gas") or []):
        if isinstance(g, str):
            m = re.match(r"^\s*(\d+/\d+/\d+)\s*[|;,:\t ]\s*(.*)$", g)
            if not m:
                raise ToolError("gas: chuoi phai co dang 'x/y/z ten' hoac 'x/y/z|ten': %r" % g)
            out.append({"ga": m.group(1), "name": m.group(2).strip()})
        elif isinstance(g, dict):
            ga = str(g.get("ga") or g.get("address") or "").strip()
            if not GA_RE.match(ga):
                raise ToolError("gas: dia chi nhom sai dinh dang x/y/z: %r" % ga)
            d = dict(g)
            d["ga"] = ga
            d["name"] = str(g.get("ten") or g.get("name") or "")
            out.append(d)
        else:
            raise ToolError("gas: moi phan tu la {ga,name,length?} hoac chuoi 'x/y/z ten'")
    if not out:
        raise ToolError("Can 'gas' (danh sach [{ga,name,length?}]) hoac 'csv_path' (file CSV xuat tu ETS).")
    return out


def _vi_label(base):
    words = [w for w in re.split(r"[\s_]+", base.strip()) if w]
    res, prev = [], ""
    for w in words:
        m = re.match(r"^[pP]\.(\w+)$", w)
        if m:
            res.append("phòng")
            w, prev = m.group(1), "phòng"
        k = _fold(w)
        if k == "an":
            v = "ăn" if prev in ("bàn", "phòng", "ban", "phong") else w.lower()
        elif k in _VI_WORDS:
            v = _VI_WORDS[k]
        else:
            v = w if (w.isupper() or re.search(r"\d", w)) else w.lower()
        res.append(v)
        prev = v
    t = " ".join(res).strip()
    return t[:1].upper() + t[1:] if t else base


def _room_hint(key):
    toks = set(re.split(r"[^a-z0-9]+", key))
    if "ban" in toks and "an" in toks:
        return "Phòng ăn"
    for tok, room in _ROOM_TOKENS:
        if tok in toks:
            return room
    return "Chưa phân phòng"


_SKIP_RULES = [
    (re.compile(r"^8\s*bit|\bscene"), "dia chi canh (scene) 1 byte: can gia tri 0-255 cua tung canh, hoi nguoi dung roi tao nut scene{ga,value}"),
    (re.compile(r"\bctnn\b"), "ngo vao nut nhan nhap nha (khong phai den/cam bien de hien thi)"),
    (re.compile(r"^khoa\b|\bkhoa_"), "dia chi khoa cam bien"),
    (re.compile(r"thermostat|fan speed|setpoint|valve|ventilation|heating|cooling|temperature|nhiet|dieu hoa|\bdh\d"), "dieu hoa/nhiet do: chua tu dong, dung status{dpt:FLOAT_16,unit:C} + switch thu cong"),
    (re.compile(r"\bcb\b|\bcam bien\b|\bpir\b"), "cam bien (hien tai chi tu dong cho an ninh/cua)"),
]
_LIGHT = re.compile(r"\b(den|led|downlight|dl|chum|hat|roi|tha)\b")
_BLIND = re.compile(r"\b(rem|curtain|blind)\b")
_SEC = re.compile(r"an ninh|canh bao|bao dong|tran nuoc|\bcua\b|\bcong\b|khoa cua")


@tool("ayc_plan_from_ga", "KHONG GHI GI. Doc danh sach dia chi nhom (GA) va DE XUAT control: ghep dia chi lenh voi 'Status_...', ghep den dim '... 1bit' + '... 8bit' thanh 1 dimmer, "
      "goi y loai (den/dimmer/rem/trang thai an ninh), ten tieng Viet va phong. Bo qua scene, ngo vao nut nhan, dieu hoa (co ly do). "
      "Nguon: gas=[{ga,name,length?}] (lay tu svs_knx_ga_list/ga_get_list...) hoac csv_path (CSV xuat tu ETS). Ket qua la GOI Y: hay xac nhan phong/ten voi nguoi dung, "
      "sau do dua 'spec' vao ayc_create_rooms.",
      {"gas": {"type": "array", "description": "[{ga:'4/7/14', name:'Den tran khu pk-DL4.6 1bit', length:'1 Bit'}] (length/do_dai/dpt khong bat buoc)", "items": {"type": ["object", "string"]}},
       "csv_path": S, "prefix": {"type": "string", "description": "Chi xet GA bat dau bang tien to nay, vd '4/'"}}, [])
def t_plan_from_ga(a):
    gas = _parse_gas(a)
    pre = str(a.get("prefix") or "")
    if pre:
        gas = [g for g in gas if g["ga"].startswith(pre)]
        if not gas:
            raise ToolError("Khong co dia chi nao bat dau bang '%s'" % pre)
    recs, skipped = {}, []
    for g in gas:
        name, f = g["name"], _fold(g["name"])
        reason = next((why for rx, why in _SKIP_RULES if rx.search(f)), None)
        if reason:
            skipped.append({"ga": g["ga"], "ten": name, "ly_do": reason})
            continue
        status = bool(_STATUS_PFX.match(name))
        base = _STATUS_PFX.sub("", name)
        m = _BIT_SFX.search(base)
        bits = int(m.group(1)) if m else None
        base = _BIT_SFX.sub("", base)
        if bits is None:
            ln = _ga_length(g)
            bits = 1 if ln == "bit" else 8 if ln == "byte" else None
        label_src = _PAREN.sub("", _CODE_SFX.sub("", base)).strip(" -_")
        key = _fold(label_src)
        r = recs.setdefault(key, {"ten_goc": label_src, "cmd1": None, "cmd8": None, "st1": None, "st8": None, "ga_names": []})
        if bits == 8:
            r["st8" if status else "cmd8"] = g["ga"]
        elif bits == 1 or bits is None:
            r["st1" if status else "cmd1"] = g["ga"]
        r["ga_names"].append(name)
    out, ask = [], []
    for key, r in recs.items():
        label = _vi_label(r["ten_goc"])
        room = _room_hint(key)
        if r["cmd8"] and r["cmd1"]:
            spec = {"type": "dimmer", "label": label, "switch_ga": r["cmd1"], "value_ga": r["cmd8"]}
            if r["st1"]:
                spec["switch_status_ga"] = r["st1"]
            if r["st8"]:
                spec["value_status_ga"] = r["st8"]
            kind = "dimmer"
        elif r["cmd8"] and not r["cmd1"]:
            skipped.append({"ga": r["cmd8"], "ten": r["ten_goc"], "ly_do": "chi co dia chi 8 bit, thieu dia chi bat/tat 1 bit de lam dimmer"})
            continue
        elif r["cmd1"]:
            if _BLIND.search(key):
                spec, kind = {"type": "blinds", "label": label, "ga": r["cmd1"]}, "blinds"
            elif _SEC.search(key) and not _LIGHT.search(key):
                spec, kind = {"type": "status", "label": label, "ga": r["cmd1"]}, "status"
                ask.append("'%s' (%s) la trang thai: 0 la Mo hay Dong? (dat texts, vd {\"0\":\"Mở\",\"1\":\"Đóng\"})" % (label, r["cmd1"]))
            else:
                spec = {"type": "switch", "label": label, "ga": r["cmd1"]}
                if r["st1"]:
                    spec["status_ga"] = r["st1"]
                kind = "den" if _LIGHT.search(key) else "switch_khac"
        else:
            skipped.append({"ga": r["st1"] or r["st8"], "ten": r["ten_goc"], "ly_do": "chi co dia chi trang thai, khong co dia chi lenh"})
            continue
        out.append({"phong_goi_y": room, "loai": kind, "ten_goc": r["ten_goc"], "spec": spec})
    out.sort(key=lambda x: (x["phong_goi_y"], x["loai"]))
    by_room = {}
    for x in out:
        by_room[x["phong_goi_y"]] = by_room.get(x["phong_goi_y"], 0) + 1
    ask.append("Ten tieng Viet va phong chi la GOI Y tu ten ETS (vd 'roi', 'tran' co the khac nghia theo nha). Xac nhan voi nguoi dung truoc khi tao.")
    return {"so_ga_doc": len(gas), "so_control_de_xuat": len(out), "theo_phong": by_room, "de_xuat": out,
            "bo_qua": skipped, "cau_hoi_cho_nguoi_dung": ask,
            "buoc_tiep": "Chon control can dung, nhom theo phong/trang (Hoat canh, Chieu sang, Rem, An ninh...), roi goi ayc_create_rooms (dry_run=true truoc). Ban mien phi chi 6 control."}


@tool("ayc_set_room_image", "Dat anh nen (o phong tren man hinh chinh) cho phong tu file JPEG tren may.",
      {"room": S, "image_path": {"type": "string", "description": "duong dan file .jpg"}, "dry_run": DRY}, ["room", "image_path"], write=True)
def t_set_room_image(a):
    def mutate(p):
        try:
            p.set_room_image(_req(a, "room"), _read_jpg(_req(a, "image_path")))
        except AycError as e:
            raise ToolError(str(e))
        return {"phong": a["room"], "anh": a["image_path"]}
    return _commit("set_room_image", "doi anh phong", mutate, a.get("dry_run", False))


@tool("ayc_backup", "Sao luu file du an hien tai vao thu muc du lieu (backup/<ten>/).", write=True)
def t_backup(a):
    path = _current_path()
    _proj(path)
    return {"da_sao_luu": _backup(path, "manual")}


@tool("ayc_history", "Nhat ky cac lan ghi gan day (moi nhat o cuoi).", {"limit": {"type": "integer"}})
def t_history(a):
    path = _current_path()
    h = [x for x in _hist_read() if not path or x.get("file") == path]
    return {"so_muc": len(h), "gan_day": h[-int(a.get("limit", 15)):]}


@tool("ayc_undo", "Hoan tac lan ghi gan nhat tren du an hien tai (khoi phuc tu ban sao luu). Co the goi nhieu lan de lui nhieu buoc.", write=True)
def t_undo(a):
    if READONLY:
        raise ToolError("Che do chi doc.")
    path = _current_path()
    _proj(path)
    hist = [x for x in _hist_read() if x.get("file") == path]
    restored = {x.get("restored") for x in hist if x.get("op") == "undo"}
    cands = [x for x in hist if x.get("backup") and x["backup"] not in restored and os.path.isfile(x["backup"])]
    if not cands:
        raise ToolError("Khong con ban sao luu nao de hoan tac.")
    last = cands[-1]
    safety = _backup(path, "undo-safety")
    tmp = path + ".mcp.tmp"
    shutil.copy2(last["backup"], tmp)
    _replace(tmp, path)
    _hist_add({"op": "undo", "file": path, "summary": "hoan tac: %s" % last.get("summary"), "restored": last["backup"], "safety_backup": safety})
    return {"da_hoan_tac": last.get("summary"), "tong_quan": _counts(_proj(path)), "ban_truoc_khi_hoan_tac": safety}


@tool("ayc_diagnostics", "Kiem tra du an: tham chieu id, o vuot luoi, ten dia chi trung (Editor khong mo duoc), dia chi mo coi, so control so voi gioi han ban mien phi.")
def t_diag(a):
    p = _proj()
    errs = p.validate()
    used = set()
    for c in p.p["controls"]:
        used.update(p.refs_of(c))
    orphan = [x["id"] for x in p.p["addresses"] if x["id"] not in used]
    n = len(p.p["controls"])
    return {"file": p.path, "loi": errs, "dia_chi_mo_coi": orphan[:20], "so_dia_chi_mo_coi": len(orphan),
            "tong_quan": _counts(p), "dat_gioi_han_mien_phi": n <= FREE_LIMIT,
            "meta": p.data["meta"], "ket_luan": "OK" if not errs else "CO LOI"}


@tool("ayc_fix_names", "Sua ten dia chi bi trung (loi Editor 'Duplicate address name ...', khong mo duoc file): them GA vao sau ten, vd 'Tung bung [2/0/0]'. "
      "Nhan tren app khong doi. File tao tu ban <=0.2.0 co nhieu phong cung ten control thi can chay 1 lan.",
      {"dry_run": DRY}, [], write=True)
def t_fix_names(a):
    def mut(p):
        ch = p.fix_address_names()
        return {"so_ten_da_sua": len(ch), "vi_du": [{"id": i, "cu": o, "moi": n} for i, o, n in ch[:10]],
                "ghi_chu": "Khong co ten trung." if not ch else "Da them GA vao ten dia chi trung."}
    return _commit("fix_names", "sua ten dia chi trung", mut, a.get("dry_run"))


def _write_connect_file():
    try:
        with open(os.path.join(_data_dir(), "DANG-KET-NOI.txt"), "w", encoding="utf-8") as f:
            f.write("%s\nDu an dang mo: %s\n" % (TITLE, _current_path()))
    except OSError:
        pass


# ---------- giao thuc MCP ----------
def _instructions():
    s = ("%s. MCP dung file giao dien ayControl (.a3z) tu danh sach dia chi nhom KNX; KHONG dieu khien truc tiep. "
         "Quy trinh: ayc_info -> ayc_new(path,name,knx_ip) hoac ayc_open(path) -> ayc_create_room(label, groups) -> mo file bang ayControl Editor, chuyen len dien thoai. "
         "Moi lan ghi deu sao luu va co the ayc_undo; ghi thu bang dry_run=true. Ten co dau tieng Viet duoc. " % TITLE)
    s += "Control: " + CTRL_HELP
    try:
        path = _current_path()
        if path and os.path.isfile(path):
            p = _proj(path)
            s += " DU AN DANG MO: %s (%s), %s." % (path, p.p["label"].get("en"), _counts(p))
        else:
            s += " Chua mo du an nao."
    except Exception:
        pass
    return s


def _tools_list():
    return [{"name": t["name"], "description": t["description"], "inputSchema": t["schema"]}
            for t in TOOLS if not (READONLY and t["write"])]


def _call(name, args):
    t = next((x for x in TOOLS if x["name"] == name), None)
    if not t or (READONLY and t["write"]):
        raise ToolError("Khong co tool '%s'. Danh sach: %s" % (name, ", ".join(x["name"] for x in TOOLS if not (READONLY and x["write"]))))
    if not isinstance(args, dict):
        args = {}
    extra = set(args) - set(t["schema"]["properties"])
    if extra:
        raise ToolError("Tham so la: %s. Tool %s nhan: %s" % (sorted(extra), name, sorted(t["schema"]["properties"])))
    for k in t["schema"]["required"]:
        if args.get(k) in (None, ""):
            raise ToolError("Thieu tham so bat buoc '%s' cua %s" % (k, name))
    return t["fn"](args)


def _send(msg):
    sys.stdout.write(json.dumps(msg, ensure_ascii=True) + "\n")
    sys.stdout.flush()


def handle(msg):
    mid, method = msg.get("id"), msg.get("method")
    if method is None:
        return None
    if mid is None:
        return None  # notification
    try:
        if method == "initialize":
            pv = (msg.get("params") or {}).get("protocolVersion") or "2024-11-05"
            return {"jsonrpc": "2.0", "id": mid, "result": {
                "protocolVersion": pv, "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {"name": NAME, "title": TITLE, "version": SERVER_VERSION}, "instructions": _instructions()}}
        if method == "ping":
            return {"jsonrpc": "2.0", "id": mid, "result": {}}
        if method == "tools/list":
            return {"jsonrpc": "2.0", "id": mid, "result": {"tools": _tools_list()}}
        if method == "tools/call":
            prm = msg.get("params") or {}
            try:
                res = _call(prm.get("name"), prm.get("arguments") or {})
                return {"jsonrpc": "2.0", "id": mid, "result": {"content": [{"type": "text", "text": json.dumps(res, ensure_ascii=False, indent=1)}]}}
            except ToolError as e:
                return {"jsonrpc": "2.0", "id": mid, "result": {"isError": True, "content": [{"type": "text", "text": "LOI: %s" % e}]}}
            except AycError as e:
                return {"jsonrpc": "2.0", "id": mid, "result": {"isError": True, "content": [{"type": "text", "text": "LOI: %s" % e}]}}
            except Exception as e:  # loi khong luong truoc: bao ro, khong sap server
                return {"jsonrpc": "2.0", "id": mid, "result": {"isError": True, "content": [{"type": "text", "text": "LOI NOI BO (%s): %s. Bao lai cho nguoi lam MCP kem lenh vua goi." % (type(e).__name__, e)}]}}
        return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": "Method not found: %s" % method}}
    except Exception as e:
        return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32603, "message": str(e)}}


def main():
    if "--version" in sys.argv:
        print(TITLE)
        return
    if "--dem-tool" in sys.argv:
        print(len(_tools_list()))
        return
    try:
        sys.stdin.reconfigure(encoding="utf-8")
    except Exception:
        pass
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except ValueError:
            _send({"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Parse error"}})
            continue
        if isinstance(msg, list):
            outs = [r for r in (handle(m) for m in msg) if r]
            if outs:
                _send(outs)
            continue
        r = handle(msg)
        if r:
            _send(r)


if __name__ == "__main__":
    main()
