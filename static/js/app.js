"use strict";
const el=id=>document.getElementById(id);
const input=el("source-text"), extractButton=el("extract-btn"), diversity=el("diversity");
const HISTORY_KEY="keywords.analysisHistory.v1";
let last=[];
const METHODS=["ensemble","keybert","yake","rake"];
const LABELS={ensemble:"Ensemble",keybert:"KeyBERT-style",yake:"YAKE",rake:"RAKE"};
const readHistory=()=>{try{const value=JSON.parse(localStorage.getItem(HISTORY_KEY)||"[]");return Array.isArray(value)?value:[];}catch{return[];}};
const writeHistory=items=>{try{localStorage.setItem(HISTORY_KEY,JSON.stringify(items.slice(0,100)));}catch{el("status").textContent="Results generated, but browser storage is full; export or remove old history."; }};
const esc=value=>String(value).replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const fmtDate=value=>new Date(value).toLocaleString();
function showView(name){
 const target=el("view-"+name);if(!target)return;
 document.querySelectorAll(".view").forEach(view=>{view.classList.toggle("active",view===target);});
 document.querySelectorAll(".nav-item").forEach(item=>item.classList.toggle("active",item.dataset.view===name));
 const titles={dashboard:"Dashboard",analyze:"New analysis",compare:"Compare algorithms",history:"Analysis history",library:"Research library"};
 el("page-title").textContent=titles[name]||"Dashboard";
 if(name==="dashboard")renderDashboard();if(name==="history")renderHistory();if(name==="library"){renderLibrary();renderCollections();}
}
document.querySelectorAll("[data-view]").forEach(trigger=>{
 trigger.addEventListener("click",event=>{
  event.preventDefault();
  showView(trigger.dataset.view);
 });
});
function syncCounts(){el("char-count").textContent=input.value.length.toLocaleString()+" / 50,000";}
input.addEventListener("input",syncCounts);
const sample="Artificial intelligence is transforming modern education by providing personalized learning experiences for students. AI-powered learning platforms analyze student performance, identify knowledge gaps, and recommend suitable study materials. Teachers can use artificial intelligence tools to automate routine tasks, evaluate student progress, and improve classroom engagement. Machine learning and natural language processing are helping educational institutions develop intelligent tutoring systems. However, schools must also address data privacy, algorithmic bias, and responsible AI usage. The future of education depends on combining innovative technology with human creativity, critical thinking, and effective teaching practices.";
el("sample-btn").addEventListener("click",()=>{input.value=sample;syncCounts();});

el("upload-document-btn").addEventListener("click",async()=>{
 const file=el("document-file").files[0];
 if(!file){el("upload-status").textContent="Choose a TXT, PDF or DOCX file first.";return;}
 const button=el("upload-document-btn");button.disabled=true;el("upload-status").textContent="Extracting and saving document...";
 try{
  const form=new FormData();form.append("file",file);
  const response=await fetch("/api/documents",{method:"POST",body:form});
  const data=await response.json();if(!response.ok||!data.success)throw new Error(data.error||"Upload failed.");
  const detailResponse=await fetch("/api/documents/"+data.document.document_id);
  const detail=await detailResponse.json();if(!detailResponse.ok||!detail.success)throw new Error(detail.error||"Document saved, but its text could not be loaded.");
  input.value=detail.document.text||"";syncCounts();
  el("upload-status").textContent=(data.created?"Document saved to Research Library. ":"Existing document found. ")+data.document.character_count.toLocaleString()+" characters extracted.";
  el("status").textContent="Document ready. Choose an algorithm and run keyword extraction.";
 }catch(error){el("upload-status").textContent=error.message;}
 finally{button.disabled=false;}
});

