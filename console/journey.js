"use strict";

function field(label, control) {
  const wrap = document.createElement("label");
  wrap.className = "field";
  wrap.append(document.createTextNode(label), control);
  return wrap;
}

function input(type, name, autocomplete) {
  const node = document.createElement("input");
  Object.assign(node, {type, name, autocomplete, required:true});
  return node;
}

function submitForm(form, button, submit) {
  const feedback = element("p", "", "warn");
  feedback.setAttribute("role","status");
  form.append(button, feedback);
  form.onsubmit = async event => {
    event.preventDefault();
    button.disabled = true;
    try { await submit(); }
    catch (error) { feedback.textContent = error.message; }
    finally { button.disabled = false; }
  };
}

function localAccess(signup = false) {
  const form = document.createElement("form");
  const name = input("text","username","username");
  const password = input("password","password",signup ? "new-password" : "current-password");
  name.minLength = 3; name.maxLength = 80;
  password.minLength = 12; password.maxLength = 256;
  form.append(field(config.mode === "ec2" ? "Email or account name" : "Local username", name), field("Password (12 or more characters)", password));
  submitForm(form, element("button", signup ? "Create account" : "Sign in", "primary"), async () => {
    const identity = await request(signup ? "/local/register" : "/local/login", "POST",
      {username:name.value, password:password.value});
    sessionStorage.setItem("identity", JSON.stringify(identity));
    location.replace(location.pathname);
  });
  const hosted = config.mode === "ec2";
  show(signup ? (hosted ? "Create your TagMitra account" : "Create a local account") : (hosted ? "Sign in to TagMitra" : "Sign in on this computer"), [
    element("p", hosted ? "Your vehicles, evidence and case history are isolated inside your private account." : "This account belongs to the local preview. Use a new password here. The hosted app uses Amazon Cognito."),
    form, action(signup ? (hosted ? "I already have an account" : "I have a local account") : (hosted ? "Create an account" : "Create a local account"), () => localAccess(!signup))]);
}

const issuerLabels = {other:"Other issuer / unsure", hdfc:"HDFC Bank", icici:"ICICI Bank", sbi:"State Bank of India"};
const issuerRoutes = {
  icici:["Open ICICI FASTag portal ↗","https://myfastag.icicibank.com/CUSTLOGIN/Default.aspx",
    "Sign in to the bank portal and open Helpdesk → Raise Request/Complaint."],
  sbi:["Open SBI complaint portal ↗","https://crcf.bank.sbi/ccf",
    "Open SBI’s complaint form and report the incorrect FASTag deduction with the transaction details."],
  hdfc:["Open HDFC FASTag dispute instructions ↗","https://v.hdfc.bank.in/htdocs/common/fastag/faq.html",
    "HDFC accepts FASTag disputes through Service Request in its customer portal. Its FASTag FAQ explains the steps."],
  other:["Find my bank on NPCI ↗","https://www.npci.org.in/product/netc/netc-fastag-helpline",
    "Find the bank that issued your tag and contact its FASTag team with these transaction IDs."]
};
function configureVehicle() {
  const form = document.createElement("form");
  const vehicle = input("text","vehicle","off");
  vehicle.pattern = "[A-Za-z0-9_.\\-]{1,80}";
  vehicle.maxLength = 80;
  const issuer = document.createElement("select");
  for (const [id,label] of Object.entries(issuerLabels)) issuer.add(new Option(label,id));
  form.append(field("Vehicle ID used by your toll source", vehicle), field("FASTag issuer", issuer));
  submitForm(form, element("button","Save vehicle","primary"), async () => {
    const saved = await request("/vehicles","POST",{vehicle:vehicle.value.trim(),issuer:issuer.value});
    selectedVehicle = saved.vehicle;
    resetReviewChoice();
    $("access").close();
    await poll(epoch);
    renderJourney();
  });
  show("Add or update a vehicle", [element("p","Use the identifier from your authorised toll source. You can save the same ID again to update its bank."),form]);
}

