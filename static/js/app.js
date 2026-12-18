"use strict";
const el=id=>document.getElementById(id);
const input=el("source-text"), extractButton=el("extract-btn"), diversity=el("diversity");
const HISTORY_KEY="keywords.analysisHistory.v1";
let last=[], latestAnalysis=null;
const METHODS=["ensemble","keybert","yake","rake"];
const LABELS={ensemble:"Ensemble",keybert:"KeyBERT-style",yake:"YAKE",rake:"RAKE"};
const readHistory=()=>{try{const value=JSON.parse(localStorage.getItem(HISTORY_KEY)||"[]");return Array.isArray(value)?value:[];}catch{return[];}};
const writeHistory=items=>{try{localStorage.setItem(HISTORY_KEY,JSON.stringify(items.slice(0,100)));}catch{el("status").textContent="Results generated, but browser storage is full; export or remove old history."; }};
const esc=value=>String(value).replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const fmtDate=value=>new Date(value).toLocaleString();
function showView(name){document.querySelectorAll(".view").forEach(v=>v.classList.toggle("active",v.id==="view-"+name));document.querySelectorAll(".nav-item").forEach(v=>v.classList.toggle("active",v.dataset.view===name));const titles={dashboard:"Dashboard",analyze:"New analysis",compare:"Compare algorithms",analytics:"Document analytics",history:"Analysis history"};el("page-title").textContent=titles[name]||"Dashboard";if(name==="dashboard")renderDashboard();if(name==="history")renderHistory();if(name==="analytics")renderAnalytics();}
document.querySelectorAll("[data-view]").forEach(node=>node.addEventListener("click",()=>showView(node.dataset.view)));
function syncCounts(){el("char-count").textContent=input.value.length.toLocaleString()+" / 50,000";}
input.addEventListener("input",syncCounts);
const sample="Artificial intelligence is transforming modern education by providing personalized learning experiences for students. AI-powered learning platforms analyze student performance, identify knowledge gaps, and recommend suitable study materials. Teachers can use artificial intelligence tools to automate routine tasks, evaluate student progress, and improve classroom engagement. Machine learning and natural language processing are helping educational institutions develop intelligent tutoring systems. However, schools must also address data privacy, algorithmic bias, and responsible AI usage. The future of education depends on combining innovative technology with human creativity, critical thinking, and effective teaching practices.";
el("sample-btn").addEventListener("click",()=>{input.value=sample;syncCounts();});
function selectedMethod(){return document.querySelector('input[name="method"]:checked').value;}
function renderKeywords(rows){el("keyword-list").replaceChildren(...rows.map(item=>{const chip=document.createElement("div");chip.className="keyword";const term=document.createElement("strong");term.textContent=item.keyword;const score=document.createElement("span");score.textContent=Number(item.score).toFixed(3);chip.append(term,score);return chip;}));}
function saveAnalysis(record){const items=readHistory();items.unshift(record);writeHistory(items);latestAnalysis=record;renderDashboard();}
async function runExtraction(){
 const text=input.value.trim(),method=selectedMethod(),top_n=Number(el("top-n").value),div=Number(diversity.value);
 if(text.length<10){el("status").textContent="Please enter at least 10 characters.";return;}
 extractButton.disabled=true;el("status").textContent="Extracting keywords with the existing lightweight models...";
 try{const response=await fetch("/api/extract",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({text,method,top_n,diversity:div})});const data=await response.json();if(!response.ok||!data.success)throw new Error(data.error||"Extraction failed.");
 last=data.keywords||[];renderKeywords(last);el("results-meta").textContent=data.count+" keywords · "+LABELS[method]+" · "+data.processing_time+"s · diversity "+div.toFixed(2);el("results-section").hidden=false;el("status").textContent="Extraction completed successfully. Saved to this browser's history.";
 const record={id:crypto.randomUUID?crypto.randomUUID():String(Date.now()),title:(el("document-file").files[0]?.name||"Text analysis"),text,method,top_n,diversity:div,keywords:last,processing_time:data.processing_time,created_at:new Date().toISOString()};
 saveAnalysis(record);el("results-section").scrollIntoView({behavior:"smooth",block:"start"});
 }catch(error){el("status").textContent=error.message;}finally{extractButton.disabled=false;}
}
extractButton.addEventListener("click",runExtraction);
diversity.addEventListener("input",()=>el("diversity-value").textContent=Number(diversity.value).toFixed(2));
el("top-n").addEventListener("input",()=>el("top-n-value").textContent=el("top-n").value);
el("copy-btn").addEventListener("click",async()=>{try{await navigator.clipboard.writeText(last.map(x=>x.keyword+"\t"+x.score).join("\n"));el("copy-btn").textContent="Copied!";}catch{el("copy-btn").textContent="Copy unavailable";}});
el("document-file").addEventListener("change",async event=>{const file=event.target.files[0];if(!file)return;el("upload-status").textContent="Reading "+file.name+"...";const form=new FormData();form.append("file",file);try{const response=await fetch("/api/documents/parse",{method:"POST",body:form});const data=await response.json();if(!response.ok||!data.success)throw new Error(data.error||"Document parsing failed.");input.value=data.text;syncCounts();el("upload-status").textContent="Loaded "+data.filename+" · "+data.characters.toLocaleString()+" characters. Review the text, then extract."; }catch(error){el("upload-status").textContent=error.message;event.target.value="";}});
async function compare(){const text=el("compare-text").value.trim(),top_n=Number(el("compare-top-n").value),diversity=Number(el("compare-diversity").value);if(text.length<10){el("compare-status").textContent="Enter at least 10 characters.";return;}if(!Number.isFinite(diversity)||diversity<0||diversity>1){el("compare-status").textContent="Diversity must be between 0 and 1.";return;}const button=el("compare-btn");button.disabled=true;el("compare-status").textContent="Running all four methods...";try{const response=await fetch("/api/compare",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({text,top_n,diversity})});const data=await response.json();if(!response.ok||!data.success)throw new Error(data.error||"Comparison failed.");const grid=el("comparison-results");grid.replaceChildren();for(const method of METHODS){const rows=data.results[method]||[];const card=document.createElement("article");card.className="panel compare-card";const title=document.createElement("h3");title.textContent=LABELS[method];card.append(title);rows.forEach((row,index)=>{const line=document.createElement("div");line.className="compare-row";line.innerHTML="<span>"+(index+1)+". "+esc(row.keyword)+"</span><b>"+Number(row.score).toFixed(3)+"</b>";card.append(line);});grid.append(card);}const common=document.createElement("article");common.className="panel common-card";common.innerHTML="<h3>Keywords shared by all four methods</h3>"+((data.common_keywords||[]).map(x=>'<span class="tag">'+esc(x)+'</span>').join("")||'<span class="muted">No exact shared keywords in the returned top results.</span>');grid.append(common);el("compare-status").textContent="Comparison complete · "+data.processing_time+" seconds total."; }catch(error){el("compare-status").textContent=error.message;}finally{button.disabled=false;}}
el("compare-btn").addEventListener("click",compare);
function renderDashboard(){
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
function renderAnalytics(){
 const items=readHistory(),selector=el("analytics-source"),selected=selector.value;el("topic-results").replaceChildren();el("topic-status").textContent="Select an analysis, then discover its topics.";selector.replaceChildren(new Option("Latest analysis","latest"));items.forEach((x,i)=>selector.add(new Option(x.title+" · "+fmtDate(x.created_at),String(i))));if(selected!=="latest"&&Number(selected)<items.length)selector.value=selected;
 const record=items[selector.value==="latest"?0:Number(selector.value)],cloud=el("word-cloud"),chart=el("frequency-chart"),table=el("analytics-table");cloud.replaceChildren();chart.replaceChildren();table.replaceChildren();
 if(!record){cloud.textContent="Run and save an analysis to generate a keyword cloud.";cloud.className="word-cloud empty-state";chart.textContent="Keyword frequency will appear here.";chart.className="frequency-list empty-state";table.innerHTML='<tr><td colspan="3" class="empty-state">No analysis selected.</td></tr>';el("analytics-meta").textContent="";return;}
 cloud.className="word-cloud";chart.className="frequency-list";const max=Math.max(1,...record.keywords.map(x=>Number(x.score)||0));
 const source=record.text.toLowerCase();const occurrenceCounts=record.keywords.map(item=>{const term=item.keyword.toLowerCase();let count=0,pos=0;while((pos=source.indexOf(term,pos))!==-1){count++;pos+=Math.max(1,term.length);}return count;});const occurrenceMax=Math.max(1,...occurrenceCounts);record.keywords.forEach((item,index)=>{const count=occurrenceCounts[index];
  const word=document.createElement("span");word.className="cloud-word";word.style.fontSize=(14+(Number(item.score)||0)/max*22)+"px";word.textContent=item.keyword;cloud.append(word);
  const tr=document.createElement("tr");tr.innerHTML="<td>"+esc(item.keyword)+"</td><td>"+Number(item.score).toFixed(4)+"</td><td>"+count+"</td>";table.append(tr);
  const bar=document.createElement("div");bar.className="frequency-row";bar.innerHTML="<span>"+esc(item.keyword)+"</span><div class='usage-track'><i style='width:"+Math.max(3,count/occurrenceMax*100)+"%'></i></div><b>"+count+"</b>";chart.append(bar);
 });el("analytics-meta").textContent=record.title+" · "+fmtDate(record.created_at);
}
el("history-search").addEventListener("input",renderHistory);el("history-method").addEventListener("change",renderHistory);
el("analytics-source").addEventListener("change",renderAnalytics);

async function discoverTopics(){
 const items=readHistory(),selector=el("analytics-source"),record=items[selector.value==="latest"?0:Number(selector.value)];
 if(!record){el("topic-status").textContent="Run or select a saved analysis first.";return;}
 const button=el("topic-btn");button.disabled=true;el("topic-status").textContent="Discovering document topics...";
 try{
  const response=await fetch("/api/topics",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({text:record.text,num_topics:Number(el("topic-count").value),words_per_topic:Number(el("topic-words").value)})});
  const data=await response.json();if(!response.ok||!data.success)throw new Error(data.error||"Topic discovery failed.");
  const output=el("topic-results");output.replaceChildren();
  data.topics.forEach(topic=>{
   const card=document.createElement("article");card.className="panel compare-card";
   const heading=document.createElement("h3");heading.textContent="Topic "+topic.topic_id+" · "+topic.label;card.append(heading);
   const meta=document.createElement("p");meta.className="muted";meta.textContent="Average document share: "+(topic.document_share*100).toFixed(1)+"%";card.append(meta);
   topic.keywords.forEach(item=>{const row=document.createElement("div");row.className="compare-row";const name=document.createElement("span");name.textContent=item.keyword;const score=document.createElement("b");score.textContent=item.weight.toFixed(2);row.append(name,score);card.append(row);});
   output.append(card);
  });
  el("topic-status").textContent="Discovered "+data.topics.length+" topics from "+data.segments_analyzed+" text segments · "+data.processing_time+"s. Topics are exploratory and may need human interpretation.";
 }catch(error){el("topic-status").textContent=error.message;}finally{button.disabled=false;}
}
el("topic-btn").addEventListener("click",discoverTopics);

renderDashboard();syncCounts();el("diversity-value").textContent=Number(diversity.value).toFixed(2);el("top-n-value").textContent=el("top-n").value;