function selectedMethod(){return document.querySelector('input[name="method"]:checked').value;}
function renderKeywords(rows){el("keyword-list").replaceChildren(...rows.map(item=>{const chip=document.createElement("div");chip.className="keyword";const term=document.createElement("strong");term.textContent=item.keyword;const score=document.createElement("span");score.textContent=Number(item.score).toFixed(3);chip.append(term,score);return chip;}));}
function saveAnalysis(record){const items=readHistory();items.unshift(record);writeHistory(items);renderDashboard();}
async function runExtraction(){
 const text=input.value.trim(),method=selectedMethod(),top_n=Number(el("top-n").value),div=Number(diversity.value);
 if(text.length<10){el("status").textContent="Please enter at least 10 characters.";return;}
 extractButton.disabled=true;el("status").textContent="Extracting keywords with the existing lightweight models...";
 try{const response=await fetch("/api/extract",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({text,method,top_n,diversity:div})});const data=await response.json();if(!response.ok||!data.success)throw new Error(data.error||"Extraction failed.");
 last=data.keywords||[];renderKeywords(last);el("results-meta").textContent=data.count+" keywords · "+LABELS[method]+" · "+data.processing_time+"s · diversity "+div.toFixed(2);el("results-section").hidden=false;el("status").textContent="Extraction completed successfully. Saved to this browser's history.";
 const record={id:crypto.randomUUID?crypto.randomUUID():String(Date.now()),title:"Text analysis",text,method,top_n,diversity:div,keywords:last,processing_time:data.processing_time,created_at:new Date().toISOString()};
 saveAnalysis(record);el("results-section").scrollIntoView({behavior:"smooth",block:"start"});
 }catch(error){el("status").textContent=error.message;}finally{extractButton.disabled=false;}
}
extractButton.addEventListener("click",runExtraction);
diversity.addEventListener("input",()=>el("diversity-value").textContent=Number(diversity.value).toFixed(2));
el("top-n").addEventListener("input",()=>el("top-n-value").textContent=el("top-n").value);
el("copy-btn").addEventListener("click",async()=>{try{await navigator.clipboard.writeText(last.map(x=>x.keyword+"\t"+x.score).join("\n"));el("copy-btn").textContent="Copied!";}catch{el("copy-btn").textContent="Copy unavailable";}});
async function compare(){const text=el("compare-text").value.trim(),top_n=Number(el("compare-top-n").value),diversity=Number(el("compare-diversity").value);if(text.length<10){el("compare-status").textContent="Enter at least 10 characters.";return;}if(!Number.isFinite(diversity)||diversity<0||diversity>1){el("compare-status").textContent="Diversity must be between 0 and 1.";return;}const button=el("compare-btn");button.disabled=true;el("compare-status").textContent="Running all four methods...";try{const response=await fetch("/api/compare",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({text,top_n,diversity})});const data=await response.json();if(!response.ok||!data.success)throw new Error(data.error||"Comparison failed.");const grid=el("comparison-results");grid.replaceChildren();for(const method of METHODS){const rows=data.results[method]||[];const card=document.createElement("article");card.className="panel compare-card";const title=document.createElement("h3");title.textContent=LABELS[method];card.append(title);rows.forEach((row,index)=>{const line=document.createElement("div");line.className="compare-row";line.innerHTML="<span>"+(index+1)+". "+esc(row.keyword)+"</span><b>"+Number(row.score).toFixed(3)+"</b>";card.append(line);});grid.append(card);}const common=document.createElement("article");common.className="panel common-card";common.innerHTML="<h3>Keywords shared by all four methods</h3>"+((data.common_keywords||[]).map(x=>'<span class="tag">'+esc(x)+'</span>').join("")||'<span class="muted">No exact shared keywords in the returned top results.</span>');grid.append(common);el("compare-status").textContent="Comparison complete · "+data.processing_time+" seconds total."; }catch(error){el("compare-status").textContent=error.message;}finally{button.disabled=false;}}
el("compare-btn").addEventListener("click",compare);

