"use strict";
const $=id=>document.getElementById(id);
const labels={open:"פתוח",assigned:"משויך",active:"בביצוע",completed:"הושלם",pallet_full:"משטח מלא",picked:"לוקט",alt_mix:"לוקט מיקס אחר",not_found:"לא נמצא"};
const types={pants:"השלמת מכנסיים",tights:"השלמת גרביונים",daily:"ליקוט יומי",melange:"מלאנז׳"};
const state={user:null,page:"",waves:[],users:[],stores:[],analytics:[],imports:[],locations:[],drafts:new Map(),selectedWave:null,selectedAssign:new Set(),selectedDelete:new Set(),filters:{},busy:false,currentRequest:0};
const closed=w=>["completed","pallet_full"].includes(w.status);
const num=n=>Number(n||0).toLocaleString("he-IL");
const dateText=s=>s?new Date(s).toLocaleString("he-IL",{timeZone:"Asia/Jerusalem"}):"—";
const today=()=>new Intl.DateTimeFormat("en-CA",{timeZone:"Asia/Jerusalem",year:"numeric",month:"2-digit",day:"2-digit"}).format(new Date());
let toastTimer;
function notify(message,error=false){const toast=$("toast");toast.textContent=message;toast.classList.toggle("error",error);toast.hidden=false;clearTimeout(toastTimer);toastTimer=setTimeout(()=>toast.hidden=true,5500)}
function node(tag,props={},...children){
  const el=document.createElement(tag);
  for(const [k,v] of Object.entries(props)){
    if(k==="class")el.className=v;
    else if(k==="on")for(const [event,handler] of Object.entries(v))el.addEventListener(event,handler);
    else if(k==="dataset")Object.assign(el.dataset,v);
    else if(k==="style")Object.assign(el.style,v);
    else if(k in el)el[k]=v;
    else if(v!==undefined&&v!==null)el.setAttribute(k,String(v));
  }
  function add(v){if(Array.isArray(v))v.forEach(add);else if(v!==null&&v!==undefined&&v!==false)el.append(v instanceof Node?v:document.createTextNode(String(v)))}
  children.forEach(add);return el;
}
const div=(cls,...c)=>node("div",{class:cls},...c);
const btn=(label,handler,cls="primary",disabled=false)=>node("button",{type:"button",class:cls,disabled,on:{click:handler}},label);
const label=(text,control)=>node("label",{},text,control);
function select(options,value,handler,props={}){
  const el=node("select",props);
  options.forEach(([v,t])=>el.append(node("option",{value:String(v)},t)));
  el.value=String(value??"");
  if(handler)el.addEventListener("change",()=>handler(el.value));
  return el;
}
function input(props={}){return node("input",props)}
function status(s){return node("span",{class:"pill "+s},labels[s]||s||"—")}
function title(text,actions){return div("panel-title",node("h2",{},text),actions)}
function panel(text,...children){return div("panel",text?title(text):null,...children)}
function table(headers,rows,empty="אין נתונים להצגה"){
  const body=rows.length?rows.map(row=>node("tr",{},row.map(c=>node("td",{},c??"—")))):
    [node("tr",{},node("td",{colSpan:headers.length,class:"empty"},empty))];
  const t=node("table",{},node("thead",{},node("tr",{},headers.map(h=>node("th",{},h)))),node("tbody",{},body));
  return div("table-wrap",t);
}
function meter(percent){const p=Math.max(0,Math.min(100,Math.round(percent||0)));return div("meter-wrap",div("meter",node("div",{style:{width:p+"%"}})),node("small",{},p+"%"))}
function metrics(pairs){return div("cards",pairs.map(([n,t])=>div("card",node("strong",{},num(n)),node("span",{},t))))}
function counts(w){const a=w.items||[],total=a.reduce((s,i)=>s+i.qty,0),done=a.filter(i=>i.status!=="open").reduce((s,i)=>s+i.qty,0);return {total,done,open:total-done,percent:total?done/total*100:0}}
function group(rows,key){const groups=new Map();for(const r of rows){const k=key(r)||"לא ידוע";const g=groups.get(k)||{total:0,done:0,picked:0,missing:0};g.total+=r.qty;g.done+=r.status==="open"?0:r.qty;g.picked+=r.picked_qty||0;g.missing+=r.status==="not_found"?r.qty:0;groups.set(k,g)}return [...groups.entries()].sort((a,b)=>b[1].total-a[1].total)}
function bars(rows,key){const g=group(rows,key);if(!g.length)return div("empty","אין נתונים");const list=div("barlist");g.forEach(([k,v])=>list.append(div("barline",node("span",{},k),meter(v.total?v.done/v.total*100:0),node("span",{},num(v.done)+" / "+num(v.total)))));return list}
function summary(rows){const total=rows.reduce((s,r)=>s+r.qty,0),picked=rows.reduce((s,r)=>s+(r.picked_qty||0),0),missing=rows.filter(r=>r.status==="not_found").reduce((s,r)=>s+r.qty,0),open=rows.filter(r=>r.status==="open").reduce((s,r)=>s+r.qty,0);return metrics([[total,"יחידות בדוח"],[picked,"יחידות שלוקטו בפועל"],[open,"יחידות פתוחות"],[missing,"יחידות לא נמצא"]])}
async function api(path,{method="GET",body,form}={}){
  const options={method,credentials:"same-origin",headers:{"X-KLC-Request":"1"}};
  if(form)options.body=form;
  else if(body!==undefined){options.headers["Content-Type"]="application/json";options.body=JSON.stringify(body)}
  const res=await fetch(path,options);
  const data=await res.json().catch(()=>({error:"תשובת שרת לא תקינה."}));
  if(!res.ok){if(res.status===401&&path!=="/api/login")showLogin();throw new Error(data.error||data.message||"הפעולה נכשלה.")}
  return data;
}
function showLogin(){state.user=null;$("application").hidden=true;$("login").hidden=false;stopScanner();state.drafts.clear()}
async function start(){try{const r=await api("/api/me");if(r.user)await enter(r.user);else showLogin()}catch(e){notify(e.message,true)}}
async function enter(user){state.user=user;state.selectedWave=null;state.drafts.clear();state.filters={};state.selectedAssign.clear();state.selectedDelete.clear();$("login").hidden=true;$("application").hidden=false;
  document.body.classList.toggle("worker-mode",user.role==="worker");
  $("identity").replaceChildren(node("strong",{},user.username),node("small",{},user.role==="admin"?"מנהל":"עובד"));
  state.page=user.role==="admin"?"dashboard":"picking";renderNav();await load();
}
const adminPages=[["dashboard","דשבורד","◫"],["upload","טעינת קבצים","↑"],["assign","שיוך גלים","⇄"],["status","סטטוס גלים","◉"],["corrections","תיקוני שורות","✎"],["missing","לא נמצאו","!"],["analytics","ניתוח נתונים","▥"],["imports","קבצים וגיבויים","▤"],["users","ניהול משתמשים","♙"],["stores","חנויות","⌂"],["locations","ניהול מיקומים","⌖"]];
const workerPages=[["picking","הליקוטים שלי","◫"],["personal","ביצועים אישיים","▥"]];
function renderNav(){const nav=$("navigation");const pages=state.user.role==="admin"?adminPages:workerPages;
  nav.replaceChildren(...pages.map(([key,text,icon])=>node("button",{type:"button",class:state.page===key?"active":"",on:{click:()=>navigate(key)}},node("span",{class:"nav-icon"},icon),text)));
  $("pageTitle").textContent=pages.find(x=>x[0]===state.page)?.[1]||"KLC";
  $("dateText").textContent=new Date().toLocaleDateString("he-IL",{timeZone:"Asia/Jerusalem",weekday:"long",day:"numeric",month:"long",year:"numeric"});
}
async function navigate(page){state.page=page;renderNav();$("page").replaceChildren(div("empty","טוען נתונים…"));await load()}
function params(obj){const q=new URLSearchParams();for(const [k,v] of Object.entries(obj))if(v!==""&&v!==undefined&&v!==null)q.set(k,v);const s=q.toString();return s?"?"+s:""}
function currentFilters(page){return state.filters[page]||(state.filters[page]={})}
async function load({quiet=false}={}){
  if(!state.user)return;const requestId=++state.currentRequest,page=state.page,user=state.user;
  try{
    const jobs=[];
    if(user.role==="admin"){
      if(["dashboard","assign","status","corrections"].includes(page))jobs.push(api("/api/waves").then(x=>["waves",x]));
      if(["dashboard","assign","users","analytics","missing"].includes(page))jobs.push(api("/api/users").then(x=>["users",x]));
      if(["dashboard","analytics","missing","stores"].includes(page))jobs.push(api("/api/stores").then(x=>["stores",x]));
      if(["dashboard","analytics","missing","corrections"].includes(page)){
        const f=page==="missing"?{...currentFilters(page),status:"not_found"}:currentFilters(page);
        jobs.push(api("/api/analytics"+params(page==="corrections"?{}:f)).then(x=>["analytics",x]))
      }
      if(page==="imports")jobs.push(api("/api/imports").then(x=>["imports",x]));
      if(page==="locations"){
        const kind=currentFilters("locations").kind||"daily";
        jobs.push(api("/api/locations/"+encodeURIComponent(kind)).then(x=>["locations",x]));
      }
      if(page==="analytics"||page==="missing")jobs.push(api("/api/import-dates").then(x=>["reportDates",x]));
    }else if(page==="picking")jobs.push(api("/api/waves").then(x=>["waves",x]));
    else jobs.push(api("/api/my-performance"+params(currentFilters(page))).then(x=>["analytics",x]));
    const results=await Promise.all(jobs);
    if(requestId!==state.currentRequest||state.page!==page||state.user!==user)return;
    for(const [k,v] of results)state[k]=v;
    render();
  }catch(e){if(!quiet&&requestId===state.currentRequest){notify(e.message,true);$("page").replaceChildren(div("info",e.message))}}
}
async function mutate(path,method="POST",body,form,after){
  if(state.busy)return null;state.busy=true;
  try{const r=await api(path,{method,body,form});notify(r.message||"הפעולה בוצעה.");if(after)await after(r);else await load();return r}
  catch(e){notify(e.message,true);return null}
  finally{state.busy=false}
}
function render(){if(!state.user)return;const pages={dashboard:renderDashboard,upload:renderUpload,assign:renderAssign,status:renderStatus,corrections:renderCorrections,missing:()=>renderAnalytics(true),analytics:()=>renderAnalytics(false),imports:renderImports,users:renderUsers,stores:renderStores,locations:renderLocations,picking:renderPicking,personal:renderPersonal};
  const result=pages[state.page]?.();$("page").replaceChildren(...(Array.isArray(result)?result:[result]));}