async function manageFeed() {
  if (config.mode === "static") {
    show("Automatic FASTag source",[
      element("p","A public website cannot retrieve bank FASTag records by vehicle number. Automatic syncing needs an authorised issuer or fleet-provider integration."),
      element("p","For this vehicle workspace, use Check a statement to analyse a CSV or JSON export. Authorised provider feeds are available when cloud processing access is enabled.")
    ]);
    return;
  }
  const prompt = element("p","Ask your issuer or fleet provider to send its authorised FASTag export to this account. After the provider connects, debits arrive automatically. A vehicle ID alone cannot retrieve bank records.");
  const children = [prompt];
  const create = action(data.connection?.active ? "Replace existing feed key" : "Create feed key", async () => {
    const v = await request("/connection","POST");
    const base = new URL(apiBase,location.href).href;
    const nodes = [element("p","Give your authorised provider the events URL and secret header below. This key is shown once."),
      element("code",base+"/feeds/"+data.fleet+"/events"), element("pre","X-Feed-Key: "+v.key),
      element("p","For a Traccar tracker, forward JSON to"), element("code",base+"/feeds/"+data.fleet+"/traccar")];
    if (config.bucket) nodes.push(element("p","Authorised scheduled exports can also be delivered to"),
      element("code","s3://"+config.bucket+"/feeds/"+data.fleet+"/"));
    show("Provider connection details",nodes);
    await poll(epoch);
  });
  if (data.connection?.active) children.push(element("p","Replacing the key disconnects providers using the current key."));
  children.push(create);
  if (data.connection?.active) children.push(action("Disconnect provider", async () => {
    await request("/connection","DELETE"); $("access").close(); await poll(epoch);
  }));
  show("Connect a FASTag source",children);
}

let selectedVehicle = "", activeTrip = null;
let chosenReviewVehicle = "";
function resetReviewChoice(){
  if(config.mode!=="static")return;
  chosenReviewVehicle="";
  document.body.classList.add("source-pending");
}
function renderJourney() {
  $("setup").hidden = !token;
  $("complaint").hidden = !current();
  if (!token) return;
  const profiles = data.profiles || [];
  const select = $("tripVehicle");
  const ids = [...new Set([...profiles,...(data.vehicles || [])].map(p => p.vehicle))].sort();
  if (!ids.includes(selectedVehicle)) selectedVehicle = ids[0] || "";
  select.replaceChildren(...(ids.length ? ids : ["Add a vehicle to start"]).map(id => new Option(id,id)));
  select.value = selectedVehicle || "Add a vehicle to start";
  select.disabled = !ids.length || !!activeTrip;
  $("gpsStart").disabled = !selectedVehicle;
  $("gpsStart").hidden = !!activeTrip;
  $("gpsStop").hidden = !activeTrip;
  $("editVehicle").disabled = !!activeTrip;
  $("setupFeed").textContent = data.connection?.active ? "Manage toll source" : "Connect toll source";
  $("feedStatus").textContent = data.connection?.active ? (data.tollReceived ? "Last toll received "+day(data.tollReceived)+" "+ist(data.tollReceived)+" IST." : "Key issued. Waiting for the first toll record.") : (config.mode==="local" ? "Use Run connected demo to simulate an authorised FASTag provider, or connect your own source." : config.mode==="static" ? "Review illustrative FASTag activity for this vehicle, or check a CSV/JSON statement stored in this browser. Automatic bank sync requires an authorised provider." : "Connect an authorised provider for automatic debits.");
  $("localDemo").hidden = !(config.mode === "local" || config.mode === "static" || config.mode === "ec2");
  $("localDemo").textContent = config.mode === "static" ? "Review FASTag activity" : config.mode === "ec2" ? "Load sample provider activity" : "Run connected demo";
  $("localDemo").disabled = !selectedVehicle;
}

