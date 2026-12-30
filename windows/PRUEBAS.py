"""Tests with a synthetic transport and temporary DB; does not transmit."""
import asyncio
import copy
from contextlib import closing
import datetime as dt
import queue
import tempfile
import unittest
import sqlite3
from unittest.mock import patch,Mock
from pathlib import Path
from types import SimpleNamespace as E
import app

TEST_NODES=[
    {"name":"RPT Test A","key":"ab"*6,"enabled":True},
    {"name":"RPT Test B","key":"cd"*6,"enabled":True},
    {"name":"RPT Test C","key":"","enabled":True},
]
class Types:
    OK="ok";ERROR="error";LOGIN_SUCCESS="login";LOGIN_FAILED="bad";STATUS_RESPONSE="status";TELEMETRY_RESPONSE="telemetry"
class Fake:
    def __init__(self, response=True):self.commands=self;self.response=response
    async def get_contacts(self):
        return E(type="contacts",payload={"abababababababab"+"a"*48:{"adv_name":"RPT Test A","public_key":"abababababababab"+"a"*48}})
    async def send_login_sync(self,c,p,timeout=30):return E(type=Types.LOGIN_SUCCESS,payload={})
    async def req_status_sync(self,c,timeout=60):
        return {"pubkey_pre":"abababababab","bat":4063,"uptime":23456} if self.response else None
    async def req_telemetry_sync(self,c,timeout=60):
        return [{"channel":1,"type":"voltage","value":4.06},{"channel":1,"type":"temperature","value":31.2}] if self.response else None

class Tests(unittest.TestCase):
    def test_voltage_priority(self):
        s=app.make_sample(TEST_NODES[0],{"bat":4063},{"lpp":[{"channel":1,"type":"voltage","value":4.06},{"channel":1,"type":"temperature","value":31.2}]})
        self.assertAlmostEqual(s["voltaje_V"],4.063);self.assertEqual(s["temperatura_C"],31.2);self.assertEqual(s["resultado"],"OK")
    def test_poll(self):
        s=asyncio.run(app.poll(Fake(),Types,dict(TEST_NODES[0]),"test-only"))
        self.assertAlmostEqual(s["voltaje_V"],4.063);self.assertEqual(s["temperatura_C"],31.2)
    def test_no_response(self):
        s=asyncio.run(app.poll(Fake(False),Types,dict(TEST_NODES[0]),"test-only"))
        self.assertEqual(s["resultado"],"Sin datos");self.assertIsNone(s["voltaje_V"])
    def test_name_discovery(self):
        key,c=app.resolve_contact({"abcdef123456":{"adv_name":"RPT Test C"}},TEST_NODES[2])
        self.assertEqual(key,"abcdef123456")
    def test_database(self):
        old_data,old_db=app.DATA,app.DB
        try:
            with tempfile.TemporaryDirectory() as tmp:
                app.DATA=Path(tmp);app.DB=app.DATA/"test.sqlite"
                app.store_sample(app.make_sample(TEST_NODES[0],{"bat":4027}))
                with app.db_open() as con:
                    self.assertEqual(con.execute("SELECT voltaje_V FROM samples").fetchone()[0],4.027)
        finally:app.DATA,app.DB=old_data,old_db
    def test_database_handle_closed_after_success(self):
        with tempfile.TemporaryDirectory() as tmp:
            data=Path(tmp); db=data/"test.sqlite"
            with patch.object(app,"DATA",data),patch.object(app,"DB",db):
                with app.db_open() as con:
                    con.execute("INSERT INTO samples(nodo) VALUES(?)",("RPT Test",))
                with self.assertRaises(sqlite3.ProgrammingError):
                    con.execute("SELECT 1")
                with app.db_open() as reopened:
                    self.assertEqual(reopened.execute("SELECT nodo FROM samples").fetchone()[0],"RPT Test")
                db.unlink()
    def test_database_rollback_and_close_on_exception(self):
        with tempfile.TemporaryDirectory() as tmp:
            data=Path(tmp); db=data/"test.sqlite"
            with patch.object(app,"DATA",data),patch.object(app,"DB",db):
                with self.assertRaisesRegex(RuntimeError,"rollback test"):
                    with app.db_open() as con:
                        con.execute("INSERT INTO samples(nodo) VALUES(?)",("RPT Test",))
                        raise RuntimeError("rollback test")
                with self.assertRaises(sqlite3.ProgrammingError):
                    con.execute("SELECT 1")
                with app.db_open() as reopened:
                    self.assertEqual(reopened.execute("SELECT COUNT(*) FROM samples").fetchone()[0],0)
                db.unlink()

