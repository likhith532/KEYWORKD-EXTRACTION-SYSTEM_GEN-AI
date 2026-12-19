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
 if(name==="dashboard")renderDashboard();if(name==="history")renderHistory();if(name==="library")renderLibrary();
}
document.addEventListener("click",event=>{
 const trigger=event.target.closest("[data-view]");if(!trigger)return;
 event.preventDefault();showView(trigger.dataset.view);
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
   tr.innerHTML="<td>"+esc(doc.title)+"</td><td>"+esc((doc.source_type||"").toUpperCase())+"</td><td>"+Number(doc.character_count||0).toLocaleString()+"</td><td>"+Number(doc.analysis_count||0)+"</td><td>"+(doc.latest_analysis_version?"v"+doc.latest_analysis_version:"—")+"</td><td><button class='text-button' data-analyze-document='"+doc.document_id+"'>Analyze</button></td>";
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
 }catch(error){status.textContent=error.message;body.innerHTML='<tr><td colspan="6" class="empty-state">Research Library is temporarily unavailable.</td></tr>';}
}
\nfunction renderDashboard(){
 const items=readHistory(),total=items.reduce((s,x)=>s+(x.keywords?.length||0),0),avg=items.length?items.reduce((s,x)=>s+Number(x.processing_time||0),0)/items.length:0;
 el("stat-analyses").textContent=items.length;el("stat-keywords").textContent=total;el("stat-documents").textContent=new Set(items.map(x=>x.text)).size;el("stat-time").textContent=items.length?avg.toFixed(2)+"s":"—";
 const recent=el("dashboard-recent");recent.replaceChildren();recent.className=items.length?"recent-list":"recent-list empty-state";
 if(!items.length)recent.textContent="Your completed analyses will appear here.";
 items.slice(0,5).forEach(x=>{const row=document.createElement("div");row.className="recent-row";row.innerHTML="<div><b>"+esc(x.title)+"</b><small>"+esc(LABELS[x.method]||x.method)+" · "+fmtDate(x.created_at)+"</small></div><strong>"+(x.keywords?.length||0)+" terms</strong>";recent.append(row);});
 const usage=el("method-usage");usage.replaceChildren();usage.className=items.length?"usage-list":"usage-list empty-state";
 if(!items.length){usage.textContent="Run an analysis to see method usage.";return;}
 METHODS.forEach(m=>{const count=items.filter(x=>x.method===m).length,row=document.createElement("div");row.className="usage-row";row.innerHTML="<span>"+LABELS[m]+"</span><div class='usage-track'><i style='width:"+(count/items.length*100)+"%'></i></div><b>"+count+"</b>";usage.append(row);});
}
function renderHistory(){
 const items=readHistory(),query=el("history-search").value.toLowerCase(),method=el("history-method").value,body=el("history-table");body.replaceChildren();
 const rows=items.filter(x=>(!method||x.method===method)&&(!query||(x.title+" "+(x.keywords||[]).map(k=>k.keyword).join(" ")).toLowerCase().includes(query)));
 if(!rows.length){body.innerHTML='<tr><td colspan="6" class="empty-state">No matching analyses.</td></tr>';return;}
 rows.forEach(x=>{const tr=document.createElement("tr");tr.innerHTML="<td>"+esc(x.title)+"</td><td>"+esc(LABELS[x.method]||x.method)+"</td><td>"+(x.keywords?.length||0)+"</td><td>"+Number(x.processing_time||0).toFixed(2)+"s</td><td>"+fmtDate(x.created_at)+"</td><td><button class='text-button' data-open='"+esc(x.id)+"'>Open</button> <button class='text-button danger' data-delete='"+esc(x.id)+"'>Delete</button></td>";body.append(tr);});
 body.querySelectorAll("[data-open]").forEach(button=>button.addEventListener("click",()=>{const x=readHistory().find(v=>v.id===button.dataset.open);if(!x)return;input.value=x.text;syncCounts();document.querySelector('input[name="method"][value="'+x.method+'"]').checked=true;last=x.keywords||[];renderKeywords(last);el("results-section").hidden=false;el("status").textContent="Loaded saved analysis.";showView("analyze");}));
 body.querySelectorAll("[data-delete]").forEach(button=>button.addEventListener("click",()=>{writeHistory(readHistory().filter(x=>x.id!==button.dataset.delete));renderHistory();renderDashboard();}));
}
el("history-search").addEventListener("input",renderHistory);el("history-method").addEventListener("change",renderHistory);


renderDashboard();syncCounts();el("diversity-value").textContent=Number(diversity.value).toFixed(2);el("top-n-value").textContent=el("top-n").value;
