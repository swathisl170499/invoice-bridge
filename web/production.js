"use strict";
window.PRODUCTION = true;
const nativeFetch = window.fetch.bind(window);
window.fetch = async (...args) => {
 const response = await nativeFetch(...args);
 if (response.status===401 && !String(args[0]).includes("/api/session")) showLogin();
 return response;
};
const ops = {tab:"release",me:null,specs:[],builds:[],models:[],catalog:null,selected:"",report:null,
 name:"Source system",country:"DE",profile:"custom",mapping:"[]",source:"",mode:"xml",rules:"[]",cases:"[]",xsd:"",xml:"",key:"",result:"",modelId:"",observations:"",amount:"",currency:"INR",audit:[]};
let loginDialog;
function showLogin(){
 if(loginDialog?.open)return;
 if(!loginDialog){
  loginDialog=document.createElement("dialog");
  loginDialog.innerHTML='<h2>Sign in to Invoice Bridge</h2><p class="muted">Enter your assigned access key.</p><form id="login-form"><label class="field">Access key<input class="search" type="password" id="login-key" autocomplete="current-password" required></label><p id="login-error" role="alert"></p><div class="actions"><button class="btn" type="submit">Sign in</button></div></form>';
  document.body.append(loginDialog);
  loginDialog.addEventListener("cancel",e=>e.preventDefault());
  loginDialog.querySelector("form").addEventListener("submit",async e=>{
   e.preventDefault();
   const input=loginDialog.querySelector("input"),err=loginDialog.querySelector("#login-error");
   const res=await nativeFetch("/api/session",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({token:input.value})});
   input.value="";
   if(!res.ok){err.textContent="Sign-in failed. Check your access key or try later.";return;}
   loginDialog.close(); location.reload();
  });
 }
 loginDialog.showModal();
}
async function opsLoad(){
 try{
  ops.me=await api("/api/me");
  [ops.specs,ops.builds,ops.models]=await Promise.all([api("/api/specs"),api("/api/builds"),api("/api/models")]);
  ops.catalog=await api("/api/catalog?country="+encodeURIComponent(ops.country));
  if(!ops.selected&&ops.specs.length)ops.selected=ops.specs[0].id;
  navigate("operations");
 }catch(e){if(!loginDialog?.open)toast(e.message);}
}
function fileBase64(file){return new Promise((resolve,reject)=>{const reader=new FileReader();reader.onload=()=>resolve(String(reader.result).split(",")[1]);reader.onerror=reject;reader.readAsDataURL(file);});}
function pretty(x){return JSON.stringify(x,null,2);}
function editor(id,label,value,rows=7){return '<label class="field">'+label+'<textarea class="code-input" id="'+id+'" rows="'+rows+'" spellcheck="false">'+esc(value)+'</textarea></label>';}
function opsButton(id,label,disabled=false){return '<button class="btn secondary" id="'+id+'" '+(disabled?"disabled":"")+'>'+label+'</button>';}
function opsView(){
 const tabs=[["release","Release engine"],["catalog","Peppol catalog"],["model","Prediction lab"],["audit","Audit"]];
 return heading("Release console","Design, test, approve and build invoice artifacts.",ops.me?'<span class="badge">'+esc(ops.me.principal)+' · '+esc(ops.me.role)+'</span>':"")+
 '<div class="actions ops-tabs">'+tabs.map(([id,label])=>'<button class="btn '+(ops.tab===id?"":"secondary")+'" data-ops-tab="'+id+'">'+label+'</button>').join("")+
 '<button class="linkbtn" id="ops-logout">Sign out</button></div>'+
 (ops.tab==="release"?releaseView():ops.tab==="catalog"?catalogView():ops.tab==="model"?modelView():auditView());
}
function releaseView(){
 return '<section class="card panel"><h2>1 · Specification</h2><p class="muted">Create an immutable revision from Excel requirements or edit the example. Include both passing and failing scenarios.</p>'+
 '<div class="actions">'+opsButton("ops-example","Load example")+'<label class="btn secondary" for="ops-xlsx">Import XLSX / CSV</label><input hidden id="ops-xlsx" type="file" accept=".xlsx,.csv">'+
 '<label class="btn secondary" for="ops-xsd">Load XSD</label><input hidden id="ops-xsd" type="file" accept=".xsd"></div>'+
 '<div class="mapping-grid"><label class="field">Specification name<input class="search" id="ops-name" value="'+esc(ops.name)+'"></label>'+
 '<label class="field">Supplier country reference<input class="search" id="ops-country" maxlength="2" value="'+esc(ops.country)+'"></label></div>'+
 '<label class="field">Validation profile<select class="search" id="ops-profile"><option value="custom" '+(ops.profile==="custom"?"selected":"")+'>Custom rules</option><option value="peppol-bis-3" '+(ops.profile==="peppol-bis-3"?"selected":"")+'>Peppol BIS 3 (configured artifacts)</option></select></label><p class="section-title">Field rules</p>'+editor("ops-rules","Rules JSON",ops.rules)+
 editor("ops-cases","Scenario JSON",ops.cases)+
 editor("ops-mapping","Source-to-XML mapping JSON (optional)",ops.mapping)+
 (ops.xsd?'<p class="notice">Standalone XSD loaded.</p>':"")+
 '<div class="actions">'+opsButton("ops-create","Save new revision")+'</div></section>'+
 '<section class="card panel"><h2>2 · Test and approve</h2><p class="muted">Run the saved scenario suite. A different approver must approve a passing revision.</p>'+
 '<label class="field">Saved revision<select id="ops-spec" class="search"><option value="">Select a revision</option>'+
 ops.specs.map(s=>'<option value="'+esc(s.id)+'" '+(s.id===ops.selected?"selected":"")+'>'+esc(s.name)+' · '+esc(s.id.slice(0,8))+' · '+(s.approved_by?"Approved":"Draft")+'</option>').join("")+'</select></label>'+
 '<div class="actions">'+opsButton("ops-test","Run scenarios",!ops.selected)+opsButton("ops-approve","Approve revision",!ops.selected)+'</div>'+
 (ops.report?'<pre>'+esc(pretty(ops.report))+'</pre>':"")+'</section>'+
 '<section class="card panel"><h2>3 · Build artifacts</h2><p class="muted">Build only from an approved, tested revision. Successful builds contain XML, validation evidence and a PDF specification.</p>'+
 '<div class="actions"><label class="btn secondary" for="ops-xml-file">Upload source XML</label><input hidden id="ops-xml-file" type="file" accept=".xml"></div>'+
 '<label class="field">Build input<select class="search" id="ops-mode"><option value="xml" '+(ops.mode==="xml"?"selected":"")+'>XML</option><option value="source" '+(ops.mode==="source"?"selected":"")+'>Source JSON</option></select></label>'+
 editor("ops-xml","Source XML",ops.xml,8)+
 editor("ops-source","Source JSON",ops.source,8)+
 '<label class="field">Idempotency key<input class="search" id="ops-key" value="'+esc(ops.key)+'" placeholder="Unique key for this build"></label>'+
 '<div class="actions">'+opsButton("ops-preview","Preview source mapping",!ops.selected)+opsButton("ops-build","Run build",!ops.selected)+opsButton("ops-new-key","New key")+'</div>'+
 (ops.result?'<pre>'+esc(ops.result)+'</pre>':"")+'</section>'+
 '<section class="card panel"><h2>Build history</h2>'+ (ops.builds.length?ops.builds.map(b=>'<div class="notice"><strong>'+esc(b.id.slice(0,8))+'</strong> · '+esc(new Date(b.created*1000).toLocaleString())+
 '<div class="actions">'+(b.files||[]).map(f=>'<a class="btn secondary" href="/api/builds/'+esc(b.id)+'/files/'+f+'">'+esc(f)+'</a>').join("")+'</div></div>').join(""):'<p class="muted">No builds yet.</p>')+'</section>';
}
function catalogView(){
 const c=ops.catalog;if(!c)return "";
 return '<section class="card panel"><h2>Peppol reference catalog</h2><p class="muted">Curated UBL paths. Country links describe applicability and require review. Source-system PUF paths remain organization-specific.</p>'+
 '<div class="actions"><select class="search" id="ops-country-select"><option>DE</option><option>SE</option><option>NO</option><option>Other</option></select>'+opsButton("ops-country-load","Load country references")+'</div>'+
 '<p><a href="'+esc(c.national_rules)+'" target="_blank" rel="noopener noreferrer">Official national rule methodology</a></p>'+
 c.country_rules.map(r=>'<div class="notice"><a href="'+esc(r.source)+'" target="_blank" rel="noopener noreferrer">'+esc(r.id)+'</a> · '+esc(r.description)+'</div>').join("")+
 '<div class="table-wrap"><table><thead><tr><th>Term</th><th>UBL path</th><th></th></tr></thead><tbody>'+
 c.terms.map((t,i)=>'<tr><td>'+esc(t.id)+' · '+esc(t.field)+'</td><td>'+esc(t.path)+'</td><td><button class="linkbtn" data-add-term="'+i+'">Add draft rule</button></td></tr>').join("")+
 '</tbody></table></div><p><a href="https://docs.peppol.eu/poacc/billing/3.0/syntax/ubl-invoice/tree/" target="_blank" rel="noopener noreferrer">Official syntax tree</a></p></section>';
}
function modelView(){
 return '<section class="card panel"><h2>Amount anomaly model</h2><p class="muted">Train a median/MAD baseline per currency. The last 20% is held out. Scores are review signals.</p>'+
 editor("ops-observations","Historical observations JSON",ops.observations||pretty(Array.from({length:10},(_,i)=>({currency:"INR",amount:1000+i*10}))))+
 '<div class="actions">'+opsButton("ops-train","Train model")+'</div></section>'+
 '<section class="card panel"><h2>Score observation</h2><label class="field">Model<select class="search" id="ops-model">'+ops.models.map(m=>'<option value="'+esc(m.id)+'">'+esc(m.document.currency)+' · '+esc(m.id.slice(0,8))+'</option>').join("")+'</select></label>'+
 '<div class="mapping-grid"><label class="field">Amount<input class="search" id="ops-amount" value="'+esc(ops.amount)+'"></label><label class="field">Currency<input class="search" id="ops-currency" value="'+esc(ops.currency)+'"></label></div>'+
 '<div class="actions">'+opsButton("ops-score","Score",!ops.models.length)+'</div></section>'+
 (ops.result?'<pre>'+esc(ops.result)+'</pre>':"");
}
function auditView(){return '<section class="card panel"><h2>Audit events</h2><p class="muted">Admin access is required.</p>'+opsButton("ops-audit","Refresh audit")+
 '<pre>'+esc(pretty(ops.audit))+'</pre></section>';}
