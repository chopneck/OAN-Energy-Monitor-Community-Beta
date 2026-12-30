"""OAN Energy Monitor: local USB/BLE MeshCore repeater logger."""
import asyncio
import csv
import datetime as dt
import json
import math
import queue
import re
import sqlite3
import threading
import time
import unicodedata
from collections.abc import Mapping
from pathlib import Path
try:
    import tkinter as tk
    from tkinter import ttk, filedialog, messagebox, simpledialog
except ImportError:  # Raspberry Pi OS Lite: collector does not need a display.
    tk = ttk = filedialog = messagebox = simpledialog = None

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "datos"
CONFIG = DATA / "config.json"
DB = DATA / "telemetria.sqlite3"
VERSION = "1.7.0-docker.1"
DEFAULT_NODES = []
REQUEST_TIMEOUT = 60
RADIO_FIELDS = ("radio_freq", "radio_bw", "radio_sf", "radio_cr")
CHILE_PROFILE = {"mode":"verify","radio_freq":927.875,"radio_bw":62.5,"radio_sf":8,"radio_cr":5}
DEFAULT = {"transport":"USB","port":"","ble_address":"","interval_hours":4,
           "nodes":DEFAULT_NODES,"radio_profile":None,
           "alerts":{"min_voltage":None,"max_temperature":None,"no_contact_hours":12.0,"sound":False}}

def radio_profile(mode, values=()):
    """Validate a local expectation only; never change the companion radio."""
    if mode == "current":
        return {"mode":"current"}
    if mode != "verify":
        raise ValueError("Seleccione un modo de radio.")
    try:
        freq,bw,sf,cr = [float(str(v).replace(",",".")) for v in values]
    except (ValueError, TypeError):
        raise ValueError("Ingrese frecuencia (MHz), ancho de banda (kHz), SF y CR numéricos.") from None
    if (not all(math.isfinite(x) for x in (freq,bw,sf,cr))
            or not 0 < freq <= 3000 or not 0 < bw <= 1000
            or sf not in range(5,13) or cr not in range(5,9)):
        raise ValueError("Parámetros inválidos: frecuencia y BW positivos, SF 5–12, CR 5–8.")
    return dict(zip(("mode",*RADIO_FIELDS),("verify",freq,bw,int(sf),int(cr))))

def radio_check(profile, info):
    """Return (allowed, description). Strict verification requires all fields."""
    if not isinstance(profile, Mapping):
        return False, "Configure primero el perfil de radio."
    mode=profile.get("mode")
    actual=[]
    for key in RADIO_FIELDS:
        try:
            value=float(info[key])
            if not math.isfinite(value):raise ValueError
            actual.append(value)
        except (KeyError,TypeError,ValueError,OverflowError):
            actual.append(None)
    label=" / ".join(f"{v:g}" if v is not None else "?" for v in actual)
    label=f"Radio {label} (MHz / kHz / SF / CR)"
    if mode=="current":
        return True,label+" · parámetros existentes, sin modificar"
    if mode!="verify":
        return False,"Perfil de radio no válido. Abra el asistente."
    try:
        expected=radio_profile(mode,[profile.get(k) for k in RADIO_FIELDS])
    except ValueError:
        return False,"Perfil de radio no válido. Abra el asistente."
    if any(v is None or abs(v-expected[k])>0.001 for k,v in zip(RADIO_FIELDS,actual)):
        return False,label+" · no coincide o faltan parámetros. Revise el companion y el perfil."
    return True,label+" · verificada"

FIELDS = ["fecha_utc", "nodo", "clave", "resultado", "voltaje_V", "temperatura_C",
          "uptime_s", "rx", "tx", "noise_dBm", "rssi_dBm", "snr_dB", "rx_errors",
          "tx_queue", "status_json", "telemetry_json", "detalle", "gateway", "gateway_key", "transporte", "endpoint", "ruta_inicial", "saltos_inicial", "ruta_final", "saltos_final", "recuperacion_ruta", "intentos"]
COLS = ", ".join(FIELDS)

def norm(s):
    return re.sub(r"[^a-z0-9]", "", unicodedata.normalize("NFKD", str(s)).encode("ascii", "ignore").decode().lower())

def now():
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")

def local_time(s):
    try: return dt.datetime.fromisoformat(s).astimezone().strftime("%d/%m %H:%M")
    except (ValueError, TypeError): return "—"

def write_web_state(state):
    # Atomic, minimal heartbeat for the separately running read-only viewer.
    allowed={"stopped","connecting","connected","retrying","stopping"}
    if state not in allowed:return False
    try:
        DATA.mkdir(exist_ok=True)
        dest=DATA/"estado_web.json"
        tmp=dest.with_suffix(".tmp")
        tmp.write_text(json.dumps({"state":state,"updated_at":now()}),encoding="utf-8")
        tmp.replace(dest)
        return True
    except OSError:return False

def config_load():
    DATA.mkdir(exist_ok=True)
    if CONFIG.exists():
        saved=json.loads(CONFIG.read_text(encoding="utf-8"))
        return {**json.loads(json.dumps(DEFAULT)), **{k:v for k,v in saved.items() if k in DEFAULT}}
    return json.loads(json.dumps(DEFAULT))

