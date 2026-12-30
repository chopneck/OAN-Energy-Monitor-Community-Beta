"""Container-specific unit tests (no Docker daemon or hardware required)."""
import contextlib
import datetime as dt
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import app
import oan_pi as pi
import visor_web
import healthcheck

class ContainerTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(prefix="oan-docker-")
        self.root=Path(self.temp.name)
        self.data=self.root/"datos"
        self.secrets=self.root/"secrets"
        self.secrets.mkdir(mode=0o700)
        self.stack=contextlib.ExitStack()
        for k,v in (("DATA",self.data),("CONFIG",self.data/"config.json"),("DB",self.data/"telemetria.sqlite3")):
            self.stack.enter_context(patch.object(app,k,v))
        self.stack.enter_context(patch.dict(os.environ,{"OAN_CREDENTIALS_FILE":str(self.secrets/"credentials.json")}))
        self.cfg={**app.config_load(),"transport":"USB","port":"/dev/oan-radio","radio_profile":{"mode":"current"}}
        app.config_save(self.cfg)
    def tearDown(self):
        self.stack.close();self.temp.cleanup()
    def test_secret_outside_readonly_web_mount(self):
        pi.save_secret("synthetic-secret","123456")
        self.assertEqual(pi.secret_path(),self.secrets/"credentials.json")
        self.assertEqual(stat.S_IMODE(pi.secret_path().stat().st_mode),0o600)
        self.assertFalse((self.data/"credentials.json").exists())
        self.assertEqual(pi.read_secret(),("synthetic-secret","123456"))
        self.assertNotIn("synthetic-secret",json.dumps(visor_web.overview(self.data)))
    def test_usb_mapping_required(self):
        with patch.dict(os.environ,{"OAN_TRANSPORT":"USB","OAN_CONTAINER_USB_DEVICE":"/dev/oan-radio"}):
            self.assertEqual(pi.validate_cfg(self.cfg),self.cfg)
            for bad in ({**self.cfg,"port":"/dev/ttyACM0"},{**self.cfg,"transport":"Bluetooth","ble_address":"AA:BB:CC:DD:EE:FF"}):
                with self.assertRaises(ValueError):pi.validate_cfg(bad)
    def test_ble_transport_profile(self):
        with patch.dict(os.environ,{"OAN_TRANSPORT":"Bluetooth"}):
            with self.assertRaises(ValueError):pi.validate_cfg(self.cfg)
            cfg={**self.cfg,"transport":"Bluetooth","ble_address":"11:22:33:44:55:66"}
            self.assertEqual(pi.validate_cfg(cfg),cfg)
    def test_web_bind_explicit(self):
        s=visor_web.Server(0,self.data)
        try:self.assertEqual(s.server_address[0],"127.0.0.1")
        finally:s.server_close()
        s=visor_web.Server(0,self.data,bind="0.0.0.0")
        try:self.assertEqual(s.server_address[0],"0.0.0.0")
        finally:s.server_close()
        with self.assertRaises(ValueError):visor_web.Server(0,self.data,bind="192.0.2.1")
    def test_heartbeat_health(self):
        t=dt.datetime.now(dt.timezone.utc)
        path=self.data/"estado_web.json"
        for age,state,healthy in ((1,"connected",True),(20,"retrying",True),(100,"connected",False),(0,"stopped",False)):
            path.write_text(json.dumps({"state":state,"updated_at":(t-dt.timedelta(seconds=age)).isoformat()}))
            self.assertEqual(healthcheck.monitor(self.data,t),healthy)
        path.write_text("invalid")
        self.assertFalse(healthcheck.monitor(self.data,t))
    @unittest.skipIf(os.getuid()==0,"Host prep deliberately refuses root")
    def test_prepare_host_no_overwrite(self):
        shutil.copy(app.ROOT/"preparar_docker.sh",self.root/"preparar_docker.sh")
        # /dev/null is a synthetic char-device fixture; it is never opened for serial I/O.
        result=subprocess.run(["bash",str(self.root/"preparar_docker.sh"),"/dev/null"],capture_output=True,text=True)
        self.assertEqual(result.returncode,0,result.stderr)
        env=self.root/".env"
        self.assertIn("COMPOSE_FILE=compose.yaml:compose.usb.yaml",env.read_text())
        self.assertIn(f"OAN_UID={os.getuid()}",env.read_text())
        self.assertIn("OAN_USB_DEVICE=/dev/null",env.read_text())
        self.assertEqual(stat.S_IMODE(env.stat().st_mode),0o600)
        self.assertEqual(stat.S_IMODE(self.secrets.stat().st_mode),0o700)
        before=env.read_text()
        result=subprocess.run(["bash",str(self.root/"preparar_docker.sh"),"/dev/null"],capture_output=True,text=True)
        self.assertNotEqual(result.returncode,0)
        self.assertEqual(env.read_text(),before)

if __name__=="__main__":unittest.main()
