"use strict";
const $ = id => document.getElementById(id);
const fmt = (n,d=1) => n==null||!Number.isFinite(n)?"—":n.toLocaleString("es",{minimumFractionDigits:d,maximumFractionDigits:d});
const dateFmt=new Intl.DateTimeFormat("es",{day:"2-digit",month:"2-digit",hour:"2-digit",minute:"2-digit",hourCycle:"h23"});
const chartFmt=new Intl.DateTimeFormat("es",{day:"2-digit",month:"2-digit",hour:"2-digit",minute:"2-digit",hourCycle:"h23"});
function date(s){if(!s)return "—";const d=new Date(s);return Number.isNaN(+d)?"—":dateFmt.format(d);}
function age(s){if(!s||Number.isNaN(+new Date(s)))return "Sin registro";const m=Math.floor(Math.max(0,Date.now()-new Date(s))/60000);if(m<1)return "Hace menos de 1 min";if(m<60)return "Hace "+m+" min";const h=Math.floor(m/60);return h<48?"Hace "+h+" h "+(m%60)+" min":"Hace "+Math.floor(h/24)+" días";}
function el(tag,text,className){const e=document.createElement(tag);if(text!==undefined)e.textContent=text;if(className)e.className=className;return e;}
let state=null,selected="",latestHistory=null,historyToken=0,refreshing=false;
const labels={"connected":["Companion conectado","good"],"connecting":["Conectando companion","warn"],"retrying":["Reconectando companion","bad"],"stopping":["Deteniendo monitor","warn"],"stopped":["Monitor detenido","neutral"],"stale":["Estado del monitor desactualizado","warn"],"unknown":["Estado del monitor no disponible","neutral"]};
function statusClass(s){return s==="Con respuesta"?"good":s==="No reciente"||s==="Sin respuesta"||s==="No confirmado"?"warn":"neutral";}
function renderOverview(o){
  state=o;const nodes=o.nodes,enabled=nodes.filter(n=>n.enabled);
  const st=labels[o.station.state]||labels.unknown;
  $("station-dot").className="dot "+st[1];$("station-state").textContent=st[0];
  $("station-detail").textContent=o.station.updated_at?"Último estado reportado: "+date(o.station.updated_at)+" · "+age(o.station.updated_at):"Sin señal del monitor; las mediciones históricas siguen visibles.";
  const last=nodes.map(n=>n.contact_at).filter(Boolean).sort().pop();
  $("last-response").textContent=date(last);$("response-age").textContent=age(last);
  $("interval").textContent=fmt(o.interval_hours,o.interval_hours%1?1:0)+" h";
  $("count-total").textContent=nodes.length;$("count-total-sub").textContent=enabled.length+" activos";
  $("count-ok").textContent=enabled.filter(n=>n.availability==="Con respuesta").length;
  $("count-warning").textContent=enabled.filter(n=>["No reciente","Sin respuesta","No confirmado"].includes(n.availability)).length;
  $("count-alerts").textContent=enabled.reduce((s,n)=>s+n.alerts.length,0);
  $("update-label").textContent="Leído "+date(o.retrieved_at);
  const previous=selected;
  if(!nodes.some(n=>n.name===selected))selected=nodes[0]?.name||"";
  const options=$("node-select");options.replaceChildren(...nodes.map(n=>{const op=el("option",n.name);op.value=n.name;return op;}));options.value=selected;options.disabled=!nodes.length;
  renderRows();
  const list=$("alert-list");list.replaceChildren();
  for(const n of nodes)for(const a of n.alerts){const item=el("div",undefined,"alert-item");item.append(el("strong",n.name+" · "+a.label),el("p",a.detail));list.append(item);}
  if(!list.childElementCount)list.append(el("p","No hay alertas según los límites configurados.","empty-state"));
  if(previous!==selected)latestHistory=null;
}
function cell(row,label,txt,cls){const td=el("td",txt,cls);td.dataset.label=label;row.append(td);return td;}
function renderRows(){
  if(!state)return;const body=$("nodes-body");body.replaceChildren();
  $("empty-nodes").hidden=state.nodes.length!==0;
  for(const n of state.nodes){
    const row=el("tr");if(n.name===selected)row.className="selected";
    const name=cell(row,"Repetidor");const b=el("button",n.name,"link-node");b.type="button";b.addEventListener("click",()=>{selectNode(n.name);$("history-title").scrollIntoView({behavior:"smooth",block:"start"});});name.append(b);
    const v=cell(row,"Batería (V)",fmt(n.voltage,3)+(n.voltage_retained?" *":""),"num"+(n.voltage_retained?" stale-mark":""));v.append(el("span",date(n.voltage_at),"age"));
    const t=cell(row,"Temp. (°C)",fmt(n.temperature,1)+(n.temperature_retained?" *":""),"num"+(n.temperature_retained?" stale-mark":""));t.append(el("span",date(n.temperature_at),"age"));
    const contact=cell(row,"Última respuesta",date(n.contact_at));contact.append(el("span",age(n.contact_at),"age"));
    const attempt=cell(row,"Último intento",date(n.attempt_at));attempt.append(el("span",n.result||"Sin consulta","age"));
    cell(row,"Ruta",n.hops==="0"?"Directa":n.hops==="Flood"?"Flood":n.hops==="—"?"—":n.hops+" salto(s)");
    cell(row,"Disponibilidad").append(el("span",n.availability,"badge "+statusClass(n.availability)));
    cell(row,"Alertas").append(el("span",n.alerts.length?String(n.alerts.length):"—","badge "+(n.alerts.length?"warn":"")));
    body.append(row);
  }
}
async function getJson(endpoint){
  const r=await fetch(endpoint,{cache:"no-store",signal:AbortSignal.timeout(12000)});
  const j=await r.json();if(!r.ok)throw Error(j.error||"No se pudo consultar el visor.");return j;
}
function selectNode(name){selected=name;$("node-select").value=name;renderRows();latestHistory=null;loadHistory();}
async function loadHistory(){
  const token=++historyToken, name=selected,days=$("days-select").value;
  if(!name){latestHistory=null;drawAll();return;}
  $("history-subtitle").textContent=name+" · Consultando registro…";
  try{
    const h=await getJson("/api/history?"+new URLSearchParams({node:name,days}));
    if(token!==historyToken||name!==selected)return;
    latestHistory=h;$("history-error").hidden=true;
    $("history-subtitle").textContent=name+" · "+h.samples.length+" intentos registrados";
    $("history-note").textContent=(h.truncated?"Mostrando las últimas 20.000 consultas. ":"")+"Los vacíos de medición no se rellenan. Horas según el dispositivo; las alertas textuales usan la hora del PC monitor.";
    drawAll();
  }catch(e){
    if(token!==historyToken)return;
    $("history-error").textContent="No se pudo actualizar el historial: "+e.message;$("history-error").hidden=false;
    $("history-subtitle").textContent=name+(latestHistory?" · Historial anterior":" · Sin historial disponible");
    drawAll();
  }
}
function drawMetric(canvas,range,key,color,dec,unit){
  const cssW=Math.max(canvas.clientWidth,100),cssH=Math.max(canvas.clientHeight,150);
  const dpr=Math.min(window.devicePixelRatio||1,2);canvas.width=Math.round(cssW*dpr);canvas.height=Math.round(cssH*dpr);
  const c=canvas.getContext("2d");c.scale(dpr,dpr);
  const rows=(latestHistory?.samples||[]).map(r=>({t:+new Date(r.at),value:r[key]})).filter(r=>Number.isFinite(r.t));
  const valid=rows.filter(r=>Number.isFinite(r.value));
  if(!valid.length){range.textContent="Sin mediciones válidas";c.font="13px Segoe UI, sans-serif";c.fillStyle="#71858b";c.textAlign="center";c.fillText("No hay datos para este período",cssW/2,cssH/2);return;}
  const values=valid.map(r=>r.value),low=Math.min(...values),high=Math.max(...values);
  range.textContent="Mín. "+fmt(low,dec)+" "+unit+" · Máx. "+fmt(high,dec)+" "+unit+" · "+valid.length+" mediciones";
  const padding=key==="voltage"?Math.max(.025,(high-low)*.12):Math.max(1,(high-low)*.12);
  const min=low-padding,max=high+padding;
  let start=rows[0].t,end=rows[rows.length-1].t;if(start===end){start-=1800000;end+=1800000;}
  const left=49,right=cssW-47,top=15,bottom=cssH-35;
  const X=t=>left+(t-start)/(end-start)*(right-left),Y=v=>bottom-(v-min)/(max-min)*(bottom-top);
  c.font="11px Segoe UI, sans-serif";c.lineWidth=1;c.textAlign="right";c.textBaseline="middle";
  for(let i=0;i<=4;i++){const v=min+(max-min)*i/4,y=Y(v);c.strokeStyle="#e3eaed";c.beginPath();c.moveTo(left,y);c.lineTo(right,y);c.stroke();c.fillStyle="#627982";c.fillText(fmt(v,key==="voltage"?2:1),left-6,y);}
  c.textAlign="center";c.textBaseline="top";
  const ticks=cssW<480?3:5;
  for(let i=0;i<ticks;i++){const t=start+(end-start)*i/(ticks-1);c.fillStyle="#627982";c.fillText(chartFmt.format(new Date(t)).replace(",",""),X(t),bottom+9);}
  const gap=(state?.interval_hours||4)*3600000*1.6;
  c.strokeStyle=color;c.lineWidth=2;let previous=null;
  for(const r of rows){if(!Number.isFinite(r.value)){previous=null;continue;}const x=X(r.t),y=Y(r.value);
    if(previous&&r.t-previous.t<=gap){c.beginPath();c.moveTo(X(previous.t),Y(previous.value));c.lineTo(x,y);c.stroke();}
    c.fillStyle=color;c.beginPath();c.arc(x,y,rows.length>300?1.4:2.7,0,Math.PI*2);c.fill();previous=r;
  }
}
function drawAll(){
 drawMetric($("voltage-chart"),$("voltage-range"),"voltage","#00857d",3,"V");
 drawMetric($("temperature-chart"),$("temperature-range"),"temperature","#c76f2a",1,"°C");
}
async function refresh(){
 if(refreshing)return;refreshing=true;$("refresh").disabled=true;
 try{const o=await getJson("/api/overview");renderOverview(o);$("network-error").hidden=true;await loadHistory();}
 catch(e){$("network-error").textContent="El visor no pudo actualizarse. Los datos visibles, si existen, son de la consulta anterior. "+e.message;$("network-error").hidden=false;}
 finally{refreshing=false;$("refresh").disabled=false;}
}
$("node-select").addEventListener("change",e=>selectNode(e.target.value));
$("days-select").addEventListener("change",()=>{latestHistory=null;loadHistory();});
$("refresh").addEventListener("click",refresh);
window.addEventListener("resize",drawAll);
drawAll();refresh();setInterval(refresh,30000);
