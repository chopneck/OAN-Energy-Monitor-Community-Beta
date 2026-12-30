"""Community Edition regression tests; no physical radio or Internet."""
import asyncio
import copy
import json
import queue
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace as E
from unittest.mock import patch

import app
import visor_web
from PRUEBAS import Types

class CommunityTests(unittest.TestCase):
    def test_fresh_install_is_empty(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)
            with patch.object(app,"DATA",path),patch.object(app,"CONFIG",path/"config.json"):
                cfg=app.config_load()
                self.assertEqual(cfg["nodes"],[])
                self.assertEqual(cfg["port"],"")
                self.assertEqual(cfg["ble_address"],"")
                self.assertEqual(cfg["interval_hours"],4)
                self.assertIsNone(cfg["radio_profile"])
                self.assertNotIn("password",cfg)
                self.assertEqual(visor_web.overview(path)["nodes"],[])
                self.assertEqual(visor_web.overview(path)["version"],app.VERSION)

    def test_radio_current_accepts_different_region_without_writes(self):
        actual={"radio_freq":868.3,"radio_bw":125,"radio_sf":9,"radio_cr":6}
        original=copy.deepcopy(actual)
        ok,description=app.radio_check({"mode":"current"},actual)
        self.assertTrue(ok)
        self.assertIn("868.3",description)
        self.assertEqual(actual,original)
        self.assertTrue(app.radio_check({"mode":"current"},{} )[0])

    def test_strict_and_chile_profiles(self):
        custom=app.radio_profile("verify",["915,5","125","9","6"])
        actual={k:custom[k] for k in app.RADIO_FIELDS}
        self.assertTrue(app.radio_check(custom,actual)[0])
        self.assertFalse(app.radio_check(custom,{**actual,"radio_sf":8})[0])
        self.assertFalse(app.radio_check(custom,{"radio_freq":915.5})[0])
        self.assertFalse(app.radio_check(custom,{**actual,"radio_freq":float("nan")})[0])
        self.assertTrue(app.radio_check(app.CHILE_PROFILE,app.CHILE_PROFILE)[0])

    def test_bad_profiles(self):
        for values in (["0","125","9","6"],["nan","125","9","6"],["915","125","9.5","6"],["915","125","9","3"],["900"]):
            with self.assertRaises(ValueError):
                app.radio_profile("verify",values)
        self.assertFalse(app.radio_check(None,{})[0])
        self.assertFalse(app.radio_check({"mode":"verify"},{} )[0])

    def test_migration_does_not_restore_defaults_or_credentials(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)
            cfg_file=path/"config.json"
            node={"name":"Local test","key":"ef"*32,"enabled":True}
            cfg_file.write_text(json.dumps({"nodes":[node],"port":"COM7","interval_hours":2,
                                            "password":"private-test","pin":"private-pin"}),encoding="utf-8")
            with patch.object(app,"DATA",path),patch.object(app,"CONFIG",cfg_file):
                cfg=app.config_load()
                self.assertEqual(cfg["nodes"],[node])
                self.assertEqual(cfg["port"],"COM7")
                self.assertEqual(cfg["interval_hours"],2)
                self.assertIsNone(cfg["radio_profile"])
                cfg["radio_profile"]=app.radio_profile("current")
                cfg["password"]="private-test"
                app.config_save(cfg)
                saved=json.loads(cfg_file.read_text())
                self.assertNotIn("password",saved)
                self.assertNotIn("pin",saved)
                self.assertEqual(saved["nodes"],[node])
                self.assertEqual(saved["radio_profile"],{"mode":"current"})

    def run_collector(self,profile):
        stop=threading.Event()
        calls=[]
        actual={"adv_type":1,"name":"Synthetic companion","radio_freq":868.3,
                "radio_bw":125,"radio_sf":9,"radio_cr":6}
        class Radio:
            def __init__(self):self.commands=self
            async def send_appstart(self):
                calls.append("read_info")
                return E(type=Types.OK,payload=actual)
            async def get_contacts(self):
                calls.append("read_contacts")
                stop.set()
                return E(type=Types.OK,payload={"ef"*32:{"type":2,"adv_name":"Synthetic repeater","public_key":"ef"*32}})
            async def disconnect(self):calls.append("disconnect")
        class Factory:
            @staticmethod
            async def create_serial(port):return Radio()
        cfg={**copy.deepcopy(app.DEFAULT),"port":"COM7","radio_profile":profile}
        out=queue.Queue()
        collector=app.Collector(cfg,"test-only",queue.Queue(),out,stop)
        with patch.dict(sys.modules,{"meshcore":E(MeshCore=Factory,EventType=Types)}):
            asyncio.run(asyncio.wait_for(collector.run(),timeout=2))
        events=list(out.queue)
        return calls,events

    def test_empty_install_discovers_without_rf_queries(self):
        calls,events=self.run_collector({"mode":"current"})
        self.assertEqual(calls,["read_info","read_contacts","disconnect"])
        self.assertTrue(any(k=="repeaters" and len(v)==1 for k,v in events))
        self.assertTrue(any(k=="radio" and "868.3" in v for k,v in events))

    def test_strict_mismatch_stops_before_discovery_or_polling(self):
        calls,events=self.run_collector(app.CHILE_PROFILE)
        self.assertEqual(calls,["read_info","disconnect"])
        self.assertTrue(any(k=="radio" and "no coincide" in v for k,v in events))

if __name__=="__main__":
    unittest.main()
