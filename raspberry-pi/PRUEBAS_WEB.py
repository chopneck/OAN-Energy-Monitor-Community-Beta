"""HTTP, database and privacy tests (synthetic data; no radio)."""
import contextlib
import datetime as dt
import hashlib
import http.client
import json
import sqlite3
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch
import app
import visor_web as web

class WebTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.data=Path(self.tmp.name)
        self.node={"name":"RPT Test <local>","key":"ab"*32,"enabled":True}
        self.other={"name":"RPT Pausado","key":"cd"*32,"enabled":False}
        self.cfg={"nodes":[self.node,self.other],"interval_hours":1,
                  "alerts":{"min_voltage":3.8,"max_temperature":50,"no_contact_hours":12},
                  "password":"SECRET-DO-NOT-SERVE","port":"COM7","ble_address":"AA:BB:CC:DD:EE:FF"}
        self.instant=time.time()
        (self.data/"config.json").write_text(json.dumps(self.cfg),encoding="utf-8")
        self.db=self.data/"telemetria.sqlite3"
        with patch.object(app,"DATA",self.data),patch.object(app,"DB",self.db):
            for h,bat,temp,result in [(2,3721,52.3,"OK"),(1,3715,None,"Parcial"),(.2,None,None,"Sin datos")]:
                row=app.make_sample(self.node,{"bat":bat} if bat is not None else None,
                    {"lpp":[{"channel":1,"type":"temperature","value":temp}]} if temp is not None else None)
                row.update(fecha_utc=dt.datetime.fromtimestamp(self.instant-h*3600,dt.timezone.utc).isoformat(),
                    resultado=result,saltos_final=1,detalle="PRIVATE-DETAIL",gateway_key="SECRET-GATEWAY")
                app.store_sample(row)
            app.write_web_state("connected")
    def tearDown(self):self.tmp.cleanup()
    def test_overview_retains_values_and_uses_whitelist(self):
        snap=web.overview(self.data,self.instant)
        n=snap["nodes"][0]
        self.assertEqual(n["voltage"],3.715);self.assertEqual(n["temperature"],52.3)
        self.assertTrue(n["voltage_retained"]);self.assertTrue(n["temperature_retained"])
        self.assertEqual(n["availability"],"Sin respuesta")
        self.assertEqual({a["code"] for a in n["alerts"]},{"voltage","temperature"})
        serialized=json.dumps(snap)
        for secret in ("SECRET-DO-NOT-SERVE","SECRET-GATEWAY","PRIVATE-DETAIL","AA:BB","ab"*32):
            self.assertNotIn(secret,serialized)
        self.assertEqual(snap["station"]["state"],"connected")
    def test_missing_and_stale_heartbeat(self):
        self.assertEqual(web.station_state(self.data,self.instant+120)["state"],"stale")
        (self.data/"estado_web.json").unlink()
        self.assertEqual(web.station_state(self.data,self.instant)["state"],"unknown")
    def test_history_preserves_gaps_and_does_not_read_other_identifiers(self):
        h=web.history(self.data,self.node["name"],7,self.instant)
        self.assertEqual(len(h["samples"]),3)
        self.assertIsNone(h["samples"][-1]["voltage"])
        self.assertIsNone(h["samples"][-1]["temperature"])
        self.assertEqual(set(h["samples"][0]),{"at","voltage","temperature"})
        self.assertIsNone(web.history(self.data,"No monitorizado",7,self.instant))
        with self.assertRaises(ValueError):web.history(self.data,self.node["name"],1000,self.instant)
    def test_read_db_is_read_only(self):
        before=hashlib.sha256(self.db.read_bytes()).digest()
        with web.read_db(self.data) as con:
            with self.assertRaises(sqlite3.OperationalError):con.execute("DELETE FROM samples")
        web.overview(self.data);web.history(self.data,self.node["name"],7)
        self.assertEqual(hashlib.sha256(self.db.read_bytes()).digest(),before)
    def test_read_only_with_no_config_or_database(self):
        with tempfile.TemporaryDirectory() as tmp:
            result=web.overview(Path(tmp))
            self.assertEqual(result["nodes"],[]);self.assertEqual(list(Path(tmp).iterdir()),[])
    def test_heartbeat_does_not_leak_configuration(self):
        payload=json.loads((self.data/"estado_web.json").read_text())
        self.assertEqual(set(payload),{"state","updated_at"})
    def test_allowed_hosts(self):
        for host in ["127.0.0.1:8765","localhost:8765","asustest.tailnet-example.ts.net","a.b.ts.net:443"]:
            self.assertTrue(web.host_allowed(host))
        for host in ["evil.example.net","ts.net.evil.example","127.0.0.1.evil.example","localhost:bad",None]:
            self.assertFalse(web.host_allowed(host))
    @contextlib.contextmanager
    def running(self):
        server=web.Server(0,self.data)
        th=threading.Thread(target=server.serve_forever,daemon=True);th.start()
        try:yield server
        finally:server.shutdown();server.server_close();th.join(2)
    def request(self,s,method,path,headers=None):
        c=http.client.HTTPConnection("127.0.0.1",s.server_port,timeout=4)
        try:
            c.request(method,path,headers=headers or {})
            r=c.getresponse();return r.status,dict(r.getheaders()),r.read()
        finally:c.close()
    def test_http_read_only_and_no_file_serving(self):
        with self.running() as s:
            self.assertEqual(s.server_address[0],"127.0.0.1")
            status,headers,body=self.request(s,"GET","/api/overview")
            self.assertEqual(status,200);self.assertIn("no-store",headers["Cache-Control"])
            self.assertIn("frame-ancestors 'none'",headers["Content-Security-Policy"])
            self.assertEqual(json.loads(body)["station"]["state"],"connected")
            self.assertEqual(self.request(s,"POST","/api/overview")[0],405)
            for path in ["/datos/config.json","/datos/telemetria.sqlite3","/app.py","/../app.py","/assets/%2e%2e/config.json"]:
                self.assertEqual(self.request(s,"GET",path)[0],404)
            self.assertEqual(self.request(s,"GET","/",{"Host":"evil.example.com"})[0],403)
            self.assertEqual(self.request(s,"GET","/",{"Host":"asustest.tailnet-example.ts.net"})[0],200)
            self.assertEqual(self.request(s,"GET","/api/history?node=no&days=7")[0],404)
            self.assertEqual(self.request(s,"GET","/api/history?node=no&days=999")[0],400)
            for path in ["/","/assets/style.css","/assets/dashboard.js","/assets/logo.png"]:
                self.assertEqual(self.request(s,"GET",path)[0],200)

if __name__=="__main__":unittest.main()