class RegressionTests(unittest.TestCase):
    def test_exact_sync_return_shapes(self):
        full="cdcdcdcdcdcdcdcd"+"a"*48
        status=app.normalize_status({"pubkey_pre":full[:12],"bat":4027,"uptime":34567},full)
        telemetry=app.normalize_telemetry([{"channel":1,"type":"voltage","value":4.02},{"channel":1,"type":"temperature","value":27.8}],full,"RPT Test B")
        sample=app.make_sample({"name":"RPT Test B","key":full},status,telemetry)
        self.assertEqual(sample["voltaje_V"],4.027)
        self.assertEqual(sample["temperatura_C"],27.8)
    def test_mismatched_key(self):
        with self.assertRaises(ValueError):
            app.normalize_status({"pubkey_pre":"7777","bat":4027},"cdcdcdcdcdcdcdcd")
    def test_telemetry_only(self):
        s=app.make_sample(TEST_NODES[0],None,app.normalize_telemetry([{"channel":1,"type":"voltage","value":4.06}],"abababababababab","RPT Test A"))
        self.assertEqual(s["voltaje_V"],4.06)
        self.assertEqual(s["resultado"],"Parcial")
    def test_login_timeout_recorded(self):
        class NoLogin(Fake):
            async def send_login_sync(self,c,p,timeout=60):return None
        s=asyncio.run(app.poll(NoLogin(),Types,dict(TEST_NODES[0]),"test-only"))
        self.assertEqual(s["resultado"],"Sin datos")
        self.assertIn("60 s",s["detalle"])
    def test_no_login_password_in_result(self):
        class BadLogin(Fake):
            async def send_login_sync(self,c,p,timeout=60):raise RuntimeError("test-only")
        s=asyncio.run(app.poll(BadLogin(),Types,dict(TEST_NODES[0]),"test-only"))
        self.assertNotIn("test-only",s["detalle"])

class TransportTests(unittest.TestCase):
    def test_usb_ble_selection(self):
        class Factory:
            async def create_serial(self,port):return ("USB",port)
            async def create_ble(self,address,**kwargs):return ("Bluetooth",address,kwargs)
        f=Factory()
        self.assertEqual(asyncio.run(app.connect_gateway(f,{"transport":"USB","port":"COM7"})),("USB","COM7"))
        self.assertEqual(asyncio.run(app.connect_gateway(f,{"transport":"Bluetooth","ble_address":"AA:BB:CC:DD:EE:FF"},"123456")),("Bluetooth","AA:BB:CC:DD:EE:FF",{"pin":"123456"}))
        self.assertEqual(asyncio.run(app.connect_gateway(f,{"transport":"Bluetooth","ble_address":"AA:BB:CC:DD:EE:FF"})),("Bluetooth","AA:BB:CC:DD:EE:FF",{}))
    def test_missing_ble(self):
        with self.assertRaises(ValueError):
            asyncio.run(app.connect_gateway(None,{"transport":"Bluetooth","ble_address":""}))
    def test_db_migration(self):
        old_data,old_db=app.DATA,app.DB
        try:
            with tempfile.TemporaryDirectory() as tmp:
                app.DATA=Path(tmp);app.DB=app.DATA/"test.sqlite"
                with closing(sqlite3.connect(app.DB)) as con, con:
                    con.execute("CREATE TABLE samples(id INTEGER PRIMARY KEY, nodo TEXT, fecha_utc TEXT, voltaje_V REAL)")
                    con.execute("INSERT INTO samples(nodo,fecha_utc,voltaje_V) VALUES('RPT Test A','2026-12-26',4.063)")
                with app.db_open() as con:
                    row=con.execute("SELECT voltaje_V,gateway,transporte,ruta_final,intentos FROM samples").fetchone()
                    self.assertEqual(row[0],4.063);self.assertIsNone(row[1]);self.assertIsNone(row[2]);self.assertIsNone(row[3]);self.assertIsNone(row[4])
        finally:app.DATA,app.DB=old_data,old_db