async function renderLibrary(){
 const body=el("library-table"),status=el("library-status");
 body.replaceChildren();status.textContent="Loading saved documents...";
 try{
  const response=await fetch("/api/documents?limit=100");const data=await response.json();
  if(!response.ok||!data.success)throw new Error(data.error||"Could not load the Research Library.");
  if(!data.enabled){status.textContent="Connect DATABASE_URL to enable the persistent Research Library.";body.innerHTML='<tr><td colspan="6" class="empty-state">Persistent storage is not configured.</td></tr>';return;}
  status.textContent=data.documents.length+" saved documents";
  if(!data.documents.length){body.innerHTML='<tr><td colspan="6" class="empty-state">Upload a TXT, PDF or DOCX document to get started.</td></tr>';return;}
  data.documents.forEach(doc=>{
   const tr=document.createElement("tr");
   tr.innerHTML="<td>"+esc(doc.title)+"</td><td>"+esc((doc.source_type||"").toUpperCase())+"</td><td>"+Number(doc.character_count||0).toLocaleString()+"</td><td>"+Number(doc.analysis_count||0)+"</td><td>"+(doc.latest_analysis_version?"v"+doc.latest_analysis_version:"—")+"</td><td><button class='text-button' data-analyze-document='"+doc.document_id+"'>Analyze</button> <button class='text-button' data-view-versions='"+doc.document_id+"'>Versions</button></td>";
   body.append(tr);
  });
  body.querySelectorAll("[data-analyze-document]").forEach(button=>button.addEventListener("click",async()=>{
   button.disabled=true;status.textContent="Running Ensemble analysis...";
   try{
    const response=await fetch("/api/documents/"+button.dataset.analyzeDocument+"/analyze",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({method:"ensemble",top_n:Number(el("top-n").value),diversity:Number(diversity.value)})});
    const result=await response.json();if(!response.ok||!result.success)throw new Error(result.error||"Analysis failed.");
    const analysis=result.analysis;input.value=analysis.text||"";syncCounts();last=analysis.keywords||[];renderKeywords(last);el("results-section").hidden=false;
    el("results-meta").textContent=last.length+" keywords · Ensemble · "+Number(analysis.processing_time_ms||0)/1000+"s · version "+analysis.analysis_version;
    el("status").textContent="Saved analysis version "+analysis.analysis_version+" for "+analysis.title;
    showView("analyze");renderLibrary();
   }catch(error){status.textContent=error.message;button.disabled=false;}
  }));
  body.querySelectorAll("[data-view-versions]").forEach(button=>button.addEventListener("click",()=>loadDocumentVersions(Number(button.dataset.viewVersions),button.closest("tr").cells[0].textContent)));
 }catch(error){status.textContent=error.message;body.innerHTML='<tr><td colspan="6" class="empty-state">Research Library is temporarily unavailable.</td></tr>';}
}



