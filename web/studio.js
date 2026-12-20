"use strict";
let studio = {name:"Source system",rules:[],xml:"",xsd:"",report:null,sheet:""};
const ruleTypes=["string","date","decimal","integer","boolean","currency","email","gstin"];
function studioView(){
 return heading("Mapping studio","Turn source-system requirements into a reviewed validation specification.")+
 '<div class="wizard"><span class="pill current">01 · Requirements</span><span class="pill">02 · Rule review</span><span class="pill">03 · XML checks</span><span class="pill">04 · PDF handoff</span></div>'+
 '<section class="card panel"><h2>Requirements workbook</h2><p class="muted">Upload an Excel XLSX or CSV with PUF Path and Field name headers. The first worksheet is read.</p>'+
 '<div class="actions"><label class="btn secondary" for="studio-file">'+icon("upload")+'Upload requirements</label><input hidden id="studio-file" type="file" accept=".xlsx,.csv">'+
 '<button class="btn secondary" id="studio-example">'+icon("spark")+'Load example</button></div>'+
 '<label class="field studio-name">Source system / specification name<input id="studio-name" class="search" maxlength="200" value="'+esc(studio.name)+'"></label></section>'+
 (studio.rules.length?rulesPanel():'<div class="notice">Optional columns include Data type, Required, Min, Max, Allowed values and Notes. Suggested rules need business review.</div>');
}
function rulesPanel(){
 return '<section class="card panel"><h2>Review validation rules</h2><p class="muted">'+studio.rules.length+' fields · '+esc(studio.sheet||"Requirements")+'. Edit proposed constraints with the source owner.</p>'+
 (state.ai_available?'<div class="notice">AI suggestions send field names and PUF paths to your configured provider.</div><button class="btn secondary" id="studio-ai">'+icon("spark")+'Propose rules with AI</button>':"")+
 studio.rules.map((r,i)=>'<details class="rule"><summary><strong>'+esc(r.field)+'</strong><span class="muted"> '+esc(r.path)+'</span></summary>'+
 '<div class="mapping-grid">'+["field","path","type","min","max","allowed","notes"].map(k=>
 '<label class="field">'+({field:"Field name",path:"PUF path",type:"Data type",min:"Minimum",max:"Maximum",allowed:"Allowed values (separate with |)",notes:"Business rule notes"}[k])+
 (k==="type"?'<select data-rule="'+i+'" data-key="'+k+'">'+ruleTypes.map(t=>'<option '+(r.type===t?'selected':'')+'>'+t+'</option>').join("")+'</select>':
 '<input class="search" data-rule="'+i+'" data-key="'+k+'" value="'+esc(r[k])+'">')+'</label>').join("")+
 '<label class="field">Required<input type="checkbox" data-rule="'+i+'" data-key="required" '+(r.required?'checked':'')+'></label></div></details>').join("")+
 '<p class="muted">Expand each field to edit. Required flags and types may be inferred when absent from the workbook.</p></section>'+
 '<section class="card panel"><h2>Validate sample XML</h2><p class="muted">Check XML structure, PUF paths, required fields, types and value constraints.</p>'+
 '<div class="actions"><label class="btn secondary" for="studio-xml">'+icon("upload")+(studio.xml?"Replace XML":"Upload XML")+'</label><input hidden id="studio-xml" type="file" accept=".xml">'+
 '<label class="btn secondary" for="studio-xsd">'+icon("upload")+(studio.xsd?"Replace XSD":"Optional XSD")+'</label><input hidden id="studio-xsd" type="file" accept=".xsd">'+
 (studio.xsd?'<button class="linkbtn" id="clear-xsd">Remove XSD</button>':"")+
 '<button class="btn" id="studio-validate" '+(studio.xml?"":"disabled")+'>'+icon("check")+'Run checks</button></div>'+
 '<p class="muted">'+(studio.xml?"Sample XML loaded. ":"No sample XML loaded. ")+(studio.xsd?"XSD loaded.":"XSD checks require the optional validation package and a standalone schema.")+'</p>'+
 '<div id="studio-report">'+reportView()+'</div></section>'+
 '<section class="card panel"><h2>Source-system handoff</h2><p class="muted">Download the draft specification and any current XML check results as a PDF. Obtain business and source-owner approval before implementation.</p>'+
 '<div class="actions"><button class="btn" id="studio-pdf">'+icon("download")+'Download specification PDF</button></div></section>';
}
function reportView(){
 const r=studio.report;if(!r)return "";
 return '<div class="notice '+(r.passed?'':'error')+'"><strong>'+(r.passed?"Checks passed":"Checks failed")+'</strong> · XML '+(r.well_formed?"well-formed":"invalid")+' · XSD '+esc(r.schema.status)+
 (r.error?'<p>'+esc(r.error)+'</p>':"")+'<p>'+esc(r.schema.detail)+'</p></div>'+
 '<div class="table-wrap"><table><thead><tr><th>Field</th><th>Matches</th><th>Result</th><th>Details</th></tr></thead><tbody>'+
 r.checks.map(c=>'<tr><td>'+esc(c.field)+'</td><td>'+c.count+'</td><td>'+esc(c.status)+'</td><td>'+esc(c.issues.join(" "))+'</td></tr>').join("")+'</tbody></table></div>';
}
function invalidateStudio(){studio.report=null;const el=$("#studio-report");if(el)el.innerHTML="";}
async function studioFileText(file,limit=1024*1024){
 if(file.size>limit)throw Error("File exceeds the size limit.");
 return file.text();
}
function fileBase64(file){return new Promise((resolve,reject)=>{const reader=new FileReader();reader.onload=()=>resolve(String(reader.result).split(",")[1]);reader.onerror=reject;reader.readAsDataURL(file);});}
async function studioAction(id){
 if(id==="studio-example"){studio={...await api("/api/studio/example"),report:null};render();}
 if(id==="studio-ai"){const result=await api("/api/studio/ai",{rules:studio.rules});studio.rules=result.rules;invalidateStudio();render();toast("AI proposals loaded. Review each rule.");}
 if(id==="clear-xsd"){studio.xsd="";invalidateStudio();render();}
 if(id==="studio-validate"){
  studio.report=await api("/api/studio/validate",{xml:studio.xml,xsd:studio.xsd,rules:studio.rules});
  render();toast(studio.report.passed?"XML checks passed.":"Review XML validation findings.");
 }
 if(id==="studio-pdf"){
  const res=await fetch("/api/studio/pdf",{method:"POST",headers:{"Content-Type":"application/json"},
   body:JSON.stringify({name:studio.name,rules:studio.rules,xml:studio.xml,xsd:studio.xsd})});
  if(!res.ok){const data=await res.json();throw Error(data.error||"PDF generation failed.");}
  const url=URL.createObjectURL(await res.blob());const a=document.createElement("a");a.href=url;a.download="source-validation-specification.pdf";a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
 }
}
document.addEventListener("click",ev=>{const id=ev.target.closest("button")?.id;if(["studio-example","studio-ai","clear-xsd","studio-validate","studio-pdf"].includes(id))studioAction(id).catch(e=>toast(e.message));});
document.addEventListener("input",ev=>{
 const el=ev.target;
 if(el.id==="studio-name")studio.name=el.value;
 if(el.dataset.rule!==undefined&&studio.rules[Number(el.dataset.rule)]){
  studio.rules[Number(el.dataset.rule)][el.dataset.key]=el.type==="checkbox"?el.checked:el.value;invalidateStudio();
 }
});
document.addEventListener("change",ev=>{
 const el=ev.target,file=el.files?.[0];if(!file)return;
 if(el.id==="studio-file")(async()=>{
  const kind=file.name.split(".").pop().toLowerCase();if(!["xlsx","csv"].includes(kind)||file.size>3*1024*1024)throw Error("Choose an XLSX or CSV under 3 MB.");
  const content=kind==="xlsx"?await fileBase64(file):await file.text();
  const result=await api("/api/studio/requirements",{kind,content});
  studio.rules=result.rules;studio.sheet=result.sheet;studio.xml="";studio.xsd="";studio.report=null;render();toast("Requirements loaded for review.");
 })().catch(e=>toast(e.message));
 if(el.id==="studio-xml"||el.id==="studio-xsd")(async()=>{
  const content=await studioFileText(file);studio[el.id==="studio-xml"?"xml":"xsd"]=content;invalidateStudio();render();
 })().catch(e=>toast(e.message));
});
