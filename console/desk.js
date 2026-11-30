"use strict";
const $ = id => document.getElementById(id);
const apiBase = window.GHOST_API.replace(/\/$/, "");
const statuses = {awaiting_gps:"Awaiting tracker evidence", review_charge:"Charge needs review",
  conflicting_gps:"Tracker evidence conflicts",duplicate_review:"Possible duplicate charge"};
const rupees = p => new Intl.NumberFormat("en-IN",{style:"currency",currency:"INR",maximumFractionDigits:2}).format(p/100);
const ist = t => t ? new Date(t).toLocaleTimeString("en-GB",{timeZone:"Asia/Kolkata",hour12:false}) : "—";
const day = t => new Date(t).toLocaleDateString("en-GB",{timeZone:"Asia/Kolkata",day:"numeric",month:"short"});
const element = (tag,text,cls) => {const n=document.createElement(tag);n.textContent=text;if(cls)n.className=cls;return n;};
let config={},run="",data={},selected="",token="",timer=0,epoch=0,lastRender="",fresh=false;
// Public reference road between the two sample plazas. Source and licence are in docs/SOURCES.md.
const expressway=[[73.285513,18.801117],[73.290604,18.79446],[73.309783,18.787281],[73.322922,18.772742],[73.329843,18.772875],[73.336579,18.769372],[73.365865,18.742356],[73.382714,18.735592],[73.445234,18.73347],[73.468758,18.741175],[73.521967,18.751573],[73.530342,18.746997],[73.534918,18.733542],[73.566883,18.710644],[73.593569,18.705382],[73.6364,18.716673],[73.645881,18.714005]];
function show(title,children) {
  $("dialogTitle").textContent=title;$("dialogBody").replaceChildren(...children);if(!$("access").open)$("access").showModal();
}
async function request(path,method="GET",payload,signal) {
  const headers=token?{Authorization:"Bearer "+token}:{};
  if(payload)headers["Content-Type"]="application/json";
  const resp=await fetch(apiBase+path,{method,headers,body:payload?JSON.stringify(payload):undefined,cache:"no-store",signal});
  const body=await resp.json();
  if(!resp.ok){const err=Error(body.error||body.message||("Request failed ("+resp.status+")"));err.status=resp.status;throw err;}
  return body;
}
// Kept deliberately small: the independent historical-audit view uses the
// same authenticated transport and never receives a token directly.
window.GHOST_AUDIT_REQUEST = request;
window.GHOST_AUDIT_AUTH = () => Boolean(token);
window.GHOST_AUDIT_SIGNIN = login;
const current=()=>data.cases?.find(x=>x.decision.id===selected)||data.cases?.[0];
function draw(){
  const canvas=$("map").querySelector("canvas"),ctx=canvas.getContext("2d"),w=canvas.clientWidth,h=canvas.clientHeight;
  const dpr=window.devicePixelRatio||1;canvas.width=Math.round(w*dpr);canvas.height=Math.round(h*dpr);ctx.scale(dpr,dpr);
  ctx.fillStyle="#fffaf2";ctx.fillRect(0,0,w,h);ctx.strokeStyle="#f0dfcb";ctx.lineWidth=1;
  for(let x=0;x<w;x+=40){ctx.beginPath();ctx.moveTo(x,0);ctx.lineTo(x,h);ctx.stroke();}
  for(let y=0;y<h;y+=40){ctx.beginPath();ctx.moveTo(0,y);ctx.lineTo(w,y);ctx.stroke();}
  const c=current();if(!c){ctx.fillStyle="#6b7280";ctx.font="15px Segoe UI";ctx.fillText("Waiting for crossing locations",22,46);return;}
  function project(p,z){
    const s=256*2**z,sin=Math.sin(Math.min(85,Math.max(-85,p.lat))*Math.PI/180);
    return [(p.lon+180)/360*s,(.5-Math.log((1+sin)/(1-sin))/(4*Math.PI))*s];
  }
  let z=15,points;
  for(;z>0;z--){points=c.places.map(p=>project(p,z));if(Math.abs(points[0][0]-points[1][0])<w*.58&&Math.abs(points[0][1]-points[1][1])<h*.54)break;}
  const ox=(points[0][0]+points[1][0]-w)/2,oy=(points[0][1]+points[1][1]-h)/2;
  const corridor=c.decision.tolls.some(t=>t.plaza==="540003")&&c.decision.tolls.some(t=>t.plaza==="540005");
  if(corridor){
    ctx.beginPath();
    expressway.forEach(([lon,lat],i)=>{const [x,y]=project({lat,lon},z);if(i)ctx.lineTo(x-ox,y-oy);else ctx.moveTo(x-ox,y-oy);});
    ctx.lineJoin="round";ctx.lineWidth=8;ctx.strokeStyle="#fed7aa";ctx.stroke();
    ctx.lineWidth=2;ctx.strokeStyle="#c2410c";ctx.stroke();
    ctx.font="12px Segoe UI";ctx.fillStyle="#9a3412";ctx.fillText("MUMBAI–PUNE EXPRESSWAY",14,23);
  }
  const px=points.map(([x,y])=>[x-ox,y-oy]);ctx.strokeStyle="#ea580c";ctx.lineWidth=2;ctx.setLineDash([5,6]);ctx.beginPath();ctx.moveTo(...px[0]);ctx.lineTo(...px[1]);ctx.stroke();ctx.setLineDash([]);
  for(const fix of c.decision.fixes){const [x,y]=project(fix,z);ctx.strokeStyle="#f97316";ctx.lineWidth=2;ctx.beginPath();ctx.arc(x-ox,y-oy,17,0,2*Math.PI);ctx.stroke();}
  px.forEach(([x,y],i)=>{const flagged=c.decision.flagged===c.decision.tolls[i].id;ctx.fillStyle=flagged?"#ea580c":"#f59e0b";ctx.beginPath();ctx.arc(x,y,7,0,2*Math.PI);ctx.fill();ctx.font="600 15px Segoe UI";const name=c.places[i].name;const nx=Math.min(w-ctx.measureText(name).width-10,Math.max(10,x+12));ctx.lineWidth=4;ctx.strokeStyle="#fffaf2";ctx.strokeText(name,nx,y+(i?25:-14));ctx.fillStyle="#17243a";ctx.fillText(name,nx,y+(i?25:-14));});
  ctx.font="12px Segoe UI";ctx.fillStyle="#6b7280";ctx.fillText(corridor?"Reference road · © OpenStreetMap contributors":"Coordinate grid · straight-line separation",10,h-10);
}
function action(text,fn){const b=element("button",text);b.onclick=async()=>{b.disabled=true;try{await fn();}catch(e){$("notice").textContent=e.message;}finally{b.disabled=false;}};return b;}
Object.assign(window,{show,element,action,field});
function tollDecision(caseData,toll){
  if(caseData?.status==="review_charge"){
    return toll.id===caseData.flagged ? {tone:"review",label:"Dispute this debit"} : {tone:"support",label:"GPS supports crossing"};
  }
  if(caseData?.status==="duplicate_review")return {tone:"review",label:"Possible duplicate"};
  if(caseData?.status==="conflicting_gps")return {tone:"hold",label:"GPS evidence conflicts"};
  return {tone:"hold",label:"GPS needed to decide"};
}
function render(){
  const item=current(),c=item?.decision;
  $("sample").textContent=config.mode==="static"||!token?"Illustrative records":"My vehicle";
  $("mode").textContent=token?"My vehicle":"FASTag activity review";
  $("intro").textContent=token?"Review FASTag activity and location evidence for this vehicle.":"Illustrative FASTag activity on the Mumbai–Pune Expressway. Watch the finding change when location evidence arrives.";
  $("account").textContent=token?(config.mode==="static"?"Change vehicle":"Sign out"):(config.mode==="static"?"Add vehicle":"Sign in / create account");
  $("replay").hidden=!!token;
  $("vehicle").textContent=c?.vehicle||data.vehicles?.[0]?.vehicle||"—";
  $("records").textContent=(data.vehicles||[]).reduce((n,v)=>n+v.events,0);
  const charge=c?.tolls.find(t=>t.id===c.flagged);
  $("money").textContent=charge?rupees(charge.paise):"—";$("checked").textContent=ist(data.health?.checked);
  $("corridor").textContent=item?item.places.map(p=>p.name).join(" / "):"Vehicle evidence";
  const flaggedIndex=c?.tolls.findIndex(t=>t.id===c.flagged),flaggedPlace=flaggedIndex>=0?item.places[flaggedIndex]?.name:"this plaza";
  const supportedIndex=c?.tolls.findIndex(t=>t.id!==c.flagged),supportedPlace=supportedIndex>=0?item.places[supportedIndex]?.name:"the other plaza";
  const phoneEvidence=c?.fixes.some(f=>f.source==="phone");
  const finding={
    awaiting_gps:"GPS needed before choosing a charge",
    review_charge:charge?"Dispute "+rupees(charge.paise)+" at "+flaggedPlace:"Charge needs review",
    conflicting_gps:"GPS evidence conflicts",
    duplicate_review:"Possible duplicate debit"
  }[c?.status]||(token?"No open cases":"Waiting for toll records");
  const reason={
    awaiting_gps:"The crossings cannot both fit this time window, but TagMitra will not guess which debit is wrong until location evidence arrives.",
    review_charge:(phoneEvidence?"Phone GPS":"Tracker evidence")+" places the vehicle near "+supportedPlace+". It does not support the "+flaggedPlace+" debit.",
    conflicting_gps:"The available location fixes support different crossings. Keep both debits open and do not file a complaint yet.",
    duplicate_review:"These transaction IDs have the same amount at the same plaza within two minutes. Review both before filing."
  }[c?.status]||(token?"Connected sources appear here as records arrive.":"The sample feed sends two toll records first, then delivers a delayed tracker fix.");
  $("finding").textContent=finding;$("reason").textContent=reason;
  const verdict=$("verdict");verdict.replaceChildren();
  if(c?.status){
    const review=c.status==="review_charge"||c.status==="duplicate_review";
    verdict.className="verdict"+(review?" review":"");
    const text=document.createElement("div");
    if(c.status==="review_charge"){
      text.append(element("strong","Recommended action"),element("span","File a complaint for the "+flaggedPlace+" debit. GPS supports the "+supportedPlace+" crossing."));
    }else if(c.status==="duplicate_review"){
      text.append(element("strong","Recommended action"),element("span","Use the issuer’s duplicate-debit process and include both transaction IDs below."));
    }else if(c.status==="conflicting_gps"){
      text.append(element("strong","Do not file a complaint yet"),element("span","Wait for another accurate location record. TagMitra keeps this case open."));
    }else{
      text.append(element("strong","No complaint is recommended yet"),element("span","The toll times conflict, but GPS has not identified which debit needs review."));
    }
    verdict.append(element("b",review?"!":"?", "mark"),text);
  }
  $("charges").replaceChildren();c?.tolls.forEach((t,i)=>{
    const decision=tollDecision(c,t),r=element("div","","charge "+decision.tone+(t.id===c.flagged?" flag":""));
    const name=element("span","");name.append(element("b",item.places[i].name),element("small",ist(t.time)+" IST · "+t.id));
    r.append(name,element("em",decision.label,"decision "+decision.tone),element("span",rupees(t.paise)));$("charges").append(r);
  });
  $("bound").textContent=c&&c.kind!=="Possible duplicate"?c.km+" km straight line · "+Math.round(c.seconds/60)+" min between crossings. Allowing for clock and location error still requires at least "+c.minSpeed+" km/h."+(item.road.available?" Road route: "+item.road.km+" km.":""):"";
  $("download").hidden=!item;
  $("complaint").hidden=!(c&&(c.status==="review_charge"||c.status==="duplicate_review"));
  $("complaint").textContent=c?.status==="review_charge"&&charge?"Prepare complaint for "+rupees(charge.paise)+" at "+flaggedPlace:c?.status==="duplicate_review"?"Prepare duplicate-debit complaint":"Prepare complaint";
  $("selector").replaceChildren();
  if(data.cases?.length>1){const select=document.createElement("select");select.ariaLabel="Select case";for(const x of data.cases){
    const flagged=x.decision.tolls.findIndex(t=>t.id===x.decision.flagged);
    const action=x.decision.status==="review_charge"&&flagged>=0?"Dispute "+rupees(x.decision.tolls[flagged].paise)+" at "+x.places[flagged].name:statuses[x.decision.status];
    const opt=element("option",x.places.map(p=>p.name).join(" / ")+" · "+action);opt.value=x.decision.id;select.append(opt);
  }select.value=c.id;select.onchange=()=>{selected=select.value;render();};$("selector").append(select);}
  $("history").replaceChildren();for(const rev of item?.history||[]){const row=element("li","");const info=element("div",statuses[rev.status]);info.append(element("small","Revision "+rev.revision+" · "+rev.eventId+(rev.flagged?" · review "+rev.flagged:"")));row.append(element("time",ist(rev.at)),info);$("history").append(row);}
  for(const f of c?.fixes||[]){const row=element("li","");const info=element("div",(f.source==="phone"?"Paired phone fix":"Tracker fix")+" · ±"+f.accuracy+" m");info.append(element("small","Captured "+day(f.time)+" "+ist(f.time)+" IST · received "+day(f.received)+" "+ist(f.received)+" IST"));row.append(element("time",ist(f.received)),info);$("history").append(row);}
  $("sources").replaceChildren(element("p",token&&config.mode!=="static"?"Vehicle workspace: "+data.fleet:"Illustrative FASTag activity and tracker fixes. Plaza coordinates come from the NETC January 2025 directory."),
     element("p",data.scheduled?"Last scheduled sync: "+day(data.scheduled.at)+" "+ist(data.scheduled.at)+" IST.":"The last processed record appears in the overview above."));
  if(token){
    if(config.emailEnabled)$("sources").append(action(data.alerts?"Disable email alerts":"Enable email alerts",async()=>{await request("/alerts",data.alerts?"DELETE":"POST");await poll(epoch);}));
  }
  $("runtime").textContent=config.mode==="aws"?"AWS vehicle console":config.mode==="ec2"?"AWS EC2 vehicle console · Verify findings with your issuer":"Independent FASTag review tool · Verify findings with your issuer";renderJourney();draw();
}
async function poll(e){
  clearTimeout(timer);if(e!==epoch)return;
  try{const next=await request(token?"/fleet":"/demo?run="+encodeURIComponent(run));if(e!==epoch)return;
    if(config.mode==="static" && token){
      const cases=next.cases.filter(item=>chosenReviewVehicle && item.decision.vehicle===chosenReviewVehicle && chosenReviewVehicle===selectedVehicle);
      next.cases=cases;
      document.body.classList.toggle("source-pending",cases.length===0);
    }
    const serialized=JSON.stringify(next);if(serialized!==lastRender){data=next;lastRender=serialized;render();}
    $("notice").textContent="";
  }catch(err){if(e!==epoch)return;
    if(token && [401,403].includes(err.status)){sessionStorage.removeItem("identity");token="";await stopGps();$("access").close();await sample();$("notice").textContent="Your session expired. Sign in again to view your vehicles.";return;}
    $("notice").textContent="Could not refresh: "+err.message;}
  if(e===epoch)timer=setTimeout(()=>poll(e),token?(["local","static","ec2"].includes(config.mode)?2500:7000):(current()?.decision.fixes.length?20000:1700));
}
async function sample(){const e=++epoch;clearTimeout(timer);lastRender="";data={};render();$("replay").disabled=true;
  try{run=(await request("/demo","POST")).run;await poll(e);}finally{$("replay").disabled=false;}}
