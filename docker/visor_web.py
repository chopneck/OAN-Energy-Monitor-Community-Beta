"""OAN read-only viewer. Loopback only; use a private authenticated proxy."""
import argparse
import contextlib
import datetime as dt
import json
import math
import re
import sqlite3
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
import app

ROOT=Path(__file__).resolve().parent
PAGES=ROOT/"web"
DATA=ROOT/"datos"
PORT=8765
MAX_HISTORY=20000
DAYS={1,7,30,90,365}
ASSETS={"/":("index.html","text/html; charset=utf-8"),
         "/assets/style.css":("style.css","text/css; charset=utf-8"),
         "/assets/dashboard.js":("dashboard.js","application/javascript; charset=utf-8")}

class ViewerError(Exception):pass

def read_config(data):
    try:
        value=json.loads((data/"config.json").read_text(encoding="utf-8"))
        if not isinstance(value,dict) or not isinstance(value.get("nodes"),list):
            raise ValueError
        for n in value["nodes"]:
            if not isinstance(n,dict) or not isinstance(n.get("name"),str):
                raise ValueError
        return value
    except FileNotFoundError:
        return {"nodes":[],"interval_hours":4}
    except (OSError,ValueError,TypeError):
        raise ViewerError("No se pudo leer la configuración del monitor.")

def station_state(data,instant):
    try:
        state=json.loads((data/"estado_web.json").read_text(encoding="utf-8"))
        if state.get("state") not in {"stopped","connecting","connected","retrying","stopping"}:raise ValueError
        stamp=app.utc_timestamp(state.get("updated_at"))
        if stamp is None:raise ValueError
        age=max(0,instant-stamp)
        return {"state":state["state"] if age<=90 else "stale",
                "updated_at":state["updated_at"]}
    except (OSError,ValueError,TypeError,AttributeError):
        return {"state":"unknown","updated_at":None}

@contextlib.contextmanager
def read_db(data):
    # No schema changes, no writes, no credentials or raw configuration served.
    db=data/"telemetria.sqlite3"
    if not db.is_file():
        yield None
        return
    try:
        with contextlib.closing(sqlite3.connect(db.resolve().as_uri()+"?mode=ro",uri=True,timeout=3)) as con:
            con.row_factory=sqlite3.Row
            con.execute("PRAGMA query_only=ON")
            con.execute("BEGIN")
            yield con
    except sqlite3.Error:
        raise ViewerError("Base de datos no disponible. El registro local no se ha modificado.")

def val(row,key):
    return None if row is None else app.numeric(row[key])

def stamp(row):
    return row["fecha_utc"] if row is not None else None

def overview(data,instant=None):
    instant=time.time() if instant is None else instant
    cfg=read_config(data)
    interval=app.numeric(cfg.get("interval_hours"))
    if interval is None or interval<=0:interval=4
    records=[]
    with read_db(data) as con:
        for node in cfg["nodes"]:
            snap=app.read_snapshot(con,node) if con is not None else {k:None for k in ("last","voltage","temperature","measurement","contact","first")}
            last=snap["last"];vr=snap["voltage"];tr=snap["temperature"]
            alerts=app.snapshot_alerts(snap,node,cfg,instant)
            records.append({"name":node["name"],"enabled":bool(node.get("enabled")),
                "voltage":val(vr,"voltaje_V"),"temperature":val(tr,"temperatura_C"),
                "voltage_at":stamp(vr),"temperature_at":stamp(tr),"measurement_at":stamp(snap["measurement"]),
                "attempt_at":stamp(last),"contact_at":stamp(snap["contact"]),
                "voltage_retained":bool(vr is not None and last is not None and vr["id"]!=last["id"]),
                "temperature_retained":bool(tr is not None and last is not None and tr["id"]!=last["id"]),
                "availability":app.availability(snap,node,alerts),
                "result":last["resultado"] if last is not None else None,
                "hops":app.cached_hops(last),"alerts":[{"code":code,"label":label,"detail":detail} for code,label,detail in alerts]})
    # Only a whitelist: no keys, passwords, addresses, radio endpoint, or raw log.
    return {"version":app.VERSION,"retrieved_at":dt.datetime.fromtimestamp(instant,dt.timezone.utc).isoformat(),
            "station":station_state(data,instant),"interval_hours":interval,"nodes":records}

def history(data,name,days,instant=None):
    cfg=read_config(data)
    node=next((n for n in cfg["nodes"] if n["name"]==name),None)
    if node is None: return None
    if days not in DAYS:raise ValueError
    instant=time.time() if instant is None else instant
    cutoff=dt.datetime.fromtimestamp(instant,dt.timezone.utc)-dt.timedelta(days=days)
    with read_db(data) as con:
        if con is None:rows=[]
        else:
            where,args=app.history_filter(node)
            rows=con.execute(f"SELECT fecha_utc,voltaje_V,temperatura_C FROM samples WHERE {where} AND fecha_utc>=? ORDER BY fecha_utc DESC,id DESC LIMIT ?",(*args,cutoff.isoformat(timespec="seconds"),MAX_HISTORY+1)).fetchall()
    truncated=len(rows)>MAX_HISTORY
    rows=list(reversed(rows[:MAX_HISTORY]))
    return {"name":name,"days":days,"truncated":truncated,
            "samples":[{"at":r["fecha_utc"],"voltage":val(r,"voltaje_V"),"temperature":val(r,"temperatura_C")} for r in rows if app.utc_timestamp(r["fecha_utc"]) is not None]}

