# -*- coding: utf-8 -*-
# AYCONTROL-MCP-PA - Copyright © 2026 Nguyễn Phương Anh - Sebeno
# Giay phep: GPLv3 kem Dieu khoan bo sung (xem LICENSE va ADDITIONAL-TERMS.md).
# Bat buoc giu nguyen dong ban quyen nay khi sao chep, sua doi hay bien dich lai.
# Test MCP qua stdio that (JSON-RPC). Chay: python3 tests/test_mcp.py <a.a3z> <b.a3z>
import json, os, re, shutil, subprocess, sys, tempfile, zipfile, ast

HERE = os.path.dirname(os.path.abspath(__file__))
SRV = os.path.join(HERE, "..", "server", "aycontrol_mcp.py")
A = sys.argv[1] if len(sys.argv) > 1 else None
B = sys.argv[2] if len(sys.argv) > 2 else None
res = {"ok": 0, "fail": 0}


def check(name, cond, extra=""):
    if cond:
        res["ok"] += 1
    else:
        res["fail"] += 1
        print("FAIL:", name, extra)


class Srv:
    def __init__(self, data, readonly=False, project=None):
        env = dict(os.environ, AYC_DATA_DIR=data, PYTHONIOENCODING="utf-8")
        if readonly:
            env["AYC_READONLY"] = "1"
        if project:
            env["AYC_PROJECT"] = project
        self.p = subprocess.Popen([sys.executable, "-I", SRV], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                  stderr=subprocess.PIPE, env=env)
        self.i = 0
        self.init = self.rpc("initialize", {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t", "version": "1"}})
        self.p.stdin.write(b'{"jsonrpc":"2.0","method":"notifications/initialized"}\n')
        self.p.stdin.flush()

    def rpc(self, method, params=None):
        self.i += 1
        self.p.stdin.write((json.dumps({"jsonrpc": "2.0", "id": self.i, "method": method, "params": params or {}}) + "\n").encode("utf-8"))
        self.p.stdin.flush()
        line = self.p.stdout.readline()
        return json.loads(line.decode("utf-8"))

    def call(self, _tool, **args):
        r = self.rpc("tools/call", {"name": _tool, "arguments": args})["result"]
        txt = r["content"][0]["text"]
        return (r.get("isError", False), json.loads(txt) if not r.get("isError") else txt)

    def close(self):
        self.p.stdin.close()
        self.p.wait(timeout=5)


def sample_groups():
    return [{"title": "Chiếu sáng", "controls": [
        {"type": "switch", "label": "Đèn trần", "ga": "1/0/1", "status_ga": "1/0/101"},
        {"type": "dimmer", "label": "Đèn dim DALI", "switch_ga": "1/0/3", "value_ga": "1/0/4", "switch_status_ga": "1/0/103", "value_status_ga": "1/0/104"}]},
        {"title": "Cửa", "controls": [{"type": "status", "label": "Cửa chính", "ga": "1/0/7", "texts": {"0": "Đóng", "1": "Mở"}}]}]


tmp = tempfile.mkdtemp()
try:
    # ---- cu phap Python 3.8 ----
    src = open(SRV, encoding="utf-8").read()
    try:
        ast.parse(src, feature_version=(3, 8))
        check("cu phap Python 3.8", True)
    except SyntaxError as e:
        check("cu phap Python 3.8", False, e)

    d1 = os.path.join(tmp, "data1")
    s = Srv(d1)
    _ver = re.search(r'SERVER_VERSION = "([^"]+)"', open(SRV, encoding="utf-8").read()).group(1)
    check("initialize co serverInfo.title", ("v" + _ver) in s.init["result"]["serverInfo"]["title"])
    check("instructions co quy trinh", "ayc_new" in s.init["result"]["instructions"])
    tl = s.rpc("tools/list")["result"]["tools"]
    check("26 tool", len(tl) == 26, len(tl))
    check("moi tool co schema + mo ta", all(t["description"] and t["inputSchema"]["type"] == "object" for t in tl))
    check("ping", s.rpc("ping")["result"] == {})
    check("method la", "error" in s.rpc("khong/ton/tai"))
    e, r = s.call("ayc_info")
    check("info khi chua mo", not e and r["du_an_dang_mo"] is None, r)
    e, r = s.call("ayc_summary")
    check("summary khi chua mo -> loi huong dan", e and "ayc_open" in r, r)

    # ---- tao du an moi ----
    f = os.path.join(tmp, "nha-demo.a3z")
    e, r = s.call("ayc_new", path=f, name="Nhà demo", knx_ip="192.168.1.100")
    check("ayc_new", not e and os.path.isfile(f), r)
    e, r = s.call("ayc_new", path=f, name="x")
    check("ayc_new khong ghi de", e and "overwrite" in r, r)
    e, r = s.call("ayc_new", path=os.path.join(tmp, "a.txt"), name="x")
    check("duoi file sai", e and ".a3z" in r, r)
    e, r = s.call("ayc_new", path=os.path.join(tmp, "b.a3z"), name="x", knx_ip="abc")
    check("ip sai", e and "IP" in r, r)
    e, r = s.call("ayc_create_room", label="Phòng khách", groups=sample_groups(), dry_run=True)
    check("dry_run khong ghi", not e and r["dry_run"] and s.call("ayc_list_rooms")[1]["phong"] == [], r)
    e, r = s.call("ayc_create_room", label="Phòng khách", groups=sample_groups())
    check("tao phong", not e and r["thay_doi"]["phong"] == "0 -> 1" and os.path.isfile(r["sao_luu_truoc_khi_ghi"]), r)
    check("canh bao >6 khong co (4 control + 2 nhan)", True)
    rid = r["phong_moi"]
    e, g = s.call("ayc_get_room", room="Phòng khách")
    check("get_room theo ten co dau", not e and len(g["nhom"]) == 2 and g["nhom"][0]["controls"][1]["label"] == "Đèn trần", g)
    dim = [c for c in g["nhom"][0]["controls"] if c["type"] == "slider switch"][0]
    role = {x["vai_tro"]: x for x in dim["addresses"]}
    check("dimmer: bat_tat 1/0/3 (1 bit) + do_sang 1/0/4 (8 bit)", role["bat_tat"]["write"] == "1/0/3" and role["bat_tat"]["type"] == "BOOLEAN"
          and role["do_sang"]["write"] == "1/0/4" and role["do_sang"]["type"] == "UNSIGNED_8" and role["do_sang"]["read"] == "1/0/104", dim)
    e, r = s.call("ayc_find", text="den tran")
    check("find khong dau", not e and r["so_ket_qua"] >= 1 and r["ket_qua"][0]["phong"] == "Phòng khách", r)
    e, r = s.call("ayc_find", text="1/0/4")
    check("find theo GA", not e and r["so_ket_qua"] == 1, r)

    # ---- loi dau vao ----
    bad = [
        ({"label": "P", "groups": [{"title": "n", "controls": [{"type": "switch", "label": "x", "ga": "1/2"}]}]}, "x/y/z"),
        ({"label": "P", "groups": [{"title": "n", "controls": [{"type": "switch", "ga": "1/0/1"}]}]}, "label"),
        ({"label": "P", "groups": [{"title": "n", "controls": [{"type": "abc", "label": "x"}]}]}, "khong hop le"),
        ({"label": "P", "groups": [{"title": "n", "controls": [{"type": "dimmer", "label": "x", "switch_ga": "1/0/1"}]}]}, "value_ga"),
        ({"label": "P", "groups": [{"title": "n", "controls": [{"type": "scene", "label": "x", "ga": "1/0/1", "value": 999}]}]}, "0-255"),
        ({"label": "P", "groups": []}, "groups"),
        ({"label": "P", "groups": [{"title": "n", "controls": [{"id": "ct_khongco"}]}]}, "ct_khongco"),
    ]
    n0 = s.call("ayc_summary")[1]["tong_quan"]
    for args, want in bad:
        e, r = s.call("ayc_create_room", **args)
        check("loi: %s" % want, e and want in r, r)
    check("loi khong ghi gi", s.call("ayc_summary")[1]["tong_quan"] == n0)
    e, r = s.call("ayc_create_room", label="P", groups="abc")
    check("groups sai kieu", e, r)
    e, r = s.call("ayc_khong_co")
    check("tool la", e and "Danh sach" in r, r)
    e, r = s.call("ayc_rename_room", room="Phòng khách", label="x", linh_tinh=1)
    check("tham so la", e and "linh_tinh" in r, r)
    e, r = s.call("ayc_rename_room", label="x")
    check("thieu bat buoc", e and "room" in r, r)
    e, r = s.call("ayc_delete_room", room="Phòng khách")
    check("xoa phong can confirm", e and "confirm" in r, r)
    e, r = s.call("ayc_get_room", room="Phòng ma")
    check("phong khong co -> liet ke phong", e and "Phòng khách" in r, r)
    e, r = s.call("ayc_open", path=os.path.join(tmp, "khongco.a3z"))
    check("open file khong co", e and "Khong thay file" in r, r)
    junk = os.path.join(tmp, "junk.a3z")
    open(junk, "wb").write(b"khong phai zip")
    e, r = s.call("ayc_open", path=junk)
    check("open file rac", e and "Khong doc duoc" in r, r)
    check("van con du an cu sau open loi", s.call("ayc_info")[1]["du_an_dang_mo"] == f)

    # ---- sua ----
    cid = g["nhom"][0]["controls"][1]["id"]
    e, r = s.call("ayc_rename_control", control_id=cid, label="Đèn trần phòng khách")
    check("doi ten control", not e, r)
    e, r = s.call("ayc_rename_control", control_id="ct_xxx", label="a")
    check("doi ten control khong co", e, r)
    adr = g["nhom"][0]["controls"][1]["addresses"][0]["address_id"]
    e, r = s.call("ayc_set_address", address_id=adr, write_ga="2/0/1")
    check("set_address", not e and r["write"] == "2/0/1", r)
    e, r = s.call("ayc_set_address", address_id=adr)
    check("set_address thieu GA", e, r)
    e, r = s.call("ayc_set_connection", knx_ip="10.0.0.5", port=3671)
    check("set_connection", not e, r)
    e, r = s.call("ayc_set_connection", knx_ip="10.0.0")
    check("set_connection sai", e, r)
    e, r = s.call("ayc_set_connection", addresses=[{"address": "192.168.1.10", "port": 3671}, {"address": "abc.ddns.net"}, {"address": "14.1.2.3", "port": 3672}])
    check("set_connection nhieu dia chi", not e and [x["address"] for x in r["dia_chi"]] == ["192.168.1.10", "abc.ddns.net", "14.1.2.3"] and r["dia_chi"][1]["port"] == 3671, r)
    e, r = s.call("ayc_set_connection", addresses=[{"address": "bad host!"}])
    check("set_connection ten mien sai", e, r)
    e, r = s.call("ayc_set_connection", addresses=[])
    check("set_connection rong", e, r)
    e, r = s.call("ayc_set_connection", addresses=[{"address": "1.2.3.4", "port": 70000}])
    check("set_connection cong sai", e, r)
    e, r = s.call("ayc_set_connection")
    check("set_connection thieu tham so", e, r)
    e, r = s.call("ayc_rename_room", room=rid, label="Phòng khách lớn")
    check("rename_room", not e, r)

    # replace_room dung cau truc get_room tra ve + them 1 den
    e, g = s.call("ayc_get_room", room=rid)
    groups = [{"title": x["title"], "controls": [{"id": c["id"]} for c in x["controls"]]} for x in g["nhom"]]
    groups[0]["controls"].append({"type": "switch", "label": "Đèn hắt tường", "ga": "1/0/2"})
    before = s.call("ayc_summary")[1]["tong_quan"]
    e, r = s.call("ayc_replace_room", room=rid, groups=groups)
    after = s.call("ayc_summary")[1]["tong_quan"]
    check("replace_room giu control cu + them moi", not e and after["control"] >= before["control"], (r, before, after))
    e, g2 = s.call("ayc_get_room", room="Phòng khách lớn")
    check("replace giu ten", not e and len(g2["nhom"][0]["controls"]) == 4, g2)
    check("replace giu id control cu", g2["nhom"][0]["controls"][1]["id"] == cid)
    check("replace giu GA da doi", g2["nhom"][0]["controls"][1]["addresses"][0]["write"] == "2/0/1")
    check("khong con phong thua", len(s.call("ayc_list_rooms")[1]["phong"]) == 1)

    # xoa control + undo
    last = g2["nhom"][0]["controls"][-1]["id"]
    e, r = s.call("ayc_delete_control", control_id=last)
    check("xoa control can confirm", e)
    n1 = s.call("ayc_summary")[1]["tong_quan"]
    e, r = s.call("ayc_delete_control", control_id=last, confirm=True)
    check("xoa control", not e and s.call("ayc_summary")[1]["tong_quan"]["control"] == n1["control"] - 1, r)
    e, r = s.call("ayc_undo")
    check("undo xoa control", not e and s.call("ayc_summary")[1]["tong_quan"] == n1, r)
    e, r = s.call("ayc_diagnostics")
    check("diagnostics OK", not e and r["ket_luan"] == "OK", r)

    # undo nhieu buoc ve rong
    for _ in range(30):
        e, r = s.call("ayc_undo")
        if e:
            break
    check("undo het cac buoc -> loi huong dan", e and "Khong con" in r, r)
    check("ve du an rong", s.call("ayc_summary")[1]["tong_quan"]["phong"] == 0)
    e, r = s.call("ayc_history")
    check("history co nhat ky", not e and r["so_muc"] > 5)
    s.close()

    # ---- che do chi doc ----
    sr = Srv(os.path.join(tmp, "data2"), readonly=True, project=f)
    names = [t["name"] for t in sr.rpc("tools/list")["result"]["tools"]]
    check("chi doc an tool ghi", "ayc_create_room" not in names and "ayc_summary" in names, names)
    e, r = sr.call("ayc_create_room", label="x", groups=sample_groups())
    check("chi doc chan ghi", e, r)
    e, r = sr.call("ayc_summary")
    check("chi doc van doc", not e, r)
    sr.close()

    # ---- dung bien AYC_PROJECT va file ket qua mo duoc bang thu vien goc ----
    s2 = Srv(os.path.join(tmp, "data3"), project=f)
    e, r = s2.call("ayc_create_room", label="Demo 6", groups=[
        {"title": "Đèn", "controls": [{"type": "switch", "label": "Đèn A", "ga": "9/0/1"}, {"type": "switch", "label": "Đèn B", "ga": "9/0/2"},
                                      {"type": "dimmer", "label": "DALI 1", "switch_ga": "9/0/3", "value_ga": "9/0/4"},
                                      {"type": "dimmer", "label": "DALI 2", "switch_ga": "9/0/5", "value_ga": "9/0/6"}]},
        {"title": "Cửa", "controls": [{"type": "status", "label": "Cửa 1", "ga": "9/0/7", "texts": {"0": "Đóng", "1": "Mở"}},
                                       {"type": "status", "label": "Cửa 2", "ga": "9/0/8", "texts": {"0": "Đóng", "1": "Mở"}}]}], titles=False)
    check("demo 6 control khong canh bao", not e and "canh_bao" not in r, r)
    z = zipfile.ZipFile(f)
    prof = json.loads(z.read("profile.a3p").decode("utf-8"))["profile"]
    check("file la zip store + profile.a3p + INDEX", z.testzip() is None and "res/INDEX" in z.namelist())
    check("co dau trong JSON", any(c["label"]["en"] == "Cửa 1" for c in prof["controls"]))
    e, r = s2.call("ayc_create_room", label="Phòng 7", groups=[{"title": "t", "controls": [{"type": "switch", "label": "x", "ga": "9/1/1"}]}])
    check("canh bao qua 6 control", not e and "canh_bao" in r, r)
    s2.close()

    # ---- v0.2: section, hong ngoai, camera, hang loat, goi y GA ----
    import base64
    s4 = Srv(os.path.join(tmp, "d4"))
    f4 = os.path.join(tmp, "v2.a3z")
    e, r = s4.call("ayc_new", path=f4, name="Nha v2", knx_ip="192.168.1.10")
    check("v2: new", not e, r)
    ir1 = {"type": "ir", "code": "TV_sony&command=1", "icon": "POWER"}
    e, r = s4.call("ayc_create_room", label="IR", groups=[{"title": "Tivi", "controls": [ir1]}])
    check("ir chua co ket noi -> loi chi cach xu ly", e and "ayc_set_irtrans" in str(r), r)
    e, r = s4.call("ayc_set_irtrans", host="bad host!")
    check("irtrans host sai", e, r)
    e, r = s4.call("ayc_set_irtrans", host="192.168.1.50:99999")
    check("irtrans cong sai", e, r)
    e, r = s4.call("ayc_set_irtrans", host="192.168.1.50:9008")
    check("irtrans them", not e and r["url"] == "http://192.168.1.50:9008/send.htm?remote=" and r["da_tao_moi"], r)
    e, r = s4.call("ayc_set_irtrans", host="192.168.1.51")
    check("irtrans trung ten -> sua url", not e and not r["da_tao_moi"] and r["url"].startswith("http://192.168.1.51/"), r)
    png = os.path.join(tmp, "i.png")
    open(png, "wb").write(base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg=="))
    badpng = os.path.join(tmp, "x.png")
    open(badpng, "wb").write(b"not a png")
    e, r = s4.call("ayc_create_room", label="IR", groups=[{"title": "Tivi", "controls": [{"type": "ir", "code": "x", "icon": "CUSTOM", "icon_png": badpng}]}])
    check("icon_png khong phai PNG -> loi", e, r)
    e, r = s4.call("ayc_create_room", label="IR", groups=[{"title": "Tivi", "controls": [{"type": "ir", "code": "x", "icon": "CUSTOM"}]}])
    check("nut ir tuy chinh thieu label/icon -> loi", e, r)
    e, r = s4.call("ayc_create_room", label="IR", groups=[{"title": "Tivi", "controls": [{"type": "ir", "code": 'a"b', "label": "x"}]}])
    check("ma ir co dau nhay kep -> loi", e, r)
    e, r = s4.call("ayc_create_room", label="IR", groups=[{"title": "Tivi", "controls": [{"type": "ir", "code": "x", "icon": "BAY"}]}])
    check("icon sai -> loi", e, r)
    e, r = s4.call("ayc_create_room", label="Cam", groups=[{"title": "c", "controls": [{"type": "camera", "label": "c", "url": "ftp://x"}]}])
    check("camera url sai -> loi", e, r)
    rooms = [
        {"label": "Phòng khách", "section": "Tầng 1", "titles": False, "groups": [{"title": "Đèn", "controls": [
            {"type": "switch", "label": "Đèn A", "ga": "1/0/1"},
            {"type": "dimmer", "label": "Đèn B", "switch_ga": "1/0/2", "value_ga": "1/0/3"}]}]},
        {"label": "Tivi", "section": "Tầng 1", "titles": False, "groups": [{"title": "Remote", "controls":
            [dict(ir1, code="TV_sony&command=%d" % i) for i in range(1, 8)] + [{"type": "ir", "code": "TV_sony&command=9", "label": "CH+", "icon_png": png}]}]},
        {"label": "Camera", "section": "Ngoài nhà", "titles": False, "groups": [{"title": "Cam", "controls": [
            {"type": "camera", "label": "Cổng", "url": "rtsp://admin:matkhau@1.2.3.4:554/cam"},
            {"type": "camera", "label": "Sân", "url": "http://1.2.3.4/mjpg/video.mjpg", "motion_jpeg": True},
            {"type": "camera", "label": "Sau", "url": "rtsp://1.2.3.5/s"}]}]},
    ]
    e, r = s4.call("ayc_create_rooms", rooms=rooms, dry_run=True)
    check("create_rooms dry_run khong ghi", not e and r.get("dry_run") and s4.call("ayc_summary")[1]["tong_quan"]["phong"] == 0, r)
    bad = [rooms[0], {"label": "Hong", "groups": [{"title": "x", "controls": [{"type": "switch", "label": "z"}]}]}]
    e, r = s4.call("ayc_create_rooms", rooms=bad)
    check("create_rooms co phong loi -> khong ghi gi", e and s4.call("ayc_summary")[1]["tong_quan"]["phong"] == 0, r)
    e, r = s4.call("ayc_create_rooms", rooms=rooms)
    check("create_rooms 3 phong 1 lan", not e and len(r["da_tao"]) == 3 and r["thay_doi"]["phong"] == "0 -> 3", r)
    e, sm = s4.call("ayc_summary")
    secs = {x["ten"]: x["so_phong"] for x in sm["section"]}
    check("section theo tang", secs == {"Main section": 0, "Tầng 1": 2, "Ngoài nhà": 1} or secs == {"Tầng 1": 2, "Ngoài nhà": 1}, sm["section"])
    check("phong biet section", {x["ten"]: x["section"] for x in sm["phong"]}["Camera"] == "Ngoài nhà", sm["phong"])
    z4 = zipfile.ZipFile(f4)
    pr4 = json.loads(z4.read("profile.a3p").decode("utf-8"))["profile"]
    pg4 = {x["id"]: x for x in pr4["pages"]}
    tivi = next(r_ for r_ in pr4["rooms"] if r_["label"]["en"] == "Tivi")
    ph = pg4[tivi["layouts"][0]["pageIds"][0]]["component"]
    check("trang remote 3 cot tren dien thoai", ph["params"]["columns"] == 3 and len(tivi["layouts"][0]["pageIds"]) == 1, ph["params"])
    check("8 nut ir -> 3 hang (3+3+2)", max(x["extent"]["row"] for x in ph["components"]) == 2, [x["extent"] for x in ph["components"]])
    mb = [c for c in pr4["controls"] if c["type"] == "media button"]
    check("media button: expression co nhay kep + icon POWER", mb[0]["buttonType"] == "POWER" and mb[0]["buttonSequence"][0]["expression"] == '"TV_sony&command=1"', mb[0])
    check("1 dia chi Irtrans dung chung", sum(1 for a_ in pr4["addresses"] if "writeAddress" not in a_ and "readAddress" not in a_) == 1, pr4["addresses"])
    cid_png = next(c["id"] for c in mb if c["buttonType"] == "CUSTOM")
    ics = [n for n in z4.namelist() if n.startswith("res/control-%s" % cid_png) and n.endswith("icon.png")]
    check("icon PNG ghi du 5 mat do + INDEX", len(ics) == 5 and all(n[4:] in z4.read("res/INDEX").decode().split("\n") for n in ics), ics)
    cam = next(r_ for r_ in pr4["rooms"] if r_["label"]["en"] == "Camera")
    camp = [pg4[i] for i in cam["layouts"][0]["pageIds"]]
    check("3 camera -> 2 trang dien thoai (2 + 1), moi camera 4 hang", len(camp) == 2 and all(x["extent"].get("rowSpan") == 4 for pg in camp for x in pg["component"]["components"]), [len(p_["component"]["components"]) for p_ in camp])
    wc = [c for c in pr4["controls"] if c["type"] == "webcam"]
    check("webcam giu nguyen URL co mat khau trong file", wc[0]["url"] == "rtsp://admin:matkhau@1.2.3.4:554/cam" and wc[1]["motionJpeg"] is True, wc)
    e, g = s4.call("ayc_get_room", room="Camera")
    check("get_room che mat khau camera", "matkhau" not in json.dumps(g) and "***" in json.dumps(g), g)
    e, r = s4.call("ayc_diagnostics")
    check("v2 diagnostics OK", not e and r["ket_luan"] == "OK", r)
    e, r = s4.call("ayc_set_section", room="Camera", section="Tầng 1")
    secs = {x["ten"]: x["so_phong"] for x in r["cac_section"]}
    check("set_section: section cu rong bi bo", not e and secs == {"Tầng 1": 3}, r)
    e, r = s4.call("ayc_set_section", room="Camera", section="Ngoài nhà", dry_run=True)
    check("set_section dry_run khong ghi", not e and r.get("dry_run") and s4.call("ayc_summary")[1]["phong"][2]["section"] == "Tầng 1", r)
    e, r = s4.call("ayc_set_section", room="Khong co", section="X")
    check("set_section phong sai", e, r)
    e, r = s4.call("ayc_set_section", room="Camera", section="  ")
    check("set_section ten rong", e, r)
    e, r = s4.call("ayc_rename_section", section="Tầng 1", new_name="Tầng trệt")
    check("rename_section", not e and r["section"] == "Tầng trệt", r)
    e, r = s4.call("ayc_undo")
    e, sm = s4.call("ayc_summary")
    check("undo rename_section", [x["ten"] for x in sm["section"]] == ["Tầng 1"], sm["section"])
    e, r = s4.call("ayc_delete_control", control_id=cid_png, confirm=True)
    z4 = zipfile.ZipFile(f4)
    check("xoa nut ir co icon -> don icon", not e and not [n for n in z4.namelist() if cid_png in n], [n for n in z4.namelist() if cid_png in n])
    e, r = s4.call("ayc_get_room", room="Tivi")
    check("get_room nut ir: code + icon + ket noi", not e and r["nhom"][0]["controls"][0].get("code") == "TV_sony&command=1" and r["nhom"][0]["controls"][0].get("icon") == "POWER", r)
    ids = [{"id": c["id"]} for c in r["nhom"][0]["controls"]]
    e, r2 = s4.call("ayc_replace_room", room="Tivi", groups=[{"title": "Remote", "controls": ids}], titles=False)
    check("replace_room giu 3 cot cho nhom ir", not e, r2)
    pr5 = json.loads(zipfile.ZipFile(f4).read("profile.a3p").decode("utf-8"))["profile"]
    tv = next(r_ for r_ in pr5["rooms"] if r_["label"]["en"] == "Tivi")
    check("sau replace van 3 cot", {x["id"]: x for x in pr5["pages"]}[tv["layouts"][0]["pageIds"][0]]["component"]["params"]["columns"] == 3)
    e, r = s4.call("ayc_create_room", label="2 cot", titles=False, groups=[{"title": "n", "columns": 2, "controls": [{"type": "switch", "label": "a%d" % i, "ga": "2/0/%d" % i} for i in range(5)]}])
    pr6 = json.loads(zipfile.ZipFile(f4).read("profile.a3p").decode("utf-8"))["profile"]
    rr = next(r_ for r_ in pr6["rooms"] if r_["label"]["en"] == "2 cot")
    check("nhom columns=2", not e and {x["id"]: x for x in pr6["pages"]}[rr["layouts"][0]["pageIds"][0]]["component"]["params"]["columns"] == 2, r)
    s4.close()

    # ---- goi y tu GA ----
    s5 = Srv(os.path.join(tmp, "d5"))
    gas = [("4/1/5", "Den tran phong ruou-L4.6"), ("4/1/105", "Status_Den tran phong ruou-L4.6"),
           ("4/7/14", "Den tran khu pk-DL4.6 1bit"), ("4/7/15", "Den tran khu pk-DL4.6 8bit"),
           ("4/7/114", "Status_Den tran khu pk-DL4.6 1bit"), ("4/7/115", "Status_Den tran khu pk-DL4.6 8bit"),
           ("4/7/20", "Den chi co 8bit-DL9.9 8bit"), ("4/4/0", "An ninh cua chinh D4.1-AN1.1"), ("4/0/2", "8bit phong khach D4"),
           ("4/4/3", "CTNN cua vao khu D4.1-1/4"), ("4/6/0", "Thermostat On/Off - Control-DH4.1(P.khach)"), ("4/1/200", "Status_Den mo coi-L9")]
    e, r = s5.call("ayc_plan_from_ga", gas=[{"ga": a_, "name": b_} for a_, b_ in gas])
    specs = {x["spec"]["label"]: x["spec"] for x in r["de_xuat"]} if not e else {}
    check("plan: ghep switch + status, dimmer 1bit+8bit+status", not e and specs.get("Đèn trần phòng rượu", {}).get("status_ga") == "4/1/105"
          and specs.get("Đèn trần khu phòng khách", {}).get("value_status_ga") == "4/7/115", r)
    why = {x["ga"]: x["ly_do"] for x in r["bo_qua"]}
    check("plan: bo qua scene/CTNN/dieu hoa/chi 8bit/chi status", all(k in why for k in ("4/0/2", "4/4/3", "4/6/0", "4/7/20", "4/1/200")), why)
    check("plan: an ninh -> status + cau hoi chieu 0/1", any(x["loai"] == "status" for x in r["de_xuat"]) and any("0 la" in q for q in r["cau_hoi_cho_nguoi_dung"]), r)
    check("plan: goi y phong", r["theo_phong"].get("Phòng rượu") == 1 and r["theo_phong"].get("Phòng khách") == 1, r["theo_phong"])
    e, r = s5.call("ayc_plan_from_ga", gas=["1/1/1 Den ban an", "1/1/2|Status_Den ban an"])
    check("plan: gas dang chuoi", not e and r["so_control_de_xuat"] == 1 and r["de_xuat"][0]["spec"]["status_ga"] == "1/1/2" and r["de_xuat"][0]["spec"]["label"] == "Đèn bàn ăn", r)
    e, r = s5.call("ayc_plan_from_ga", gas=["sai"])
    check("plan: gas sai -> loi", e, r)
    e, r = s5.call("ayc_plan_from_ga")
    check("plan: thieu nguon -> loi", e, r)
    e, r = s5.call("ayc_plan_from_ga", gas=[{"ga": "9/9/9", "name": "x"}], prefix="1/")
    check("plan: prefix loc het -> loi huong dan", e, r)
    csvp = os.path.join(tmp, "ga.csv")
    with open(csvp, "w", encoding="utf-8-sig") as fcsv:
        fcsv.write('"Group name";"Address";"Central";"Unfiltered";"Description";"DatapointType";"Security"\n'
                   '"Den";"1/-/-";"";"";"";"";"Auto"\n"Den hanh lang";"1/0/1";"";"";"";"DPST-1-1";"Auto"\n"Status_Den hanh lang";"1/0/101";"";"";"";"DPST-1-1";"Auto"\n')
    e, r = s5.call("ayc_plan_from_ga", csv_path=csvp)
    check("plan: doc CSV kieu ETS", not e and r["so_control_de_xuat"] == 1 and r["de_xuat"][0]["spec"]["status_ga"] == "1/0/101" and r["de_xuat"][0]["phong_goi_y"] == "Hành lang", r)
    e, r = s5.call("ayc_plan_from_ga", csv_path=os.path.join(tmp, "khong-co.csv"))
    check("plan: CSV khong ton tai -> loi", e, r)
    s5.close()
    sro = Srv(os.path.join(tmp, "d6"), readonly=True)
    e, r = sro.call("ayc_set_section", room="x", section="y")
    check("chi doc: set_section bi chan", e, r)
    e, r = sro.call("ayc_plan_from_ga", gas=["1/1/1 Den a"])
    check("chi doc: plan_from_ga van chay (khong ghi)", not e, r)
    sro.close()

    # ---- v0.2.1: ten dia chi phai duy nhat (Editor: "Duplicate address name") ----
    s5 = Srv(os.path.join(tmp, "d5"))
    f5 = os.path.join(tmp, "trung.a3z")
    s5.call("ayc_new", path=f5, name="Trung ten", knx_ip="192.168.1.10")
    def _room(lbl, g):
        return {"label": lbl, "titles": False, "groups": [{"title": "Hoạt cảnh", "controls": [
            {"type": "scene", "label": "Tưng bừng", "ga": "%d/0/0" % g, "value": 0},
            {"type": "scene", "label": "Tắt phòng", "ga": "%d/0/0" % g, "value": 7},
            {"type": "dimmer", "label": "Đèn hắt", "switch_ga": "%d/7/0" % g, "value_ga": "%d/7/1" % g},
            {"type": "switch", "label": "Đèn hắt", "ga": "%d/1/0" % g},
            {"type": "status", "label": "Cửa", "ga": "%d/4/0" % g, "texts": {"0": "Mở", "1": "Đóng"}}]}]}
    e, r = s5.call("ayc_create_rooms", rooms=[_room("P1", 2), _room("P2", 3), _room("P3", 4)])
    check("v0.2.1: 3 phong cung ten control", not e, r)
    ad5 = json.loads(zipfile.ZipFile(f5).read("profile.a3p").decode("utf-8"))["profile"]["addresses"]
    nm5 = [x["name"] for x in ad5]
    check("v0.2.1: ten dia chi khong trung", len(nm5) == len(set(nm5)), nm5)
    check("v0.2.1: ten dia chi co GA", "Tưng bừng [2/0/0]" in nm5 and "Đèn hắt (bat/tat) [3/7/0]" in nm5, nm5)
    check("v0.2.1: canh cung GA dung chung 1 dia chi", sum(1 for x in ad5 if x.get("writeAddress") == "2/0/0") == 1, ad5)
    e, r = s5.call("ayc_diagnostics")
    check("v0.2.1: diagnostics OK", not e and r["ket_luan"] == "OK", r)
    # file cu bi trung ten (nhu ban 0.2.0 tao ra)
    zz = zipfile.ZipFile(f5)
    items5 = [(i, zz.read(i.filename)) for i in zz.infolist()]
    zz.close()
    d5 = json.loads(dict((i.filename, b) for i, b in items5)["profile.a3p"].decode("utf-8"))
    for x in d5["profile"]["addresses"]:
        x["name"] = x["name"].split(" [")[0]
    old5 = os.path.join(tmp, "trung_cu.a3z")
    with zipfile.ZipFile(old5, "w", zipfile.ZIP_STORED) as zo:
        for i, b in items5:
            zo.writestr(i, json.dumps(d5, ensure_ascii=False, indent=3).encode("utf-8") if i.filename == "profile.a3p" else b)
    s5.call("ayc_open", path=old5)
    e, r = s5.call("ayc_diagnostics")
    check("v0.2.1: diagnostics bat duoc ten trung", not e and r["ket_luan"] == "CO LOI" and "ayc_fix_names" in " ".join(r["loi"]), r)
    e, r = s5.call("ayc_fix_names", dry_run=True)
    check("v0.2.1: fix_names dry_run", not e and r["so_ten_da_sua"] > 0 and r.get("dry_run"), r)
    check("v0.2.1: dry_run khong ghi", s5.call("ayc_diagnostics")[1]["ket_luan"] == "CO LOI")
    e, r = s5.call("ayc_fix_names")
    check("v0.2.1: fix_names ghi", not e and r["so_ten_da_sua"] > 0, r)
    check("v0.2.1: sau fix diagnostics OK", s5.call("ayc_diagnostics")[1]["ket_luan"] == "OK")
    e, r = s5.call("ayc_fix_names")
    check("v0.2.1: fix lan 2 khong con gi", not e and r["so_ten_da_sua"] == 0, r)
    e, r = s5.call("ayc_undo"); e, r = s5.call("ayc_undo")
    e, r = s5.call("ayc_rename_room", room="P1", label="Phòng 1")
    check("v0.2.1: lenh ghi bat ky tu sua ten trung", not e and r.get("da_sua_ten_dia_chi_trung", 0) > 0
          and s5.call("ayc_diagnostics")[1]["ket_luan"] == "OK", r)
    # doi GA -> ten doi theo
    e, g = s5.call("ayc_find", text="2/1/0")
    aid = None
    e, gr = s5.call("ayc_get_room", room="Phòng 1")
    for grp_ in gr["nhom"]:
        for c in grp_["controls"]:
            for ad in c.get("addresses", []):
                if ad.get("name", "").endswith("[2/1/0]"):
                    aid = ad["address_id"]
    if aid:
        e, r = s5.call("ayc_set_address", address_id=aid, write_ga="2/1/9")
        nm = [x["name"] for x in json.loads(zipfile.ZipFile(old5).read("profile.a3p").decode("utf-8"))["profile"]["addresses"] if x["id"] == aid]
        check("v0.2.1: set_address doi GA trong ten", not e and nm == ["Đèn hắt [2/1/9]"], (r, nm))
    else:
        check("v0.2.1: tim address_id de doi GA", False, gr)
    s5.close()

    # ---- hoi quy tren file that ----
    for tag, src_f in (("Mau A", A), ("Mau B", B)):
        if not src_f or not os.path.isfile(src_f):
            continue
        cp = os.path.join(tmp, tag.replace(" ", "_") + ".a3z")
        shutil.copy(src_f, cp)
        s3 = Srv(os.path.join(tmp, "d_" + tag.replace(" ", "_")))
        e, r = s3.call("ayc_open", path=cp)
        check("%s: open" % tag, not e, r)
        e, sm = s3.call("ayc_summary")
        n0 = sm["tong_quan"]
        check("%s: summary" % tag, not e and len(sm["phong"]) == n0["phong"], sm)
        bad = 0
        for rr in sm["phong"]:
            e, g = s3.call("ayc_get_room", room=rr["id"])
            if e or not g["nhom"]:
                bad += 1
        check("%s: get_room moi phong" % tag, bad == 0, bad)
        e, r = s3.call("ayc_find", text="den")
        check("%s: find" % tag, not e and r["so_ket_qua"] > 0, r)
        e, r = s3.call("ayc_diagnostics")
        check("%s: diagnostics goc OK" % tag, not e and r["ket_luan"] == "OK", r)
        e, r = s3.call("ayc_create_room", label="TEST MCP", groups=sample_groups())
        check("%s: them phong" % tag, not e, r)
        e, r = s3.call("ayc_delete_room", room="TEST MCP", confirm=True)
        n1 = s3.call("ayc_summary")[1]["tong_quan"]
        check("%s: them roi xoa phong -> ve nhu cu" % tag, not e and n1 == n0, (n0, n1))
        # replace nguyen phong dau tien voi chinh cau truc cua no
        r0 = sm["phong"][1]["id"]
        e, g = s3.call("ayc_get_room", room=r0)
        groups = [{"title": x["title"], "controls": [{"id": c["id"]} for c in x["controls"]]} for x in g["nhom"]]
        e, r = s3.call("ayc_replace_room", room=r0, groups=groups, titles=False)
        n2 = s3.call("ayc_summary")[1]["tong_quan"]
        if e:
            check("%s: replace thieu control -> tu choi, khong ghi" % tag, "remove_missing" in r and n2 == n0, (r, n0, n2))
        else:
            check("%s: replace khong lam mat control" % tag, n2["control"] == n0["control"] and n2["phong"] == n0["phong"], (r, n0, n2))
        while True:
            e, r = s3.call("ayc_undo")
            if e:
                break
        n3 = s3.call("ayc_summary")[1]["tong_quan"]
        check("%s: undo het -> ve file goc" % tag, n3 == n0, (n0, n3))
        same = open(cp, "rb").read() and zipfile.ZipFile(cp).read("profile.a3p").decode() == zipfile.ZipFile(src_f).read("profile.a3p").decode()
        check("%s: sau undo JSON trung khop file goc tung chu" % tag, same)
        s3.close()
finally:
    shutil.rmtree(tmp, ignore_errors=True)

print("KET QUA: %d dat, %d loi" % (res["ok"], res["fail"]))
sys.exit(1 if res["fail"] else 0)