class RouteFake(Fake):
    def __init__(self, hops=2, first="success"):
        super().__init__()
        self.hops=hops
        self.first=first
        self.key="abababababababab"+"a"*48
        self.logins=0
        self.resets=0
        self.status_calls=0
        self.telemetry_calls=0
    async def get_contacts(self):
        path="123456789abc"[:max(0,self.hops)*4]
        return E(type="contacts",payload={self.key:{"adv_name":"RPT Test A","public_key":self.key,
            "out_path_len":self.hops,"out_path":path,"out_path_hash_mode":1}})
    async def send_login_sync(self,c,p,timeout=60):
        self.logins+=1
        if self.logins==1 and self.first=="timeout":return None
        if self.first=="reject":return E(type=Types.LOGIN_FAILED,payload={})
        if self.hops==-1:self.hops=3
        return E(type=Types.LOGIN_SUCCESS,payload={})
    async def req_status_sync(self,c,timeout=60):
        self.status_calls+=1
        if self.first=="dual_timeout" and self.logins==1:return None
        return await super().req_status_sync(c,timeout)
    async def req_telemetry_sync(self,c,timeout=60):
        self.telemetry_calls+=1
        if self.first in ("partial","dual_timeout") and self.logins==1:return None
        return await super().req_telemetry_sync(c,timeout)
    async def reset_path(self,key):
        assert key==self.key
        self.resets+=1
        self.hops=-1
        return E(type=Types.OK,payload={})

async def no_sleep(*args,**kwargs):pass

class RouteTests(unittest.TestCase):
    def run_poll(self,fake,force=False):
        with patch("app.asyncio.sleep",new=no_sleep):
            return asyncio.run(app.poll(fake,Types,dict(TEST_NODES[0]),"test-only",force_route=force))
    def test_multihop_success(self):
        f=RouteFake()
        s=self.run_poll(f)
        self.assertEqual(s["saltos_final"],2)
        self.assertIn("1234 → 5678",s["ruta_final"])
        self.assertEqual(s["intentos"],1)
        self.assertEqual(f.resets,0)
        self.assertEqual(s["voltaje_V"],4.063)
    def test_known_path_login_timeout_recovery(self):
        f=RouteFake(first="timeout")
        s=self.run_poll(f)
        self.assertEqual(s["intentos"],2)
        self.assertEqual(f.resets,1)
        self.assertEqual(s["saltos_final"],3)
        self.assertTrue(s["recuperacion_ruta"].startswith("Automática"))
        self.assertEqual(s["resultado"],"OK")
    def test_dual_timeout_recovery(self):
        f=RouteFake(first="dual_timeout")
        s=self.run_poll(f)
        self.assertEqual((f.resets,f.logins,f.status_calls,f.telemetry_calls),(1,2,2,2))
        self.assertEqual(s["resultado"],"OK")
    def test_unknown_path_timeout_no_retry(self):
        f=RouteFake(hops=-1,first="timeout")
        s=self.run_poll(f)
        self.assertEqual((f.resets,f.logins),(0,1))
        self.assertIsNone(s["saltos_inicial"])
        self.assertEqual(s["resultado"],"Sin datos")
    def test_auth_rejection_never_resets(self):
        f=RouteFake(first="reject")
        s=self.run_poll(f)
        self.assertEqual((f.resets,f.logins),(0,1))
        self.assertIn("Login rechazado",s["detalle"])
    def test_partial_response_does_not_reset(self):
        f=RouteFake(first="partial")
        s=self.run_poll(f)
        self.assertEqual((f.resets,f.logins),(0,1))
        self.assertEqual(s["resultado"],"Parcial")
    def test_manual_rediscovery(self):
        f=RouteFake()
        s=self.run_poll(f,True)
        self.assertEqual((f.resets,f.logins),(1,1))
        self.assertEqual(s["saltos_final"],3)
        self.assertTrue(s["recuperacion_ruta"].startswith("Manual"))
    def test_route_widths(self):
        self.assertEqual(app.route_snapshot({"out_path_len":3,"out_path":"01abf0","out_path_hash_mode":0}),("3 salto(s): 01 → ab → f0",3))
        self.assertEqual(app.route_snapshot({"out_path_len":2,"out_path":"010203040506","out_path_hash_mode":2}),("2 salto(s): 010203 → 040506",2))
        self.assertEqual(app.route_snapshot({"out_path_len":0}),("Directa",0))
        self.assertEqual(app.route_snapshot({"out_path_len":-1}),("Flood / sin ruta",None))