async function runConnectedDemo() {
  if (!selectedVehicle) return;
  const result = await request("/local/connected-feed-demo","POST",{vehicle:selectedVehicle});
  if(config.mode==="static")chosenReviewVehicle=result.vehicle;
  setGps((config.mode==="static"?"Illustrative FASTag activity":config.mode==="ec2"?"Sample provider activity":"Synthetic provider feed")+" loaded for "+result.vehicle+". Location evidence will arrive in a few seconds.");
  await poll(epoch);
}

function nearPlaza(lat, lon) {
  const rad = Math.PI / 180;
  return config.plazas.some(p => {
    const h = Math.sin((lat-p.lat)*rad/2)**2 + Math.cos(lat*rad)*Math.cos(p.lat*rad)*Math.sin((lon-p.lon)*rad/2)**2;
    return 6371 * 2 * Math.asin(Math.sqrt(Math.min(1,h))) <= config.phoneRadiusKm;
  });
}

function setGps(message) { $("gpsStatus").textContent = message; }
function stopGps(message = "Trip sharing is off.") {
  const trip = activeTrip;
  activeTrip = null;
  if (trip) {
    if (trip.watch !== null) navigator.geolocation.clearWatch(trip.watch);
    clearTimeout(trip.expiry); clearInterval(trip.retry);
    trip.pending.length = 0;
    trip.abort.abort();
  }
  setGps(message); renderJourney();
  if (trip?.id && token) return request("/trips","DELETE",{trip:trip.id}).catch(() => {});
  return Promise.resolve();
}

async function sendFixes(trip) {
  if (activeTrip !== trip || !trip.id || trip.sending || !trip.pending.length) return;
  trip.sending = true;
  try {
    while (activeTrip === trip && trip.pending.length) {
      const fix = trip.pending[0];
      const result = await request("/fixes","POST",{...fix,trip:trip.id},trip.abort.signal);
      if (activeTrip !== trip) return;
      trip.pending.shift();
      setGps(result.accepted ? "Near-plaza fix received at "+ist(fix.time)+" IST." : "Sharing is on. Waiting for a precise near-plaza fix.");
    }
  } catch (error) {
    if (activeTrip !== trip) return;
    if ([400,401,403].includes(error.status)) await stopGps("Trip ended. "+error.message);
    else setGps("Connection interrupted. Retrying recent fixes while this trip stays open.");
  } finally { trip.sending = false; }
}

function askForGps() {
  const consent = action("Allow GPS for this trip", startGps);
  const skip = action("Continue without phone GPS", () => {
    $("access").close(); setGps("Phone GPS is off. Toll checks and linked trackers still work.");
  });
  show("Use this phone on "+selectedVehicle+"?", [
    element("p","Start while parked, with this phone in the selected vehicle. Keep this page visible during the trip."),
    element("p","Only accurate fixes within "+config.phoneRadiusKm+" km of a supported plaza are sent to your private account. Evidence is retained for up to 90 days. Hiding the page, signing out or stopping the trip ends sharing."),
    element("p","Covered plazas: "+config.plazas.map(p=>p.name).join(", ")+"."),
    consent, skip]);
}

