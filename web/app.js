"use strict";
const paths = {
 grid:'<rect x="3" y="3" width="7" height="7" rx="1.5"/><rect x="14" y="3" width="7" height="7" rx="1.5"/><rect x="3" y="14" width="7" height="7" rx="1.5"/><rect x="14" y="14" width="7" height="7" rx="1.5"/>',
 upload:'<path d="M12 16V3m-5 5 5-5 5 5M4 15v5h16v-5"/>',
 file:'<path d="M6 3h8l5 5v13H6zM14 3v6h5M9 13h7m-7 4h7"/>',
 book:'<path d="M12 6c-3-3-6-3-9-2v14c4-1 6 0 9 2 3-2 5-3 9-2V4c-3-1-6-1-9 2zm0 0v14"/>',
 database:'<ellipse cx="12" cy="5" rx="8" ry="3"/><path d="M4 5v14c0 4 16 4 16 0V5M4 12c0 4 16 4 16 0"/>',
 check:'<path d="m4 12 5 5L20 6"/>',
 layers:'<path d="m12 3 9 5-9 5-9-5 9-5zm-9 9 9 5 9-5m-18 5 9 5 9-5"/>',
 map:'<rect x="2" y="4" width="7" height="6" rx="1"/><rect x="15" y="14" width="7" height="6" rx="1"/><path d="M9 7h5a4 4 0 0 1 4 4v3"/>',
 spark:'<path d="m12 2 2.5 7.5L22 12l-7.5 2.5L12 22l-2.5-7.5L2 12l7.5-2.5L12 2z"/>',
 arrow:'<path d="M4 12h15m-6-6 6 6-6 6"/>',
 download:'<path d="M12 3v13m-5-5 5 5 5-5M4 17v4h16v-4"/>'
};
const icon = name => '<svg class="icon" viewBox="0 0 24 24" aria-hidden="true">'+(paths[name]||'')+'</svg>';
const esc = value => String(value ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const $ = s => document.querySelector(s);
const labels = {overview:"Overview",import:"Import & map",invoices:"Invoices",guide:"Integration guide",studio:"Mapping studio",operations:"Release console"};
let state = {invoices:[],stats:{},fields:[],line_fields:[],ai_available:false};
let view = "overview", draft = null, stage = 1, preview = null, search = "";
let toastTimer;
function toast(message){const el=$("#toast");el.textContent=message;el.classList.add("show");clearTimeout(toastTimer);toastTimer=setTimeout(()=>el.classList.remove("show"),3500);}
async function api(path, body){
 const res=await fetch(path,body===undefined?{}:{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body)});
 const data=await res.json();if(!res.ok)throw Error(data.error||data.detail||"Request failed");return data;
}
async function refresh(){state=await api("/api/state");}
function navigate(next){
 view=next; document.querySelectorAll(".nav").forEach(b=>{b.classList.toggle("active",b.dataset.view===next);b.setAttribute("aria-current",b.dataset.view===next?"page":"false");});
 $("#crumb").textContent=labels[next];render();
}
function heading(title,sub,action=""){return '<div class="heading"><div><div class="eyebrow">E-invoicing workspace</div><h1>'+title+'</h1><p class="subtitle">'+sub+'</p></div>'+action+'</div>';}
function button(label,action,ico="arrow",cls=""){return '<button class="btn '+cls+'" data-action="'+action+'">'+icon(ico)+label+'</button>';}
function badge(valid){return '<span class="badge '+(valid?'':'invalid')+'">'+(valid?'Validated':'Needs review')+'</span>';}
function table(rows){
 if(!rows.length)return '<div class="empty">No invoices found.</div>';
 return '<div class="table-wrap"><table><thead><tr><th>Invoice</th><th>Buyer</th><th>Amount</th><th>Status</th><th></th></tr></thead><tbody>'+
 rows.map(r=>'<tr><td><strong>'+esc(r.invoice.invoice_number||"Unnumbered")+'</strong><br><span class="muted">'+esc(r.invoice.issue_date||"—")+'</span></td><td>'+esc(r.invoice.buyer?.name||"—")+'</td><td>'+esc(r.invoice.currency||"")+' '+esc(r.totals.gross||"—")+'</td><td>'+badge(!r.errors.length)+'</td><td><button class="linkbtn" data-detail="'+r.id+'">View</button></td></tr>').join("")+'</tbody></table></div>';
}
function overview(){
 const metrics=[["Invoices processed",state.stats.invoices,"Stored in workspace","file",""],["Validated",state.stats.valid,"Ready for export","check","teal"],["Import runs",state.stats.runs,"Source batches","layers","purple"]];
 return heading("Workspace overview","Transform source records into structured electronic invoices.")+
 '<section class="hero"><svg class="hero-art" viewBox="0 0 300 190" aria-hidden="true"><g fill="none" stroke="#80afff" stroke-width="1.2"><path d="M50 142 172 20l105 105-122 122z"/><path d="m27 119 122-122 105 105-122 122z"/><path d="m78 105 74-74 68 68-74 74zM93 105l58-58m-43 74 58-58m-43 74 58-58"/><circle cx="245" cy="43" r="5"/><circle cx="49" cy="157" r="4"/></g></svg><div class="hero-content"><div class="eyebrow">Source to invoice</div><h2>Build your next invoice batch</h2><p>Upload source data, review field mappings, validate records and export invoices in your preferred format.</p>'+button("Import source data","start","upload","light")+'</div></section>'+
 '<div class="metrics">'+metrics.map(m=>'<div class="metric"><div><div class="metric-label">'+m[0]+'</div><div class="metric-value">'+(m[1]??0)+'</div><div class="metric-note">'+m[2]+'</div></div><div class="metric-icon '+m[4]+'">'+icon(m[3])+'</div></div>').join("")+'</div>'+
 '<section class="card"><div class="card-head"><div><h2>Processing workflow</h2><p>Four steps from source data to export</p></div></div><div class="steps">'+
 [["upload","Ingest","Upload CSV or JSON"],["map","Map","Match source fields"],["check","Validate","Review totals and errors"],["download","Export","PDF, JSON or UBL XML"]].map((s,i)=>'<div class="step"><div class="step-top">'+icon(s[0])+'<span class="step-num">0'+(i+1)+'</span></div><h3>'+s[1]+'</h3><p>'+s[2]+'</p></div>').join("")+'</div></section>'+
 '<section class="card"><div class="card-head"><div><h2>Recent invoices</h2><p>Latest processed records</p></div><button class="linkbtn" data-action="all">View all '+icon("arrow")+'</button></div>'+table(state.invoices.slice(0,5))+'</section>';
}
function invoices(){
 const rows=state.invoices.filter(r=>JSON.stringify(r.invoice).toLowerCase().includes(search.toLowerCase()));
 return heading("Invoices","Review processed invoices and download exports.",button("New import","start","upload"))+
 '<section class="card"><div class="card-head"><h2>Invoice register</h2><input class="search" id="search" placeholder="Search invoices" aria-label="Search invoices" value="'+esc(search)+'"></div><div id="results">'+table(rows)+'</div></section>';
}
function pills(){return '<div class="wizard">'+["Source","Mapping","Preview"].map((s,i)=>'<span class="pill '+(stage===i+1?"current":"")+'">'+(i+1)+' · '+s+'</span>').join("")+'</div>';}
function sourceView(){
 return heading("Import & map","Ingest source records and create a validated invoice batch.")+pills()+
 '<section class="card panel"><h2>Choose a source document</h2><p class="muted">Upload a CSV or JSON file, up to 4 MB. JSON may contain an object or an array of records.</p>'+
 '<div class="drop" id="drop">'+icon("upload")+'<h3>Drop your file here</h3><p>or browse your device</p><label class="btn secondary" for="source-file">Choose file</label><input id="source-file" type="file" accept=".csv,.json" hidden></div>'+
 '<div class="actions">'+button("Try example data","example","spark","secondary")+'</div></section>'+
 '<section class="card panel"><h2>Database ingestion</h2><p class="muted">For SQLite source tables, run the batch importer from the command line. The integration guide includes the command.</p><div class="actions">'+button("Integration guide","guide","book","secondary")+'</div></section>';
}
function options(keys,selected){return '<option value="">— Unmapped —</option>'+keys.map(k=>'<option value="'+esc(k)+'" '+(k===selected?'selected':'')+'>'+esc(k)+'</option>').join("");}
function mappingView(){
 const fields=state.fields.filter(f=>f!=="lines");
 return heading("Import & map","Review suggested field matches before processing.")+pills()+
 '<section class="card panel"><div class="card-head"><div><h2>Field mapping</h2><p>'+esc(draft.name)+' · '+draft.info.record_count+' source rows</p></div></div>'+
 '<div class="notice">Local suggestions are based on field names. Review every mapping before importing.</div>'+
 '<div class="actions"><label class="btn secondary" for="map-file">'+icon("upload")+'Load mapping document</label><input hidden id="map-file" type="file" accept=".json,.csv">'+
 (state.ai_available?button("Suggest with AI","ai","spark","secondary"):"")+'</div>'+
 '<div class="section-title">Invoice fields</div><div class="mapping-grid">'+fields.map(f=>'<label class="field">'+esc(f)+'<select data-map="'+esc(f)+'">'+options(draft.info.keys,draft.mapping[f])+'</select></label>').join("")+
 '<label class="field">Line items array (JSON only)<select data-map="lines">'+options(draft.info.keys,draft.mapping.lines)+'</select></label></div>'+
 '<div class="section-title">Line item fields</div><p class="muted">For flat CSV rows, match columns below. For nested JSON, match fields inside each line item.</p>'+
 '<div class="mapping-grid">'+state.line_fields.map(f=>'<label class="field">'+esc(f)+'<select data-line="'+esc(f)+'">'+options(draft.info.line_keys,draft.lines[f])+'</select></label>').join("")+'</div>'+
 '<div class="actions">'+button("Change source","reset","upload","secondary")+button("Validate preview","preview","check")+'</div></section>';
}
function previewView(){
 return heading("Import & map","Review validation results before saving the batch.")+pills()+
 '<section class="card panel"><h2>Validation preview</h2><p class="muted">'+preview.count+' invoices · '+preview.valid+' valid · '+(preview.count-preview.valid)+' need review</p>'+
 (preview.count>20?'<div class="notice">Showing the first 20 invoices.</div>':"")+
 preview.results.map(r=>'<div class="notice '+(r.errors.length?'error':'')+'"><strong>'+esc(r.invoice.invoice_number||"Unnumbered")+'</strong> · '+(r.errors.length?esc(r.errors.join("; ")):esc((r.invoice.currency||"")+' '+(r.totals.gross||""))+' · Validated')+'</div>').join("")+
 '<details><summary>View structured JSON</summary><pre>'+esc(JSON.stringify(preview.results.map(r=>r.invoice),null,2))+'</pre></details>'+
 '<div class="actions">'+button("Edit mapping","back","map","secondary")+button("Save batch","save","database")+'</div></section>';
}
function guide(){
 return heading("Integration guide","Connect source systems and configure export workflows.")+
 '<section class="card panel"><h2>Upload workflow</h2><ol class="guide-list"><li>Upload a CSV with one line item per row, or JSON records with optional nested line arrays.</li><li>Map source fields to invoice fields. Upload a mapping JSON with <code>mapping</code> and <code>line_mapping</code> objects, or CSV with <code>target,source</code> columns. Prefix line targets with <code>lines.</code>.</li><li>Preview validation and save the batch. Open a validated invoice to export PDF, JSON or basic UBL XML.</li></ol></section>'+
 '<section class="card panel"><h2>SQLite ETL</h2><p class="muted">Read a source table in read-only mode and persist mapped invoices to the workspace database.</p><pre>python -m invoice_bridge.etl --source source.sqlite --table invoice_rows --mapping examples/mapping.json --db data/invoices.sqlite</pre></section>'+
 '<section class="card panel"><h2>AI-assisted mapping</h2><p class="muted">Set INVOICE_AI_URL, INVOICE_AI_MODEL and optionally INVOICE_AI_KEY before starting the server. The configured OpenAI-compatible endpoint receives field names only when you select Suggest with AI. Review all suggestions.</p><div class="notice">UBL XML is a basic export. Check jurisdiction-specific mandates and validate against the required schema and business rules before submission.</div></section>';
}
function render(){
 $("#main").innerHTML=view==="overview"?overview():view==="invoices"?invoices():view==="guide"?guide():view==="operations"?opsView():view==="studio"?studioView():stage===1?sourceView():stage===2?mappingView():previewView();
 if(view==="import"&&stage===1)bindDrop();
}
function bindDrop(){
 const drop=$("#drop");
 for(const e of ["dragenter","dragover"])drop.addEventListener(e,ev=>{ev.preventDefault();drop.classList.add("over");});
 for(const e of ["dragleave","drop"])drop.addEventListener(e,ev=>{ev.preventDefault();drop.classList.remove("over");});
 drop.addEventListener("drop",ev=>{if(ev.dataTransfer.files[0])loadFile(ev.dataTransfer.files[0]).catch(e=>toast(e.message));});
}
async function loadSource(source){
 const info=await api("/api/inspect",{content:source.content,kind:source.kind});
 draft={...source,info,mapping:info.mapping,lines:info.line_mapping};stage=2;render();
}
async function loadFile(file){
 const kind=file.name.split(".").pop().toLowerCase();
 if(!["csv","json"].includes(kind)||file.size>4*1024*1024)throw Error("Choose a CSV or JSON file under 4 MB.");
 await loadSource({name:file.name,kind,content:await file.text()});
}
function payload(){return {name:draft.name,kind:draft.kind,content:draft.content,mapping:draft.mapping,line_mapping:draft.lines};}
function detail(id){
 const r=state.invoices.find(x=>x.id===id);if(!r)return;
 const inv=r.invoice;
 $("#detail-content").innerHTML='<div class="detail-head"><h2>'+esc(inv.invoice_number||"Invoice")+'</h2><button class="close" data-action="close" aria-label="Close">×</button></div>'+
 '<p class="muted">'+esc(r.source)+' · '+esc(inv.issue_date)+'</p><p>'+badge(!r.errors.length)+'</p>'+
 (r.errors.length?'<div class="notice error">'+esc(r.errors.join("; "))+'</div>':"")+
 '<pre>'+esc(JSON.stringify(inv,null,2))+'</pre><h3>Export invoice</h3><div class="actions">'+
 (r.errors.length?'<a class="btn secondary" href="/api/invoices/'+id+'/json">JSON</a>':
 ["pdf","json","xml"].map(f=>'<a class="btn secondary" href="/api/invoices/'+id+'/'+f+'">'+icon("download")+(f==="xml"?"UBL XML":f.toUpperCase())+'</a>').join(""))+'</div>';
 $("#detail").showModal();
}
async function act(action){
 if(action==="start"||action==="reset"){draft=null;preview=null;stage=1;navigate("import");}
 else if(action==="all")navigate("invoices");
 else if(action==="guide")navigate("guide");
 else if(action==="example"){const ex=await api("/api/example");await loadSource(ex);}
 else if(action==="preview"){preview=await api("/api/preview",payload());stage=3;render();}
 else if(action==="back"){stage=2;render();}
 else if(action==="save"){const result=await api("/api/run",payload());await refresh();stage=1;draft=null;navigate("invoices");toast("Saved "+result.count+" invoices.");}
 else if(action==="ai"){const result=await api("/api/ai-suggest",{keys:draft.info.keys});draft.mapping=result.mapping;render();toast("AI suggestions loaded. Review before saving.");}
 else if(action==="close")$("#detail").close();
}
document.addEventListener("click",ev=>{
 const nav=ev.target.closest("[data-view]");if(nav){if(nav.dataset.view==="import"&&view!=="import"){stage=1;draft=null;}navigate(nav.dataset.view);return;}
 const action=ev.target.closest("[data-action]");if(action){act(action.dataset.action).catch(e=>toast(e.message));return;}
 const d=ev.target.closest("[data-detail]");if(d)detail(Number(d.dataset.detail));
});
document.addEventListener("change",ev=>{
 const el=ev.target;
 if(el.dataset.map&&draft)draft.mapping[el.dataset.map]=el.value;
 if(el.dataset.line&&draft)draft.lines[el.dataset.line]=el.value;
 if(el.id==="source-file"&&el.files[0])loadFile(el.files[0]).catch(e=>toast(e.message));
 if(el.id==="map-file"&&el.files[0]){
  const f=el.files[0];(async()=>{if(f.size>1000000)throw Error("Mapping file too large.");
   const config=await api("/api/mapping",{kind:f.name.split(".").pop().toLowerCase(),content:await f.text()});
   if(!config.mapping||typeof config.mapping!=="object")throw Error("Mapping document needs a mapping object.");
   draft.mapping=config.mapping;draft.lines=config.line_mapping||{};render();toast("Mapping loaded.");})().catch(e=>toast(e.message));
 }
});
document.addEventListener("input",ev=>{if(ev.target.id==="search"){search=ev.target.value;$("#results").innerHTML=table(state.invoices.filter(r=>JSON.stringify(r.invoice).toLowerCase().includes(search.toLowerCase())));}});
document.querySelectorAll("[data-icon]").forEach(el=>el.innerHTML=icon(el.dataset.icon));
if (!window.PRODUCTION) refresh().then(render).catch(e=>{$("#main").textContent="Unable to load workspace: "+e.message;});