def config_save(cfg):
    DATA.mkdir(exist_ok=True)
    tmp = CONFIG.with_suffix(".tmp")
    tmp.write_text(json.dumps({k:v for k,v in cfg.items() if k in DEFAULT}, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(CONFIG)

def db_open():
    DATA.mkdir(exist_ok=True)
    con = sqlite3.connect(DB, timeout=10)
    con.row_factory = sqlite3.Row
    con.execute("""CREATE TABLE IF NOT EXISTS samples (
       id INTEGER PRIMARY KEY, fecha_utc TEXT, nodo TEXT, clave TEXT, resultado TEXT,
       voltaje_V REAL, temperatura_C REAL, uptime_s INTEGER, rx INTEGER, tx INTEGER,
       noise_dBm REAL, rssi_dBm REAL, snr_dB REAL, rx_errors INTEGER, tx_queue INTEGER,
       status_json TEXT, telemetry_json TEXT, detalle TEXT, gateway TEXT, gateway_key TEXT, transporte TEXT, endpoint TEXT, ruta_inicial TEXT, saltos_inicial INTEGER, ruta_final TEXT, saltos_final INTEGER, recuperacion_ruta TEXT, intentos INTEGER)""")
    existing = {row[1] for row in con.execute("PRAGMA table_info(samples)")}
    for column, kind in (("gateway","TEXT"),("gateway_key","TEXT"),("transporte","TEXT"),("endpoint","TEXT"),
                         ("ruta_inicial","TEXT"),("saltos_inicial","INTEGER"),("ruta_final","TEXT"),("saltos_final","INTEGER"),
                         ("recuperacion_ruta","TEXT"),("intentos","INTEGER")):
        if column not in existing:
            con.execute(f"ALTER TABLE samples ADD COLUMN {column} {kind}")
    con.commit()
    con.execute("CREATE INDEX IF NOT EXISTS samples_node_date ON samples(nodo, fecha_utc)")
    con.execute("CREATE INDEX IF NOT EXISTS samples_node_id ON samples(nodo, id)")
    return con

def store_sample(sample):
    with db_open() as con:
        con.execute(f"INSERT INTO samples ({COLS}) VALUES ({','.join('?' for _ in FIELDS)})",
                    [sample.get(k) for k in FIELDS])

def numeric(x):
    return x if isinstance(x, (float, int)) and not isinstance(x, bool) and math.isfinite(x) else None

def make_sample(node, status=None, telemetry=None, detail=""):
    status, telemetry = status or {}, telemetry or {}
    bat = numeric(status.get("bat"))
    voltage = bat / 1000 if bat is not None and bat > 0 else None
    temp = None
    for item in telemetry.get("lpp", []):
        val = numeric(item.get("value"))
        if item.get("channel") != 1: continue
        if item.get("type") == "temperature": temp = val
        if item.get("type") == "voltage" and voltage is None and val is not None and val > 0: voltage = val
    return dict(fecha_utc=now(), nodo=node["name"], clave=node["key"],
                resultado="OK" if voltage is not None and temp is not None else "Parcial" if voltage is not None or temp is not None or status else "Sin datos",
                voltaje_V=voltage, temperatura_C=temp, uptime_s=status.get("uptime"),
                rx=status.get("nb_recv"), tx=status.get("nb_sent"), noise_dBm=status.get("noise_floor"),
                rssi_dBm=status.get("last_rssi"), snr_dB=status.get("last_snr"),
                rx_errors=status.get("recv_errors"), tx_queue=status.get("tx_queue_len"),
                status_json=json.dumps(status, ensure_ascii=False, default=str) if status else "",
                telemetry_json=json.dumps(telemetry, ensure_ascii=False, default=str) if telemetry else "",
                detalle=detail)

# Alert thresholds are intentionally unset for voltage/temperature until the
# operator chooses limits appropriate to the repeater's hardware.
DEFAULT_ALERTS={"min_voltage":None,"max_temperature":None,"no_contact_hours":12.0,"sound":False}
ALERT_KEYS=("min_voltage","max_temperature","no_contact_hours")

def utc_timestamp(value):
    try:
        parsed=dt.datetime.fromisoformat(value)
        if parsed.tzinfo is None:parsed=parsed.replace(tzinfo=dt.timezone.utc)
        return parsed.timestamp()
    except (ValueError,TypeError,OverflowError,OSError):
        return None

def elapsed_hours(value,now_ts):
    stamp=utc_timestamp(value)
    return max(0,(now_ts-stamp)/3600) if stamp is not None else None

def alert_settings(cfg,node=None):
    result={**DEFAULT_ALERTS,**(cfg.get("alerts") or {})}
    if node and isinstance(node.get("alerts"),dict):
        for k in ALERT_KEYS:
            if k in node["alerts"]:result[k]=node["alerts"][k]
    return result

def parse_alert_limit(text,positive=False):
    text=str(text).strip().replace(",",".")
    if not text:return None
    val=float(text)
    if not math.isfinite(val) or (positive and val<=0):
        raise ValueError("Límite inválido")
    return val

def history_filter(node):
    # Keep histories distinct if a different radio reuses a display name.
    # Earlier prefix-only keys are compatible with their later full key.
    name=node["name"]
    key=str(node.get("key") or "").lower()
    if key:
        return ("nodo=? AND (clave IS NULL OR clave='' OR substr(lower(clave),1,length(?))=? OR substr(?,1,length(clave))=lower(clave))",
                (name,key,key,key))
    return "nodo=?",(name,)

def read_snapshot(con,node):
    where,args=history_filter(node)
    def row(extra="",order="DESC"):
        return con.execute(f"SELECT * FROM samples WHERE {where} {extra} ORDER BY id {order} LIMIT 1",args).fetchone()
    return {"last":row(),"voltage":row("AND voltaje_V IS NOT NULL"),
            "temperature":row("AND temperatura_C IS NOT NULL"),
            "measurement":row("AND (voltaje_V IS NOT NULL OR temperatura_C IS NOT NULL)"),
            "contact":row("AND (resultado IN ('OK','Parcial') OR COALESCE(status_json,'')<>'' OR COALESCE(telemetry_json,'')<>'')"),
            "first":row(order="ASC")}

def received_response(row):
    return bool(row and (row["resultado"] in ("OK","Parcial") or row["status_json"] or row["telemetry_json"]))

def snapshot_alerts(snapshot,node,cfg,now_ts):
    if not node.get("enabled"):return []
    limits=alert_settings(cfg,node)
    alerts=[]
    v=snapshot["voltage"];t=snapshot["temperature"]
    lim=numeric(limits["min_voltage"])
    if v and lim is not None and v["voltaje_V"]<lim:
        alerts.append(("voltage","Batería baja",f"Última lectura {v['voltaje_V']:.3f} V ({local_time(v['fecha_utc'])}); límite {lim:g} V."))
    lim=numeric(limits["max_temperature"])
    if t and lim is not None and t["temperatura_C"]>lim:
        alerts.append(("temperature","Temperatura alta",f"Última temperatura reportada {t['temperatura_C']:.1f} °C ({local_time(t['fecha_utc'])}); límite {lim:g} °C."))
    lim=numeric(limits["no_contact_hours"])
    since=snapshot["contact"] or snapshot["first"]
    age=elapsed_hours(since["fecha_utc"],now_ts) if since else None
    if lim is not None and lim>0 and age is not None and age>=lim:
        label="Última respuesta" if snapshot["contact"] else "Primer intento, sin respuesta confirmada"
        alerts.append(("contact","Sin contacto reciente",f"{label}: {local_time(since['fecha_utc'])} ({age:.1f} h); límite {lim:g} h. Puede deberse al companion, la ruta o el repetidor."))
    return alerts

def availability(snapshot,node,alerts):
    if not node.get("enabled"):return "Pausado"
    if any(a[0]=="contact" for a in alerts):return "No reciente"
    if not snapshot["last"]:return "Pendiente"
    if received_response(snapshot["last"]):return "Con respuesta"
    if snapshot["contact"]:return "Sin respuesta"
    return "No confirmado"

def cached_hops(row):
    if not row:return "—"
    if row["saltos_final"] is not None:return str(row["saltos_final"])
    return "Flood" if str(row["ruta_final"] or "").startswith("Flood") else "—"

def chart_records(rows):
    result=[]
    for row in rows:
        stamp=utc_timestamp(row["fecha_utc"])
        if stamp is not None:
            result.append((stamp,numeric(row["voltaje_V"]),numeric(row["temperatura_C"])))
    return sorted(result,key=lambda r:r[0])

def chart_range(vals,step):
    lo=math.floor((min(vals)-step*.4)/step)*step
    hi=math.ceil((max(vals)+step*.4)/step)*step
    if hi<=lo:hi=lo+step
    return lo,hi

def labeled_time(row):
    return local_time(row["fecha_utc"]) if row else "—"

def resolve_contact(contacts, node):
    hits = []
    for key, contact in contacts.items():
        full = str(contact.get("public_key") or key).lower()
        if isinstance(contact.get("public_key"), bytes): full = contact["public_key"].hex()
        if node["key"]:
            match = full.startswith(node["key"].lower())
        else:
            match = norm(contact.get("adv_name", "")) == norm(node["name"])
        if match:
            hits.append((full, {**contact, "public_key": full}))
    if len(hits) != 1:
        raise RuntimeError("Contacto no detectado" if not hits else "Identificador ambiguo: ingrese clave pública completa")
    return hits[0]

async def authenticate(mc, et, contact, password, timeout=REQUEST_TIMEOUT):
    # Match the CLI: wait synchronously for the login confirmation.
    event = await mc.commands.send_login_sync(contact, password, timeout=timeout)
    if event is None:
        raise RuntimeError(f"Sin confirmación de login ({timeout} s)")
    if event.type != et.LOGIN_SUCCESS:
        raise RuntimeError("Login rechazado")

def unwrap_response(response):
    """Sync API returns a dict/list directly, not an Event."""
    return getattr(response, "payload", response)

def normalize_status(response, full):
    payload = unwrap_response(response)
    if payload is None: return None
    if not isinstance(payload, Mapping):
        raise TypeError("Estado: se esperaba un diccionario")
    payload = dict(payload)
    prefix = payload.get("pubkey_pre")
    if isinstance(prefix, bytes): prefix = prefix.hex()
    if prefix and not full.startswith(str(prefix).lower()):
        raise ValueError("Identificador de respuesta no coincide")
    if not any(k in payload for k in ("bat", "uptime", "nb_recv", "nb_sent", "noise_floor")):
        return None
    return payload

def normalize_telemetry(response, full, name):
    payload = unwrap_response(response)
    if payload is None: return None
    if isinstance(payload, Mapping):
        prefix=payload.get("pubkey_pre")
        if isinstance(prefix, bytes): prefix=prefix.hex()
        if prefix and not full.startswith(str(prefix).lower()):
            raise ValueError("Identificador de respuesta no coincide")
        payload=payload.get("lpp")
    if not isinstance(payload, list):
        raise TypeError("Telemetría: se esperaba una lista LPP")
    if not payload: return None
    if not all(isinstance(item, Mapping) for item in payload):
        raise TypeError("Telemetría: elemento LPP inválido")
    return {"name":name,"pubkey_pre":full[:16],"lpp":[dict(item) for item in payload]}

def request_error(label, exc):
    # No login secrets or raw packet data in diagnostics; these calls use only contacts.
    if isinstance(exc,(AttributeError,TypeError,ValueError)):
        return f"{label}: {type(exc).__name__}: {str(exc)[:180]}"
    return f"{label}: {type(exc).__name__}"

def route_snapshot(contact):
    """Stored outbound route, not a trace or proof of which repeaters forwarded."""
    if not contact: return ("No disponible", None)
    hops=contact.get("out_path_len")
    if not isinstance(hops,int): return ("No disponible",None)
    if hops < 0: return ("Flood / sin ruta",None)
    if hops == 0: return ("Directa",0)
    raw=contact.get("out_path","")
    if isinstance(raw,bytes):raw=raw.hex()
    raw=str(raw).lower()
    mode=contact.get("out_path_hash_mode")
    width=2*(mode+1) if isinstance(mode,int) and 0<=mode<=2 else None
    if width is None and len(raw) % hops == 0 and len(raw)//hops in (2,4,6):
        width=len(raw)//hops
    if width and re.fullmatch(r"[0-9a-f]+",raw) and len(raw)>=hops*width:
        raw=" → ".join(raw[i:i+width] for i in range(0,hops*width,width))
    elif not raw: raw="ruta sin detalle"
    return (f"{hops} salto(s): {raw}",hops)

async def read_contact(mc, et, node):
    res=await mc.commands.get_contacts()
    if res is None or res.type == et.ERROR:
        raise RuntimeError("No se pudo leer la lista de contactos")
    full, contact=resolve_contact(res.payload,node)
    node["key"]=full
    return full, contact

async def safe_refresh(mc, et, node, contact):
    try:
        _, refreshed=await read_contact(mc,et,node)
        return refreshed
    except Exception:
        return contact

async def forget_route(mc, et, node, contact):
    # This resets ONLY the selected contact's cached outbound route on the
    # local companion; it does not modify a remote repeater's configuration.
    result=await mc.commands.reset_path(contact["public_key"])
    if result is None or result.type != et.OK:
        raise RuntimeError("No se pudo borrar la ruta local")
    # CLI resets the cached fields after successful firmware reset.
    fallback={**contact,"out_path":"","out_path_len":-1,"out_path_hash_mode":-1}
    return await safe_refresh(mc,et,node,fallback)

async def single_attempt(mc,et,node,full,contact,password):
    status=telemetry=None
    notes=[]
    try:
        await authenticate(mc,et,contact,password)
        notes.append("Login OK")
    except Exception as exc:
        # Never retry a rejected password or an unknown API failure.
        is_timeout=isinstance(exc,TimeoutError) or (isinstance(exc,RuntimeError) and str(exc)==f"Sin confirmación de login ({REQUEST_TIMEOUT} s)")
        reason=f"Sin confirmación de login ({REQUEST_TIMEOUT} s)" if is_timeout else "Login rechazado" if isinstance(exc,RuntimeError) and str(exc)=="Login rechazado" else type(exc).__name__
        return status,telemetry,notes+[reason],contact,is_timeout
    contact=await safe_refresh(mc,et,node,contact)
    status_no_answer=telemetry_no_answer=False
    try:
        response=await mc.commands.req_status_sync(contact,timeout=REQUEST_TIMEOUT)
        status=normalize_status(response,full)
        if status is None:
            status_no_answer=response is None
            notes.append("Sin respuesta de estado")
    except TimeoutError:
        status_no_answer=True;notes.append("Tiempo de espera de estado")
    except Exception as exc:
        notes.append(request_error("estado",exc))
    await asyncio.sleep(1)
    try:
        response=await mc.commands.req_telemetry_sync(contact,timeout=REQUEST_TIMEOUT)
        telemetry=normalize_telemetry(response,full,node["name"])
        if telemetry is None:
            telemetry_no_answer=response is None
            notes.append("Sin respuesta de telemetría")
    except TimeoutError:
        telemetry_no_answer=True;notes.append("Tiempo de espera de telemetría")
    except Exception as exc:
        notes.append(request_error("telemetría",exc))
    return status,telemetry,notes,contact,status_no_answer and telemetry_no_answer

async def poll(mc, et, node, password, force_route=False):
    status=telemetry=None
    notes=[]
    contact=None
    initial=("No disponible",None)
    recovery="No"
    attempts=0
    try:
        full,contact=await read_contact(mc,et,node)
        initial=route_snapshot(contact)
        if force_route:
            recovery="Manual: ruta local reiniciada"
            try:
                contact=await forget_route(mc,et,node,contact)
            except Exception:
                recovery="Manual: no se pudo reiniciar"
                raise RuntimeError("No se pudo borrar la ruta local")
        attempts+=1
        status,telemetry,attempt_notes,contact,timeout=await single_attempt(mc,et,node,full,contact,password)
        notes.extend(attempt_notes)
        # Retry once only if a stored path may have failed; if first attempt
        # was already flood and no route was learned, do not flood again.
        route_known=initial[1] is not None or route_snapshot(contact)[1] is not None
        if not force_route and timeout and route_known and status is None and telemetry is None:
            try:
                contact=await forget_route(mc,et,node,contact)
                recovery="Automática: ruta local reiniciada"
            except Exception:
                recovery="Automática: no se pudo reiniciar"
                notes.append("No se pudo borrar la ruta local")
            else:
                await asyncio.sleep(2)
                attempts+=1
                status,telemetry,attempt_notes,contact,_=await single_attempt(mc,et,node,full,contact,password)
                notes.append("Segundo intento por recuperación de ruta")
                notes.extend(attempt_notes)
        # Refresh the cached route after a completed attempt. That is not a trace.
        if status is not None or telemetry is not None:
            contact=await safe_refresh(mc,et,node,contact)
    except Exception as exc:
        known=("Contacto no detectado","Identificador ambiguo: ingrese clave pública completa",
               "No se pudo leer la lista de contactos","No se pudo borrar la ruta local")
        notes.append(str(exc) if isinstance(exc,RuntimeError) and str(exc) in known else type(exc).__name__)
    final=route_snapshot(contact)
    sample=make_sample(node,status,telemetry,"; ".join(notes))
    sample.update(ruta_inicial=initial[0],saltos_inicial=initial[1],ruta_final=final[0],saltos_final=final[1],recuperacion_ruta=recovery,intentos=attempts)
    return sample

def usb_devices():
    from serial.tools.list_ports import comports
    return [(p.device, p.description or "USB serial") for p in comports()]

async def ble_devices():
    from bleak import BleakScanner
    found = await BleakScanner.discover(timeout=6.0, return_adv=True)
    devices = []
    for address, (device, adv) in found.items():
        name = adv.local_name or device.name or "Sin nombre"
        uuids = [u.lower() for u in (adv.service_uuids or [])]
        likely = name.lower().startswith("meshcore") or "6e400001-b5a3-f393-e0a9-e50e24dcca9e" in uuids
        # Keep all named devices selectable, since regional/older builds can use custom names.
        if likely or name != "Sin nombre":
            devices.append((address, name, likely))
    return [(a, n + (" [MeshCore probable]" if l else "")) for a,n,l in sorted(devices, key=lambda x: (not x[2],x[1].lower()))]

async def connect_gateway(meshcore, cfg, pin=""):
    if cfg.get("transport", "USB") == "Bluetooth":
        address = cfg.get("ble_address", "").strip()
        if not address: raise ValueError("Seleccione un dispositivo Bluetooth")
        return await meshcore.create_ble(address, **({"pin": pin} if pin else {}))
    return await meshcore.create_serial(port=cfg["port"])

def endpoint_for(cfg):
    return cfg.get("ble_address", "") if cfg.get("transport") == "Bluetooth" else cfg.get("port", "")

def repeater_candidates(contacts):
    """Only validated repeater contacts already known by the companion."""
    found={}
    for key,c in contacts.items():
        if not isinstance(c,Mapping) or c.get("type") != 2: continue
        key=c.get("public_key") or key
        if isinstance(key,bytes): key=key.hex()
        key=str(key).lower()
        if not re.fullmatch(r"[0-9a-f]{64}",key): continue
        name=str(c.get("adv_name") or "").strip() or f"RPT {key[:12]}"
        found[key]={"name":name,"key":key,"enabled":True}
    return sorted(found.values(),key=lambda n:(n["name"].casefold(),n["key"]))

def unmonitored_repeaters(contacts,nodes):
    return [n for n in contacts if not any(
        (old.get("key") and n["key"].startswith(old["key"].lower())) or
        (not old.get("key") and norm(old["name"])==norm(n["name"]))
        for old in nodes)]

def update_schedule(nodes,due,new_nodes,now):
    """Apply an update from the UI between requests; retain existing due times."""
    old={n["name"]:n for n in nodes}
    new=[]
    for n in new_nodes:
        if not n.get("enabled"):continue
        n=dict(n)
        previous=old.get(n["name"])
        if previous and previous.get("key") and (not n.get("key") or previous["key"].startswith(n["key"])):
            n["key"]=previous["key"]
        new.append(n)
    return new,{n["name"]:due.get(n["name"], now) for n in new}

def add_discovered_nodes(cfg, chosen):
    """Add selected repeaters only; aliases prevent collisions in the table."""
    nodes=[dict(n) for n in cfg["nodes"]]
    count=0
    for candidate in unmonitored_repeaters(chosen,nodes):
        if any(n.get("key") and candidate["key"].startswith(n["key"].lower()) for n in nodes):continue
        n=dict(candidate)
        base=n["name"]
        idx=1
        while any(old["name"]==n["name"] for old in nodes):
            n["name"]=f"{base} [{n['key'][:12]}"+(f"-{idx}" if idx>1 else "")+"]"
            idx+=1
        nodes.append(n)
        count+=1
    return {**cfg,"nodes":nodes},count

class Collector:
    def __init__(self, cfg, password, inbox, outbox, stop, pin="", updates=None, scan_requested=None):
        self.cfg, self.password, self.inbox, self.outbox, self.stop = cfg, password, inbox, outbox, stop
        self.pin = pin
        self.updates = updates if updates is not None else queue.Queue()
        self.scan_requested = scan_requested if scan_requested is not None else threading.Event()

    async def run(self):
        try:
            from meshcore import MeshCore, EventType
        except ImportError:
            self.outbox.put(("message", "Falta MeshCore: reconstruya la imagen Docker"))
            return
        nodes = [dict(n) for n in self.cfg["nodes"] if n.get("enabled")]
        interval = float(self.cfg["interval_hours"]) * 3600
        start = time.monotonic()
        due = {n["name"]: start + i * interval / len(nodes) for i, n in enumerate(nodes)} if nodes else {}
        mc = None
        gateway = {}
        next_discovery = 0
        try:
            while not self.stop.is_set():
                try:
                    latest=None
                    while True:
                        try:latest=self.updates.get_nowait()
                        except queue.Empty:break
                    if latest is not None:
                        nodes,due=update_schedule(nodes,due,latest,time.monotonic())
                    if mc is not None:
                        connected = getattr(mc, "is_connected", True)
                        if callable(connected): connected = connected()
                        if not connected:
                            self.outbox.put(("connection_state","connecting"))
                            try: await mc.disconnect()
                            except Exception: pass
                            mc = None
                    if mc is None:
                        self.outbox.put(("connection_state","connecting"))
                        transport = self.cfg.get("transport","USB")
                        endpoint = endpoint_for(self.cfg)
                        self.outbox.put(("message", f"Conectando por {transport} a {endpoint}…"))
                        mc = await connect_gateway(MeshCore, self.cfg, self.pin)
                        if mc is None: raise RuntimeError("Companion no disponible")
                        info = await mc.commands.send_appstart()
                        if info.type == EventType.ERROR: raise RuntimeError("No se pudo leer companion")
                        p = info.payload
                        if int(p.get("adv_type", 1)) != 1:
                            self.outbox.put(("message", "El dispositivo seleccionado no es un Companion MeshCore."))
                            return
                        gateway = {"gateway": p.get("name", ""), "gateway_key": p.get("public_key", ""), "transporte": transport, "endpoint": endpoint}
                        self.outbox.put(("gateway", f"{gateway['gateway'] or endpoint} · {transport}"))
                        next_discovery=0
                        allowed, radio_description = radio_check(self.cfg.get("radio_profile"),p)
                        self.outbox.put(("radio",radio_description))
                        if not allowed:
                            self.outbox.put(("message",radio_description))
                            return
                        self.outbox.put(("connection_state","connected"))
                        self.outbox.put(("message", f"Conexión {transport} activa · consultas escalonadas"))
                    # Read the local contact list, not the RF network. Fresh
                    # adverts that have been accepted by the companion appear here.
                    if time.monotonic()>=next_discovery or self.scan_requested.is_set():
                        self.scan_requested.clear()
                        try:
                            event=await mc.commands.get_contacts()
                            if event is None or event.type==EventType.ERROR or not isinstance(event.payload,Mapping):
                                self.outbox.put(("discovery_error","No se pudo leer la lista de contactos."))
                            else:
                                self.outbox.put(("repeaters",repeater_candidates(event.payload)))
                        except Exception:
                            self.outbox.put(("discovery_error","No se pudo leer la lista de contactos."))
                        next_discovery=time.monotonic()+60
                    # Recheck edits received during contact enumeration.
                    latest=None
                    while True:
                        try:latest=self.updates.get_nowait()
                        except queue.Empty:break
                    if latest is not None:
                        nodes,due=update_schedule(nodes,due,latest,time.monotonic())
                    if self.stop.is_set():break
                    node = None
                    force_route=False
                    try:
                        wanted,force_route = self.inbox.get_nowait()
                        node = next((n for n in nodes if n["name"] == wanted), None)
                    except queue.Empty:
                        pass
                    if node is None and nodes:
                        force_route=False
                        candidate = min(nodes, key=lambda n: due[n["name"]])
                        if due[candidate["name"]] <= time.monotonic(): node = candidate
                    if node is None:
                        await asyncio.sleep(.5)
                        continue
                    self.outbox.put(("message", f"Consultando: {node['name']}…"))
                    sample = await poll(mc, EventType, node, self.password,force_route=force_route)
                    sample.update(gateway)
                    store_sample(sample)
                    due[node["name"]] = time.monotonic() + interval
                    self.outbox.put(("sample", sample))
                    self.outbox.put(("message", f"{node['name']}: {sample['resultado']} · próxima consulta en {self.cfg['interval_hours']} h"))
                except Exception as exc:
                    self.outbox.put(("connection_state","retrying"))
                    if type(exc).__name__ in ("BlePairingError", "BleAuthenticationError"):
                        self.outbox.put(("message", "No se pudo autenticar el Bluetooth. Revise el PIN/emparejamiento y vuelva a iniciar."))
                        return
                    self.outbox.put(("message", f"Conexión/registro: {type(exc).__name__}. Reintento en 30 s; cierre otras apps MeshCore."))
                    if mc:
                        try: await mc.disconnect()
                        except Exception: pass
                    mc = None
                    for _ in range(30):
                        if self.stop.is_set(): break
                        await asyncio.sleep(1)
        finally:
            self.password = ""
            self.pin = ""
            if mc:
                try: await mc.disconnect()
                except Exception: pass

    def start(self):
        try: asyncio.run(self.run())
        finally: self.outbox.put(("stopped", None))

class App(tk.Tk if tk is not None else object):
    def __init__(self):
        super().__init__()
        self.title(f"OAN Energy Monitor {VERSION} — Community Edition")
        self.geometry("1350x850")
        self.minsize(1000, 690)
        self.cfg = config_load()
        with db_open(): pass
        self.worker = None
        self.scanning = False
        self.inbox, self.outbox = queue.Queue(), queue.Queue()
        self.stop = threading.Event()
        self.updates=queue.Queue()
        self.scan_requested=threading.Event()
        self.discovered=[]
        self.discovery_status="Inicia el monitor para detectar repetidores por advert."
        self.discovery_window=None
        self.alert_window=None
        self.alerts_config_window=None
        self.current_alerts=[]
        self.alert_ids=set()
        self.snapshots={}
        self.logo_image=None
        self.next_status_refresh=time.monotonic()+30
        self.web_state="stopped"
        self.next_heartbeat=0
        write_web_state(self.web_state)
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.closing = False
        self.configure(bg="#eef3f4")
        style = ttk.Style(self)
        style.configure("Treeview", rowheight=28)
        style.configure("Treeview.Heading", font=("Segoe UI",9,"bold"))
        top = tk.Frame(self, bg="#143b47", padx=16, pady=10)
        top.pack(fill="x")
        self.logo_label=tk.Label(top,bg="#143b47",borderwidth=0)
        brand=tk.Frame(top,bg="#143b47");self.brand=brand;brand.pack(side="left",fill="x",expand=True)
        tk.Label(brand, text="OAN ENERGY MONITOR", font=("Segoe UI", 21, "bold"), fg="white", bg="#143b47").pack(anchor="w")
        tk.Label(brand, text="Community Edition  /  Telemetría de repetidores MeshCore", fg="#b7d9da", bg="#143b47", font=("Segoe UI", 10)).pack(anchor="w")
        ttk.Button(top,text="Logo OAN…",command=self.select_logo).pack(side="right",padx=4)
        self.setup_btn=ttk.Button(top,text="Asistente / radio…",command=self.setup_radio)
        self.setup_btn.pack(side="right",padx=4)
        self.load_logo()
        settings = ttk.Frame(self, padding=12)
        settings.pack(fill="x")
        self.transport = tk.StringVar(value=self.cfg.get("transport","USB"))
        self.endpoint = tk.StringVar(value=endpoint_for(self.cfg))
        self.interval = tk.StringVar(value=str(self.cfg.get("interval_hours",4)))
        self.password = tk.StringVar()
        self.pin = tk.StringVar()
        ttk.Label(settings,text="Conexión del companion").grid(row=0,column=0,sticky="w")
        self.transport_box = ttk.Combobox(settings,textvariable=self.transport,values=["USB","Bluetooth"],state="readonly",width=12)
        self.transport_box.grid(row=1,column=0,padx=(0,12),sticky="w")
        self.transport_box.bind("<<ComboboxSelected>>",self.transport_changed)
        self.endpoint_label=ttk.Label(settings,text="Dispositivo / puerto")
        self.endpoint_label.grid(row=0,column=1,sticky="w")
        self.endpoint_box=ttk.Combobox(settings,textvariable=self.endpoint,width=38)
        self.endpoint_box.grid(row=1,column=1,padx=(0,6),sticky="ew")
        self.scan_btn=ttk.Button(settings,text="Buscar dispositivos",command=self.scan)
        self.scan_btn.grid(row=1,column=2,padx=(0,12))
        ttk.Label(settings,text="PIN BLE (opcional)").grid(row=0,column=3,sticky="w")
        self.pin_box=ttk.Entry(settings,textvariable=self.pin,show="*",width=15)
        self.pin_box.grid(row=1,column=3,padx=(0,12),sticky="w")
        ttk.Label(settings,text="Intervalo (horas)").grid(row=2,column=0,sticky="w",pady=(8,0))
        self.interval_box=ttk.Entry(settings,textvariable=self.interval,width=12)
        self.interval_box.grid(row=3,column=0,padx=(0,12),sticky="w")
        ttk.Label(settings,text="Contraseña RPT (solo en memoria)").grid(row=2,column=1,sticky="w",pady=(8,0))
        self.password_box=ttk.Entry(settings,textvariable=self.password,show="*",width=32)
        self.password_box.grid(row=3,column=1,padx=(0,12),sticky="w")
        self.start_btn = ttk.Button(settings,text="Iniciar monitor",command=self.start)
        self.start_btn.grid(row=3,column=2,padx=4)
        self.stop_btn = ttk.Button(settings,text="Detener",command=self.request_stop,state="disabled")
        self.stop_btn.grid(row=3,column=3,padx=4)
        settings.columnconfigure(1,weight=1)
        if self.transport.get()=="USB": self.pin_box.config(state="disabled")
        self.gateway_text=tk.StringVar(value="Companion: no conectado")
        ttk.Label(self,textvariable=self.gateway_text,padding=(14,2),font=("Segoe UI",10,"bold")).pack(fill="x")
        self.radio_text=tk.StringVar(value=self.radio_summary())
        ttk.Label(self,textvariable=self.radio_text,padding=(14,2),foreground="#34535a").pack(fill="x")
        self.message = tk.StringVar(value="Monitor detenido · seleccione el companion, introduzca la contraseña e inicie")
        ttk.Label(self,textvariable=self.message,padding=(14,4)).pack(fill="x")
        frame=ttk.Frame(self,padding=(12,4));frame.pack(fill="x")
        self.tree=ttk.Treeview(frame,columns=("node","v","t","measurement","attempt","hops","availability","state","alerts"),show="headings",height=6,selectmode="browse")
        for c,title,w in [("node","Repetidor",235),("v","Batería (V)",92),("t","Temp. (°C)",92),("measurement","Última medición",116),("attempt","Último intento",116),("hops","Saltos*",68),("availability","Disponibilidad",125),("state","Resultado",85),("alerts","Alertas",78)]:
            self.tree.heading(c,text=title);self.tree.column(c,width=w,minwidth=w if c!="node" else 180,anchor="w",stretch=c=="node")
        vs=ttk.Scrollbar(frame,orient="vertical",command=self.tree.yview)
        hs=ttk.Scrollbar(frame,orient="horizontal",command=self.tree.xview)
        self.tree.configure(yscrollcommand=vs.set,xscrollcommand=hs.set)
        frame.columnconfigure(0,weight=1)
        self.tree.grid(row=0,column=0,sticky="nsew");vs.grid(row=0,column=1,sticky="ns");hs.grid(row=1,column=0,sticky="ew")
        self.tree.tag_configure("alert",background="#fff0d9",foreground="#713c08")
        self.tree.tag_configure("noresponse",foreground="#8b4b29")
        self.tree.tag_configure("paused",foreground="#7c8589")
        self.tree.bind("<<TreeviewSelect>>",lambda _: self.refresh_chart())
        controls=ttk.Frame(self,padding=(12,5));controls.pack(fill="x")
        management=ttk.Frame(controls);management.pack(fill="x")
        actions=ttk.Frame(controls);actions.pack(fill="x",pady=(5,0))
        self.edit_btn=ttk.Button(management,text="Editar / añadir repetidor",command=self.edit)
        self.edit_btn.pack(side="left")
        self.toggle_btn=ttk.Button(management,text="Activar / pausar",command=self.toggle)
        self.toggle_btn.pack(side="left",padx=6)
        self.delete_btn=ttk.Button(management,text="Eliminar RPT",command=self.delete_selected)
        self.delete_btn.pack(side="left",padx=6)
        self.discover_btn=ttk.Button(management,text="RPT detectados (0)",command=self.open_discovery)
        self.discover_btn.pack(side="left",padx=6)
        self.alert_button=ttk.Button(management,text="Alertas (0)",command=self.open_alerts)
        self.alert_button.pack(side="left",padx=6)
        ttk.Button(management,text="Configurar alertas",command=self.configure_alerts).pack(side="left",padx=6)
        self.poll_btn=ttk.Button(actions,text="Consultar seleccionado ahora",command=self.manual,state="disabled")
        self.poll_btn.pack(side="left")
        self.route_btn=ttk.Button(actions,text="Redescubrir ruta y consultar",command=lambda:self.manual(force_route=True),state="disabled")
        self.route_btn.pack(side="left",padx=6)
        ttk.Button(actions,text="Exportar CSV",command=self.export).pack(side="right")
        graph=ttk.Frame(self,padding=(12,8));graph.pack(fill="both",expand=True)
        self.graph_title=tk.StringVar(value="Historial de voltaje y temperatura")
        ttk.Label(graph,textvariable=self.graph_title,font=("Segoe UI",12,"bold")).pack(anchor="w")
        row=ttk.Frame(graph);row.pack(fill="x")
        self.days=tk.StringVar(value="7")
        ttk.Label(row,text="Días:").pack(side="left")
        combo=ttk.Combobox(row,textvariable=self.days,values=["1","7","30","90","365"],state="readonly",width=5)
        combo.pack(side="left",padx=6);combo.bind("<<ComboboxSelected>>",lambda _:self.refresh_chart())
        self.summary=tk.StringVar(value="")
        self.detail_text=tk.StringVar(value="")
        self.route_text=tk.StringVar(value="")
        ttk.Label(row,textvariable=self.summary,foreground="#34535a").pack(side="left",padx=12)
        self.freshness_text=tk.StringVar(value="")
        ttk.Label(graph,textvariable=self.freshness_text,foreground="#34535a",wraplength=1150).pack(anchor="w",pady=(4,0))
        ttk.Label(graph,textvariable=self.route_text,wraplength=1000,foreground="#34535a").pack(anchor="w",pady=(4,0))
        ttk.Label(graph,textvariable=self.detail_text,wraplength=1000,foreground="#34535a").pack(anchor="w",pady=(2,0))
        self.canvas=tk.Canvas(graph,bg="white",highlightthickness=1,highlightbackground="#cedadd")
        self.canvas.pack(fill="both",expand=True,pady=6)
        self.canvas.bind("<Configure>",lambda _:self.refresh_chart())
        self.refresh()
        self.after(500,self.drain)
        if not self.cfg.get("radio_profile"):
            self.after_idle(self.setup_radio)

    def radio_summary(self):
        profile=self.cfg.get("radio_profile")
        if not profile:return "Radio: configure el perfil en el asistente."
        if profile.get("mode")=="current":return "Radio: usar la configuración existente del companion."
        return "Radio esperada: "+" / ".join(str(profile.get(k,"?")) for k in RADIO_FIELDS)+" (MHz / kHz / SF / CR)"

    def setup_radio(self):
        if self.worker or self.scanning:return
        win=tk.Toplevel(self)
        win.title("OAN · Configuración inicial")
        win.transient(self);win.grab_set()
        panel=ttk.Frame(win,padding=18);panel.pack(fill="both",expand=True)
        ttk.Label(panel,text="Configure su estación MeshCore",font=("Segoe UI",14,"bold")).pack(anchor="w")
        ttk.Label(panel,text="1. Configure el companion en MeshCore para su red y región autorizada antes de iniciar. El monitor solo lee los parámetros; no cambia la radio.",wraplength=540).pack(anchor="w",pady=(10,8))
        profile=self.cfg.get("radio_profile") or {"mode":"current"}
        mode=tk.StringVar(value=profile.get("mode","current"))
        ttk.Radiobutton(panel,text="Usar la radio tal como está configurada (todas las regiones)",variable=mode,value="current").pack(anchor="w")
        ttk.Radiobutton(panel,text="Verificar parámetros esperados antes de consultar",variable=mode,value="verify").pack(anchor="w",pady=(4,0))
        grid=ttk.Frame(panel);grid.pack(fill="x",pady=8)
        values=[]
        for i,(key,label) in enumerate(zip(RADIO_FIELDS,("MHz","BW (kHz)","SF","CR"))):
            var=tk.StringVar(value=str(profile.get(key,"")))
            values.append(var)
            ttk.Label(grid,text=label).grid(row=0,column=i,padx=3,sticky="w")
            ttk.Entry(grid,textvariable=var,width=12).grid(row=1,column=i,padx=3,sticky="ew")
        def chile():
            mode.set("verify")
            for key,var in zip(RADIO_FIELDS,values):var.set(str(CHILE_PROFILE[key]))
        ttk.Button(panel,text="Cargar preset MeshCore Chile",command=chile).pack(anchor="w")
        ttk.Label(panel,text="2. En la ventana principal, busque el companion USB o Bluetooth, indique el intervalo y la contraseña autorizada de los repetidores. Inicie el monitor.",wraplength=540).pack(anchor="w",pady=(12,6))
        ttk.Label(panel,text="3. Abra RPT detectados y elija únicamente sus repetidores autorizados, o añádalos por nombre/clave pública. No se consultan automáticamente todos los contactos.",wraplength=540).pack(anchor="w",pady=(0,8))
        def save():
            try:
                selected=radio_profile(mode.get(),[v.get() for v in values])
                cfg={**self.cfg,"radio_profile":selected}
                config_save(cfg)
            except (ValueError,OSError) as exc:
                messagebox.showerror("Configuración",str(exc),parent=win);return
            self.cfg=cfg;self.radio_text.set(self.radio_summary());win.destroy()
            self.message.set("Perfil guardado · seleccione su companion y comience.")
        buttons=ttk.Frame(panel);buttons.pack(fill="x",pady=(6,0))
        ttk.Button(buttons,text="Cancelar",command=win.destroy).pack(side="right")
        ttk.Button(buttons,text="Guardar perfil",command=save).pack(side="right",padx=8)

    def load_logo(self):
        # Prefer the user's persistent logo; the bundled original is a fallback.
        for path in (DATA/"logo_oan.png",ROOT/"logo_oan.png"):
            if path.is_file():
                try:
                    image=tk.PhotoImage(file=str(path))
                    scale=max(1,math.ceil(max(image.width()/126,image.height()/88)))
                    self.logo_image=image.subsample(scale,scale) if scale>1 else image
                    self.logo_label.config(image=self.logo_image)
                    self.logo_label.pack(side="left",before=self.brand,padx=(0,14))
                    # Reuse the actual OAN emblem for the Tk window icon.
                    try:self.iconphoto(True,self.logo_image)
                    except tk.TclError:pass
                    return True
                except (tk.TclError,OSError):
                    continue
        self.logo_label.pack_forget()
        return False

    def select_logo(self):
        path=filedialog.askopenfilename(title="Seleccionar logo original OAN (PNG)",filetypes=[("Imagen PNG","*.png")],parent=self)
        if not path:return
        try:
            # Validate via Tk before replacing the persistent copy.
            image=tk.PhotoImage(file=path)
            if image.width()<1 or image.height()<1:raise ValueError
            data=Path(path).read_bytes()
            DATA.mkdir(exist_ok=True)
            tmp=DATA/"logo_oan.tmp"
            tmp.write_bytes(data);tmp.replace(DATA/"logo_oan.png")
            self.load_logo()
        except (OSError,tk.TclError,ValueError):
            messagebox.showerror("Logo OAN","No se pudo abrir o guardar la imagen PNG.",parent=self)

    def open_alerts(self):
        if self.alert_window is not None and self.alert_window.winfo_exists():
            self.alert_window.lift();return
        win=tk.Toplevel(self);self.alert_window=win
        win.title("Alertas de supervisión OAN")
        win.geometry("940x420");win.minsize(570,300);win.transient(self)
        frame=ttk.Frame(win,padding=12);frame.pack(fill="both",expand=True)
        self.al_warning=tk.StringVar()
        ttk.Label(frame,textvariable=self.al_warning,wraplength=850).pack(anchor="w",pady=(0,8))
        table=ttk.Frame(frame);table.pack(fill="both",expand=True)
        self.alert_tree=ttk.Treeview(table,columns=("node","type","detail"),show="headings",selectmode="browse",height=8)
        for key,title,width in [("node","Repetidor",230),("type","Alerta",155),("detail","Último dato y límite configurado",510)]:
            self.alert_tree.heading(key,text=title)
            self.alert_tree.column(key,width=width,stretch=key=="detail",minwidth=width)
        sy=ttk.Scrollbar(table,orient="vertical",command=self.alert_tree.yview)
        sx=ttk.Scrollbar(table,orient="horizontal",command=self.alert_tree.xview)
        self.alert_tree.configure(yscrollcommand=sy.set,xscrollcommand=sx.set)
        table.columnconfigure(0,weight=1);table.rowconfigure(0,weight=1)
        self.alert_tree.grid(row=0,column=0,sticky="nsew");sy.grid(row=0,column=1,sticky="ns");sx.grid(row=1,column=0,sticky="ew")
        buttons=ttk.Frame(frame);buttons.pack(fill="x",pady=(8,0))
        ttk.Button(buttons,text="Configurar alertas",command=self.configure_alerts).pack(side="left")
        ttk.Button(buttons,text="Cerrar",command=self.close_alerts).pack(side="right")
        win.protocol("WM_DELETE_WINDOW",self.close_alerts)
        self.refresh_alert_window()

    def close_alerts(self):
        if self.alert_window is not None:self.alert_window.destroy()
        self.alert_window=None

    def refresh_alert_window(self):
        if self.alert_window is None or not self.alert_window.winfo_exists():return
        self.alert_tree.delete(*self.alert_tree.get_children())
        for name,code,label,detail in self.current_alerts:
            self.alert_tree.insert("","end",values=(name,label,detail))
        self.al_warning.set(f"{len(self.current_alerts)} alertas activas. Los avisos corresponden a las últimas mediciones y no certifican un fallo del repetidor." if self.current_alerts else "No hay alertas según los límites configurados. Esto no certifica que todos los repetidores estén disponibles.")

    def configure_alerts(self):
        if self.alerts_config_window is not None and self.alerts_config_window.winfo_exists():
            self.alerts_config_window.lift();return
        win=tk.Toplevel(self);self.alerts_config_window=win
        win.title("Configurar límites de alerta")
        win.geometry("540x390");win.minsize(460,340);win.transient(self)
        panel=ttk.Frame(win,padding=15);panel.pack(fill="both",expand=True)
        ttk.Label(panel,text="Límites de supervisión",font=("Segoe UI",12,"bold")).pack(anchor="w")
        ttk.Label(panel,text="Deja un campo vacío para desactivar ese aviso. Ajusta los límites a cada hardware; la temperatura es la reportada por el nodo.",wraplength=470).pack(anchor="w",pady=(5,12))
        scope=tk.StringVar(value="Predeterminados (todos)")
        node_names=[n["name"] for n in self.cfg["nodes"]]
        selector=ttk.Combobox(panel,textvariable=scope,values=["Predeterminados (todos)"]+node_names,state="readonly")
        selector.pack(fill="x",pady=(0,6))
        inherit=tk.BooleanVar(value=False)
        inherit_btn=ttk.Checkbutton(panel,text="Heredar los límites predeterminados",variable=inherit)
        inherit_btn.pack(anchor="w")
        fields=ttk.Frame(panel);fields.pack(fill="x",pady=8)
        vals={k:tk.StringVar() for k in ALERT_KEYS}
        entries={}
        for i,(k,title) in enumerate([("min_voltage","Batería menor que (V)"),("max_temperature","Temperatura mayor que (°C)"),("no_contact_hours","Sin respuesta confirmada (h)")]):
            ttk.Label(fields,text=title).grid(row=i,column=0,sticky="w",pady=4,padx=(0,12))
            entries[k]=ttk.Entry(fields,textvariable=vals[k],width=16)
            entries[k].grid(row=i,column=1,sticky="ew",pady=4)
        fields.columnconfigure(1,weight=1)
        sound=tk.BooleanVar(value=bool(alert_settings(self.cfg).get("sound")))
        sound_btn=ttk.Checkbutton(panel,text="Aviso sonoro cuando aparece una nueva alerta (global)",variable=sound)
        sound_btn.pack(anchor="w",pady=4)
        def selected_node():
            return next((n for n in self.cfg["nodes"] if n["name"]==scope.get()),None)
        def toggle_entries():
            state="disabled" if selected_node() and inherit.get() else "normal"
            for item in entries.values():item.config(state=state)
        def reload_fields(*_):
            node=selected_node()
            inherit.set(bool(node and not isinstance(node.get("alerts"),dict)))
            inherit_btn.config(state="normal" if node else "disabled")
            conf=alert_settings(self.cfg,node)
            for k,var in vals.items():var.set("" if conf[k] is None else str(conf[k]))
            toggle_entries()
        inherit_btn.config(command=toggle_entries)
        selector.bind("<<ComboboxSelected>>",reload_fields)
        def close_config():
            self.alerts_config_window=None;win.destroy()
        def save():
            node=selected_node()
            if scope.get()!="Predeterminados (todos)" and node is None:
                messagebox.showwarning("Límites","El repetidor ya no está en la lista.",parent=win);return
            try:
                parsed={} if node and inherit.get() else {k:parse_alert_limit(var.get(),k!="max_temperature") for k,var in vals.items()}
            except (ValueError,TypeError):
                messagebox.showwarning("Límites","Introduce números válidos: voltaje y horas deben ser positivos.",parent=win);return
            cfg=json.loads(json.dumps(self.cfg))
            cfg["alerts"]={**DEFAULT_ALERTS,**(cfg.get("alerts") or {}),"sound":sound.get()}
            if node:
                target=next(n for n in cfg["nodes"] if n["name"]==node["name"])
                if inherit.get():target.pop("alerts",None)
                else:target["alerts"]=parsed
            else:cfg["alerts"].update(parsed)
            try:config_save(cfg)
            except OSError:
                messagebox.showerror("Límites","No se pudo guardar la configuración.",parent=win);return
            self.cfg=cfg
            close_config()
            self.refresh()
        buttons=ttk.Frame(panel);buttons.pack(fill="x",pady=(10,0))
        ttk.Button(buttons,text="Cancelar",command=close_config).pack(side="right")
        ttk.Button(buttons,text="Guardar",command=save).pack(side="right",padx=8)
        win.protocol("WM_DELETE_WINDOW",close_config)
        reload_fields()

    def transport_changed(self, event=None):
        mode = self.transport.get()
        self.endpoint_box.configure(values=())
        self.endpoint.set(self.cfg.get("ble_address","") if mode=="Bluetooth" else self.cfg.get("port",""))
        self.pin.set("")
        self.pin_box.configure(state="normal" if mode=="Bluetooth" else "disabled")
        self.message.set(f"{mode}: busque o introduzca el dispositivo manualmente.")

    def scan(self):
        if self.worker or self.scanning: return
        self.scanning=True
        self.scan_btn.config(state="disabled")
        self.start_btn.config(state="disabled")
        self.transport_box.config(state="disabled")
        self.endpoint_box.config(state="disabled")
        mode=self.transport.get()
        self.message.set(f"Buscando dispositivos {mode}…")
        def task():
            try:
                result=usb_devices() if mode=="USB" else asyncio.run(ble_devices())
                self.outbox.put(("devices",(mode,result,None)))
            except Exception as exc:
                self.outbox.put(("devices",(mode,[],type(exc).__name__)))
        threading.Thread(target=task,daemon=True).start()

    def connection_controls(self, busy):
        state="disabled" if busy else "normal"
        for widget in (self.endpoint_box,self.scan_btn,self.interval_box,self.password_box):widget.config(state=state)
        self.transport_box.config(state="disabled" if busy else "readonly")
        self.pin_box.config(state="normal" if not busy and self.transport.get()=="Bluetooth" else "disabled")

    def selected(self):
        sel=self.tree.selection()
        return sel[0] if sel else None

    def refresh(self):
        sel=self.selected()
        y=self.tree.yview()
        for item in self.tree.get_children(): self.tree.delete(item)
        self.snapshots={}
        self.current_alerts=[]
        instant=time.time()
        with db_open() as con:
            for n in self.cfg["nodes"]:
                snap=read_snapshot(con,n)
                self.snapshots[n["name"]]=snap
                last=snap["last"];vr=snap["voltage"];tr=snap["temperature"]
                v=f"{vr['voltaje_V']:.3f}" if vr else "—"
                t=f"{tr['temperatura_C']:.1f}" if tr else "—"
                # Asterisk means this value is retained from an earlier attempt.
                if vr is not None and last is not None and vr["id"]!=last["id"]:v+=" *"
                if tr is not None and last is not None and tr["id"]!=last["id"]:t+=" *"
                active=snapshot_alerts(snap,n,self.cfg,instant)
                self.current_alerts.extend((n["name"],*a) for a in active)
                available=availability(snap,n,active)
                result=last["resultado"] if last else "—"
                tags=("paused",) if not n.get("enabled") else ("alert",) if active else ("noresponse",) if available in ("Sin respuesta","No confirmado") else ()
                self.tree.insert("", "end", iid=n["name"], tags=tags, values=(
                    n["name"],v,t,labeled_time(snap["measurement"]),labeled_time(last),
                    cached_hops(last),available,result,str(len(active)) if active else "—"))
        if sel and self.tree.exists(sel): self.tree.selection_set(sel)
        elif self.tree.get_children(): self.tree.selection_set(self.tree.get_children()[0])
        if y:self.tree.yview_moveto(y[0])
        ids={(a[0],a[1]) for a in self.current_alerts}
        if self.worker and ids-self.alert_ids and alert_settings(self.cfg).get("sound"):
            self.bell()
        self.alert_ids=ids
        self.alert_button.config(text=f"Alertas ({len(ids)})")
        self.refresh_alert_window()
        self.refresh_chart()
        self.refresh_discovery()

    def refresh_chart(self):
        c=self.canvas;c.delete("all")
        name=self.selected()
        if not name:
            self.graph_title.set("Historial de voltaje y temperatura")
            for var in (self.summary,self.detail_text,self.route_text,self.freshness_text):var.set("")
            c.create_text(max(c.winfo_width(),100)/2,max(c.winfo_height(),100)/2,
                          text="Añade un repetidor para comenzar.",fill="#607d86",font=("Segoe UI",11))
            return
        node=next((n for n in self.cfg["nodes"] if n["name"]==name),None)
        if not node:return
        self.graph_title.set(f"Historial · {name}")
        cutoff=(dt.datetime.now(dt.timezone.utc)-dt.timedelta(days=int(self.days.get()))).isoformat(timespec="seconds")
        where,args=history_filter(node)
        with db_open() as con:
            rows=con.execute(f"SELECT fecha_utc,voltaje_V,temperatura_C FROM samples WHERE {where} AND fecha_utc>=? ORDER BY fecha_utc,id",(*args,cutoff)).fetchall()
            snap=self.snapshots.get(name) or read_snapshot(con,node)
        last=snap["last"]
        self.freshness_text.set(f"Última tensión: {labeled_time(snap['voltage'])}  ·  Última temperatura: {labeled_time(snap['temperature'])}  ·  Última respuesta: {labeled_time(snap['contact'])}   (* valor conservado de una consulta anterior)")
        self.detail_text.set(f"Último intento ({local_time(last['fecha_utc'])}): {last['detalle'] or last['resultado']}" if last else "Aún no se ha consultado este nodo.")
        self.route_text.set(f"Ruta guardada: {last['ruta_final'] or 'No registrada'} · {last['recuperacion_ruta'] or 'Sin registro'} · Intentos: {last['intentos'] if last['intentos'] is not None else '—'}" if last else "Ruta: pendiente de consulta")
        records=chart_records(rows)
        self.summary.set(f"{sum(r[1] is not None for r in records)} con voltaje  ·  {sum(r[2] is not None for r in records)} con temperatura  ·  Saltos* = ruta guardada")
        w=max(c.winfo_width(),100);h=max(c.winfo_height(),100)
        if w<350 or h<100:return
        times=[r[0] for r in records]
        t0,t1=(min(times),max(times)) if times else (0,1)
        if t0==t1:t0-=3600;t1+=3600
        self.draw_metric(c,records,1,"Voltaje de batería","V","#008c83",.1,t0,t1,0,w/2,h)
        self.draw_metric(c,records,2,"Temperatura reportada","°C","#d47d35",2,t0,t1,w/2,w,h)

    def draw_metric(self,c,records,index,title,unit,color,step,t0,t1,x0,x1,h):
        vals=[r[index] for r in records if r[index] is not None]
        c.create_rectangle(x0+5,5,x1-5,h-5,outline="#dbe5e7",fill="white")
        c.create_text(x0+17,15,anchor="nw",text=title,fill="#143b47",font=("Segoe UI",11,"bold"))
        if not vals:
            c.create_text((x0+x1)/2,h/2,text="Sin mediciones válidas",fill="#607d86",font=("Segoe UI",10))
            return
        fmt=".3f" if index==1 else ".1f"
        c.create_text(x0+17,35,anchor="nw",text=f"Mín {min(vals):{fmt}} {unit} · Máx {max(vals):{fmt}} {unit}",fill="#527077",font=("Segoe UI",9))
        if h<115:return
        lo,hi=chart_range(vals,step)
        left,right,top,bottom=x0+65,x1-25,57,h-36
        if right-left<70 or bottom-top<15:return
        for i in range(4):
            tick=lo+(hi-lo)*i/3;y=bottom-(bottom-top)*i/3
            c.create_line(left,y,right,y,fill="#e1e8e9")
            c.create_text(left-6,y,text=f"{tick:.2f}" if index==1 else f"{tick:.1f}",anchor="e",fill="#45616a",font=("Segoe UI",8))
        for i in range(3 if right-left<270 else 4):
            count=3 if right-left<270 else 4
            fraction=i/(count-1)
            x=left+(right-left)*fraction
            stamp=dt.datetime.fromtimestamp(t0+(t1-t0)*fraction)
            c.create_text(x,bottom+14,text=stamp.strftime("%d/%m %H:%M"),fill="#45616a",font=("Segoe UI",8))
        previous=None
        for record in records:
            t=record[0];value=record[index]
            if value is None:previous=None;continue
            x=left+(right-left)*(t-t0)/(t1-t0);y=bottom-(bottom-top)*(value-lo)/(hi-lo)
            if previous and t-previous[2]<=float(self.cfg.get("interval_hours",4))*3600*1.6:
                c.create_line(previous[0],previous[1],x,y,fill=color,width=2)
            c.create_oval(x-2.7,y-2.7,x+2.7,y+2.7,fill=color,outline="")
            previous=(x,y,t)

    def edit(self):
        name=self.selected()
        old=next((n for n in self.cfg["nodes"] if n["name"]==name),None)
        if old and messagebox.askyesno("Repetidor","¿Editar el seleccionado?\nNo: añadir otro repetidor."):
            newname=simpledialog.askstring("Repetidor","Nombre exacto en MeshCore:",initialvalue=name,parent=self)
            if newname is None:return
            if newname!=name:
                messagebox.showinfo("Identidad","Se mantiene el nombre para preservar el historial. Añada otro si necesita cambiarlo.")
                return
        else:
            old=None
            newname=simpledialog.askstring("Nuevo repetidor","Nombre exacto en MeshCore:",parent=self)
            if not newname:return
        newname=newname.strip()
        if not newname or (not old and any(n["name"]==newname for n in self.cfg["nodes"])):
            messagebox.showwarning("Nombre","Nombre vacío o duplicado.");return
        key=simpledialog.askstring("Identificador","Clave pública (12–64 hex) o vacío para detectar por nombre:",initialvalue=old["key"] if old else "",parent=self)
        if key is None:return
        key=key.strip().lower()
        if key and not re.fullmatch(r"[0-9a-f]{12,64}",key):
            messagebox.showwarning("Clave","Use al menos 12 caracteres hexadecimales.");return
        if key and any(n is not old and n["key"] and (n["key"].startswith(key) or key.startswith(n["key"])) for n in self.cfg["nodes"]):
            messagebox.showwarning("Clave","Ya existe otro repetidor con esta clave.");return
        if old:old["key"]=key
        else:self.cfg["nodes"].append({"name":newname,"key":key,"enabled":True})
        config_save(self.cfg);self.refresh()

    def toggle(self):
        n=next((n for n in self.cfg["nodes"] if n["name"]==self.selected()),None)
        if n:n["enabled"]=not n["enabled"];config_save(self.cfg);self.refresh()

    def save_nodes(self,cfg):
        try:config_save(cfg)
        except OSError:
            messagebox.showerror("Configuración","No se pudo guardar la lista de repetidores.",parent=self)
            return False
        self.cfg=cfg
        if self.worker:
            self.updates.put(json.loads(json.dumps(cfg["nodes"])))
        self.refresh()
        return True

    def delete_selected(self):
        name=self.selected()
        if not name or not any(n["name"]==name for n in self.cfg["nodes"]):
            messagebox.showinfo("Eliminar RPT","Selecciona un repetidor de la tabla.",parent=self)
            return
        if not messagebox.askyesno("Eliminar RPT",
                f"¿Eliminar {name} de la monitorización?\n\nSe conservará el historial en SQLite y CSV. No se modifica el repetidor ni el companion. Una consulta en curso puede terminar.",
                parent=self):
            return
        cfg={**self.cfg,"nodes":[n for n in self.cfg["nodes"] if n["name"]!=name]}
        if self.save_nodes(cfg):
            self.message.set(f"{name}: eliminado de la lista de monitorización.")

    def open_discovery(self):
        if self.discovery_window is not None and self.discovery_window.winfo_exists():
            self.discovery_window.lift()
            if self.worker:self.request_discovery()
            return
        win=tk.Toplevel(self)
        self.discovery_window=win
        win.title("Añadir repetidores detectados por advert")
        win.geometry("780x400");win.minsize(500,300)
        win.transient(self)
        content=ttk.Frame(win,padding=12);content.pack(fill="both",expand=True)
        ttk.Label(content,text="Selecciona los repetidores que deseas monitorizar.",wraplength=650).pack(anchor="w",pady=(0,8))
        self.discovery_label=tk.StringVar(value=self.discovery_status)
        ttk.Label(content,textvariable=self.discovery_label,wraplength=650).pack(anchor="w",pady=(0,6))
        table=ttk.Frame(content);table.pack(fill="both",expand=True)
        self.discovery_tree=ttk.Treeview(table,columns=("name","key"),show="headings",selectmode="extended",height=8)
        self.discovery_tree.heading("name",text="Nombre anunciado")
        self.discovery_tree.heading("key",text="Clave pública (prefijo)")
        self.discovery_tree.column("name",width=380,stretch=True)
        self.discovery_tree.column("key",width=180,stretch=False)
        vs=ttk.Scrollbar(table,orient="vertical",command=self.discovery_tree.yview)
        self.discovery_tree.configure(yscrollcommand=vs.set)
        vs.pack(side="right",fill="y");self.discovery_tree.pack(side="left",fill="both",expand=True)
        buttons=ttk.Frame(content);buttons.pack(fill="x",pady=(10,0))
        self.discovery_scan_btn=ttk.Button(buttons,text="Actualizar lista",command=self.request_discovery)
        self.discovery_scan_btn.pack(side="left")
        self.discovery_add_btn=ttk.Button(buttons,text="Añadir seleccionados",command=self.add_selected_repeaters)
        self.discovery_add_btn.pack(side="right")
        self.discovery_tree.bind("<<TreeviewSelect>>",lambda _:self.discovery_add_btn.config(state="normal" if self.discovery_tree.selection() else "disabled"))
        win.protocol("WM_DELETE_WINDOW",self.close_discovery)
        self.refresh_discovery()
        if self.worker:self.request_discovery()

    def close_discovery(self):
        if self.discovery_window is not None:
            self.discovery_window.destroy()
            self.discovery_window=None

    def request_discovery(self):
        if self.worker and not self.stop.is_set():
            self.scan_requested.set()
            self.discovery_status="Actualizando contactos locales después de la consulta en curso…"
        else:
            self.discovery_status="Monitor detenido. Inícialo para recibir nuevos adverts."
        self.refresh_discovery()

    def refresh_discovery(self):
        candidates=unmonitored_repeaters(self.discovered,self.cfg["nodes"])
        self.discover_btn.config(text=f"RPT detectados ({len(candidates)})")
        if self.discovery_window is None or not self.discovery_window.winfo_exists():return
        tree=self.discovery_tree
        selected=set(tree.selection())
        for item in tree.get_children():tree.delete(item)
        for n in candidates:
            tree.insert("","end",iid=n["key"],values=(n["name"],n["key"][:12]))
        keep=[k for k in selected if tree.exists(k)]
        if keep:tree.selection_set(keep)
        self.discovery_add_btn.config(state="normal" if keep else "disabled")
        self.discovery_scan_btn.config(state="normal" if self.worker and not self.stop.is_set() else "disabled")
        self.discovery_label.set(f"{self.discovery_status} · {len(candidates)} nuevos.")

    def add_selected_repeaters(self):
        keys=set(self.discovery_tree.selection())
        chosen=[n for n in self.discovered if n["key"] in keys]
        cfg,count=add_discovered_nodes(self.cfg,chosen)
        if count and self.save_nodes(cfg):
            self.message.set(f"{count} repetidor(es) añadido(s) desde adverts.")
            self.discovery_status="Añadidos a la monitorización."
            self.refresh_discovery()

    def start(self):
        if not self.cfg.get("radio_profile"):
            self.setup_radio()
            return
        try:
            interval=float(self.interval.get())
            if not 0.5<=interval<=168:raise ValueError
        except ValueError:
            messagebox.showwarning("Intervalo","Ingrese entre 0,5 y 168 horas (use punto decimal).");return
        endpoint=self.endpoint.get().split(" | ",1)[0].strip()
        if not endpoint or not self.password.get():
            messagebox.showwarning("Configuración","Seleccione un companion e ingrese la contraseña de los RPT.");return
        if self.transport.get()=="Bluetooth" and self.pin.get() and not re.fullmatch(r"[0-9]{6}",self.pin.get()):
            messagebox.showwarning("PIN Bluetooth","Ingrese los seis dígitos del PIN o déjelo vacío si ya está emparejado.");return
        self.cfg.update(transport=self.transport.get(),interval_hours=interval)
        self.cfg["ble_address" if self.transport.get()=="Bluetooth" else "port"]=endpoint
        config_save(self.cfg)
        self.stop.clear();self.inbox=queue.Queue()
        self.updates=queue.Queue();self.scan_requested=threading.Event()
        self.discovered=[];self.discovery_status="Esperando contactos del companion…"
        collector=Collector(json.loads(json.dumps(self.cfg)),self.password.get(),self.inbox,self.outbox,self.stop,pin=self.pin.get() if self.transport.get()=="Bluetooth" else "",updates=self.updates,scan_requested=self.scan_requested)
        self.password.set("");self.pin.set("")
        self.connection_controls(True)
        self.setup_btn.config(state="disabled")
        self.gateway_text.set("Companion: conectando…")
        self.web_state="connecting";write_web_state(self.web_state)
        self.worker=threading.Thread(target=collector.start,daemon=True);self.worker.start()
        for b in (self.start_btn,self.edit_btn,self.toggle_btn):b.config(state="disabled")
        self.stop_btn.config(state="normal");self.poll_btn.config(state="normal");self.route_btn.config(state="normal")
        self.refresh_discovery()

    def request_stop(self):
        self.web_state="stopping";write_web_state(self.web_state)
        self.stop.set();self.stop_btn.config(state="disabled")
        self.poll_btn.config(state="disabled");self.route_btn.config(state="disabled");self.message.set("Deteniendo después de la consulta actual…")
        self.refresh_discovery()

    def manual(self,force_route=False):
        sel=self.selected()
        if any(n["name"]==sel and n.get("enabled") for n in self.cfg["nodes"]):
            if force_route and not messagebox.askyesno("Redescubrir ruta","Se olvidará la ruta guardada de este contacto en el companion y se iniciará una consulta MeshCore. ¿Continuar?"):
                return
            self.inbox.put((sel,force_route))
            self.message.set("Redescubrimiento en cola." if force_route else "Consulta manual en cola.")

    def drain(self):
        try:
            while True:
                kind,value=self.outbox.get_nowait()
                if kind=="message":self.message.set(value)
                elif kind=="connection_state":
                    if not self.stop.is_set():
                        self.web_state=value;write_web_state(self.web_state)
                elif kind=="gateway":self.gateway_text.set("Companion: "+value)
                elif kind=="radio":self.radio_text.set(value)
                elif kind=="devices":
                    mode,items,error=value
                    self.scanning=False
                    self.endpoint_box.configure(values=[f"{a} | {n}" for a,n in items])
                    self.endpoint_box.config(state="normal")
                    self.transport_box.config(state="readonly")
                    self.start_btn.config(state="normal")
                    self.scan_btn.config(state="normal")
                    if error:self.message.set(f"Búsqueda {mode}: {error}. Revise conexión y permita Bluetooth.")
                    elif items:
                        self.message.set(f"{len(items)} dispositivos encontrados. Seleccione su companion.")
                    else:self.message.set(f"No se encontraron dispositivos {mode}. Puede ingresar la dirección/puerto manualmente.")
                elif kind=="repeaters":
                    self.discovered=value
                    self.discovery_status="Contactos recibidos mediante adverts y guardados en el companion."
                    self.refresh_discovery()
                elif kind=="discovery_error":
                    self.discovery_status=value
                    self.refresh_discovery()
                elif kind=="sample":
                    if value["clave"]:
                        for n in self.cfg["nodes"]:
                            if n["name"]==value["nodo"] and (not n["key"] or value["clave"].startswith(n["key"])):
                                n["key"]=value["clave"]
                        config_save(self.cfg)
                    self.refresh()
                elif kind=="stopped":
                    self.web_state="stopped";write_web_state(self.web_state)
                    self.worker=None
                    self.connection_controls(False)
                    self.setup_btn.config(state="normal")
                    self.gateway_text.set("Companion: no conectado")
                    for b in (self.start_btn,self.edit_btn,self.toggle_btn):b.config(state="normal")
                    self.stop_btn.config(state="disabled");self.poll_btn.config(state="disabled");self.route_btn.config(state="disabled")
                    self.message.set("Monitor detenido · " + self.message.get())
                    self.discovery_status="Monitor detenido. Se muestra la última lista recibida."
                    self.refresh_discovery()
        except queue.Empty: pass
        if time.monotonic()>=self.next_heartbeat:
            self.next_heartbeat=time.monotonic()+15
            write_web_state(self.web_state)
        if time.monotonic()>=self.next_status_refresh:
            self.next_status_refresh=time.monotonic()+30
            if not self.closing:self.refresh()
        if self.closing and self.worker is None:self.destroy()
        else:self.after(500,self.drain)

    def export(self):
        path=filedialog.asksaveasfilename(defaultextension=".csv",initialfile="OAN_telemetria.csv",filetypes=[("CSV","*.csv")])
        if not path:return
        with db_open() as con, open(path,"w",encoding="utf-8-sig",newline="") as f:
            writer=csv.writer(f,delimiter=";")
            writer.writerow(FIELDS)
            writer.writerows(con.execute(f"SELECT {COLS} FROM samples ORDER BY id"))
        messagebox.showinfo("Exportación","CSV guardado. Fecha UTC, voltaje en V y temperatura en °C.")

    def close(self):
        if self.worker:
            self.closing=True;self.request_stop()
        else:
            write_web_state("stopped")
            self.destroy()

if __name__=="__main__":
    if tk is None:
        raise SystemExit("Interfaz gráfica no instalada. Use ./oan.sh help en Raspberry Pi.")
    App().mainloop()