def host_allowed(value):
    # Avoid accepting arbitrary internet Host names for a local private service.
    if not isinstance(value,str) or len(value)>253:return False
    return bool(re.fullmatch(r"(?:localhost|127\.0\.0\.1|(?:[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\.)+ts\.net)(?::[0-9]{1,5})?",value.lower()))

class Handler(BaseHTTPRequestHandler):
    server_version=f"OAN-Web/{app.VERSION}"
    sys_version=""
    def log_message(self,fmt,*args):pass
    def setup(self):
        super().setup()
        self.connection.settimeout(10)
    def response(self,status,body,content_type):
        self.send_response(status)
        self.send_header("Content-Type",content_type)
        self.send_header("Content-Length",str(len(body)))
        self.send_header("Cache-Control","no-store")
        self.send_header("X-Content-Type-Options","nosniff")
        self.send_header("Referrer-Policy","no-referrer")
        self.send_header("X-Frame-Options","DENY")
        self.send_header("Content-Security-Policy","default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'")
        self.end_headers()
        if self.command!="HEAD":self.wfile.write(body)
    def json_response(self,status,payload):
        self.response(status,json.dumps(payload,ensure_ascii=False,allow_nan=False,separators=(",",":")).encode(),"application/json; charset=utf-8")
    def do_HEAD(self):self.do_GET()
    def do_GET(self):
        if not host_allowed(self.headers.get("Host")):
            self.json_response(403,{"error":"Host no autorizado."});return
        try:
            request=urlsplit(self.path)
            if request.scheme or request.netloc or len(self.path)>4096:
                self.json_response(400,{"error":"Solicitud inválida."});return
            path=request.path
            if path=="/assets/logo.png":
                # Bundled logo only: no arbitrary path or directory exposure.
                self.response(200,(ROOT/"logo_oan.png").read_bytes(),"image/png");return
            if path in ASSETS:
                name,kind=ASSETS[path];self.response(200,(PAGES/name).read_bytes(),kind);return
            if path=="/favicon.ico":
                self.response(200,(ROOT/"logo_oan.png").read_bytes(),"image/png");return
            if path=="/api/overview":
                self.json_response(200,overview(self.server.data_path));return
            if path=="/api/history":
                q=parse_qs(request.query,max_num_fields=3)
                if not q.get("node") or len(q.get("node",[]))!=1 or len(q["node"][0])>512:
                    self.json_response(400,{"error":"Seleccione un repetidor."});return
                days=int(q.get("days",["7"])[0])
                if days not in DAYS:raise ValueError
                result=history(self.server.data_path,q["node"][0],days)
                self.json_response(200,result) if result is not None else self.json_response(404,{"error":"Repetidor no monitorizado."})
                return
            self.json_response(404,{"error":"Recurso no disponible."})
        except ViewerError as exc:
            self.json_response(503,{"error":str(exc)})
        except (ValueError,TypeError,KeyError):
            self.json_response(400,{"error":"Solicitud o datos no válidos."})
        except OSError:
            self.json_response(503,{"error":"No se pudo leer el recurso."})
    def do_POST(self):self.json_response(405,{"error":"Visor de solo lectura."})
    do_PUT=do_DELETE=do_PATCH=do_POST

class Server(ThreadingHTTPServer):
    daemon_threads=True
    def __init__(self,port,data,bind="127.0.0.1"):
        self.data_path=Path(data)
        if bind not in ("127.0.0.1","0.0.0.0"):raise ValueError("Bind inválido")
        super().__init__((bind,port),Handler)

def main():
    parser=argparse.ArgumentParser(description="OAN Energy Monitor: visor web privado de solo lectura.")
    parser.add_argument("--port",type=int,default=PORT)
    parser.add_argument("--bind",choices=("127.0.0.1","0.0.0.0"),default="127.0.0.1",help="0.0.0.0 solo dentro del contenedor con publicación loopback.")
    parser.add_argument("--open",action="store_true",help="Abre el navegador local.")
    parser.add_argument("--data",type=Path,default=DATA,help="Carpeta datos del monitor.")
    args=parser.parse_args()
    try:server=Server(args.port,args.data,args.bind)
    except OSError:
        print("No se pudo iniciar el visor: revise si el puerto ya está ocupado.")
        return 1
    url=f"http://127.0.0.1:{server.server_port}/"
    print("OAN WEB — solo lectura");print(url);print("Mantenga esta ventana abierta. Ctrl+C para cerrar.")
    if args.bind=="0.0.0.0":print("Escucha interna del contenedor; publique exclusivamente en el loopback del host.")
    print("Para acceso remoto use Tailscale Serve privado; no configure Funnel ni puertos del router.")
    if args.open:
        try:webbrowser.open(url)
        except Exception:pass
    try:server.serve_forever()
    except KeyboardInterrupt:pass
    finally:server.server_close()
    return 0

if __name__=="__main__":raise SystemExit(main())