function filterBar(page,{report=false,missing=false,personal=false}={}){
  const f=currentFilters(page), set=(k,v)=>{f[k]=v;load()};
  const controls=[];
  if(!personal){
    controls.push(label("עובד",select([["","כל העובדים"],...state.users.map(u=>[u.username,u.username])],f.worker,v=>set("worker",v))));
    controls.push(label("חנות",select([["","כל החנויות"],...state.stores.map(s=>[s.store_number,s.store_number+" "+s.store_name])],f.store,v=>set("store",v))));
    controls.push(label("סוג גל",select([["","כל הסוגים"],...Object.entries(types)],f.kind,v=>set("kind",v))));
    if(!missing)controls.push(label("סטטוס",select([["","כל הסטטוסים"],...["open","picked","alt_mix","not_found"].map(s=>[s,labels[s]])],f.status,v=>set("status",v))));
  }
  controls.push(label("תאריך ביצוע",input({type:"date",value:f.picked_date||"",on:{change:e=>set("picked_date",e.target.value)}})));
  if(report)controls.push(label("תאריך העלאת דוח",select([["","כל התאריכים"],...(state.reportDates||[]).map(d=>[d,d])],f.date,v=>set("date",v))));
  controls.push(btn("נקה סינון",()=>{state.filters[page]={};load()},"secondary small"));
  return div("toolbar",...controls)
}
function waveRows(list,actions){return list.map(w=>{const c=counts(w);return [w.wave_no,w.source_label,w.store,w.assigned_username||"לא שויך",status(w.status),num(c.total),meter(c.percent),actions?actions(w):null]})}
function renderDashboard(){
  const rows=state.analytics,active=state.waves.filter(w=>!closed(w)),unassigned=active.filter(w=>!w.assigned_to);
  return [panel(null,filterBar("dashboard")),summary(rows),div("grid2",panel("ביצוע לפי עובד",bars(rows,r=>r.picked_by||r.assigned_to||"לא שויך")),panel("ביצוע לפי חנות",bars(rows,r=>r.store))),panel("ביצוע לפי תאריך",bars(rows,r=>r.picked_at?.slice(0,10)||"טרם בוצע")),panel("גלים פתוחים ("+active.length+")",div("toolbar",node("span",{class:"tag"},unassigned.length+" ללא שיוך"),btn("לשיוך גלים",()=>navigate("assign"),"secondary small")),table(["גל","סוג","חנות","עובד","סטטוס","יחידות","טופל","פעולה"],waveRows(active,w=>btn("פרטים",()=>{state.correctionWave=w.id;navigate("corrections")},"secondary small"))))]
}
function renderUpload(){
  const filePicker=input({type:"file",multiple:true,accept:".xlsx,.xlsm"});
  const picking=node("div",{class:"upload-box"},node("h3",{},"דוחות ליקוט"),node("p",{class:"muted"},"ארבעה סוגי דוחות מזוהים לפי מבנה הקובץ. ניתן לבחור מספר קבצים."),filePicker,btn("טען דוחות",async()=>{const files=[...filePicker.files];if(!files.length)return notify("יש לבחור קובץ.",true);const fd=new FormData();files.forEach(f=>fd.append("files",f));await mutate("/api/upload/picking","POST",undefined,fd,r=>{filePicker.value="";$("uploadResults").replaceChildren(div("info",r.message),table(["קובץ","סוג","שורות","דולגו","מצב"],r.files.map(f=>[f.filename,f.label,f.rows,f.skipped,f.duplicate?"כבר יובא":"נטען"])));})}));
  function locationBox(kind,text,desc){const file=input({type:"file",accept:".xlsx,.xlsm"});return div("upload-box",node("h3",{},text),node("p",{class:"muted"},desc),file,btn("טען מיקומים",async()=>{if(!file.files[0])return notify("יש לבחור קובץ.",true);const fd=new FormData();fd.append("file",file.files[0]);await mutate("/api/upload/locations/"+kind,"POST",undefined,fd,()=>{file.value=""})},"secondary"))}
  return [panel("קליטת דוחות",picking),node("div",{id:"uploadResults"}),panel("מיקומי מחסן",locationBox("daily","דוח מיקומים","קוד פריט ← תאור / תיאור"))]
}
function workerOptions(){return [["","בחר עובד"],...state.users.filter(u=>u.role==="worker"&&u.active).map(u=>[u.id,u.username])]}
function renderAssign(){
  const available=state.waves.filter(w=>!closed(w)&&!w.assigned_to);
  const live=new Set(available.map(w=>w.id));for(const id of state.selectedAssign)if(!live.has(id))state.selectedAssign.delete(id);
  const workers=workerOptions(),bulk=select(workers,""),summaryLabel=node("span",{class:"tag"});
  const count=()=>summaryLabel.textContent=state.selectedAssign.size+" גלים נבחרו";count();
  const selectAll=input({type:"checkbox",checked:available.length>0&&available.every(w=>state.selectedAssign.has(w.id)),on:{change:e=>{available.forEach(w=>e.target.checked?state.selectedAssign.add(w.id):state.selectedAssign.delete(w.id));render()}}});
  const rows=available.map(w=>{const check=input({type:"checkbox",checked:state.selectedAssign.has(w.id),on:{change:e=>{e.target.checked?state.selectedAssign.add(w.id):state.selectedAssign.delete(w.id);count()}}}),sel=select(workers,"");return [check,w.wave_no,w.source_label,w.store,num(counts(w).total),div("actions",sel,btn("שייך",()=>sel.value?mutate("/api/assign","POST",{waveId:w.id,user_id:Number(sel.value)}):notify("בחר עובד.",true),"primary small"))]});
  return [panel(null,div("toolbar",label("שיוך מרובה",bulk),btn("שייך מסומנים",()=>{if(!bulk.value||!state.selectedAssign.size)return notify("בחר עובד וגלים.",true);mutate("/api/assign/bulk","POST",{user_id:Number(bulk.value),waveIds:[...state.selectedAssign]})}),node("label",{class:"filter-check"},selectAll,"בחר הכל"),summaryLabel)),panel("גלים זמינים לשיוך",table(["בחירה","גל","סוג","חנות","יחידות","שיוך לעובד"],rows,"אין גלים זמינים לשיוך"))]
}
function renderStatus(){
  const active=state.waves.filter(w=>!closed(w)),finished=state.waves.filter(closed);
  const filter=currentFilters("status");
  const filtered=list=>list.filter(w=>(!filter.store||w.store.includes(filter.store))&&(!filter.kind||w.source_type===filter.kind));
  const controls=div("toolbar",label("חיפוש חנות",input({value:filter.store||"",placeholder:"מספר או שם",on:{change:e=>{filter.store=e.target.value;render()}}})),label("סוג גל",select([["","כל הסוגים"],...Object.entries(types)],filter.kind,v=>{filter.kind=v;render()})),btn("מחק מסומנים",()=>{if(!state.selectedDelete.size)return notify("לא נבחרו גלים.",true);if(confirm("למחוק את "+state.selectedDelete.size+" הגלים וכל שורותיהם?"))mutate("/api/waves/bulk-delete","POST",{waveIds:[...state.selectedDelete]},undefined,async()=>{state.selectedDelete.clear();await load()})},"danger"));
  function rows(list){return filtered(list).map(w=>{const c=counts(w);return [input({type:"checkbox",checked:state.selectedDelete.has(w.id),on:{change:e=>e.target.checked?state.selectedDelete.add(w.id):state.selectedDelete.delete(w.id)}}),w.wave_no,w.source_label,w.store,w.assigned_username||"—",status(w.status),num(c.total),num(c.open),meter(c.percent),div("actions",w.assigned_to&&!closed(w)?btn("הסר שיוך",()=>{if(confirm("להסיר שיוך מהגל?"))mutate("/api/wave/unassign","POST",{waveId:w.id})},"warning small"):null,btn("פרטים",()=>{state.correctionWave=w.id;navigate("corrections")},"secondary small"),btn("מחק",()=>{if(confirm("למחוק את גל "+w.wave_no+"?"))mutate("/api/waves/"+encodeURIComponent(w.id),"DELETE")},"danger small"))]})}
  const headers=["בחירה","גל","סוג","חנות","עובד","מצב","יחידות","נותרו","טופל","פעולות"];
  return [metrics([[active.length,"גלים פתוחים"],[active.filter(w=>w.assigned_to).length,"גלים משויכים"],[active.filter(w=>!w.assigned_to).length,"ממתינים לשיוך"],[finished.length,"גלים סגורים"]]),panel(null,controls),panel("גלים ללא שיוך",table(headers,rows(active.filter(w=>!w.assigned_to)))),panel("גלים בביצוע",table(headers,rows(active.filter(w=>w.assigned_to)))),panel("גלים שהושלמו",table(headers,rows(finished)))]
}
function renderImports(){
  const file=input({type:"file",accept:".json,application/json"});
  const backup=panel("גיבוי ושחזור",div("toolbar",btn("הורד גיבוי JSON",()=>location.assign("/api/backup"),"green"),file,btn("שחזר גיבוי",async()=>{if(!file.files[0])return notify("בחר קובץ גיבוי.",true);if(!confirm("השחזור יחליף את נתוני הליקוט והמערכת מהגיבוי. המשתמשים וקודי הכניסה הקיימים יישמרו. גיבוי למצב הנוכחי יישמר בתיקיית backups. להמשיך?"))return;try{const data=JSON.parse(await file.files[0].text());await mutate("/api/restore","POST",{data,overwrite:true},undefined,()=>showLogin())}catch(e){notify("קובץ גיבוי לא תקין.",true)}},"warning")),node("p",{class:"muted"},"גיבוי מכיל נתונים ארגוניים וגיבובי קודים. שמור אותו במקום מוגן."));
  return [backup,panel("קבצים שנטענו",table(["שם קובץ","סוג","תאריך ושעה","שורות","טופלו","התקדמות","מצב","פעולה"],state.imports.map(r=>[r.filename,r.source_label,dateText(r.created_at),r.total_items,r.done_items,meter(r.percent),r.completed?status("completed"):status("open"),btn("מחק ייבוא",()=>{if(confirm("למחוק את הקובץ, את השורות שהגיעו ממנו ואת הגלים שיתרוקנו כתוצאה מהמחיקה בלבד?"))mutate("/api/imports/"+encodeURIComponent(r.id),"DELETE")},"danger small")])))]
}
function renderUsers(){
  const username=input({placeholder:"שם משתמש",maxLength:80}),code=input({placeholder:"קוד חדש",type:"password",maxLength:128}),role=select([["worker","עובד"],["admin","מנהל"]],"worker");
  const create=panel("יצירת משתמש",div("form-grid",label("שם משתמש",username),label("קוד כניסה",code),label("תפקיד",role),btn("צור משתמש",()=>mutate("/api/users","POST",{username:username.value.trim(),code:code.value,role:role.value}))));
  function edit(u){
    const name=prompt("שם משתמש:",u.username);if(name===null)return;
    const newRole=prompt("תפקיד: worker או admin",u.role);if(newRole===null)return;
    const newCode=prompt("קוד חדש (השאר ריק כדי לא לשנות):","");if(newCode===null)return;
    const body={username:name,role:newRole};if(newCode)body.code=newCode;
    mutate("/api/users/"+u.id,"PATCH",body);
  }
  // All workers, including disabled workers; no administrator can be selected.
  const workers=state.users.filter(u=>u.role==="worker");
  const workerSelect=select([["","בחר עובד למחיקה"],...workers.map(u=>[u.id,u.username+(u.active?"":" (מושבת)")])],"");
  const remove=btn("מחק עובד",async()=>{
    const worker=workers.find(u=>String(u.id)===workerSelect.value);
    if(!worker)return notify("יש לבחור עובד מתוך הרשימה.",true);
    if(!confirm("למחוק לצמיתות את העובד "+worker.username+"? השיוכים הפעילים שלו ישוחררו."))return;
    await mutate("/api/users/"+worker.id,"DELETE",{confirm_username:worker.username});
  },"danger",true);
  workerSelect.addEventListener("change",()=>{remove.disabled=!workerSelect.value});
  const deletion=panel("מחיקת עובד",div("toolbar",label("בחר עובד מתוך הרשימה",workerSelect),remove),node("p",{class:"muted"},"מנהלים אינם נכללים ברשימה ואינם ניתנים למחיקה. אפשר להשבית עובד במקום למחוק אותו."));
  const saved=panel("משתמשים שמורים ("+state.users.length+")",table(["שם משתמש","תפקיד","פעיל","נוצר","פעולות"],state.users.map(u=>[u.username,u.role==="admin"?"מנהל":"עובד",u.active?node("span",{class:"pill picked"},"פעיל"):node("span",{class:"pill not_found"},"מושבת – שמור"),dateText(u.created_at),div("actions",u.username!=="admin"?btn("ערוך",()=>edit(u),"secondary small"):null,btn("שנה קוד",()=>{const c=prompt("הזן קוד חדש:");if(c)mutate("/api/users/"+u.id,"PATCH",{code:c})},"warning small"),u.username!=="admin"?btn(u.active?"השבת":"הפעל",()=>mutate("/api/users/"+u.id,"PATCH",{active:!u.active}),"secondary small"):null)])));
  return [create,deletion,saved];
}
function renderLocations(){
  const f=currentFilters("locations"),kind=f.kind||"daily";
  const query=(f.q||"").trim().toLowerCase(),all=state.locations||[];
  const matching=all.filter(r=>!query||r.model_key.toLowerCase().includes(query)||r.location.toLowerCase().includes(query));
  const pageSize=100,maxPage=Math.max(1,Math.ceil(matching.length/pageSize)),page=Math.min(Math.max(1,f.page||1),maxPage);
  const visible=matching.slice((page-1)*pageSize,page*pageSize);
  const kindPicker=select([["daily","ליקוט יומי"],["melange","מלאנז׳"]],kind,value=>{f.kind=value;f.page=1;f.q="";load()});
  const search=input({placeholder:"חפש דגם או מיקום",value:f.q||"",on:{change:e=>{f.q=e.target.value;f.page=1;render()}}});
  const controls=div("toolbar",label("סוג מיקום",kindPicker),label("חיפוש",search),btn("נקה חיפוש",()=>{f.q="";f.page=1;render()},"secondary small"));
  const rows=visible.map(r=>[r.model_key,r.location,dateText(r.updated_at),btn("מחק מיקום",()=>{
    if(confirm("למחוק את מיקום הדגם "+r.model_key+"? שורות הליקוט יישארו, אך המיקום שלהן יעודכן."))mutate("/api/locations/"+encodeURIComponent(kind)+"/"+encodeURIComponent(r.model_key),"DELETE");
  },"danger small")]);
  return [panel("מיקומים שמורים ("+matching.length+")",controls,table(["דגם","מיקום","עודכן","פעולה"],rows,"אין מיקומים להצגה"),div("toolbar",btn("הקודם",()=>{f.page=page-1;render()},"secondary small",page===1),node("span",{},page+" / "+maxPage),btn("הבא",()=>{f.page=page+1;render()},"secondary small",page===maxPage)))];
}
function renderStores(){
  const n=input({type:"number",min:0,placeholder:"מספר חנות"}),name=input({placeholder:"שם חנות"}),area=input({placeholder:"אזור"});
  return [panel("חנות חדשה",div("form-grid",label("מספר חנות",n),label("שם חנות",name),label("אזור",area),btn("הוסף",()=>{if(n.value==="")return notify("מספר חנות חובה.",true);mutate("/api/stores","POST",{store_number:Number(n.value),store_name:name.value,store_area:area.value})}))),panel("חנויות",table(["מספר","שם","אזור","פעולות"],state.stores.map(s=>[s.store_number,s.store_name,s.store_area,div("actions",btn("ערוך",()=>{const name=prompt("שם חנות:",s.store_name);if(name===null)return;const area=prompt("אזור:",s.store_area);if(area===null)return;mutate("/api/stores/"+s.store_number,"PATCH",{store_name:name,store_area:area})},"secondary small"),btn("מחק",()=>{if(confirm("למחוק חנות "+s.store_number+"? לא ניתן למחוק חנות המקושרת לגלים."))mutate("/api/stores/"+s.store_number,"DELETE")},"danger small"))])))]
}
function analyticsTable(rows){return table(["גל","סוג","חנות","דגם","מיקס","מיקום","כמות דוח","לוקט בפועל","ברקוד","מיקס בפועל","מצב","עובד","תאריך"],rows.map(r=>[r.wave_no,r.source_label,r.store,r.model,r.mix,r.location||"—",r.qty,r.picked_qty??"—",r.picked_model||"—",r.actual_mix||"—",status(r.status),r.picked_by||r.assigned_to||"—",dateText(r.picked_at)]))}
function renderAnalytics(missing){
  const page=missing?"missing":"analytics",rows=state.analytics,f=missing?{...currentFilters(page),status:"not_found"}:currentFilters(page);
  return [panel(null,filterBar(page,{report:true,missing}),div("toolbar",btn("ייצוא לאקסל",()=>location.assign("/api/analytics/export"+params(f)),"green"))),summary(rows),div("grid2",panel("לפי עובד",bars(rows,r=>r.picked_by||r.assigned_to)),panel("לפי חנות",bars(rows,r=>r.store))),panel(missing?"שורות שלא נמצאו":"פירוט שורות ("+rows.length+")",analyticsTable(rows))]
}
function renderCorrections(){
  const sort=state.waves,filter=currentFilters("corrections");
  const matching=sort.filter(w=>(!filter.store||w.store.includes(filter.store))&&(!filter.date||w.created_at.startsWith(filter.date)));
  const chosen=matching.find(w=>w.id===state.correctionWave)||matching[0];state.correctionWave=chosen?.id;
  const selector=select(matching.length?matching.map(w=>[w.id,w.wave_no+" | "+w.store+" | "+w.source_label]):[["","אין גלים"]],chosen?.id,v=>{state.correctionWave=v;render()});
  const controls=div("toolbar",label("חיפוש חנות",input({placeholder:"מספר או שם",value:filter.store||"",on:{change:e=>{filter.store=e.target.value;render()}}})),label("תאריך יצירת גל",input({type:"date",value:filter.date||"",on:{change:e=>{filter.date=e.target.value;render()}}})),label("גל",selector));
  const rows=state.analytics.filter(r=>r.wave_id===chosen?.id);
  const tableRows=rows.map(r=>{
    const scan=["pants","tights"].includes(r.source_type),opts=["open","picked",...(scan?[]:["alt_mix"]),"not_found"];
    const st=select(opts.map(s=>[s,labels[s]]),r.status), barcode=input({type:"text",value:r.picked_model||"",placeholder:"סריקה / הקלדה",disabled:!scan||r.status!=="picked",maxLength:200}),mix=select([["","בחר"],..."ABCDEFGHIJKLMNOPQRSTUVWXYZ".split("").map(m=>[m,m])],r.actual_mix||"",null,{disabled:r.status!=="alt_mix"}),qty=input({type:"number",min:1,max:1000000,value:r.picked_qty||r.qty,disabled:!["picked","alt_mix"].includes(r.status)});
    st.addEventListener("change",()=>{barcode.disabled=!scan||st.value!=="picked";mix.disabled=st.value!=="alt_mix";qty.disabled=!["picked","alt_mix"].includes(st.value);if(barcode.disabled)barcode.value=""});
    const save=()=>mutate("/api/item/admin-correction-v28","POST",{itemId:r.item_id,status:st.value,barcode:barcode.value,actualMix:mix.value,pickedQty:qty.disabled?null:Number(qty.value)});
    barcode.addEventListener("keydown",e=>{if(e.key==="Enter"){e.preventDefault();save()}});
    return [r.model,r.mix,r.location||"—",r.qty,status(r.status),st,scan?barcode:"—",scan?"—":mix,qty,div("actions",btn("שמור",save,"primary small"),btn("מחק שורה",()=>{
      if(confirm("למחוק רק את שורת הליקוט של הדגם "+r.model+" במיקס "+r.mix+"? יתר השורות והגל יישמרו."))mutate("/api/item/"+encodeURIComponent(r.item_id),"DELETE");
    },"danger small"))]
  });
  return [panel("בחירת גל",controls),panel("תיקון שורות",table(["דגם","מיקס","מיקום","כמות דוח","סטטוס נוכחי","סטטוס חדש","ברקוד","מיקס בפועל","כמות בפועל","פעולה"],tableRows))]
}
function draft(i){if(!state.drafts.has(i.id))state.drafts.set(i.id,{barcode:i.picked_model||"",qty:i.picked_qty>0?i.picked_qty:i.qty,mix:i.actual_mix||""});return state.drafts.get(i.id)}
function renderPicking(){
  const waves=state.waves;
  if(!waves.length)return panel(null,div("empty",node("h2",{},"אין גלים משויכים"),node("p",{class:"muted"},"המנהל יוכל לשייך לך גל ליקוט חדש.")));
  const w=waves.find(w=>w.id===state.selectedWave)||waves[0];state.selectedWave=w.id;
  const next=waves[waves.indexOf(w)+1],c=counts(w),showOpen=currentFilters("picking").openOnly||false;
  const choose=select(waves.map(x=>[x.id,x.wave_no+" | "+x.store+" | "+x.source_label]),w.id,id=>{state.selectedWave=id;render()});
  const head=panel(null,div("wave-summary",label("בחר גל ליקוט",choose),node("h2",{},w.store),div("actions",node("span",{class:"tag"},w.wave_no),node("span",{class:"tag"},w.source_label),status(w.status)),meter(c.percent),metrics([[c.total,"סה״כ יחידות"],[c.done,"טופלו"],[c.open,"נותרו"],[w.items.length,"שורות"]]),next?div("info","הגל הבא: "+next.store+" · "+next.source_label+" · "+num(counts(next).total)+" יחידות"):null,div("worker-toolbar",btn("משטח מלא",()=>{if(confirm("לסגור משטח וליצור גל המשך עם השורות הפתוחות?"))mutate("/api/wave/pallet-full","POST",{waveId:w.id},undefined,async r=>{state.selectedWave=r.newWaveId;await load()})},"warning",!c.done||!c.open),btn("ליקוט הושלם – סגור משטח",()=>{if(confirm("לסגור את הגל?"))mutate("/api/wave/complete","POST",{waveId:w.id})},"green",c.open>0)),node("label",{class:"filter-check"},input({type:"checkbox",checked:showOpen,on:{change:e=>{currentFilters("picking").openOnly=e.target.checked;render()}}}),"הצג רק שורות פתוחות")));
  const scan=["pants","tights"].includes(w.source_type);
  const list=w.items.filter(i=>!showOpen||i.status==="open").map(i=>{
    const d=draft(i),barcode=input({type:"text",inputMode:"numeric",placeholder:"הקלד או סרוק ברקוד",value:d.barcode,maxLength:200,on:{input:e=>d.barcode=e.target.value}}),qty=input({type:"number",inputMode:"numeric",min:1,max:1000000,value:d.qty,on:{input:e=>d.qty=e.target.value}}),mix=select([["","בחר מיקס"],..."ABCDEFGHIJKLMNOPQRSTUVWXYZ".split("").map(v=>[v,v])],d.mix,v=>d.mix=v);
    const save=async s=>{
      if(s==="picked"&&scan&&!d.barcode.trim()){notify("יש לסרוק או להקליד ברקוד.",true);barcode.focus();return}
      if(s==="alt_mix"&&!d.mix){notify("יש לבחור מיקס בפועל.",true);mix.focus();return}
      await mutate("/api/item/status","POST",{itemId:i.id,status:s,barcode:d.barcode,actualMix:d.mix,pickedQty:["picked","alt_mix"].includes(s)?Number(d.qty):null},undefined,async()=>{state.drafts.delete(i.id);await load()});
    };
    return div("pick-card "+i.status,
      div("pick-top",
        div("pick-location-block",
          node("div",{class:"pick-field-label"},"מיקום"),
          node("div",{class:"pick-location"+(i.location?"":" no-location"),dir:"auto"},i.location||"ללא מיקום")),
        status(i.status)),
      div("pick-model-block",
        node("div",{class:"pick-field-label"},"מספר דגם"),
        node("div",{class:"pick-model",dir:"auto"},i.model)),
      div("pick-details",
        div("pick-detail",node("span",{class:"pick-field-label"},"מיקס / מידה"),node("strong",{dir:"auto"},i.mix)),
        div("pick-detail",node("span",{class:"pick-field-label"},"כמות בדוח"),node("strong",{},num(i.qty)))),
      (i.picked_model||i.picked_qty!==null&&i.picked_qty!==undefined)?
        div("pick-meta",i.picked_model?node("span",{},"ברקוד: "+i.picked_model):null,
          i.picked_qty!==null&&i.picked_qty!==undefined?node("span",{},"לוקטו: "+i.picked_qty):null):null,
      scan?div("scan-row",label("ברקוד / דגם שלוקט",barcode),
        btn("סרוק",()=>openScanner(value=>{d.barcode=value;barcode.value=value}),"secondary")):null,
      div("pick-qty",node("span",{},"כמות ליקוט"),label("יחידות",qty)),
      div("pick-actions",
        btn("לוקט",()=>save("picked"),"green"),
        btn(scan?"אין מלאי":"לא נמצא",()=>save("not_found"),"danger"),
        scan?null:div("alt-row",mix,btn("לוקט מיקס אחר",()=>save("alt_mix"),"warning")),
        btn("ביטול סימון",()=>save("open"),"secondary pick-reset",i.status==="open")))
  });
  return [head,list.length?div("picking-list",list):panel(null,div("empty","אין שורות להצגה. כל השורות טופלו."))]
}
function renderPersonal(){
  const rows=state.analytics;
  return [panel(null,filterBar("personal",{personal:true})),summary(rows),div("grid2",panel("ביצוע לפי חנות",bars(rows,r=>r.store)),panel("אחוז ביצוע יומי",bars(rows,r=>r.picked_at?.slice(0,10)||"לא בוצע"))),panel("הגלים שלי",analyticsTable(rows))]
}
let stream=null,scanTimer=null,scanRun=0;
async function openScanner(onRead){
  if(state.user?.role!=="worker")return;
  if(!navigator.mediaDevices?.getUserMedia||!("BarcodeDetector" in window)){notify("סריקת מצלמה אינה נתמכת בדפדפן זה. אפשר להזין ברקוד ידנית.",true);return}
  stopScanner();const active=++scanRun,dialog=$("scanDialog");dialog.showModal();
  try{
    const detector=new BarcodeDetector();
    const camera=await navigator.mediaDevices.getUserMedia({video:{facingMode:{ideal:"environment"}},audio:false});
    if(active!==scanRun||!dialog.open){camera.getTracks().forEach(t=>t.stop());return}
    stream=camera;$("scanVideo").srcObject=stream;await $("scanVideo").play();
    async function loop(){if(active!==scanRun||!stream)return;try{const result=await detector.detect($("scanVideo"));if(active!==scanRun)return;if(result[0]?.rawValue){onRead(result[0].rawValue);stopScanner();notify("הברקוד נקלט.");return}}catch(e){}if(active===scanRun)scanTimer=setTimeout(loop,180)}
    loop()
  }catch(e){stopScanner();notify("לא ניתן להפעיל מצלמה. בדוק הרשאה או הקלד ברקוד.",true)}
}
function stopScanner(){scanRun++;clearTimeout(scanTimer);if(stream){stream.getTracks().forEach(t=>t.stop());stream=null}const video=$("scanVideo");if(video)video.srcObject=null;if($("scanDialog")?.open)$("scanDialog").close()}
$("closeScanner").addEventListener("click",stopScanner);$("scanDialog").addEventListener("cancel",e=>{e.preventDefault();stopScanner()});
$("loginForm").addEventListener("submit",async e=>{e.preventDefault();const f=e.currentTarget,button=f.querySelector("button");button.disabled=true;$("loginError").textContent="";try{const r=await api("/api/login",{method:"POST",body:{username:f.elements.username.value,code:f.elements.code.value}});f.elements.code.value="";await enter(r.user);notify(r.message)}catch(e){$("loginError").textContent=e.message}finally{button.disabled=false}});
$("logout").addEventListener("click",async()=>{try{await api("/api/logout",{method:"POST"});showLogin()}catch(e){notify(e.message,true)}});
$("refresh").addEventListener("click",()=>load());
setInterval(()=>{if(state.user&&!state.busy&&!document.hidden&&["dashboard","status","assign","picking"].includes(state.page)&&!["INPUT","SELECT","TEXTAREA"].includes(document.activeElement?.tagName)&&!$("scanDialog").open)load({quiet:true})},12000);
window.addEventListener("pagehide",stopScanner);start();