async function loadDocumentVersions(documentId,title){
 const panel=el("version-workspace"),status=el("version-status"),list=el("version-list");
 panel.hidden=false;el("version-title").textContent=title+" · version history";status.textContent="Loading versions…";list.replaceChildren();el("version-diff").replaceChildren();
 try{
  const response=await fetch("/api/documents/"+documentId+"/versions"),data=await response.json();
  if(!response.ok||!data.success)throw new Error(data.error||"Could not load versions.");
  const versions=data.versions||[];status.textContent=versions.length+" saved version"+(versions.length===1?"":"s");
  if(!versions.length){list.textContent="No analysis versions yet.";return;}
  const from=el("version-from"),to=el("version-to");from.replaceChildren();to.replaceChildren();
  versions.forEach(version=>{
   const optionLabel="v"+version.analysis_version+" · "+LABELS[version.method]+" · "+fmtDate(version.created_at);
   [from,to].forEach(select=>{const option=document.createElement("option");option.value=version.id;option.textContent=optionLabel;select.append(option);});
   const row=document.createElement("div");row.className="version-row";
   const detail=document.createElement("div");detail.innerHTML="<b>Version "+version.analysis_version+"</b><small>"+esc(LABELS[version.method]||version.method)+" · "+fmtDate(version.created_at)+" · "+(version.keywords||[]).length+" keywords</small>";
   const restore=document.createElement("button");restore.type="button";restore.className="text-button";restore.textContent="Restore as new version";
   restore.addEventListener("click",async()=>{
    if(!window.confirm("Restore this snapshot as a new version? Existing versions will remain unchanged."))return;
    restore.disabled=true;try{const r=await fetch("/api/documents/"+documentId+"/versions/"+version.id+"/restore",{method:"POST"});const d=await r.json();if(!r.ok||!d.success)throw new Error(d.error||"Restore failed.");status.textContent="Restored as version "+d.restored.analysis_version;await loadDocumentVersions(documentId,title);await renderLibrary();}catch(error){status.textContent=error.message;restore.disabled=false;}
   });
   row.append(detail,restore);list.append(row);
  });
  if(versions.length>1){from.selectedIndex=versions.length-1;to.selectedIndex=0;}
  el("compare-versions-btn").onclick=async()=>{
   const a=from.value,b=to.value;if(!a||!b||a===b){el("version-diff").textContent="Choose two different versions.";return;}
   const r=await fetch("/api/documents/"+documentId+"/versions/compare?from="+encodeURIComponent(a)+"&to="+encodeURIComponent(b));
   const d=await r.json();if(!r.ok||!d.success){el("version-diff").textContent=d.error||"Comparison failed.";return;}
   const host=el("version-diff");host.replaceChildren();
   const summary=document.createElement("p");summary.textContent="Added "+d.summary.added+" · Removed "+d.summary.removed+" · Retained "+d.summary.retained;host.append(summary);
   [["Added",d.added],["Removed",d.removed],["Score changes",d.retained.filter(x=>x.score_delta!==0)]].forEach(([label,items])=>{
    const section=document.createElement("section"),heading=document.createElement("h4");heading.textContent=label;section.append(heading);
    const text=document.createElement("p");text.textContent=items.length?items.map(x=>x.keyword+(x.score_delta!==undefined?" ("+(x.score_delta>0?"+":"")+x.score_delta.toFixed(3)+")":"")).join(" · "):"None";section.append(text);host.append(section);
   });
  };
 }catch(error){status.textContent=error.message;}
}