async function startGps() {
  $("access").close();
  if (!window.isSecureContext || !navigator.geolocation) { setGps("This browser needs HTTPS or localhost and location support."); return; }
  if (!token || !selectedVehicle || activeTrip) return;
  const trip = {watch:null,id:null,pending:[],abort:new AbortController(),last:0,started:Date.now(),vehicle:selectedVehicle};
  activeTrip = trip; renderJourney(); setGps("Waiting for your browser’s location permission.");
  try {
    const grant = await request("/trips","POST",{vehicle:trip.vehicle,consent:"near-plaza-v1"});
    if (activeTrip !== trip) { await request("/trips","DELETE",{trip:grant.trip}); return; }
    trip.id = grant.trip;
    trip.expiry = setTimeout(() => stopGps("Trip ended. Start another trip to share again."),Math.max(0,grant.expires*1000-Date.now()));
    trip.retry = setInterval(() => sendFixes(trip),15000);
    trip.watch = navigator.geolocation.watchPosition(position => {
      if (activeTrip !== trip) return;
      if (position.timestamp < trip.started) { setGps("Waiting for a fresh fix from this trip."); return; }
      const {latitude:lat,longitude:lon,accuracy} = position.coords;
      if (accuracy<=0 || accuracy>150 || !nearPlaza(lat,lon)) { setGps("GPS is on. Waiting for a precise fix near a covered plaza."); return; }
      if (position.timestamp-trip.last<15000 || trip.pending.length >= 32) return;
      trip.last = position.timestamp;
      trip.pending.push({id:String(Math.floor(position.timestamp)),time:new Date(position.timestamp).toISOString(),lat,lon,accuracy});
      sendFixes(trip);
    }, error => {
      if (activeTrip !== trip) return;
      if (error.code===1) stopGps("Location permission declined. Toll checks still work. You can enable location in browser settings.");
      else setGps("Waiting for a GPS signal. You can continue without phone location.");
    }, {enableHighAccuracy:true,maximumAge:0,timeout:30000});
  } catch (error) { if (activeTrip===trip) await stopGps(error.message); }
}

function officialLink(label, href) {
  const link = element("a",label,"external");
  Object.assign(link,{href,target:"_blank",rel:"noopener noreferrer",referrerPolicy:"no-referrer"});
  return link;
}

function dispute() {
  const item = current();
  if (!item) return;
  const c = item.decision;
  const profile = data.profiles?.find(p => p.vehicle===c.vehicle);
  const rows = c.tolls.map((t,i)=>[item.places[i].name,t.id,new Date(t.time).toLocaleString("en-IN",{timeZone:"Asia/Kolkata"})+" IST",rupees(t.paise)].join(" | "));
  const demonstration = config.mode === "static";
  const summary = [demonstration ? "ILLUSTRATIVE REVIEW — VERIFY WITH ISSUER BEFORE SUBMITTING" : token ? "FASTag deduction review request" : "ILLUSTRATIVE REVIEW — VERIFY WITH ISSUER BEFORE SUBMITTING", "Vehicle: "+c.vehicle,...rows,
    "Finding: "+statuses[c.status]+".",c.flagged ? "Please verify transaction "+c.flagged+" against the plaza record." : "Please check both transactions. These records do not identify a single incorrect debit."].join("\n");
  const copy = element("textarea");
  copy.value=summary; copy.readOnly=true; copy.rows=7;
  const who = document.createElement("select");
  for (const [id,label] of Object.entries(issuerLabels)) who.add(new Option(label,id));
  who.value=profile?.issuer || "other";
  const destination = element("div","","disputeLinks");
  const update = () => {
    const [label,href,instructions] = issuerRoutes[who.value] || issuerRoutes.other;
    destination.replaceChildren(element("p",instructions),officialLink(label,href),
      officialLink("Open IHMCL complaint guidance ↗","https://ihmcl.co.in/fastag-user/"),
      officialLink("Call the national toll helpline · 1033","tel:1033"));
  };
  who.onchange=update; update();
  const status = element("p",""); status.setAttribute("role","status");
  show(token&&!demonstration ? "Dispute a FASTag deduction" : "Review dispute options",[
    element("p",token&&!demonstration ? "The summary omits GPS coordinates. The full evidence download includes them. Choose what to share with your issuer. Opening a link sends no trip details." : "Verify any finding with your issuer before submitting a complaint."),
    field("Transaction summary",copy),action("Copy summary",async()=>{
      try {await navigator.clipboard.writeText(summary);status.textContent="Summary copied.";}
      catch {copy.focus();copy.select();status.textContent="Summary selected. Use your device’s Copy command.";}
    }),status,field("Issuing bank",who),destination]);
}

document.addEventListener("visibilitychange",() => {
  if (document.hidden && activeTrip) stopGps("Trip sharing stopped when the page was hidden.");
});
window.addEventListener("pagehide",() => { if (activeTrip) stopGps(); });
