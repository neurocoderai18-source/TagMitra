"use strict";
// Client-side version of the five review checks. It is used only by the
// public S3 fallback: rows remain in the visitor's browser and are never
// sent to Ghost Toll. The Lambda path uses fleet/audit.py instead.
(() => {
  const classes={car:"Car / jeep / van",lcv:"LCV",bus_truck:"Bus / truck",multi_axle:"Multi-axle"};
  const words=value=>new Set(String(value||"").toLowerCase().match(/[a-z0-9]+/g)||[]);
  const earth=(a,b)=>{const r=Math.PI/180,dlat=(b.lat-a.lat)*r,dlon=(b.lon-a.lon)*r,h=Math.sin(dlat/2)**2+Math.cos(a.lat*r)*Math.cos(b.lat*r)*Math.sin(dlon/2)**2;return 6371*2*Math.asin(Math.sqrt(Math.min(1,h)));};
  const parseTime=value=>{let text=String(value||"").trim();if(!text)throw Error("Each transaction needs an ISO date and time.");if(!/[zZ]$|[+-]\d\d:\d\d$/.test(text))text+="+05:30";const parsed=new Date(text);if(Number.isNaN(parsed.valueOf()))throw Error("Use an ISO date and time, for example 2026-11-14T14:32:00+05:30.");return parsed;};
  function match(value,catalog){
    const valueText=String(value||"").replace(/\s+/g," ").trim().toLowerCase();if(!valueText)return null;
    for(const [id,p] of Object.entries(catalog))if(valueText===id.toLowerCase()||valueText.includes(p.name.toLowerCase())||p.name.toLowerCase().includes(valueText))return id;
    const source=words(valueText);for(const [id,p] of Object.entries(catalog)){const other=words(p.name),overlap=[...source].filter(word=>other.has(word)).length;if(overlap&&overlap/Math.max(other.size,1)>=.5)return id;}return null;
  }
  function audit(rawRows,vehicleClass="car"){
    if(!classes[vehicleClass])throw Error("Choose a supported vehicle class.");
    if(!Array.isArray(rawRows)||rawRows.length<1||rawRows.length>500)throw Error("Upload 1–500 transaction rows.");
    const catalog=window.GHOST_STATIC_CATALOG||{}, unmatched=[];
    const rows=rawRows.filter(row=>row&&typeof row==="object").map((row,index)=>{
      const source=row.plazaName??row.plaza_name??row.plaza??row.toll??"";const plaza=match(source,catalog);const amount=Number(row.amount??row.amt??row.debit);
      if(!Number.isFinite(amount)||amount<=0||amount>100000)throw Error("Each transaction needs a positive amount in rupees.");
      if(!plaza)unmatched.push(String(source||"Unmatched toll"));
      return {id:String(row.transaction_id??row.transactionId??row.id??("ROW-"+(index+1))).slice(0,100),time:parseTime(row.timestamp??row.date??row.datetime??row.time),amount:Math.round(amount*100)/100,plaza,sourcePlaza:String(source||plaza||"Unmatched toll")};
    }).sort((a,b)=>a.time-b.time||a.id.localeCompare(b.id));
    if(!rows.length)throw Error("No valid transaction rows were found.");
    const ref=row=>{const p=catalog[row.plaza];return {transaction:row.id,plaza:p.name,state:p.state,amount:row.amount,time:row.time.toISOString(),lat:p.lat,lon:p.lon};};
    const finding=(type,severity,amount,title,explanation,transactions,details={})=>({type,severity,amount:Math.round(amount*100)/100,title,explanation,transactions:transactions.map(ref),...details});
    const findings=[];
    for(let i=0;i<rows.length-1;i++){
      const [a,b]=[rows[i],rows[i+1]];if(!a.plaza||!b.plaza||a.plaza===b.plaza)continue;const seconds=(b.time-a.time)/1000;if(seconds<=0)continue;const km=earth(catalog[a.plaza],catalog[b.plaza]),speed=km*3600/seconds;
      if(speed>180)findings.push(finding("IMPOSSIBLE_JOURNEY",speed>1000?"critical":"high",b.amount,"Impossible journey",`The minimum straight-line journey requires ${Math.round(speed).toLocaleString("en-IN")} km/h. Road distance can only be longer; review the later debit.`,[a,b],{distanceKm:Math.round(km*10)/10,timeMinutes:Math.round(seconds/6)/10,requiredSpeed:Math.round(speed),reviewTransaction:b.id}));
    }
    for(let i=0;i<rows.length-1;i++){
      const [a,b]=[rows[i],rows[i+1]],seconds=(b.time-a.time)/1000;if(a.plaza&&a.plaza===b.plaza&&Math.abs(a.amount-b.amount)<=1&&seconds>0&&seconds<=60)findings.push(finding("DUPLICATE_CHARGE","high",b.amount,"Duplicate debit",`Two matching debits appeared at the same plaza ${Math.round(seconds)} seconds apart. Ask the issuer to verify the second transaction.`,[a,b],{timeSeconds:Math.round(seconds),reviewTransaction:b.id}));
    }
    for(const row of rows){if(!row.plaza)continue;const rates=catalog[row.plaza].rates||{},expected=rates[vehicleClass];if(!expected||row.amount<=expected*1.05)continue;const chargedAs=Object.entries(rates).find(([name,rate])=>name!==vehicleClass&&Math.abs(row.amount-rate)<=Math.max(2,rate*.03));if(chargedAs)findings.push(finding("WRONG_CLASS","high",row.amount-expected,"Possible wrong vehicle class",`This ${classes[vehicleClass]} profile is expected to pay ₹${expected.toFixed(0)}; the ₹${row.amount.toFixed(0)} debit matches the ${classes[chargedAs[0]]} rate. Verify the plaza tariff effective on that date.`,[row],{expectedAmount:expected,chargedAs:chargedAs[0],reviewTransaction:row.id}));}
    const known=rows.filter(row=>row.plaza);if(known.length>=4)for(const row of known){const nearest=Math.min(...known.filter(other=>other!==row).map(other=>earth(catalog[row.plaza],catalog[other.plaza])));if(nearest>500)findings.push(finding("PHANTOM_TOLL","high",row.amount,"Isolated toll debit",`This plaza is ${Math.round(nearest).toLocaleString("en-IN")} km from the nearest other known crossing in this statement. It is inconsistent with the observed travel pattern and should be checked.`,[row],{nearestKm:Math.round(nearest),reviewTransaction:row.id}));}
    for(let i=0;i<rows.length;i++){const first=rows[i];if(!first.plaza)continue;for(let j=i+1;j<rows.length;j++){const second=rows[j],hours=(second.time-first.time)/3600000;if(hours>24)break;if(second.plaza!==first.plaza||hours<2||Math.abs(second.amount-first.amount)>1)continue;if(rows.slice(i+1,j).some(row=>row.plaza&&row.plaza!==first.plaza))continue;findings.push(finding("MISSING_EXEMPTION","medium",second.amount/2,"Check return-trip entitlement",`Two full-rate debits at the same plaza occurred ${hours.toFixed(1)} hours apart without an intervening plaza. Check whether your issuer, pass, or local concession entitled the return crossing to a discount.`,[first,second],{timeHours:Math.round(hours*10)/10,reviewTransaction:second.id}));break;}}
    const rank={critical:0,high:1,medium:2};findings.sort((a,b)=>rank[a.severity]-rank[b.severity]||b.amount-a.amount||a.type.localeCompare(b.type));findings.forEach((item,index)=>item.id=`audit-${index+1}-${item.type.toLowerCase()}`);
    return {summary:{transactions:rows.length,matched:known.length,unmatched:[...new Set(unmatched)].sort(),findings:findings.length,atRisk:Math.round(findings.reduce((sum,item)=>sum+item.amount,0)*100)/100,vehicleClass},findings,transactions:known.map(row=>({...ref(row),matched:true})),plazas:Object.entries(catalog).map(([id,p])=>({id,name:p.name,state:p.state,lat:p.lat,lon:p.lon})),synthetic:false};
  }
  window.GHOST_STATIC_AUDIT=audit;
})();