function b64(b){return btoa(String.fromCharCode(...new Uint8Array(b))).replaceAll("+","-").replaceAll("/","_").replaceAll("=","");}
async function login(){
  if(token){await stopGps();if(config.mode==="local"||config.mode==="ec2")await request("/local/logout","POST",{});sessionStorage.removeItem("identity");token="";
    if(config.mode==="static"){location.replace(location.pathname);return;}
    location.replace((config.mode==="local"||config.mode==="ec2")?location.pathname:config.domain+"/logout?"+new URLSearchParams({client_id:config.client,logout_uri:location.origin+"/"}));return;}
  if(config.mode==="static"){
    const form=document.createElement("form"),vehicle=document.createElement("input"),issuer=document.createElement("select");
    Object.assign(vehicle,{required:true,maxLength:80,placeholder:"e.g. MH02AB1234"});
    for(const [id,label] of Object.entries({other:"Other issuer / unsure",hdfc:"HDFC Bank",icici:"ICICI Bank",sbi:"State Bank of India"}))issuer.add(new Option(label,id));
    vehicle.pattern="[A-Za-z0-9_.\\-]{1,80}";
    form.append(field("Vehicle registration number",vehicle),field("FASTag issuer",issuer));
    const start=element("button","Add vehicle","primary");form.append(start);
    const errorText=element("p","","warn");errorText.setAttribute("role","alert");form.append(errorText);
    form.onsubmit=async event=>{
      event.preventDefault();start.disabled=true;
      try {
        selectedVehicle=vehicle.value.trim().toUpperCase();
        await request("/vehicles","POST",{vehicle:selectedVehicle,issuer:issuer.value});
        document.body.classList.add("source-pending");
        token="on-device";
        sessionStorage.setItem("identity",JSON.stringify({value:token,until:Date.now()+8*60*60*1000}));
        $("vehicleEntry").hidden=true;document.body.classList.remove("entry-pending");
        await poll(++epoch);
      } catch(error){errorText.textContent=error.message;}finally{start.disabled=false;}
    };
    $("entryForm").replaceChildren(form);$("vehicleEntry").hidden=false;
    return;
  }
  if(config.mode==="local"||config.mode==="ec2"){localAccess();return;}
  if(!config.domain)throw Error("Sign-in configuration is unavailable. Refresh to retry.");
  const verifier=b64(crypto.getRandomValues(new Uint8Array(48))),state=b64(crypto.getRandomValues(new Uint8Array(20)));
  sessionStorage.setItem("pkce",JSON.stringify({state,verifier}));
  const challenge=b64(await crypto.subtle.digest("SHA-256",new TextEncoder().encode(verifier)));
  location.href=config.domain+"/oauth2/authorize?"+new URLSearchParams({response_type:"code",client_id:config.client,scope:"openid email",redirect_uri:location.origin+"/",state,code_challenge:challenge,code_challenge_method:"S256"});
}
async function boot(){
  config=await request("/config");const params=new URLSearchParams(location.search),code=params.get("code");
  if(code){const saved=JSON.parse(sessionStorage.getItem("pkce")||"null");history.replaceState({},"",location.pathname);sessionStorage.removeItem("pkce");
    if(!saved||saved.state!==params.get("state"))throw Error("Sign-in state expired. Sign in again.");
    const r=await fetch(config.domain+"/oauth2/token",{method:"POST",body:new URLSearchParams({grant_type:"authorization_code",client_id:config.client,code,code_verifier:saved.verifier,redirect_uri:location.origin+"/"})});
    if(!r.ok)throw Error("Sign-in expired. Sign in again.");const v=await r.json();sessionStorage.setItem("identity",JSON.stringify({value:v.id_token,until:Date.now()+v.expires_in*1000-30000}));}
  const saved=JSON.parse(sessionStorage.getItem("identity")||"null");if(saved?.until>Date.now())token=saved.value;
  if(config.mode==="static"&&!token){await login();return;}
  if(config.mode==="static")document.body.classList.add("source-pending");
  document.body.classList.remove("entry-pending");
  if(token)await poll(++epoch);else await sample();
}
$("download").onclick=()=>{const item=current();if(!item)return;const origin=config.mode==="static"?"Illustrative provider playback":token?"Operator feed":"Illustrative sample";const file=new Blob([JSON.stringify({project:"TagMitra",dataOrigin:origin,finding:"For operator review",...item},null,2)],{type:"application/json"});
  const a=document.createElement("a");a.href=URL.createObjectURL(file);a.download="ghost-toll-"+item.decision.id+".json";a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1000);};
