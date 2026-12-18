"use strict";
const el=id=>document.getElementById(id);
const input=el("source-text"),extractButton=el("extract-btn"),diversity=el("diversity");
const HISTORY_KEY="keywords.analysisHistory.v1";
let last=[],persistenceEnabled=false,persistenceConfigured=false,historyCache=[];
const METHODS=["ensemble","keybert","yake","rake"];
const LABELS={ensemble:"Ensemble",keybert:"KeyBERT-style",yake:"YAKE",rake:"RAKE",comparison:"Algorithm comparison"};
const readHistory=()=>{try{const value=JSON.parse(localStorage.getItem(HISTORY_KEY)||"[]");return Array.isArray(value)?value:[];}catch{return[];}};
const writeHistory=items=>{try{localStorage.setItem(HISTORY_KEY,JSON.stringify(items.slice(0,100)));}catch{if(el("status"))el("status").textContent="Browser storage is full; remove old history."; }};
const esc=value=>String(value).replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const fmtDate=value=>value?new Date(value).toLocaleString():"—";
async function api(url,options={}){const response=await fetch(url,options);let data={};try{data=await response.json();}catch{}if(!response.ok)throw new Error(data.error||"Request failed.");return data;}
async function refreshPersistence(){
 try{const state=await api("/api/persistence/status");persistenceEnabled=!!state.enabled;persistenceConfigured=!!state.configured;
  const pill=document.querySelector(".system-pill");if(pill){pill.textContent=persistenceEnabled?"PostgreSQL connected":persistenceConfigured?"Database unavailable":"Browser history mode";pill.classList.toggle("database-ready",persistenceEnabled);}
 }catch{persistenceEnabled=false;persistenceConfigured=false;}
}
async function loadHistory(){
 if(persistenceEnabled){const data=await api("/api/analyses?limit=100");historyCache=data.analyses||[];return historyCache;}
 historyCache=readHistory();return historyCache;
}
function showView(name){document.querySelectorAll(".view").forEach(v=>v.classList.toggle("active",v.id==="view-"+name));document.querySelectorAll(".nav-item").forEach(v=>v.classList.toggle("active",v.dataset.view===name));const titles={dashboard:"Dashboard",analyze:"New analysis",compare:"Compare algorithms",history:"Analysis history",collections:"Research collections"};el("page-title").textContent=titles[name]||"Dashboard";if(name==="dashboard")renderDashboard();if(name==="history")renderHistory();if(name==="collections")renderCollections();}
document.querySelectorAll("[data-view]").forEach(node=>node.addEventListener("click",()=>showView(node.dataset.view)));
function syncCounts(){el("char-count").textContent=input.value.length.toLocaleString()+" / 50,000";}
input.addEventListener("input",syncCounts);
const sample="Artificial intelligence is transforming modern education by providing personalized learning experiences for students. AI-powered learning platforms analyze student performance, identify knowledge gaps, and recommend suitable study materials. Teachers can use artificial intelligence tools to automate routine tasks, evaluate student progress, and improve classroom engagement. Machine learning and natural language processing are helping educational institutions develop intelligent tutoring systems. However, schools must also address data privacy, algorithmic bias, and responsible AI usage. The future of education depends on combining innovative technology with human creativity, critical thinking, and effective teaching practices.";
el("sample-btn").addEventListener("click",()=>{input.value=sample;syncCounts();});
function selectedMethod(){return document.querySelector('input[name="method"]:checked').value;}
function renderKeywords(rows){el("keyword-list").replaceChildren(...rows.map(item=>{const chip=document.createElement("div");chip.className="keyword";const term=document.createElement("strong");term.textContent=item.keyword;const score=document.createElement("span");score.textContent=Number(item.score).toFixed(3);chip.append(term,score);return chip;}));}
async function saveLocal(record){const items=readHistory();items.unshift(record);writeHistory(items);historyCache=items;await renderDashboard();}
async function runExtraction(){
 const text=input.value.trim(),method=selectedMethod(),top_n=Number(el("top-n").value),div=Number(diversity.value);
 if(text.length<10){el("status").textContent="Please enter at least 10 characters.";return;}
 extractButton.disabled=true;el("status").textContent="Extracting keywords with the existing lightweight models...";
 try{const data=await api("/api/extract",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({text,method,top_n,diversity:div})});
  last=data.keywords||[];renderKeywords(last);el("results-meta").textContent=data.count+" keywords · "+LABELS[method]+" · "+data.processing_time+"s · diversity "+div.toFixed(2);el("results-section").hidden=false;
  if(persistenceEnabled&&data.persistence==="saved"){el("status").textContent="Extraction completed successfully. Saved to PostgreSQL (analysis #"+data.analysis_id+").";await renderDashboard();}
  else {const record={id:crypto.randomUUID?crypto.randomUUID():String(Date.now()),title:"Text analysis",text,method,top_n,diversity:div,keywords:last,processing_time:data.processing_time,created_at:new Date().toISOString()};await saveLocal(record);el("status").textContent="Extraction completed successfully. Saved to this browser's history"+(persistenceConfigured?" (database unavailable).":".");}
  el("results-section").scrollIntoView({behavior:"smooth",block:"start"});
 }catch(error){el("status").textContent=error.message;}finally{extractButton.disabled=false;}
}
extractButton.addEventListener("click",runExtraction);
diversity.addEventListener("input",()=>el("diversity-value").textContent=Number(diversity.value).toFixed(2));
el("top-n").addEventListener("input",()=>el("top-n-value").textContent=el("top-n").value);
el("copy-btn").addEventListener("click",async()=>{try{await navigator.clipboard.writeText(last.map(x=>x.keyword+"\t"+x.score).join("\n"));el("copy-btn").textContent="Copied!";}catch{el("copy-btn").textContent="Copy unavailable";}});
async function compare(){const text=el("compare-text").value.trim(),top_n=Number(el("compare-top-n").value),diversity=Number(el("compare-diversity").value);if(text.length<10){el("compare-status").textContent="Enter at least 10 characters.";return;}if(!Number.isFinite(diversity)||diversity<0||diversity>1){el("compare-status").textContent="Diversity must be between 0 and 1.";return;}const button=el("compare-btn");button.disabled=true;el("compare-status").textContent="Running all four methods...";try{const data=await api("/api/compare",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({text,top_n,diversity})});const grid=el("comparison-results");grid.replaceChildren();for(const method of METHODS){const rows=data.results[method]||[],card=document.createElement("article");card.className="panel compare-card";const title=document.createElement("h3");title.textContent=LABELS[method];card.append(title);rows.forEach((row,index)=>{const line=document.createElement("div");line.className="compare-row";line.innerHTML="<span>"+(index+1)+". "+esc(row.keyword)+"</span><b>"+Number(row.score).toFixed(3)+"</b>";card.append(line);});grid.append(card);}const common=document.createElement("article");common.className="panel common-card";common.innerHTML="<h3>Keywords shared by all four methods</h3>"+((data.common_keywords||[]).map(x=>'<span class="tag">'+esc(x)+'</span>').join("")||'<span class="muted">No exact shared keywords in the returned top results.</span>');grid.append(common);el("compare-status").textContent="Comparison complete · "+data.processing_time+" seconds total."+(data.persistence==="saved"?" · Saved to PostgreSQL.":"");}catch(error){el("compare-status").textContent=error.message;}finally{button.disabled=false;}}
el("compare-btn").addEventListener("click",compare);
async function renderDashboard(){
 let items=[];try{items=await loadHistory();}catch{items=readHistory();}
 const total=items.reduce((s,x)=>s+(x.keywords?.length||0),0),avg=items.length?items.reduce((s,x)=>s+Number(x.processing_time||0),0)/items.length:0;
 el("stat-analyses").textContent=items.length;el("stat-keywords").textContent=total;el("stat-documents").textContent=new Set(items.map(x=>x.text||x.document_id)).size;el("stat-time").textContent=items.length?avg.toFixed(2)+"s":"—";
 const recent=el("dashboard-recent");recent.replaceChildren();recent.className=items.length?"recent-list":"recent-list empty-state";if(!items.length)recent.textContent="Your completed analyses will appear here.";
 items.slice(0,5).forEach(x=>{const row=document.createElement("div");row.className="recent-row";row.innerHTML="<div><b>"+esc(x.title||"Text analysis")+"</b><small>"+esc(LABELS[x.method]||x.method)+" · "+fmtDate(x.created_at)+"</small></div><strong>"+(x.keywords?.length||0)+" terms</strong>";recent.append(row);});
 const usage=el("method-usage");usage.replaceChildren();usage.className=items.length?"usage-list":"usage-list empty-state";if(!items.length){usage.textContent="Run an analysis to see method usage.";return;}
 METHODS.forEach(m=>{const count=items.filter(x=>x.method===m).length,row=document.createElement("div");row.className="usage-row";row.innerHTML="<span>"+LABELS[m]+"</span><div class='usage-track'><i style='width:"+(count/items.length*100)+"%'></i></div><b>"+count+"</b>";usage.append(row);});
}
async function renderHistory(){
 const body=el("history-table");body.replaceChildren();let items=[];try{items=await loadHistory();}catch(error){body.innerHTML='<tr><td colspan="6" class="empty-state">'+esc(error.message)+'</td></tr>';return;}
 const query=el("history-search").value.toLowerCase(),method=el("history-method").value;
 const rows=items.filter(x=>(!method||x.method===method)&&(!query||((x.title||"")+" "+(x.keywords||[]).map(k=>k.keyword).join(" ")).toLowerCase().includes(query)));
 if(!rows.length){body.innerHTML='<tr><td colspan="6" class="empty-state">No matching analyses.</td></tr>';return;}
 rows.forEach(x=>{const tr=document.createElement("tr");tr.innerHTML="<td>"+esc(x.title||"Text analysis")+"</td><td>"+esc(LABELS[x.method]||x.method)+"</td><td>"+(x.keywords?.length||0)+"</td><td>"+Number(x.processing_time||0).toFixed(2)+"s</td><td>"+fmtDate(x.created_at)+"</td><td><button class='text-button' data-open='"+esc(x.id)+"'>Open</button> <button class='text-button danger' data-delete='"+esc(x.id)+"'>Delete</button></td>";body.append(tr);});
 body.querySelectorAll("[data-open]").forEach(button=>button.addEventListener("click",async()=>{let x;if(persistenceEnabled){try{x=(await api("/api/analyses/"+button.dataset.open)).analysis;}catch(error){el("status").textContent=error.message;return;}}else x=readHistory().find(v=>String(v.id)===button.dataset.open);if(!x)return;input.value=x.text||"";syncCounts();if(x.method!=="comparison"){document.querySelector('input[name="method"][value="'+x.method+'"]').checked=true;last=x.keywords||[];renderKeywords(last);el("results-section").hidden=false;}el("status").textContent="Loaded saved analysis.";showView("analyze");}));
 body.querySelectorAll("[data-delete]").forEach(button=>button.addEventListener("click",async()=>{try{if(persistenceEnabled)await api("/api/analyses/"+button.dataset.delete,{method:"DELETE"});else writeHistory(readHistory().filter(x=>String(x.id)!==button.dataset.delete));await renderHistory();await renderDashboard();}catch(error){el("status").textContent=error.message;}}));
}
el("history-search").addEventListener("input",renderHistory);el("history-method").addEventListener("change",renderHistory);
async function renderCollections(){const host=el("collections-list");if(!host)return;host.replaceChildren();if(!persistenceEnabled){host.textContent="Connect a PostgreSQL database to create persistent research collections.";return;}try{const data=await api("/api/collections");if(!data.collections.length){host.textContent="No collections yet.";return;}data.collections.forEach(item=>{const card=document.createElement("article");card.className="panel";card.innerHTML="<h3>"+esc(item.name)+"</h3><p>"+esc(item.description||"")+"</p><small>"+item.document_count+" documents · "+fmtDate(item.created_at)+"</small> <button class='text-button danger' data-delete-collection='"+item.id+"'>Delete</button>";host.append(card);card.querySelector("button").addEventListener("click",async()=>{try{await api("/api/collections/"+item.id,{method:"DELETE"});renderCollections();}catch(error){host.textContent=error.message;}});});}catch(error){host.textContent=error.message;}}
const createCollectionButton=el("create-collection-btn");if(createCollectionButton)createCollectionButton.addEventListener("click",async()=>{const name=el("collection-name").value.trim(),description=el("collection-description").value.trim();if(!name){el("collection-status").textContent="Enter a collection name.";return;}try{await api("/api/collections",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({name,description})});el("collection-name").value="";el("collection-description").value="";el("collection-status").textContent="Collection created.";renderCollections();}catch(error){el("collection-status").textContent=error.message;}});
(async()=>{await refreshPersistence();await renderDashboard();syncCounts();el("diversity-value").textContent=Number(diversity.value).toFixed(2);el("top-n-value").textContent=el("top-n").value;})();
