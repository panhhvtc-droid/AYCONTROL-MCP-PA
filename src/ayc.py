# -*- coding: utf-8 -*-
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