class DiscoveryTests(unittest.TestCase):
    def setUp(self):
        self.k1="ab"*32
        self.k2="cd"*32
        self.k3="ef"*32
        self.contacts={
            self.k1:{"type":2,"adv_name":"RPT Nuevo","public_key":self.k1},
            self.k2:{"type":1,"adv_name":"RPT Cliente"},
            self.k3:{"type":3,"adv_name":"Sala"},
            "bad": {"type":2,"adv_name":"RPT Inválido"},
            "12"*32:{"type":2,"adv_name":"Otro","public_key":bytes.fromhex("12"*32)},
            "34"*32:{"type":4,"adv_name":"Sensor"},
        }
    def test_only_repeaters_with_valid_keys(self):
        found=app.repeater_candidates(self.contacts)
        self.assertEqual([r["name"] for r in found],["Otro","RPT Nuevo"])
        self.assertEqual(found[0]["key"],"12"*32)
        self.assertTrue(all(r["enabled"] for r in found))
    def test_existing_key_prefix_and_pending_name_filtered(self):
        found=app.repeater_candidates(self.contacts)
        old=[{"name":"Otro nombre","key":"12"*6},{"name":"RPT_Nuevo","key":""}]
        self.assertEqual(app.unmonitored_repeaters(found,old),[])
    def test_add_only_selected_and_avoid_duplicate_keys(self):
        found=app.repeater_candidates(self.contacts)
        cfg={"nodes":[]}
        new,n=app.add_discovered_nodes(cfg,[found[1]])
        self.assertEqual(n,1)
        self.assertEqual(new["nodes"],[found[1]])
        self.assertEqual(cfg["nodes"],[])
        both,n=app.add_discovered_nodes(new,found)
        self.assertEqual(n,1)
        self.assertEqual(len(both["nodes"]),2)
    def test_name_collision_is_given_unique_alias(self):
        old={"nodes":[{"name":"RPT Nuevo","key":"11"*32,"enabled":True}]}
        new,n=app.add_discovered_nodes(old,[{"name":"RPT Nuevo","key":self.k1,"enabled":True}])
        self.assertEqual(n,1)
        self.assertNotEqual(new["nodes"][0]["name"],new["nodes"][1]["name"])
        self.assertEqual(new["nodes"][1]["key"],self.k1)
    def test_schedule_updates_keep_due_and_remove_deleted(self):
        a={"name":"A","key":self.k1,"enabled":True}
        b={"name":"B","key":self.k2,"enabled":True}
        c={"name":"C","key":self.k3,"enabled":True}
        nodes,due=app.update_schedule([a,b],{"A":1200,"B":1300},[{**b,"key":self.k2[:12]},c],1000)
        self.assertEqual([n["name"] for n in nodes],["B","C"])
        self.assertEqual(nodes[0]["key"],self.k2)
        self.assertEqual(due,{"B":1300,"C":1000})
        self.assertEqual(app.update_schedule(nodes,due,[],1001),([],{}))

class DeleteTests(unittest.TestCase):
    def fake(self):
        instance=E(cfg={**copy.deepcopy(app.DEFAULT),"nodes":copy.deepcopy(TEST_NODES)},worker=True,updates=queue.Queue(),message=Mock(),refresh=Mock())
        instance.selected=lambda:instance.cfg["nodes"][0]["name"] if instance.cfg["nodes"] else None
        instance.save_nodes=lambda cfg:app.App.save_nodes(instance,cfg)
        return instance
    def test_cancel_removal(self):
        fake=self.fake();before=copy.deepcopy(fake.cfg)
        with patch("app.messagebox.askyesno",return_value=False),patch("app.config_save") as save:
            app.App.delete_selected(fake)
        self.assertEqual(fake.cfg,before);save.assert_not_called();self.assertTrue(fake.updates.empty())
    def test_remove_last_node_keeps_history_and_persists_config(self):
        fake=self.fake();fake.cfg["nodes"]=fake.cfg["nodes"][:1]
        node=dict(fake.cfg["nodes"][0])
        paths=(app.DATA,app.DB,app.CONFIG)
        try:
            with tempfile.TemporaryDirectory() as tmp:
                app.DATA=Path(tmp);app.DB=app.DATA/"test.sqlite";app.CONFIG=app.DATA/"config.json"
                app.store_sample(app.make_sample(node,{"bat":4063}))
                with patch("app.messagebox.askyesno",return_value=True):
                    app.App.delete_selected(fake)
                self.assertEqual(fake.cfg["nodes"],[])
                self.assertEqual(app.config_load()["nodes"],[])
                self.assertEqual(fake.updates.get_nowait(),[])
                with app.db_open() as con:
                    self.assertEqual(con.execute("SELECT voltaje_V FROM samples WHERE nodo=?",(node["name"],)).fetchone()[0],4.063)
        finally:app.DATA,app.DB,app.CONFIG=paths
    def test_failed_save_preserves_current_config(self):
        fake=self.fake();before=copy.deepcopy(fake.cfg)
        with patch("app.messagebox.askyesno",return_value=True),patch("app.messagebox.showerror"),patch("app.config_save",side_effect=OSError):
            app.App.delete_selected(fake)
        self.assertEqual(fake.cfg,before);self.assertTrue(fake.updates.empty())

