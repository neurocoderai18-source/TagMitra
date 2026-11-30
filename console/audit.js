"use strict";
// Historical statement audit. It is intentionally separate from the live
// provider/tracker case view: a past statement can find candidates, whereas
// tracker evidence is what can attribute a specific live debit.
(() => {
  const $ = id => document.getElementById(id);
  let report = null, selected = null;
  const money = value => new Intl.NumberFormat("en-IN", {style:"currency", currency:"INR", maximumFractionDigits:2}).format(value || 0);
  const typeName = type => type.replaceAll("_", " ").toLowerCase().replace(/\b\w/g, l => l.toUpperCase());
  const safe = value => String(value).replace(/[&<>"']/g, char => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"})[char]);

  function csv(text) {
    const rows = []; let row = [], cell = "", quote = false;
    for (let i=0; i<text.length; i++) {
      const c=text[i], next=text[i+1];
      if (c === '"' && quote && next === '"') { cell += '"'; i++; }
      else if (c === '"') quote = !quote;
      else if (c === "," && !quote) { row.push(cell.trim()); cell=""; }
      else if ((c === "\n" || c === "\r") && !quote) { if (c === "\r" && next === "\n") i++; row.push(cell.trim()); if (row.some(Boolean)) rows.push(row); row=[]; cell=""; }
      else cell += c;
    }
    if (cell || row.length) { row.push(cell.trim()); rows.push(row); }
    if (rows.length < 2) return [];
    const headers = rows.shift().map(value => value.trim().toLowerCase().replaceAll(" ", "_"));
    return rows.filter(values => values.some(Boolean)).map((values, index) => {
      const item = {}; headers.forEach((header, col) => item[header] = values[col] || "");
      return {plazaName:item.plazaname || item.plaza_name || item.plaza || item.toll || item.tollname || "", amount:item.amount || item.amt || item.debit || "", timestamp:item.timestamp || item.date || item.datetime || item.time || "", transaction_id:item.transaction_id || item.transactionid || item.txn_id || item.id || "ROW-"+(index+2)};
    });
  }

  async function readFile(file) {
    if (!file || file.size > 100000) throw Error("Choose a CSV or JSON statement smaller than 100 KB for this prototype.");
    const text = await file.text();
    if (file.name.toLowerCase().endsWith(".json")) {
      const value = JSON.parse(text); return Array.isArray(value) ? value : value.transactions || [];
    }
    return csv(text);
  }
  function dataUrl(file) {
    if (!file || file.size > 5 * 1024 * 1024) return Promise.reject(Error("Choose a PNG, JPEG or single-page PDF smaller than 5 MB."));
    return new Promise((resolve,reject) => { const reader=new FileReader();reader.onerror=()=>reject(Error("The statement image could not be read."));reader.onload=()=>resolve(reader.result);reader.readAsDataURL(file); });
  }

  function draw() {
    const box=$("indiaMap"), canvas=box.querySelector("canvas"), context=canvas.getContext("2d");
    const width=canvas.clientWidth, height=canvas.clientHeight, dpr=window.devicePixelRatio || 1;
    if (!width || !height || !report) return;
    canvas.width=Math.round(width*dpr); canvas.height=Math.round(height*dpr); context.setTransform(dpr,0,0,dpr,0,0);
    context.fillStyle="#fffaf2"; context.fillRect(0,0,width,height);
    context.strokeStyle="#f0dfcb"; context.lineWidth=1;
    for(let x=0;x<width;x+=42){context.beginPath();context.moveTo(x,0);context.lineTo(x,height);context.stroke();}
    for(let y=0;y<height;y+=42){context.beginPath();context.moveTo(0,y);context.lineTo(width,y);context.stroke();}
    const project = point => [(point.lon-68)/(98-68)*(width-34)+17, (36-point.lat)/(36-7)*(height-34)+17];
    // Approximate India outline gives context without claiming to be a boundary dataset.
    const outline=[[68,24],[70,22],[72,19],[73,16],[75,12],[77,9],[78,8],[80,9],[81,12],[82,15],[84,18],[86,21],[89,22],[92,24],[94,27],[96,28],[95,30],[93,31],[91,29],[88,28],[85,30],[82,32],[79,34],[76,33],[73,32],[71,29],[68,24]];
    context.beginPath(); outline.forEach(([lon,lat],i)=>{const [x,y]=project({lon,lat});i?context.lineTo(x,y):context.moveTo(x,y);}); context.closePath();context.fillStyle="#fff0dc";context.fill();context.strokeStyle="#f4b268";context.stroke();
    const reviewIds=new Set(report.findings.flatMap(f=>f.transactions.map(t=>t.transaction)));
    const lines=report.findings.filter(f=>f.type === "IMPOSSIBLE_JOURNEY");
    for(const finding of lines){const [a,b]=finding.transactions; if(!a || !b) continue; const start=project(a), end=project(b);context.strokeStyle="#ff786c";context.lineWidth=2;context.setLineDash([5,4]);context.beginPath();context.moveTo(...start);context.lineTo(...end);context.stroke();context.setLineDash([]);}
    for(const plaza of report.plazas){const [x,y]=project(plaza);context.fillStyle="#f4a261";context.globalAlpha=.58;context.beginPath();context.arc(x,y,2.4,0,2*Math.PI);context.fill();} context.globalAlpha=1;
    for(const txn of report.transactions){const [x,y]=project(txn); const review=reviewIds.has(txn.transaction);context.fillStyle=review?"#ea580c":"#fbbf24";context.beginPath();context.arc(x,y,review?5:3.4,0,2*Math.PI);context.fill();if(review){context.strokeStyle="#7c2d12";context.lineWidth=1.5;context.stroke();}}
    context.fillStyle="#7c2d12";context.font="600 12px Segoe UI";context.fillText("REFERENCE PLAZA CATALOGUE · ILLUSTRATIVE RECORDS",14,20);
  }

  function detail(finding) {
    const values = [
      ["Review category", typeName(finding.type)], ["Assessment", finding.title], ["Amount to check", money(finding.amount)],
      ...finding.transactions.map((t,index)=>[index ? "Related transaction" : "Transaction", `${t.plaza}, ${new Date(t.time).toLocaleString("en-IN",{timeZone:"Asia/Kolkata"})} IST · ${money(t.amount)} · ${t.transaction}`])
    ];
    if (finding.requiredSpeed) values.push(["Minimum required speed", finding.requiredSpeed.toLocaleString("en-IN")+" km/h"]);
    if (finding.distanceKm) values.push(["Straight-line lower bound", finding.distanceKm+" km"]);
    if (finding.chargedAs) values.push(["Tariff match", finding.chargedAs.replaceAll("_"," ")]);
    window.show("Review finding", [
      window.element("p", finding.explanation),
      ...values.map(([name,value])=>{const p=window.element("p","");p.append(window.element("strong",name+": "),document.createTextNode(value));return p;}),
      window.element("p","This is a screening result. Check the issuer’s records before submitting a complaint.","warn")
    ]);
  }

  function render() {
    if (!report) return;
    $("audit").hidden=false;
    $("auditBadge").textContent=report.synthetic?"Illustrative records":"Statement review";
    $("auditTransactions").textContent=report.summary.transactions;
    $("auditFindingsCount").textContent=report.summary.findings;
    $("auditAmount").textContent=money(report.summary.atRisk);
    $("auditNotice").textContent=report.synthetic ? "Illustrative records show each review check. Findings are review prompts, not proof of an incorrect debit." : "Only the rows you supplied were analysed in this browser. Findings are review prompts, not proof of an incorrect debit.";
    const target=$("auditFindings"); target.replaceChildren();
    report.findings.forEach(finding => {
      const button=document.createElement("button");button.className="auditFinding "+finding.severity+(selected===finding.id?" selected":"");button.type="button";
      button.innerHTML=`<span>${safe(typeName(finding.type))}</span><b>${safe(finding.title)}</b><small>${safe(finding.explanation)}</small><em>${money(finding.amount)} to check</em>`;
      button.onclick=()=>{selected=finding.id;render();detail(finding);};target.append(button);
    });
    if (!report.findings.length) target.textContent="No review findings in the matched transactions.";
    requestAnimationFrame(draw);
    $("audit").scrollIntoView({behavior:"smooth",block:"start"});
  }

  async function loadDemo() { report=await window.GHOST_AUDIT_REQUEST("/audit/demo"); selected=report.findings[0]?.id || null; $("access").close();render(); }
  function uploader() {
    const deviceOnly=Boolean(window.GHOST_STATIC_AUDIT);
    if (!window.GHOST_AUDIT_AUTH() && !deviceOnly) { window.show("Sign in required",[window.element("p","Sign in first to analyse and keep a private statement audit. The public synthetic audit needs no account."),window.action("Sign in / create account",async()=>window.GHOST_AUDIT_SIGNIN())]); return; }
    const form=document.createElement("form"),file=document.createElement("input"),klass=document.createElement("select"),feedback=window.element("p","","warn");
    file.type="file";file.accept=".csv,.json,.pdf,image/png,image/jpeg,application/pdf,application/json,text/csv";file.required=true;
    [["car","Car / jeep / van"],["lcv","LCV"],["bus_truck","Bus / truck"],["multi_axle","Multi-axle"]].forEach(([value,label])=>klass.add(new Option(label,value)));
    form.append(window.field("FASTag statement (CSV or JSON)",file),window.field("Vehicle class",klass),feedback);
    const submit=window.element("button","Analyse statement","primary");form.append(submit);
    form.onsubmit=async event=>{event.preventDefault();submit.disabled=true;try {const chosen=file.files[0];let transactions;if(chosen?.type.startsWith("image/") || chosen?.type === "application/pdf"){const ocr=await window.GHOST_AUDIT_REQUEST("/ocr","POST",{image:await dataUrl(chosen)});transactions=ocr.transactions;}else transactions=await readFile(chosen);if(!transactions.length)throw Error("No usable toll rows were found. Try CSV/JSON or a clearer statement image.");report=await window.GHOST_AUDIT_REQUEST("/audits","POST",{transactions,vehicleClass:klass.value});selected=report.findings[0]?.id||null;$("access").close();render();} catch(error){feedback.textContent=error.message;} finally {submit.disabled=false;}};
    window.show("Check a historical statement",[window.element("p",deviceOnly?"CSV/JSON is analysed in this browser and is not uploaded to TagMitra. Image/PDF OCR requires the cloud processing service.":"CSV/JSON works in the local preview. On the deployed AWS app, a PNG/JPEG or single-page PDF statement is encrypted in the private evidence inbox (30-day retention), read by Amazon Textract, then passed to the same private audit."),form]);
  }
  function open() { window.show("Historical FASTag review",[window.element("p","TagMitra checks an older FASTag history for five patterns: impossible journey, duplicate debit, wrong class, isolated toll, and return-trip entitlement."),window.action("Open illustrative review",loadDemo),window.action("Upload my statement",uploader)]); }
  function packet() {
    if (!report) return; const title=report.synthetic?"TAGMITRA — ILLUSTRATIVE REVIEW":"TAGMITRA — FASTag review packet";
    const text=[title,"Generated: "+new Date().toISOString(),"",`Transactions checked: ${report.summary.transactions}`,`Charges to review: ${report.summary.findings}`,`Value at risk: ${money(report.summary.atRisk)}`,"",...report.findings.flatMap((finding,index)=>[`[${index+1}] ${typeName(finding.type)} — ${finding.title}`,finding.explanation,...finding.transactions.map(t=>`${t.transaction} | ${t.plaza} | ${t.time} | ${money(t.amount)}`),`Amount to check: ${money(finding.amount)}`,""]),"Next: verify these screening findings with your FASTag issuer or the IHMCL/NHAI grievance channel before raising a complaint."].join("\n");
    const blob=new Blob([text],{type:"text/plain"}),link=document.createElement("a");link.href=URL.createObjectURL(blob);link.download="ghost-toll-review-packet.txt";link.click();setTimeout(()=>URL.revokeObjectURL(link.href),1000);
  }
  $("auditOpen").onclick=open;$("auditClose").onclick=()=>$("audit").hidden=true;$("auditPacket").onclick=packet;
  new ResizeObserver(draw).observe($("indiaMap"));
})();