$("account").onclick=()=>login().catch(e=>$("notice").textContent=e.message);
$("tripVehicle").onchange=()=>{selectedVehicle=$("tripVehicle").value;resetReviewChoice();setGps("Trip sharing is off.");};
$("editVehicle").onclick=configureVehicle;
$("setupFeed").onclick=manageFeed;
$("localDemo").onclick=()=>runConnectedDemo().catch(e=>$("notice").textContent=e.message);
$("gpsStart").onclick=askForGps;
$("gpsStop").onclick=()=>stopGps();
$("complaint").onclick=dispute;
$("replay").onclick=()=>sample().catch(e=>$("notice").textContent=e.message);
new ResizeObserver(draw).observe($("map"));boot().catch(e=>$("notice").textContent=e.message);
function installScrollMotion(){
  const items=document.querySelectorAll(".mast,.setup,.strip,.mapcard,.casecard,.ledger,.audit,.sources");
  if(matchMedia("(prefers-reduced-motion: reduce)").matches){items.forEach(item=>item.classList.add("reveal","seen"));return;}
  items.forEach((item,index)=>{item.classList.add("reveal");item.style.setProperty("--reveal-delay",Math.min(index*55,260)+"ms");});
  const observer=new IntersectionObserver(entries=>entries.forEach(entry=>{if(entry.isIntersecting){entry.target.classList.add("seen");observer.unobserve(entry.target);}}),{threshold:.08});
  items.forEach(item=>observer.observe(item));
}
installScrollMotion();