async function renderCollections(){
 const host=el("collections-list"),status=el("collections-status");
 if(!host)return;
 host.replaceChildren();status.textContent="Loading collections...";
 try{
  const [collectionResponse,documentResponse]=await Promise.all([
   fetch("/api/collections"),fetch("/api/documents?limit=100")
  ]);
  const collectionData=await collectionResponse.json(),documentData=await documentResponse.json();
  if(!collectionResponse.ok||!collectionData.success)throw new Error(collectionData.error||"Could not load collections.");
  if(!collectionData.enabled){status.textContent="Database not configured";host.innerHTML='<p class="empty-state">Configure DATABASE_URL to create persistent collections.</p>';return;}
  const documents=documentData.success&&documentData.enabled?documentData.documents:[];
  const collections=collectionData.collections||[];
  status.textContent=collections.length+" collection"+(collections.length===1?"":"s");
  if(!collections.length){host.innerHTML='<p class="empty-state">No collections yet. Create one to organize your research documents.</p>';return;}
  for(const summary of collections){
   const detailResponse=await fetch("/api/collections/"+summary.collection_id);
   const detail=await detailResponse.json();
   if(!detailResponse.ok||!detail.success)continue;
   const collection=detail.collection,card=document.createElement("article");card.className="collection-card";
   const heading=document.createElement("div");heading.className="collection-card-heading";
   const title=document.createElement("h4");title.textContent=collection.name;
   const count=document.createElement("span");count.className="collection-count";count.textContent=collection.document_count+" documents";
   heading.append(title,count);card.append(heading);
   const description=document.createElement("p");description.className="collection-description";description.textContent=collection.description||"No description";card.append(description);
   const edit=document.createElement("form");edit.className="collection-edit";
   const name=document.createElement("input");name.type="text";name.maxLength=160;name.value=collection.name;name.setAttribute("aria-label","Collection name");
   const desc=document.createElement("input");desc.type="text";desc.maxLength=1000;desc.value=collection.description||"";desc.placeholder="Description";desc.setAttribute("aria-label","Collection description");
   const save=document.createElement("button");save.type="submit";save.className="text-button";save.textContent="Save details";
   edit.append(name,desc,save);card.append(edit);
   const members=document.createElement("div");members.className="collection-members";
   if(collection.documents.length){
    collection.documents.forEach(doc=>{
     const row=document.createElement("div");row.className="collection-member";
     const label=document.createElement("span");label.textContent=doc.title+" · "+Number(doc.character_count||0).toLocaleString()+" chars";
     const remove=document.createElement("button");remove.type="button";remove.className="text-button danger";remove.textContent="Remove";
     remove.addEventListener("click",async()=>{remove.disabled=true;try{await collectionRequest("/api/collections/"+collection.collection_id+"/documents/"+doc.document_id,{method:"DELETE"});renderCollections();}catch(error){status.textContent=error.message;remove.disabled=false;}});
     row.append(label,remove);members.append(row);
    });
   }else{const empty=document.createElement("p");empty.className="muted";empty.textContent="No documents in this collection yet.";members.append(empty);}
   card.append(members);
   const add=document.createElement("form");add.className="collection-add";
   const select=document.createElement("select");select.setAttribute("aria-label","Choose a document");
   const placeholder=document.createElement("option");placeholder.value="";placeholder.textContent=documents.length?"Add a saved document…":"No saved documents available";select.append(placeholder);
   documents.filter(doc=>!collection.documents.some(member=>member.document_id===doc.document_id)).forEach(doc=>{const option=document.createElement("option");option.value=doc.document_id;option.textContent=doc.title;select.append(option);});
   const addButton=document.createElement("button");addButton.type="submit";addButton.className="text-button";addButton.textContent="＋ Add document";addButton.disabled=select.options.length<2;
   add.append(select,addButton);card.append(add);
   edit.addEventListener("submit",async event=>{event.preventDefault();save.disabled=true;try{await collectionRequest("/api/collections/"+collection.collection_id,{method:"PATCH",body:JSON.stringify({name:name.value,description:desc.value})});renderCollections();}catch(error){status.textContent=error.message;save.disabled=false;}});
   add.addEventListener("submit",async event=>{event.preventDefault();if(!select.value)return;addButton.disabled=true;try{await collectionRequest("/api/collections/"+collection.collection_id+"/documents",{method:"POST",body:JSON.stringify({document_id:Number(select.value)})});renderCollections();}catch(error){status.textContent=error.message;addButton.disabled=false;}});
   const actions=document.createElement("div");actions.className="collection-actions";
   const deleteButton=document.createElement("button");deleteButton.type="button";deleteButton.className="text-button danger";deleteButton.textContent="Delete collection";
   deleteButton.addEventListener("click",async()=>{if(!window.confirm("Delete this collection? The saved documents themselves will not be deleted."))return;deleteButton.disabled=true;try{await collectionRequest("/api/collections/"+collection.collection_id,{method:"DELETE"});renderCollections();}catch(error){status.textContent=error.message;deleteButton.disabled=false;}});
   actions.append(deleteButton);card.append(actions);host.append(card);
  }
 }catch(error){status.textContent=error.message;host.innerHTML='<p class="empty-state">Collections are temporarily unavailable.</p>';}
}
async function collectionRequest(url,options){
 const response=await fetch(url,{headers:{"Content-Type":"application/json"},...options});
 const data=await response.json();
 if(!response.ok||!data.success)throw new Error(data.error||"Collection operation failed.");
 return data;
}
el("collection-form")?.addEventListener("submit",async event=>{
 event.preventDefault();const button=event.currentTarget.querySelector("button[type=submit]");
 const name=el("collection-name").value.trim(),description=el("collection-description").value.trim();
 if(!name)return;button.disabled=true;el("collections-status").textContent="Creating collection...";
 try{await collectionRequest("/api/collections",{method:"POST",body:JSON.stringify({name,description})});el("collection-form").reset();renderCollections();}
 catch(error){el("collections-status").textContent=error.message;}finally{button.disabled=false;}
});

