"""OAN Energy Monitor Raspberry Pi headless collector and local administration."""
import argparse
import asyncio
import contextlib
import csv
import fcntl
import getpass
import json
import logging
import math
import os
from pathlib import Path
import queue
import re
import signal
import stat
import uuid
import sys
import tempfile
import threading
import time

import app

LOG = logging.getLogger("oan.pi")

def private_dir():
    app.DATA.mkdir(mode=0o700, exist_ok=True)
    if app.DATA.is_symlink() or app.DATA.stat().st_uid != os.getuid():
        raise ValueError("La carpeta datos/ debe pertenecer al usuario del monitor y no ser un enlace.")
    app.DATA.chmod(0o700)
    return app.DATA

@contextlib.contextmanager
def exclusive(name):
    """File lock held for the entire collector lifetime or config write."""
    fd = os.open(private_dir()/name, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ValueError("Operación ocupada. Detenga el monitor si está cambiando el perfil o credenciales.") from None
        yield
    finally:
        os.close(fd)

def write_private_json(path, value):
    private_dir()
    fd, temp = tempfile.mkstemp(prefix=".oan-", dir=path.parent)
    try:
        with os.fdopen(fd,"w",encoding="utf-8") as f:
            json.dump(value,f,ensure_ascii=False,indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.replace(temp,path)
    finally:
        with contextlib.suppress(FileNotFoundError):
            os.unlink(temp)

def secret_path():
    return Path(os.environ.get("OAN_CREDENTIALS_FILE",str(app.DATA/"credentials.json")))

def secret_dir():
    path=secret_path().parent
    if path.is_symlink() or not path.is_dir() or path.stat().st_uid!=os.getuid():
        raise ValueError("La carpeta de credenciales debe existir y pertenecer al usuario del colector.")
    path.chmod(0o700)
    return path

def save_secret(password, pin=""):
    if not isinstance(password,str) or not password:
        raise ValueError("Contraseña de RPT vacía.")
    if pin and not re.fullmatch(r"[0-9]{6}",pin):
        raise ValueError("El PIN BLE debe tener seis dígitos o quedar vacío.")
    private_dir()
    secret_dir()
    write_private_json(secret_path(),{"password":password,"pin":pin})

def read_secret():
    # Never follow a symlink or accept a world/group-readable secret.
    fd=os.open(secret_path(),os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    try:
        s=os.fstat(fd)
        if not stat.S_ISREG(s.st_mode) or stat.S_IMODE(s.st_mode)!=0o600 or s.st_uid!=os.getuid():
            raise ValueError("credentials.json debe ser archivo regular, propio y con permisos 600.")
        if s.st_size>4096:raise ValueError("Archivo de credenciales inválido.")
        with os.fdopen(fd,"r",encoding="utf-8",closefd=False) as f:
            try:value=json.load(f)
            except (ValueError,UnicodeError):raise ValueError("Archivo de credenciales inválido.") from None
    finally:
        os.close(fd)
    if not isinstance(value,dict):raise ValueError("Archivo de credenciales inválido.")
    password=value.get("password")
    pin=value.get("pin","")
    if not isinstance(password,str) or not password or not isinstance(pin,str) or (pin and not re.fullmatch(r"[0-9]{6}",pin)):
        raise ValueError("Credenciales no válidas.")
    return password,pin

def credentials():
    with exclusive("monitor.lock"):
        print("Para reiniciar sin intervención, puede guardar contraseña RPT y PIN BLE en un archivo privado 0600.")
        print("El archivo NO está cifrado: el propietario y root pueden leerlo. No se publica ni se sirve por HTTP.")
        if input("¿Guardar estas credenciales en disco? [s/N]: ").strip().lower() not in ("s","si","sí","y","yes"):
            print("Cancelado; las credenciales existentes no cambiaron.")
            return
        password=getpass.getpass("Contraseña RPT: ")
        if password!=getpass.getpass("Repita la contraseña: "):raise ValueError("Las contraseñas no coinciden.")
        pin=getpass.getpass("PIN BLE (Enter si no aplica): ")
        save_secret(password,pin)
        print("Credenciales privadas guardadas; no se muestran en el registro.")

def validate_cfg(cfg):
    required=os.environ.get("OAN_TRANSPORT")
    if required and cfg.get("transport")!=required:
        raise ValueError("El perfil del monitor debe coincidir con el transporte Docker. Ejecute setup.")
    mapped=os.environ.get("OAN_CONTAINER_USB_DEVICE")
    if cfg.get("transport")=="USB" and mapped and cfg.get("port")!=mapped:
        raise ValueError("Ejecute setup y utilice el puerto interno asignado por Docker.")
    if cfg.get("transport") not in ("USB","Bluetooth") or not str(app.endpoint_for(cfg)).strip():
        raise ValueError("Configure un companion con docker compose run --rm monitor setup.")
    interval=app.numeric(cfg.get("interval_hours"))
    if interval is None or not 0.5<=interval<=168:
        raise ValueError("Intervalo debe estar entre 0,5 y 168 horas.")
    profile=cfg.get("radio_profile")
    if not isinstance(profile,dict):raise ValueError("Configure perfil de radio con docker compose run --rm monitor setup.")
    if profile.get("mode")=="verify":
        app.radio_profile("verify",[profile.get(k) for k in app.RADIO_FIELDS])
    elif profile.get("mode")!="current":raise ValueError("Perfil de radio inválido.")
    nodes=cfg.get("nodes")
    if not isinstance(nodes,list):raise ValueError("Lista de repetidores inválida.")
    names=set()
    for n in nodes:
        if not isinstance(n,dict):raise ValueError("Repetidor inválido.")
        name=n.get("name");key=n.get("key")
        if not isinstance(name,str) or not name.strip() or len(name)>512 or name in names or not isinstance(key,str) or (key and not re.fullmatch(r"[a-fA-F0-9]{12,64}",key)) or not isinstance(n.get("enabled"),bool):
            raise ValueError("Repetidor inválido o nombre duplicado.")
        names.add(name)
    return cfg

def usb_list():
    # Prefer stable symlinks: /dev/ttyACM* numbers may change across reboots.
    found=[]
    mapped=os.environ.get("OAN_CONTAINER_USB_DEVICE")
    if mapped and Path(mapped).is_char_device():
        found.append((mapped,"Companion USB asignado por Docker"))
    for path in sorted(Path("/dev/serial/by-id").glob("*")):
        if path.exists():found.append((str(path),"USB serial by-id (estable)"))
    seen={str(Path(x[0]).resolve()) for x in found}
    for port,desc in app.usb_devices():
        if str(Path(port).resolve()) not in seen:found.append((port,desc))
    return found

def devices(mode):
    if mode=="USB":
        found=usb_list()
    else:
        found=asyncio.run(app.ble_devices())
    for i,(endpoint,name) in enumerate(found,1):
        print(f"{i:3d}  {endpoint}  {name}")
    if not found:print("No se encontraron dispositivos.")
    return found

def setup():
    with exclusive("monitor.lock"), exclusive("config.lock"):
        cfg=app.config_load()
        print("Configure primero el firmware Companion y los parámetros autorizados de su red MeshCore.")
        print("El programa no modifica parámetros de radio.")
        required=os.environ.get("OAN_TRANSPORT")
        if required in ("USB","Bluetooth"):
            mode=required
            print(f"Transporte seleccionado en Docker Compose: {mode}")
        else:
            transport=input(f"Transporte: 1 USB, 2 Bluetooth [{2 if cfg.get('transport')=='Bluetooth' else 1}]: ").strip()
            transport=transport or ("2" if cfg.get("transport")=="Bluetooth" else "1")
            if transport not in ("1","2"):raise ValueError("Transporte no válido.")
            mode="USB" if transport=="1" else "Bluetooth"
        current=cfg.get("port" if mode=="USB" else "ble_address","")
        mapped=os.environ.get("OAN_CONTAINER_USB_DEVICE")
        if mode=="USB" and mapped:current=mapped
        try:found=devices(mode)
        except Exception as exc:
            print(f"No se pudo enumerar ({type(exc).__name__}); ingrese el endpoint manualmente.")
            found=[]
        endpoint=input(f"Número de dispositivo o puerto/dirección [{current or 'sin seleccionar'}]: ").strip()
        if endpoint.isdecimal():
            index=int(endpoint)-1
            if not 0<=index<len(found):raise ValueError("Número de dispositivo inválido.")
            endpoint=found[index][0]
        endpoint=endpoint or current
        if not endpoint:raise ValueError("Seleccione un companion.")
        if mode=="USB" and mapped and endpoint!=mapped:raise ValueError(f"En Docker use el puerto interno {mapped}.")
        freq_option=input("Perfil radio: 1 actual del companion, 2 verificar preset Chile, 3 verificar personalizado [1]: ").strip() or "1"
        if freq_option=="1":profile=app.radio_profile("current")
        elif freq_option=="2":profile=dict(app.CHILE_PROFILE)
        elif freq_option=="3":profile=app.radio_profile("verify",[input(label+": ") for label in ("Frecuencia MHz","BW kHz","SF","CR")])
        else:raise ValueError("Perfil no válido.")
        interval_txt=input(f"Intervalo (horas) [{cfg.get('interval_hours',4)}]: ").strip()
        interval=float(interval_txt.replace(",",".")) if interval_txt else cfg.get("interval_hours",4)
        cfg.update(transport=mode,interval_hours=interval,radio_profile=profile)
        cfg["port" if mode=="USB" else "ble_address"]=endpoint
        validate_cfg(cfg)
        app.config_save(cfg)
        print("Perfil guardado. Use docker compose run --rm monitor credentials para reinicio desatendido (opcional).")

def detected():
    try:
        v=json.loads((app.DATA/"repetidores_detectados.json").read_text(encoding="utf-8"))
        if not isinstance(v.get("nodes"),list):raise ValueError
        return v
    except FileNotFoundError:return {"updated_at":None,"nodes":[]}

def show_detected():
    v=detected()
    print("Contactos de tipo repetidor guardados en el companion (última lista):",v.get("updated_at") or "sin registro")
    for n in v["nodes"]:print(f"{n['key']}  {n['name']}")
    if not v["nodes"]:print("No hay detecciones; inicie el monitor y espere adverts.")

def edit_nodes(args):
    with exclusive("config.lock"):
        cfg=app.config_load()
        nodes=cfg["nodes"]
        if args.command=="add":
            key=(args.key or "").strip().lower()
            name=(args.name or "").strip()
            if key and not re.fullmatch(r"[0-9a-f]{12,64}",key):
                raise ValueError("Use 12–64 caracteres hexadecimales de la clave pública.")
            if key and not name:
                matches=[n for n in detected()["nodes"] if n["key"].startswith(key)]
                if len(matches)!=1:raise ValueError("Clave no encontrada o ambigua. Use clave y --name.")
                cfg,count=app.add_discovered_nodes(cfg,matches)
                if not count:raise ValueError("El repetidor ya está monitorizado.")
            else:
                if not name or len(name)>512 or any(n["name"]==name for n in nodes):
                    raise ValueError("Nombre vacío, largo o duplicado.")
                if key and any(n.get("key") and (key.startswith(n["key"].lower()) or n["key"].lower().startswith(key)) for n in nodes):
                    raise ValueError("Clave duplicada o ambigua.")
                nodes.append({"name":name,"key":key,"enabled":True})
        else:
            node=next((n for n in nodes if n["name"]==args.name),None)
            if not node:raise ValueError("No existe ese nombre exacto. Use docker compose exec monitor python oan_pi.py list.")
            if args.command=="remove":nodes.remove(node)
            else:node["enabled"]=args.command=="resume"
        if cfg.get("radio_profile"):validate_cfg(cfg)
        app.config_save(cfg)
        print("Lista guardada. Se aplicará sin reiniciar; cualquier consulta en curso puede terminar. Historial conservado.")

def remember_identity(sample):
    """Pin resolved names/prefixes to the complete key, without overwriting edits."""
    full=str(sample.get("clave") or "").lower()
    if not re.fullmatch(r"[0-9a-f]{64}",full):return
    try:
        with exclusive("config.lock"):
            cfg=app.config_load()
            for node in cfg["nodes"]:
                old=node.get("key","").lower()
                if node["name"]==sample.get("nodo") and old!=full and (not old or full.startswith(old)):
                    if any(n is not node and n.get("key") and full.startswith(n["key"].lower()) for n in cfg["nodes"]):
                        return
                    node["key"]=full
                    app.config_save(cfg)
                    return
    except (ValueError,OSError):
        pass  # Another CLI process may currently be editing. Try on the next sample.

def list_nodes():
    cfg=app.config_load()
    for n in cfg["nodes"]:
        print(f"{'activo' if n['enabled'] else 'pausado':8}  {n['key'] or '(por nombre)'}  {n['name']}")
    if not cfg["nodes"]:print("Sin repetidores monitorizados.")

def set_alerts(args):
    with exclusive("config.lock"):
        cfg=app.config_load()
        limits=cfg["alerts"]
        for attr,key in (("min_voltage","min_voltage"),("max_temperature","max_temperature"),("no_contact_hours","no_contact_hours")):
            value=getattr(args,attr)
            if value is not None:limits[key]=None if value=="off" else app.parse_alert_limit(value,positive=(key!="max_temperature"))
        app.config_save(cfg)
        print("Alertas:",json.dumps(limits,ensure_ascii=False))
        print("El visor actualiza las alertas; no hay sonido en modo headless.")

def export_csv(path):
    # Export to a new file, never overwrite arbitrary existing files.
    with app.db_open() as con, open(path,"x",encoding="utf-8-sig",newline="") as f:
        writer=csv.writer(f,delimiter=";")
        writer.writerow(app.FIELDS)
        writer.writerows(con.execute(f"SELECT {app.COLS} FROM samples ORDER BY id"))
    print("CSV generado (contiene datos operacionales privados):",path)

def monitor_running():
    try:
        with exclusive("monitor.lock"):return False
    except ValueError:return True

def control_requests():
    path=app.DATA/"control_queue.json"
    try:
        value=json.loads(path.read_text(encoding="utf-8"))
        return value if isinstance(value,list) else []
    except (FileNotFoundError,ValueError):return []

def send_control(payload):
    """Queue an owner-only command file, scoped to this service session."""
    with exclusive("control.lock"):
        if not monitor_running():raise ValueError("Monitor no disponible. Inicie docker compose up -d monitor.")
        try:session=json.loads((app.DATA/"control_session.json").read_text(encoding="utf-8"))["id"]
        except (OSError,ValueError,KeyError):raise ValueError("Monitor iniciando; intente de nuevo.") from None
        # Validate before submitting. The daemon validates again before dispatch.
        control_response(payload,app.config_load(),queue.Queue(maxsize=1),threading.Event())
        requests=[r for r in control_requests() if isinstance(r,dict) and r.get("session")==session]
        if len(requests)>=32:raise ValueError("Cola de solicitudes llena.")
        requests.append({"session":session,"at":time.time(),"request":payload})
        write_private_json(app.DATA/"control_queue.json",requests)
    print("Solicitud en cola; el monitor la procesará cuando esté disponible.")

def drain_control(session,cfg,inbox,scan):
    """Consume at most once; old/restarted service commands never replay."""
    try:
        with exclusive("control.lock"):
            pending=control_requests()
            if not pending:return
            write_private_json(app.DATA/"control_queue.json",[])
    except (ValueError,OSError):return
    for item in pending:
        if not isinstance(item,dict) or item.get("session")!=session:continue
        age=time.time()-item.get("at",0) if isinstance(item.get("at"),(int,float)) else 9999
        if not 0<=age<=300:continue
        try:
            result=control_response(item.get("request"),cfg,inbox,scan)
            LOG.info("%s",result.get("message","Solicitud en cola."))
        except (ValueError,queue.Full):LOG.warning("Solicitud local rechazada o cola llena.")

def control_response(request,cfg,inbox,scan):
    if not isinstance(request,dict):raise ValueError("Solicitud inválida.")
    command=request.get("command")
    if command=="rescan":
        scan.set();return {"ok":True,"message":"Actualización de contactos en cola."}
    if command=="poll":
        name=request.get("name")
        if not any(n["name"]==name and n.get("enabled") for n in cfg["nodes"]):
            raise ValueError("Seleccione un repetidor activo (nombre exacto).")
        if inbox.full():raise ValueError("Cola de consultas llena.")
        inbox.put_nowait((name,request.get("force_route") is True))
        return {"ok":True,"message":"Consulta en cola; espere a que termine la consulta actual."}
    raise ValueError("Comando no admitido.")

async def run_collector(cfg,password,pin):
    stop=threading.Event()
    inbox=queue.Queue(maxsize=32);outbox=queue.Queue();updates=queue.Queue()
    scan=threading.Event()
    collector=app.Collector(cfg,password,inbox,outbox,stop,pin=pin,updates=updates,scan_requested=scan)
    snapshot=json.dumps(cfg["nodes"],sort_keys=True)
    active_cfg=cfg
    state="connecting"
    app.write_web_state(state)
    session=uuid.uuid4().hex
    with exclusive("control.lock"):
        write_private_json(app.DATA/"control_queue.json",[])
        write_private_json(app.DATA/"control_session.json",{"id":session})
    loop=asyncio.get_running_loop()
    def shutdown():
        stop.set()
        app.write_web_state("stopping")
    for sig in (signal.SIGTERM,signal.SIGINT):loop.add_signal_handler(sig,shutdown)
    task=asyncio.create_task(collector.run())
    last_beat=0
    last_refresh=0
    try:
        while not task.done():
            while True:
                try:kind,value=outbox.get_nowait()
                except queue.Empty:break
                if kind=="connection_state" and not stop.is_set():state=value
                elif kind=="repeaters":
                    write_private_json(app.DATA/"repetidores_detectados.json",{"updated_at":app.now(),"nodes":value})
                    LOG.info("Contactos repetidor detectados: %d",len(value))
                elif kind in ("message","radio","gateway","discovery_error"):LOG.info("%s",value)
                elif kind=="sample":
                    remember_identity(value)
                    LOG.info("Medición registrada: %s (%s)",value["nodo"],value["resultado"])
            instant=time.monotonic()
            if instant-last_refresh>=2 and not stop.is_set():
                try:
                    new=validate_cfg(app.config_load())
                    new_nodes=json.dumps(new["nodes"],sort_keys=True)
                    if new_nodes!=snapshot:
                        updates.put(new["nodes"]);snapshot=new_nodes
                    active_cfg=new
                except (ValueError,OSError,TypeError,KeyError):
                    LOG.warning("Configuración inválida; se conserva la última lista válida.")
                last_refresh=instant
            if not stop.is_set():drain_control(session,active_cfg,inbox,scan)
            if instant-last_beat>=15:
                app.write_web_state("stopping" if stop.is_set() else state)
                last_beat=instant
            await asyncio.sleep(.25)
        # Process final diagnostics on fatal profile/authentication exit.
        while not outbox.empty():
            kind,value=outbox.get_nowait()
            if kind in ("message","radio","discovery_error"):LOG.info("%s",value)
        await task
        return 0 if stop.is_set() else 2
    finally:
        stop.set()
        if not task.done():
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):await task
        with contextlib.suppress(ValueError,OSError):
            with exclusive("control.lock"):
                (app.DATA/"control_session.json").unlink(missing_ok=True)
                (app.DATA/"control_queue.json").unlink(missing_ok=True)
        for sig in (signal.SIGTERM,signal.SIGINT):loop.remove_signal_handler(sig)
        app.write_web_state("stopped")

def run(args):
    with exclusive("monitor.lock"):
        cfg=validate_cfg(app.config_load())
        if args.prompt:
            if not sys.stdin.isatty():raise ValueError("Use --prompt desde una terminal interactiva.")
            password=getpass.getpass("Contraseña RPT: ")
            pin=getpass.getpass("PIN BLE (opcional): ") if cfg["transport"]=="Bluetooth" else ""
            if not password or (pin and not re.fullmatch(r"[0-9]{6}",pin)):
                raise ValueError("Credenciales inválidas.")
        else:
            try:password,pin=read_secret()
            except FileNotFoundError:raise ValueError("Ejecute docker compose run --rm monitor credentials o docker compose run --rm monitor run --prompt.") from None
        with app.db_open():pass
        return asyncio.run(run_collector(cfg,password,pin))

def parser():
    p=argparse.ArgumentParser(description="OAN 1.7 Docker · monitor MeshCore sin pantalla")
    sub=p.add_subparsers(dest="command",required=True)
    for name,help_text in (("setup","Configurar companion y radio (monitor detenido)"),("credentials","Guardar credenciales privadas opcionales (monitor detenido)"),("list","Listar RPT monitorizados"),("detected","Listar RPT anunciados según última lectura de contactos"),("rescan","Actualizar contactos mediante monitor activo")):
        sub.add_parser(name,help=help_text)
    d=sub.add_parser("devices",help="Listar dispositivos USB/BLE (monitor detenido si usa el mismo companion)")
    d.add_argument("transport",choices=["usb","ble"])
    r=sub.add_parser("run",help="Iniciar colector sin pantalla")
    r.add_argument("--prompt",action="store_true",help="Solicitar contraseña y PIN sin guardarlos")
    a=sub.add_parser("add",help="Agregar RPT autorizado por clave detectada o nombre")
    a.add_argument("--key");a.add_argument("--name")
    for name in ("remove","pause","resume"):
        q=sub.add_parser(name,help=f"{name} RPT (nombre exacto)")
        q.add_argument("name")
    q=sub.add_parser("poll",help="Solicitar consulta inmediata (monitor activo)")
    q.add_argument("name");q.add_argument("--rediscover",action="store_true",help="Olvidar ruta guardada y redescubrirla")
    q=sub.add_parser("alerts",help="Ver o configurar alertas")
    q.add_argument("--min-voltage");q.add_argument("--max-temperature");q.add_argument("--no-contact-hours")
    q=sub.add_parser("export",help="Exportar CSV privado a archivo nuevo");q.add_argument("path",type=Path)
    sub.add_parser("check",help="Validar configuración y credenciales sin conectar radio")
    return p

def main(argv=None):
    arguments=parser().parse_args(argv)
    os.umask(0o077)
    logging.basicConfig(level=logging.INFO,format="%(asctime)s %(levelname)s %(message)s")
    # Do not enable MeshCore debug/packet logs; credentials are never printed here.
    logging.getLogger("meshcore").setLevel(logging.WARNING)
    try:
        private_dir()
        c=arguments.command
        if c=="setup":setup()
        elif c=="credentials":credentials()
        elif c=="devices":devices("USB" if arguments.transport=="usb" else "Bluetooth")
        elif c=="list":list_nodes()
        elif c=="detected":show_detected()
        elif c in ("add","remove","pause","resume"):edit_nodes(arguments)
        elif c=="poll":send_control({"command":"poll","name":arguments.name,"force_route":arguments.rediscover})
        elif c=="rescan":send_control({"command":"rescan"})
        elif c=="alerts":set_alerts(arguments)
        elif c=="export":export_csv(arguments.path)
        elif c=="run":return run(arguments)
        elif c=="check":
            validate_cfg(app.config_load());read_secret()
            print("Configuración y permisos de credenciales correctos (sin conectar radio).")
        return 0
    except (ValueError,OSError,EOFError,KeyError,TypeError) as exc:
        print(f"OAN: {exc}",file=sys.stderr)
        return 2
    except KeyboardInterrupt:return 130

if __name__=="__main__":raise SystemExit(main())