class DashboardTests(unittest.TestCase):
    def setUp(self):
        self.paths=(app.DATA,app.DB,app.CONFIG)
        self.tmp=tempfile.TemporaryDirectory()
        app.DATA=Path(self.tmp.name);app.DB=app.DATA/"test.sqlite";app.CONFIG=app.DATA/"config.json"
        self.node={"name":"RPT Test","key":"ab"*32,"enabled":True}
        self.now=dt.datetime(2026,12,26,22,tzinfo=dt.timezone.utc)
        self.cfg={"alerts":{"min_voltage":3.7,"max_temperature":45,"no_contact_hours":12}}
    def tearDown(self):
        app.DATA,app.DB,app.CONFIG=self.paths
        self.tmp.cleanup()
    def sample(self,hours,status=None,telemetry=None,node=None,**kwargs):
        s=app.make_sample(node or self.node,status,telemetry)
        s["fecha_utc"]=(self.now-dt.timedelta(hours=hours)).isoformat()
        s.update(kwargs)
        app.store_sample(s)
        return s
    def snapshot(self,node=None):
        with app.db_open() as con:return app.read_snapshot(con,node or self.node)
    def test_failed_attempt_keeps_independent_latest_metrics(self):
        self.sample(9,{"bat":4133},{"lpp":[{"channel":1,"type":"temperature","value":38.1}]})
        self.sample(5,{"bat":4020})
        last=self.sample(1,saltos_final=None,ruta_final="Flood / sin ruta")
        snap=self.snapshot()
        self.assertEqual(snap["voltage"]["voltaje_V"],4.02)
        self.assertEqual(snap["temperature"]["temperatura_C"],38.1)
        self.assertEqual(snap["last"]["fecha_utc"],last["fecha_utc"])
        self.assertEqual(snap["measurement"]["fecha_utc"],snap["voltage"]["fecha_utc"])
        self.assertEqual(app.availability(snap,self.node,[]),"Sin respuesta")
        self.assertEqual(app.cached_hops(snap["last"]),"Flood")
    def test_no_history_and_paused_availability(self):
        snap=self.snapshot()
        self.assertEqual(app.availability(snap,self.node,[]),"Pendiente")
        self.assertFalse(app.snapshot_alerts(snap,self.node,self.cfg,self.now.timestamp()))
        self.assertEqual(app.availability(snap,{**self.node,"enabled":False},[]),"Pausado")
    def test_alerts_old_values_marked_and_contact_age(self):
        self.sample(13,{"bat":3610},{"lpp":[{"channel":1,"type":"temperature","value":50.2}]})
        self.sample(1)
        snap=self.snapshot()
        alerts=app.snapshot_alerts(snap,self.node,self.cfg,self.now.timestamp())
        self.assertEqual({a[0] for a in alerts},{"voltage","temperature","contact"})
        self.assertIn("Última lectura",alerts[0][2])
        self.assertEqual(app.availability(snap,self.node,alerts),"No reciente")
        self.assertFalse(app.snapshot_alerts(snap,{**self.node,"enabled":False},self.cfg,self.now.timestamp()))
    def test_node_override_can_disable_each_threshold(self):
        self.sample(24,{"bat":3500},{"lpp":[{"channel":1,"type":"temperature","value":60}]})
        node={**self.node,"alerts":{"min_voltage":None,"max_temperature":None,"no_contact_hours":None}}
        self.assertEqual(app.snapshot_alerts(self.snapshot(),node,self.cfg,self.now.timestamp()),[])
    def test_contact_response_without_metrics_distinguished(self):
        self.sample(2,{"uptime":123})
        snap=self.snapshot()
        self.assertIsNone(snap["measurement"])
        self.assertIsNotNone(snap["contact"])
        self.assertTrue(app.received_response(snap["last"]))
        self.assertEqual(app.availability(snap,self.node,[]),"Con respuesta")
    def test_contact_alert_when_never_responded_requires_elapsed_time(self):
        self.sample(14)
        self.sample(1)
        snap=self.snapshot()
        self.assertIsNone(snap["contact"])
        self.assertEqual([a[0] for a in app.snapshot_alerts(snap,self.node,self.cfg,self.now.timestamp())],["contact"])
        self.assertEqual(app.availability(snap,self.node,[]),"No confirmado")
    def test_identity_filter_prefix_compatible_but_different_key_excluded(self):
        self.sample(5,{"bat":4050},node={**self.node,"key":self.node["key"][:12]})
        self.sample(1,{"bat":3200},node={**self.node,"key":"ef"*32})
        self.assertEqual(self.snapshot()["voltage"]["voltaje_V"],4.05)
    def test_alert_settings_persist_and_default_not_unsafe(self):
        cfg=app.config_load()
        self.assertIsNone(app.alert_settings(cfg)["min_voltage"])
        self.assertIsNone(app.alert_settings(cfg)["max_temperature"])
        cfg["alerts"]={"min_voltage":3.65,"no_contact_hours":None,"max_temperature":48,"sound":True}
        app.config_save(cfg)
        self.assertEqual(app.alert_settings(app.config_load()),cfg["alerts"])
    def test_missing_logo_is_optional(self):
        fake=E(logo_label=Mock())
        with patch("app.ROOT",app.DATA):
            self.assertFalse(app.App.load_logo(fake))
        fake.logo_label.pack_forget.assert_called_once()
    def test_bundled_logo_is_used_as_header_and_window_icon(self):
        logo=app.DATA/"logo_oan.png";logo.write_bytes(b"test")
        fake=E(logo_label=Mock(),brand=Mock(),iconphoto=Mock())
        image=Mock();image.width.return_value=88;image.height.return_value=88
        with patch("app.tk.PhotoImage",return_value=image):
            self.assertTrue(app.App.load_logo(fake))
        fake.logo_label.config.assert_called_once_with(image=image)
        fake.iconphoto.assert_called_once_with(True,image)
    def test_logo_selector_keeps_original_bytes(self):
        source=app.DATA/"my_oan.png"
        source.write_bytes(b"test-image-content")
        fake=E(load_logo=Mock())
        image=Mock();image.width.return_value=120;image.height.return_value=60
        with patch("app.filedialog.askopenfilename",return_value=str(source)),patch("app.tk.PhotoImage",return_value=image):
            app.App.select_logo(fake)
        self.assertEqual((app.DATA/"logo_oan.png").read_bytes(),source.read_bytes())
        fake.load_logo.assert_called_once()
    def test_limit_parsing(self):
        self.assertIsNone(app.parse_alert_limit(" "))
        self.assertEqual(app.parse_alert_limit("3,6",True),3.6)
        for invalid in ("-1","0","nan","inf"):
            with self.assertRaises(ValueError):app.parse_alert_limit(invalid,True)
    def test_chart_handles_equal_timestamps_missing_data_and_separate_metrics(self):
        t=self.now.isoformat()
        rows=[{"fecha_utc":t,"voltaje_V":4.1,"temperatura_C":None},
              {"fecha_utc":t,"voltaje_V":None,"temperatura_C":37.5},
              {"fecha_utc":"invalid","voltaje_V":1,"temperatura_C":12}]
        records=app.chart_records(rows)
        self.assertEqual(len(records),2)
        self.assertEqual(records[0][1:],(4.1,None))
        self.assertEqual(records[1][1:],(None,37.5))
        for key,step in ((4.1,.1),(37.5,2)):
            lo,hi=app.chart_range([key],step)
            self.assertLess(lo,key);self.assertGreater(hi,key)
    def test_draw_chart_does_not_join_failed_measurements(self):
        fake=E(cfg={"interval_hours":4})
        canvas=Mock()
        t=self.now.timestamp()
        records=[(t,4.1,32),(t+120,None,33),(t+240,4.0,None)]
        app.App.draw_metric(fake,canvas,records,1,"Voltaje","V","#008c83",.1,t,t+240,0,450,220)
        self.assertEqual(canvas.create_oval.call_count,2)
        self.assertFalse(any(c.kwargs.get("fill")=="#008c83" for c in canvas.create_line.call_args_list))
        canvas.reset_mock()
        app.App.draw_metric(fake,canvas,records,2,"Temperatura","°C","#d47d35",2,t,t+240,0,450,220)
        self.assertEqual(canvas.create_oval.call_count,2)
        self.assertTrue(any(c.kwargs.get("fill")=="#d47d35" for c in canvas.create_line.call_args_list))

if __name__=="__main__":unittest.main()