async function loadResearchInsights(){
 const status=el("insights-status");
 try{
  const [insightResponse,trendResponse]=await Promise.all([
   fetch("/api/intelligence/insights"),fetch("/api/intelligence/trends?days=14")
  ]);
  const [insightData,trendData]=await Promise.all([insightResponse.json(),trendResponse.json()]);
  if(!insightResponse.ok||!insightData.success)throw new Error(insightData.error||"Insights unavailable.");
  if(!insightData.enabled){status.textContent="Configure DATABASE_URL for persistent insights";return;}
  const data=insightData.insights||{};
  el("insight-documents").textContent=Number(data.document_count||0).toLocaleString();
  el("insight-analyses").textContent=Number(data.analysis_count||0).toLocaleString();
  el("insight-keywords").textContent=Number(data.keyword_count||0).toLocaleString();
  el("insight-covered").textContent=Number(data.documents_with_analysis||0).toLocaleString();
  const top=el("insight-top-keywords");top.replaceChildren();
  const terms=data.top_cross_document_keywords||[];
  if(!terms.length)top.innerHTML='<span class="muted">Run analyses across multiple documents to discover recurring themes.</span>';
  terms.slice(0,8).forEach(item=>{
   const row=document.createElement("div");row.className="insight-term";
   const name=document.createElement("span");name.textContent=item.keyword;
   const meta=document.createElement("b");meta.textContent=item.document_count+" docs";
   row.append(name,meta);top.append(row);
  });
  const trend=el("insight-trends");trend.replaceChildren();
  const points=trendData.success&&trendData.trends?trendData.trends:[];
  if(!points.length)trend.innerHTML='<span class="muted">No saved activity in the selected period.</span>';
  points.slice(-7).forEach(point=>{
   const row=document.createElement("div");row.className="trend-row";
   const date=document.createElement("span");date.textContent=point.date;
   const count=document.createElement("b");count.textContent=point.analyses+" analyses";
   const detail=document.createElement("small");detail.textContent=point.keywords+" keywords · "+point.documents+" documents";
   row.append(date,count,detail);trend.append(row);
  });
  status.textContent="Live database metrics";
 }catch(error){status.textContent=error.message;}
}
function renderDashboard(){
 loadResearchInsights();
 const items=readHistory(),total=items.reduce((s,x)=>s+(x.keywords?.length||0),0),avg=items.length?items.reduce((s,x)=>s+Number(x.processing_time||0),0)/items.length:0;
 el("stat-analyses").textContent=items.length;el("stat-keywords").textContent=total;el("stat-documents").textContent=new Set(items.map(x=>x.text)).size;el("stat-time").textContent=items.length?avg.toFixed(2)+"s":"—";
 const recent=el("dashboard-recent");recent.replaceChildren();recent.className=items.length?"recent-list":"recent-list empty-state";
 if(!items.length)recent.textContent="Your completed analyses will appear here.";
 items.slice(0,5).forEach(x=>{const row=document.createElement("div");row.className="recent-row";row.innerHTML="<div><b>"+esc(x.title)+"</b><small>"+esc(LABELS[x.method]||x.method)+" · "+fmtDate(x.created_at)+"</small></div><strong>"+(x.keywords?.length||0)+" terms</strong>";recent.append(row);});
 const usage=el("method-usage");usage.replaceChildren();usage.className=items.length?"usage-list":"usage-list empty-state";
 if(!items.length){usage.textContent="Run an analysis to see method usage.";return;}
 METHODS.forEach(m=>{const count=items.filter(x=>x.method===m).length,row=document.createElement("div");row.className="usage-row";row.innerHTML="<span>"+LABELS[m]+"</span><div class='usage-track'><i style='width:"+(count/items.length*100)+"%'></i></div><b>"+count+"</b>";usage.append(row);});
}
async function renderHistory(){
 const items=readHistory(),query=el("history-search").value.toLowerCase(),method=el("history-method").value,body=el("history-table");
 body.replaceChildren();
 const rows=items.filter(x=>(!method||x.method===method)&&(!query||(x.title+" "+(x.keywords||[]).map(k=>k.keyword).join(" ")).toLowerCase().includes(query)));
 if(!rows.length)body.innerHTML='<tr><td colspan="6" class="empty-state">No matching browser analyses.</td></tr>';
 rows.forEach(x=>{const tr=document.createElement("tr");tr.innerHTML="<td>"+esc(x.title)+"</td><td>"+esc(LABELS[x.method]||x.method)+"</td><td>"+(x.keywords?.length||0)+"</td><td>"+Number(x.processing_time||0).toFixed(2)+"s</td><td>"+fmtDate(x.created_at)+"</td><td><button class='text-button' data-open='"+esc(x.id)+"'>Open</button> <button class='text-button danger' data-delete='"+esc(x.id)+"'>Delete</button></td>";body.append(tr);});
 body.querySelectorAll("[data-open]").forEach(button=>button.addEventListener("click",()=>{const x=readHistory().find(v=>v.id===button.dataset.open);if(!x)return;input.value=x.text;syncCounts();document.querySelector('input[name="method"][value="'+x.method+'"]').checked=true;last=x.keywords||[];renderKeywords(last);el("results-section").hidden=false;el("status").textContent="Loaded saved analysis.";showView("analyze");}));
 body.querySelectorAll("[data-delete]").forEach(button=>button.addEventListener("click",()=>{writeHistory(readHistory().filter(x=>x.id!==button.dataset.delete));renderHistory();renderDashboard();}));
 const persistentBody=el("persistent-history-table"),persistentStatus=el("persistent-history-status");
 if(!persistentBody)return;
 persistentBody.replaceChildren();persistentStatus.textContent="Loading database records…";
 try{
  const response=await fetch("/api/analyses?limit=100"),data=await response.json();
  if(!response.ok||!data.success)throw new Error(data.error||"Persistent history unavailable.");
  if(!data.enabled){persistentStatus.textContent="DATABASE_URL not configured";persistentBody.innerHTML='<tr><td colspan="5" class="empty-state">Configure persistent storage to view database history.</td></tr>';return;}
  const saved=(data.analyses||[]).filter(x=>(!method||x.method===method)&&(!query||((x.title||"")+" "+(x.keywords||[]).map(k=>k.keyword).join(" ")).toLowerCase().includes(query)));
  persistentStatus.textContent=saved.length+" saved records";
  if(!saved.length){persistentBody.innerHTML='<tr><td colspan="5" class="empty-state">No matching persistent analyses.</td></tr>';return;}
  saved.forEach(item=>{const tr=document.createElement("tr");tr.innerHTML="<td>"+esc(item.title)+"</td><td>"+esc(LABELS[item.method]||item.method)+"</td><td>v"+item.analysis_version+"</td><td>"+(item.keywords||[]).length+"</td><td>"+fmtDate(item.created_at)+"</td>";persistentBody.append(tr);});
 }catch(error){persistentStatus.textContent=error.message;persistentBody.innerHTML='<tr><td colspan="5" class="empty-state">Persistent history is temporarily unavailable.</td></tr>';}
}
el("history-search").addEventListener("input",renderHistory);el("history-method").addEventListener("change",renderHistory);


renderDashboard();syncCounts();el("diversity-value").textContent=Number(diversity.value).toFixed(2);el("top-n-value").textContent=el("top-n").value;
