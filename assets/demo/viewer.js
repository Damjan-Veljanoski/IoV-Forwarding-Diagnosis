"use strict";
const replay = JSON.parse(document.getElementById("replay-data").content.textContent);
let selected = 0, position = 0, timer = null;
const $ = id => document.getElementById(id);
const make = (tag, value, className) => {const e=document.createElement(tag); if(value!==undefined&&value!==null)e.textContent=String(value);if(className)e.className=className;return e;};
const add = (parent,tag,value,cls) => {const e=make(tag,value,cls);parent.append(e);return e;};
const val = value => value===null||value===undefined ? "Unknown" : typeof value==="object" ? JSON.stringify(value) : String(value);
const decimal = value => typeof value==="number" ? value.toFixed(3) : "Unknown";
function kv(parent,key,value){add(parent,"dt",key);add(parent,"dd",val(value));}
function details(parent,label,data){const d=add(parent,"details");add(d,"summary",label);add(d,"pre",JSON.stringify(data,null,2));}
function status(parent,status,diagnosis){const failure=status!=="completed";const e=add(parent,"div",undefined,"status"+(failure?" failure":diagnosis==="insufficient_evidence"?" uncertain":""));add(e,"h3",failure?"No diagnosis — execution failed":diagnosis==="insufficient_evidence"?"Insufficient evidence":diagnosis==="malicious"?"Malicious":"Benign");add(e,"div",failure?"Execution status: "+status:"Completed diagnosis", "small");}
function checks(parent,citations,verification){
  if(!citations||!citations.length){add(parent,"p","No citations in this report.","empty");return;}
  citations.forEach((c,i)=>{const item=add(parent,"div",undefined,"citation");const check=(verification&&verification.checks||[])[i];add(item,"div",c.field,"reference");add(item,"p","Measured value: "+val(c.value));add(item,"span",c.stance||"supports","badge");add(item,"span"," "+(c.supports||""),"small");add(item,"p",!check?"Not checked":check.passed?"Passed recorded own-view checks":"Rejected by recorded checks",!check?"unknown":check.passed?"good":"bad");if(check){add(item,"div",Object.entries(check).filter(([k])=>k!=="field").map(([k,v])=>k+": "+val(v)).join(" · "),"small muted");}});
}
function evidence(parent,view){
  if(!view){add(parent,"p","No saved evidence view for this step.","empty");return;}
  const loss=view.loss_summary||{};const shortfall=loss.observed_shortfall_fraction||{};
  add(parent,"p","Observed window shortfall: "+val(shortfall.value)+(shortfall.unit?" "+shortfall.unit:""),"note");
  add(parent,"p","Loss timing: "+val(loss.loss_timing&&loss.loss_timing.status)+" · Packet identities/types: "+val(loss.affected_packets_or_types&&loss.affected_packets_or_types.status),"small muted");
  const scroll=add(parent,"div",undefined,"evidence-scroll"), table=add(scroll,"table"), head=add(table,"thead"), hr=add(head,"tr");["Source reference","Value / unit","Availability / provenance"].forEach(h=>add(hr,"th",h));const body=add(table,"tbody");
  (view.observations||[]).forEach(o=>{const row=add(body,"tr");add(row,"td",o.reference,"reference");add(row,"td",val(Array.isArray(o.value)?o.summary:o.value)+(o.unit?" "+o.unit:""));const d=add(row,"td");add(d,"div",o.status);add(d,"div",o.provenance,"small muted");if(o.reason)add(d,"div",o.reason,"small");});
  if(view.coverage)add(parent,"p","Computed causal coverage: "+val(view.coverage.present)+" / "+val(view.coverage.expected)+" ("+decimal(view.coverage.fraction)+")","small muted");
}
function decision(parent,d){
  if(!d){add(parent,"p","No saved arbitration at this step.","empty");return;}
  status(parent,d.execution_status,d.diagnosis);add(parent,"p",d.justification||"");
  if(d.execution_status!=="completed"){add(parent,"p","Arbitration issued no substantive diagnosis or cause-support scores.","small muted");return;}
  const support=add(parent,"div");Object.entries(d.cause_support||{}).forEach(([cause,n])=>{const row=add(support,"div",undefined,"support-row");add(row,"span",cause);const bar=add(row,"div",undefined,"bar");const fill=add(bar,"i");fill.style.width=(Math.max(0,Math.min(1,n))*100)+"%";add(row,"strong",decimal(n));});
  add(parent,"p","Support = confidence × recorded verification × coverage × own-cause score.","small muted");const dl=add(parent,"dl");kv(dl,"Overall evidence support K",d.K);kv(dl,"Every benign cause adequately assessed",d.benign_causes_assessed);kv(dl,"Witness window-count gate",d.witness_gate&&d.witness_gate.passed);if(d.debate_requested!==undefined)kv(dl,"Debate requested at this arbitration",d.debate_requested);
  if(d.debate_rounds_used!==undefined)kv(dl,"Debate rounds used",d.debate_rounds_used);
  if(d.debate_condition_after_review!==undefined)kv(dl,"Gap condition after review",d.debate_condition_after_review);
  if(d.debate_rounds_used===1&&d.debate_condition_after_review)add(parent,"p","The gap condition remained true after review. The one-round limit prevented another debate.","note");
  if(d.witness_gate){details(parent,"Witness observations and limitations",d.witness_gate);}
}
function pause(){if(timer!==null)clearInterval(timer);timer=null;$("play").textContent="Play";$("play").setAttribute("aria-pressed","false");}
function render(){
 const c=replay.cases[selected], f=c.frames[position];$("case-id").textContent=c.case_id+" · "+c.split;$("origin").textContent=c.origin==="mock"?"MOCK · controlled responses":"LIVE · saved model run";$("origin").className="badge "+c.origin;$("step-count").textContent="Step "+(position+1)+" of "+c.frames.length;
 $("slider").max=c.frames.length-1;$("slider").value=position;$("previous").disabled=position===0;$("next").disabled=position===c.frames.length-1;
 $("steps").replaceChildren();c.frames.forEach((frame,i)=>{const li=add($("steps"),"li"), b=add(li,"button");b.type="button";add(b,"span",i+1,"num");add(b,"span",frame.label);if(i===position){b.className="active";b.setAttribute("aria-current","step");}b.addEventListener("click",()=>{pause();position=i;render();});});
 const active=$("steps").querySelector(".active");if(active)$("steps").scrollTop+=active.getBoundingClientRect().top-$("steps").getBoundingClientRect().top-$("steps").clientHeight/2+active.clientHeight/2;
 const panel=$("stage");panel.replaceChildren();add(panel,"div",f.kind.replaceAll("_"," "),"stage-kicker");add(panel,"h2",f.label,"stage-title");if(f.note)add(panel,"p",f.note,"muted");
 if(f.kind==="input"){add(panel,"p","Follow the saved observations through four own-cause specialists, citation checks, optional correction/debate, and deterministic arbitration.");add(panel,"h3","Shared loss context and recorded source observations");evidence(panel,f.view);}
 if(f.kind==="attempt"){
   add(panel,"p",f.role+" · "+f.phase+" · "+f.status,"note");
   if(f.report){const grid=add(panel,"div",undefined,"metrics");[["Own score",f.report.score],["Confidence",f.report.confidence],["Coverage",f.report.coverage]].forEach(([label,n])=>{const m=add(grid,"div",undefined,"metric");add(m,"strong",decimal(n));add(m,"span",label);});add(panel,"p",f.report.rationale||"");add(panel,"p","Assigned cause: "+f.report.cause+" · Abstained: "+val(f.report.abstain),"small");add(panel,"h3","Recorded citation checks");checks(panel,f.report.evidence_cited,f.verification);if(f.verification)add(panel,"p","Recorded verification weight: "+val(f.verification.verification)+" · Assessed: "+val(f.verification.assessed),"small muted");}else add(panel,"p","No valid report was saved for this attempt.","bad");
   if(f.guard)details(panel,"Changed-score own-view safeguard",f.guard);
   if(f.peers&&f.peers.length)details(panel,"Frozen peer scores and passed citations",f.peers);
   const d=add(panel,"details");add(d,"summary","Evidence available to this specialist");evidence(d,f.view);
 }
 if(f.kind==="arbitration")decision(panel,f.decision);
 if(f.kind==="correction"||f.kind==="revision")details(panel,"Recorded disposition",f.disposition);
 if(f.kind==="final"){
   decision(panel,c.decision);if(c.verifier_enabled===false)add(panel,"p","Verifier-off: neutral citation weights; changed-score debate safeguard retained.","limit");
   add(panel,"h3","Simulated ledger outcome");add(panel,"p","Reputation loss: "+val(c.ledger.reputation_loss)+" · Payment withheld: "+val(c.ledger.payment_withheld)+" · Payment earned: "+val(c.ledger.payment_earned),"note");details(panel,"Recorded event (no ledger writes during replay)",c.ledger);add(panel,"p","This playback does not issue payments or update reputation.","small muted");
 }
 if(f.kind==="transition")add(panel,"p",f.description||"Continue to the next saved step.","note");
 details(panel,"Projected record for this step",f);
 const side=$("summary");side.replaceChildren();add(side,"h2","Recorded run");const dl=add(side,"dl");kv(dl,"Model",c.model);kv(dl,"Run",c.run_id);kv(dl,"Method",c.method);kv(dl,"Execution status",c.status);kv(dl,"Model / tool calls",val(c.cost.agent_calls)+" / "+val(c.cost.tool_calls));kv(dl,"Recorded case duration",typeof c.cost.runtime_s==="number"?c.cost.runtime_s.toFixed(3)+" s":"Unknown");kv(dl,c.cost.unmeasured_calls?"Known token subtotal (incomplete)":"Known token subtotal",c.cost.known_token_subtotal);kv(dl,"Calls with unmeasured usage",c.cost.unmeasured_calls);
 add(side,"p",c.origin==="mock"?"Mock timings and unknown usage are not GPU performance measurements.":"Playback is offline. Duration and usage come from the saved run.","small muted");if(c.budget.local_wait_expired)add(side,"p","Local timeout did not establish remote GPU cancellation.","limit");
 details(side,"Integrity and provenance",c.provenance);details(side,"Recorded policy and limits",{policy:c.policy,limits:c.limits});if(c.limitations.length)details(side,"Observation and runtime limitations",c.limitations);
 document.documentElement.dataset.replayReady="true";document.title="IoV replay · "+c.case_id;
}
replay.cases.forEach((c,i)=>{const option=make("option","Case "+(i+1)+" · "+c.case_id+" · "+c.status);option.value=i;$("case-select").append(option);});
const initial=new URLSearchParams(location.hash.slice(1));selected=Math.max(0,Math.min(replay.cases.length-1,Number(initial.get("case"))||0));position=initial.get("step")==="last"?replay.cases[selected].frames.length-1:Math.max(0,Math.min(replay.cases[selected].frames.length-1,Number(initial.get("step"))||0));$("case-select").value=selected;
$("case-select").addEventListener("change",()=>{pause();selected=Number($("case-select").value);position=0;render();});
$("slider").addEventListener("input",()=>{pause();position=Number($("slider").value);render();});
$("previous").addEventListener("click",()=>{pause();position=Math.max(0,position-1);render();});$("next").addEventListener("click",()=>{pause();position=Math.min(replay.cases[selected].frames.length-1,position+1);render();});
$("play").addEventListener("click",()=>{if(timer!==null){pause();return;}if(position===replay.cases[selected].frames.length-1)position=0;$("play").textContent="Pause";$("play").setAttribute("aria-pressed","true");render();timer=setInterval(()=>{if(position>=replay.cases[selected].frames.length-1){pause();return;}position++;render();},replay.play_interval_ms);});
document.addEventListener("keydown",e=>{if(["INPUT","SELECT","BUTTON"].includes(document.activeElement.tagName))return;if(["ArrowLeft","ArrowRight","Home","End"].includes(e.key)){e.preventDefault();pause();position=e.key==="Home"?0:e.key==="End"?replay.cases[selected].frames.length-1:Math.max(0,Math.min(replay.cases[selected].frames.length-1,position+(e.key==="ArrowRight"?1:-1)));render();}});
render();