function captureOps(){
 for(const [id,key] of Object.entries({"ops-name":"name","ops-country":"country","ops-profile":"profile","ops-mapping":"mapping","ops-source":"source","ops-mode":"mode","ops-rules":"rules","ops-cases":"cases","ops-xml":"xml","ops-key":"key","ops-spec":"selected","ops-model":"modelId","ops-amount":"amount","ops-currency":"currency","ops-observations":"observations"})){
  const el=document.getElementById(id);if(el)ops[key]=el.value;
 }
}
async function opsAction(id){
 captureOps();
 if(id==="ops-logout"){await fetch("/api/session",{method:"DELETE"});location.reload();return;}
 if(id==="ops-example"){
  const ex=await api("/api/examples/release");ops.name=ex.name;ops.rules=pretty(ex.rules);ops.xml=ex.xml;
  ops.cases=pretty(ex.cases);ops.mapping=pretty(ex.source_mapping);ops.source=pretty(ex.source);ops.profile="custom";ops.xsd="";ops.report=null;
 }else if(id==="ops-create"){
  const r=await api("/api/specs",{name:ops.name,country:ops.country,profile:ops.profile,source_mapping:JSON.parse(ops.mapping),rules:JSON.parse(ops.rules),cases:JSON.parse(ops.cases),xsd:ops.xsd});
  ops.selected=r.id;ops.specs=await api("/api/specs");ops.report=null;toast("Revision saved.");
 }else if(id==="ops-test"){
  ops.report=await api("/api/specs/"+ops.selected+"/test",{});toast(ops.report.passed?"Scenarios passed.":"Scenario mismatch.");
 }else if(id==="ops-approve"){
  await api("/api/specs/"+ops.selected+"/approve",{});ops.specs=await api("/api/specs");toast("Revision approved.");
 }else if(id==="ops-preview"){
  const r=await api("/api/specs/"+ops.selected+"/transform",{source:JSON.parse(ops.source)});
  ops.xml=r.xml;ops.result=pretty(r);
 }else if(id==="ops-new-key"){ops.key=crypto.randomUUID();}
 else if(id==="ops-build"){
  if(!ops.key)throw Error("Enter an idempotency key or generate one.");
  const input=ops.mode==="source"?{source:JSON.parse(ops.source)}:{xml:ops.xml};
  const r=await api("/api/builds",{spec_id:ops.selected,...input,idempotency_key:ops.key});
  ops.result=pretty(r);ops.builds=await api("/api/builds");toast("Build completed.");
 }else if(id==="ops-country-load"){
  ops.country=$("#ops-country-select").value;ops.catalog=await api("/api/catalog?country="+encodeURIComponent(ops.country));
 }else if(id==="ops-train"){
  const r=await api("/api/models",{observations:JSON.parse(ops.observations)});ops.result=pretty(r);ops.models=await api("/api/models");toast("Model trained.");
 }else if(id==="ops-score"){
  ops.result=pretty(await api("/api/models/"+ops.modelId+"/score",{amount:ops.amount,currency:ops.currency}));
 }else if(id==="ops-audit"){ops.audit={events:await api("/api/audit"),alerts:await api("/api/alerts")};}
 render();
}
document.addEventListener("click",e=>{
 const tab=e.target.closest("[data-ops-tab]");
 if(tab){captureOps();ops.tab=tab.dataset.opsTab;ops.result="";render();return;}
 const term=e.target.closest("[data-add-term]");
 if(term){
  const t=ops.catalog.terms[Number(term.dataset.addTerm)];
  let rules=JSON.parse(ops.rules);if(!rules.some(r=>r.path===t.path))rules.push({path:t.path,field:t.field,type:t.type,required:false,min:"",max:"",allowed:"",notes:"Review applicability: "+t.id});
  ops.rules=pretty(rules);ops.tab="release";render();toast("Draft rule added.");return;
 }
 const id=e.target.closest("button")?.id;
 if(id&&id.startsWith("ops-"))opsAction(id).catch(e=>toast(e.message));
});
document.addEventListener("change",e=>{
 const el=e.target,f=el.files?.[0];if(!f)return;
 if(el.id==="ops-xml-file")(async()=>{captureOps();if(f.size>1024*1024)throw Error("XML exceeds 1 MB.");ops.xml=await f.text();render();})().catch(e=>toast(e.message));
 if(el.id==="ops-xlsx"||el.id==="ops-xsd")(async()=>{
  captureOps();if(f.size>3*1024*1024)throw Error("File too large.");
  if(el.id==="ops-xsd"){ops.xsd=await f.text();toast("XSD loaded.");}
  else{const kind=f.name.split(".").pop().toLowerCase();const content=kind==="xlsx"?await fileBase64(f):await f.text();
   const r=await api("/api/studio/requirements",{kind,content});ops.rules=pretty(r.rules);toast("Requirements loaded.");}
  render();
 })().catch(e=>toast(e.message));
});
document.addEventListener("DOMContentLoaded",()=>opsLoad());
