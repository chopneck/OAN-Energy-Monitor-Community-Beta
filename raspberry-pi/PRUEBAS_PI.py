"""Linux headless and IPC tests; no radio, private local control queue and SQLite."""
import asyncio
import contextlib
import json
import os
from pathlib import Path
import queue
import signal
import stat
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from types import SimpleNamespace as E
from unittest.mock import patch

import app
import oan_pi as pi
import visor_web
from PRUEBAS import Types,Fake

class PiTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(prefix="oan-test-")
        self.data=Path(self.temp.name)/"datos"
        self.stack=contextlib.ExitStack()
        for key,val in (("DATA",self.data),("CONFIG",self.data/"config.json"),("DB",self.data/"telemetria.sqlite3")):
            self.stack.enter_context(patch.object(app,key,val))
        self.cfg={**app.config_load(),"transport":"USB","port":"/dev/ttyACM99","radio_profile":{"mode":"current"},"nodes":[]}
        app.config_save(self.cfg)
        pi.private_dir()
    def tearDown(self):
        self.stack.close();self.temp.cleanup()
    def test_no_tkinter(self):
        result=subprocess.run([sys.executable,"-c","import sys; sys.modules['tkinter']=None; import app, visor_web, oan_pi; assert app.tk is None; print(app.VERSION)"],cwd=app.ROOT,capture_output=True,text=True)
        self.assertEqual(result.returncode,0,result.stderr)
    def test_private_credentials_mode_and_content(self):
        pi.save_secret("test-only","123456")
        self.assertEqual(stat.S_IMODE(pi.secret_path().stat().st_mode),0o600)
        self.assertEqual(stat.S_IMODE(self.data.stat().st_mode),0o700)
        self.assertEqual(pi.read_secret(),("test-only","123456"))
        self.assertNotIn("test-only",app.CONFIG.read_text())
        self.assertNotIn("test-only",json.dumps(visor_web.overview(self.data)))
        pi.secret_path().chmod(0o644)
        with self.assertRaises(ValueError):pi.read_secret()
    def test_reject_secret_symlink(self):
        target=self.data/"not-secret";target.write_text("test")
        target.chmod(0o600)
        pi.secret_path().symlink_to(target)
        with self.assertRaises(OSError):pi.read_secret()
        pi.save_secret("test-only")
        self.assertFalse(pi.secret_path().is_symlink())
        self.assertEqual(target.read_text(),"test")
    def test_lock_prevents_second_monitor(self):
        with pi.exclusive("monitor.lock"):
            with self.assertRaises(ValueError):
                with pi.exclusive("monitor.lock"):pass
    def test_config_check(self):
        self.assertEqual(pi.validate_cfg(self.cfg),self.cfg)
        for cfg in ({**self.cfg,"radio_profile":None},{**self.cfg,"interval_hours":float("nan")},{**self.cfg,"port":""},{**self.cfg,"nodes":[{"name":"bad","key":"bad","enabled":True}]}):
            with self.assertRaises(ValueError):pi.validate_cfg(cfg)
    def test_add_pause_resume_remove_and_history(self):
        key="ab"*32
        pi.write_private_json(self.data/"repetidores_detectados.json",{"updated_at":app.now(),"nodes":[{"name":"RPT Fixture","key":key,"enabled":True}]})
        pi.edit_nodes(E(command="add",name=None,key=key[:12]))
        node=app.config_load()["nodes"][0]
        self.assertEqual(node["key"],key)
        app.store_sample(app.make_sample(node,{"bat":4012}))
        for command,enabled in (("pause",False),("resume",True)):
            pi.edit_nodes(E(command=command,name=node["name"]))
            self.assertEqual(app.config_load()["nodes"][0]["enabled"],enabled)
        pi.edit_nodes(E(command="remove",name=node["name"]))
        self.assertEqual(app.config_load()["nodes"],[])
        with app.db_open() as con:self.assertEqual(con.execute("select count(*) from samples").fetchone()[0],1)
    def test_remember_identity_does_not_overwrite_changed_key(self):
        self.cfg["nodes"]=[{"name":"A","key":"ab"*6,"enabled":True}]
        app.config_save(self.cfg)
        pi.remember_identity({"nodo":"A","clave":"ab"*32})
        self.assertEqual(app.config_load()["nodes"][0]["key"],"ab"*32)
        pi.remember_identity({"nodo":"A","clave":"ef"*32})
        self.assertEqual(app.config_load()["nodes"][0]["key"],"ab"*32)
    def test_control_validation(self):
        cfg={**self.cfg,"nodes":[{"name":"A","key":"","enabled":True}]}
        inbox=queue.Queue(maxsize=1);scan=threading.Event()
        self.assertTrue(pi.control_response({"command":"rescan"},cfg,inbox,scan)["ok"])
        self.assertTrue(scan.is_set())
        with self.assertRaises(ValueError):pi.control_response({"command":"poll","name":"B"},cfg,inbox,scan)
        pi.control_response({"command":"poll","name":"A","force_route":True},cfg,inbox,scan)
        self.assertEqual(inbox.get_nowait(),("A",True))
    def test_stale_control_requests_do_not_replay(self):
        cfg={**self.cfg,"nodes":[{"name":"A","key":"","enabled":True}]}
        inbox=queue.Queue(maxsize=32);scan=threading.Event()
        now=time.time()
        pi.write_private_json(self.data/"control_queue.json",[
            {"session":"old","at":now,"request":{"command":"poll","name":"A"}},
            {"session":"current","at":now-400,"request":{"command":"poll","name":"A"}},
            {"session":"current","at":now,"request":{"command":"rescan"}}
        ])
        pi.drain_control("current",cfg,inbox,scan)
        self.assertTrue(inbox.empty())
        self.assertTrue(scan.is_set())
        self.assertEqual(pi.control_requests(),[])

    def test_actual_collector_discovery_live_add_and_manual_poll(self):
        key="ab"*32
        calls=[]
        class Radio(Fake):
            async def send_appstart(self):
                return E(type=Types.OK,payload={"adv_type":1,"name":"Synthetic","radio_freq":868,"radio_bw":125,"radio_sf":8,"radio_cr":5})
            async def get_contacts(self):
                return E(type=Types.OK,payload={key:{"adv_name":"RPT Synthetic","public_key":key,"type":2,"out_path_len":1,"out_path":"1234","out_path_hash_mode":1}})
            async def req_status_sync(self,c,timeout=60):
                calls.append("status");return {"pubkey_pre":key[:12],"bat":4012}
            async def req_telemetry_sync(self,c,timeout=60):
                return [{"channel":1,"type":"temperature","value":25}]
            async def disconnect(self):calls.append("disconnect")
        class Factory:
            @staticmethod
            async def create_serial(port):return Radio()
        async def wait_for(predicate,timeout=10):
            end=time.monotonic()+timeout
            while not predicate():
                if time.monotonic()>end:raise AssertionError("Timed out")
                await asyncio.sleep(.05)
        async def scenario():
            task=asyncio.create_task(pi.run_collector(self.cfg,"test-only",""))
            try:
                await wait_for(lambda: (self.data/"repetidores_detectados.json").exists())
                self.assertEqual(calls,[])
                self.assertEqual(stat.S_IMODE((self.data/"control_session.json").stat().st_mode),0o600)
                pi.edit_nodes(E(command="add",name=None,key=key))
                await wait_for(lambda: "status" in calls)
                await wait_for(lambda: app.DB.exists() and visor_web.overview(self.data)["nodes"][0]["voltage"] is not None)
                pi.send_control({"command":"poll","name":"RPT Synthetic"})
                await wait_for(lambda: calls.count("status")>=2)
                # SIGTERM goes to the handler installed by the actual service.
                os.kill(os.getpid(),signal.SIGTERM)
                self.assertEqual(await asyncio.wait_for(task,timeout=5),0)
            finally:
                if not task.done():
                    task.cancel()
                    with contextlib.suppress(asyncio.CancelledError):await task
            self.assertIn("disconnect",calls)
            self.assertFalse((self.data/"control_session.json").exists())
            self.assertEqual(json.loads((self.data/"estado_web.json").read_text())["state"],"stopped")
            with app.db_open() as con:
                self.assertGreaterEqual(con.execute("select count(*) from samples").fetchone()[0],2)
        with patch.dict(sys.modules,{"meshcore":E(MeshCore=Factory,EventType=Types)}), pi.exclusive("monitor.lock"):
            asyncio.run(scenario())

if __name__=="__main__":unittest.main()
