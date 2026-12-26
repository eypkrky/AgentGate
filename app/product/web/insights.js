"use strict"
const summaryCards=items=>'<div class="metrics">'+items.map(([k,v])=>'<div class="metric"><span class="metricLabel">'+esc(k)+'</span><strong class="metricValue">'+esc(v)+'</strong></div>').join("")+'</div>'
function choicesFor(name,items,value){
 return '<select name="'+name+'">'+Object.entries(items).map(([id,title])=>'<option value="'+esc(id)+'" '+(id===value?'selected':'')+'>'+esc(title)+'</option>').join("")+'</select>'
}
let alertFeed=null, latestAlert=0, timerRunning=false, activityFilter={agent:"",user:"",hours:"24"}
const decisionKeys=["ALLOW","MONITOR","APPROVAL","BLOCK"]
const total=bar=>decisionKeys.reduce((sum,key)=>sum+(bar[key]||0),0)
function activityTime(timestamp,local,options){
 // Format server wall time without applying the browser's offset a second time.
 const d=local?new Date(local.slice(0,16)+"Z"):new Date(timestamp*1000)
 return d.toLocaleString("tr-TR",{timeZone:local?"UTC":"Europe/Istanbul",...options})
}
function bars(rows,period){
 const peak=Math.max(1,...rows.map(total)),w=720/rows.length
 const chart=rows.map((bar,i)=>{
  const label=activityTime(bar.time,bar.local_time,period===3600?{hour:"2-digit",minute:"2-digit"}:{day:"numeric",month:"short"})
  const offset=period===3600&&bar.local_time?" UTC"+esc(bar.local_time.slice(16)):""
  const x=i*w+3,width=w-6
  let y=169
  let parts=decisionKeys.map(key=>{
    const h=150*bar[key]/peak
    y-=h
    return `<rect class="bar-${key}" x="${x}" y="${y}" width="${width}" height="${h}"/>`
  }).join("")
  return `<g><title>${label}${offset} · ${decisionKeys.map(key=>status[key]+" "+bar[key]).join(", ")}</title>
  <rect class="bar-bg" x="${x}" y="19" width="${width}" height="150" rx="2"/>${parts}
  ${total(bar)?`<text x="${x+width/2}" y="${y-5}">${total(bar)}</text>`:""}
  ${period!==3600||i%3===0?`<text x="${x+width/2}" y="191">${period===3600?label.slice(0,2):label}</text>`:""}</g>`
 }).join("")
 return '<div class="scroll" tabindex="0"><svg viewBox="0 0 720 200" class="chart" role="img" aria-label="Zamana göre izin, izleme, onay ve engel sayıları">'+chart+'</svg></div>'
}
function metrics(){
 const data=state.activity
 const items=decisionKeys.map(key=>[status[key],data.bars.reduce((sum,bar)=>sum+bar[key],0)])
 return block("Etkinlik kapsamı",form("activityFilter",'<div class="tri">'+field("Zaman",choicesFor("hours",{24:"24 saat dilimi",168:"7 gün"},activityFilter.hours))+
 field("Ajan",choicesFor("agent",{"":"Tümü",...data.agents},activityFilter.agent))+field("Çalışan",choicesFor("user",{"":"Tümü",...data.people},activityFilter.user))+'</div>',"Görünümü güncelle"))+
 summaryCards(items)+block("Karar dağılımı",'<div class="steps">'+decisionKeys.map(k=>pill(k)).join("")+'</div>'+bars(data.bars,data.bucket),
 'Canlı · 5 saniye · '+esc(data.timezone||"UTC+03:00")+' · Son veri '+activityTime(data.current,data.current_local,{day:"numeric",month:"short",hour:"2-digit",minute:"2-digit"}))+
 block("Ajan bazında kullanım",table(["Ajan","Çalışan","Çağrı",""],data.profiles.map(p=>[esc(data.agents[p.agent]||p.agent.slice(0,8)),esc(data.people[p.user]||p.user.slice(0,8)),p.count,button("agentView","Geçmişi aç",p.agent)])))+
 block("Karar ve sonuç nedenleri",table(["Açıklama","Adet"],Object.entries(data.reasons).map(([key,n])=>[esc(messages[key]||key),n])))+
 block("Son 40 çağrı",jobs(data.jobs))
}
function alertsPage(){
 const feed=alertFeed||{items:[],unread:0,cursor:0}
 const mainPanel=block("Son yedi gün · "+feed.unread+" okunmamış",'<div class="row"><small id="feedTime" role="status">5 saniyede bir yenilenir</small>'+
 (feed.unread?button("seen","Tümünü okundu işaretle",feed.items[0]?.id||0):"")+'</div>'+
 feed.items.map(e=>'<div class="signal '+(e.id>feed.cursor?"unread":"")+'"><div><strong>'+esc(status[e.kind]||e.kind)+'</strong><p>'+esc(messages[e.code]||e.code||"")+'</p><small>'+fmt(e.time)+' · '+person(e.actor)+'</small></div>'+(e.ref?button("detail","İncele",e.ref):"")+'</div>').join("")+
 (!feed.items.length?empty("Henüz uyarı yok."):""),"En yeni 50 uyarı burada görünür. Okundu bilgisi hesabınıza özeldir.")
 if(state.user.role!=="admin")return mainPanel
 const hooks=state.webhooks?.items||[]
 const eventOptions=(state.webhooks?.events||["FIREWALL_BLOCK","REVIEW_REQUESTED","DLP_ALERT","INJECTION_ALERT","FIREWALL_REVISION","FAILED","PAUSED"])
 const whRows=hooks.map(h=>[
  '<strong>'+esc(h.name)+'</strong>'+(h.has_secret?' <small class="pill ALLOW">HMAC</small>':""),
  '<code>'+esc(h.url)+'</code>',
  (h.events||[]).map(ev=>'<code>'+esc(ev)+'</code>').join(" "),
  h.last_status?pill(h.last_status>=200&&h.last_status<300?"SUCCESS":"BLOCKED","HTTP "+h.last_status):h.last_error?pill("BLOCKED",h.last_error):"—",
  h.enabled?pill("SUCCESS","Etkin"):pill("BLOCKED","Kapalı"),
  button("whTest","Sına",h.id)+button("whToggle",h.enabled?"Kapat":"Aç",h.id+"/"+(!h.enabled))+button("whDelete","Sil",h.id,"danger")
 ])
 const whForm=form("whCreateForm",
  '<div class="columns">'+
   field("Ad",entry("name","Slack Güvenlik","text",'minlength="2" maxlength="80"'))+
   field("HTTPS URL",entry("url","https://hooks.example.com/agentgate","url",'maxlength="500"'))+
   field("İmza sırrı (isteğe bağlı)",'<input name="secret" type="password" maxlength="128" autocomplete="off" placeholder="HMAC-SHA256">')+
   field("Olaylar",'<select name="events" multiple required>'+eventOptions.map(ev=>'<option value="'+esc(ev)+'" selected>'+esc(status[ev]||ev)+'</option>').join("")+'</select>')+
  '</div>',
  "Webhook ekle")
 return mainPanel+block("Webhook bildirimleri · "+hooks.length,
  whForm+(hooks.length?table(["Ad","Hedef","Olaylar","Son durum","Durum","İşlem"],whRows):empty("Henüz webhook tanımlanmadı.")),
  "Yalnızca üstveri (olay kodu, zaman ve kimlik) gönderilir. Ham sırlar ve dosya içerikleri asla paylaşılmaz.")
}
let mlCalibration=null
function mlPanel(){
 const m=state.ml
 if(!m)return empty("ML durumu yükleniyor...")
 const isAdmin=state.user.role==="admin"
 const pct=v=>v==null?"—":(v*100).toFixed(1)+"%"
 const cards=[
  ["Etiketli kayıt (30g)",m.labeled_total+" / "+m.min_required],
  ["Gölge skorlu iş",m.shadow_count],
  ["Canlı izleme",m.live_scoring_active?"Aktif":m.monitor_enabled?"Açık (model yüklü değil)":"Kapalı"],
  ["Model durumu",m.model_loaded?"Bellekte":"Yüklü değil"]
 ]
 const calSourceDefault=m.labeled_total>=m.min_required?"reviewed":"synthetic"
 const controls=isAdmin?
  '<div class="row">'+
   button("mlEvalSynthetic","Sentetik kıyaslama çalıştır")+
   '<select id="mlCalSource" aria-label="Kalibrasyon veri kaynağı">'+
    '<option value="synthetic"'+(calSourceDefault==="synthetic"?" selected":"")+'>Sentetik veri</option>'+
    '<option value="reviewed"'+(calSourceDefault==="reviewed"?" selected":"")+'>Gerçek etiketli veri</option>'+
   '</select>'+
   button("mlCalibrate","Eşik kalibrasyonu")+
   button("mlEvalReviewed","Gerçek veriyle eğit ve skorla","","")+
  '</div>'+
  form("mlSettingsForm",
   '<div class="columns">'+
    field("Canlı MONITOR yükseltmesi",'<input class="checkInput" name="monitor_enabled" type="checkbox"'+(m.monitor_enabled?" checked":"")+'>')+
    field("Anomali eşiği (0.40 – 0.95)",'<input name="threshold" type="number" step="0.01" min="0.40" max="0.95" value="'+esc(m.threshold)+'" required>')+
   '</div>',
   "ML ayarını kaydet"):""
 const cal=mlCalibration
 const calTitle=cal?(cal.recommended!=null?"Eşik kalibrasyonu · Önerilen "+Number(cal.recommended).toFixed(2):"Eşik kalibrasyonu · Öneri yok (riskli örnek yok)"):""
 const calHtml=cal?block(calTitle,
  table(["Eşik","İşaretlenen","Eşleşme","Yanlış pozitif","Precision","Recall","F1",""],
   (cal.points||[]).map(p=>[
    '<code>'+Number(p.threshold).toFixed(2)+'</code>'+(cal.recommended!=null&&p.threshold===cal.recommended?' <span class="pill ALLOW">Önerilen</span>':""),
    p.flagged,p.matches,p.false_positives,pct(p.precision),pct(p.recall),pct(p.f1),
    isAdmin?button("mlApplyThreshold","Uygula",p.threshold):"—"
   ])),
  "Kaynak: "+esc(cal.source)+" · Eğitim: "+esc(cal.train??"—")+" · Test: "+cal.test+" kayıt · "+cal.positives+" riskli örnek."):""
 const rep=m.last_report
 const reportHtml=rep?
  table(["Model","Eşleşme","Gereksiz","Kaçan","Precision","Recall"],
   [["Kurallar",rep.rules.matches,rep.rules.unnecessary,rep.rules.missed,pct(rep.rules.precision),pct(rep.rules.recall)],
    ["IsolationForest",rep.isolation_forest.matches,rep.isolation_forest.unnecessary,rep.isolation_forest.missed,pct(rep.isolation_forest.precision),pct(rep.isolation_forest.recall)],
    ...(rep.extra_trees?[["ExtraTrees",rep.extra_trees.matches,rep.extra_trees.unnecessary,rep.extra_trees.missed,pct(rep.extra_trees.precision),pct(rep.extra_trees.recall)]]:[])])+
  '<small>Kaynak: '+esc(rep.source)+' · Eğitim: '+rep.train+' · Test: '+rep.test+(rep.scored!=null?' · Yeni gölge puan: '+rep.scored:"")+'</small>':
  empty("Henüz bir değerlendirme çalıştırılmadı.")
 const shadowRows=(m.top_shadow||[]).map(s=>[
  fmt(s.created),'<code>'+esc(s.tool)+'</code>',person(s.user),pill(s.decision),'<code>'+Number(s.score).toFixed(4)+'</code>',button("detail","İncele",s.id)
 ])
 return summaryCards(cards)+
  (m.startup_warning?'<p class="alert">'+esc(m.startup_warning)+'</p>':"")+
  block("Model eğitimi ve canlı izleme",
   (!m.ml_available?'<p class="alert">scikit-learn kurulu değil. requirements-ml.txt ile kurun.</p>':"")+controls,
   "Canlı ML katmanı hiçbir zaman otomatik engelleme yapmaz; yalnızca eşik üzerindeki ALLOW kararlarını MONITOR düzeyine yükseltir.")+
  block("Son değerlendirme raporu",reportHtml,"Zaman ve oturum ayrımlı (sızıntısız) ilk %10 inceleme bütçesi kıyaslaması.")+
  calHtml+
  block("En yüksek gölge anomali skorları",shadowRows.length?table(["Zaman","Araç","Kullanıcı","Karar","Skor",""],shadowRows):empty("Henüz gölge skor üretilmedi."))
}
async function opsAction(action,id){
 if(action==="mlEvalSynthetic"){
  await api("ml/evaluate",{source:"synthetic",shadow:false})
  await refresh()
  return toast("Sentetik kıyaslama tamamlandı.")
 }
 if(action==="mlCalibrate"){
  const source=$("mlCalSource")?.value||"synthetic"
  mlCalibration=await api("ml/calibrate",{source})
  render()
  return toast(mlCalibration.recommended!=null?"Eşik kalibrasyonu hazır · Önerilen: "+Number(mlCalibration.recommended).toFixed(2):"Eşik kalibrasyonu tamamlandı · Pozitif örnek olmadığı için öneri üretilmedi.")
 }
 if(action==="mlApplyThreshold"){
  await api("ml/settings",{monitor_enabled:Boolean(state.ml?.monitor_enabled),threshold:Number(id)})
  await refresh()
  return toast("Anomali eşiği "+Number(id).toFixed(2)+" olarak kaydedildi.")
 }
 if(action==="mlEvalReviewed"){
  const res=await api("ml/evaluate",{source:"reviewed",shadow:true})
  await refresh()
  return toast("Eğitim tamamlandı · "+((res.scored||0))+" iş puanlandı.")
 }
 if(action==="whTest"){
  const res=await api("webhooks/"+id+"/test",{})
  await refresh()
  return toast(res.ok?"Webhook sınaması başarılı (HTTP "+res.status+").":"Webhook hatası: "+(res.error||res.status))
 }
 if(action==="whToggle"){
  const [wid,next]=id.split("/")
  await api("webhooks/"+wid+"/toggle",{enabled:next==="true"})
  await refresh()
  return toast("Webhook güncellendi.")
 }
 if(action==="whDelete"){
  if(!confirm("Bu webhook silinsin mi?"))return
  await api("webhooks/"+id+"/delete",{})
  await refresh()
  return toast("Webhook silindi.")
 }
}
async function opsSubmit(formEl,data){
 if(formEl.id==="mlSettingsForm"){
  await api("ml/settings",{monitor_enabled:data.monitor_enabled==="on",threshold:Number(data.threshold)})
  await refresh()
  return toast("ML ayarı kaydedildi.")
 }
 if(formEl.id==="whCreateForm"){
  const selected=[...formEl.elements.events.selectedOptions].map(o=>o.value)
  await api("webhooks",{name:data.name,url:data.url,secret:data.secret||null,events:selected,enabled:true})
  await refresh()
  return toast("Webhook kaydedildi.")
 }
}
function reportsPage(){
 const data=state.reports
 return block("Bugün · "+data.today.day,'<p>'+data.today.requests+' çağrı · '+data.today.agents+' ajan · '+data.today.users+' çalışan</p><a href="'+apiBase+'/v1/insights/download" download class="shopLink">Raporları JSON olarak indir ↓</a>'+
 table(["Karar","Çağrı"],decisionKeys.map(k=>[pill(k),data.today.decisions[k]||0])))+
 block("Günlük raporlar",table(["Gün","Toplam","Engel","Onay","Hata",""],data.archive.map(d=>[d.day,d.requests,d.decisions.BLOCK||0,d.decisions.APPROVAL||0,d.stages.FAILED||0,button("reportOpen","Ayrıntılar",d.day)])),
 esc(data.today.timezone||"UTC+03:00")+" saat diliminde 00.06 sonrasında oluşturulur. Uygulama kapalı kaldıysa açılışta son yedi gün tamamlanır. En son 30 rapor gösterilir.")
}
function reportDetail(day){
 const data=state.reports.archive.find(d=>d.day===day)
 const rows=obj=>table(["Tür","Adet"],Object.entries(obj).map(([key,n])=>[esc(messages[key]||status[key]||key),n]))
 dialog(day+" · Güvenlik raporu",'<p>'+data.requests+' istek · '+data.users+' çalışan</p><h3>Kararlar</h3>'+rows(data.decisions)+'<h3>Sonuçlar</h3>'+rows(data.stages)+'<h3>Nedenler</h3>'+rows(data.reasons))
}
function riskDetail(job){
 const r=job.risk,f=job.features
 if(!r)return ""
 const limits=r.limits
 const model=r.profile?" · Profil "+esc(r.profile):""
 const channel={form:"Doğrudan form",model:"Model",external:"Harici ajan"}
 let result='<div class="risk"><strong>Risk · '+(r.risk_score==null?"Hesaplanmadı":r.risk_score+" / 100")+'</strong><p>'+esc(r.explanation)+'</p><small>'+esc(channel[r.channel]||"") +model+'</small>'
 if(r.firewall){
  const fwLabel=r.firewall.guardrail?"Koruma: "+r.firewall.guardrail:r.firewall.rule_name?"Kural: "+r.firewall.rule_name:""
  if(fwLabel)result+='<p><span class="pill BLOCK">'+esc(fwLabel)+'</span> DLP: <code>'+esc(r.firewall.dlp_mode||"REDACT")+'</code></p>'
 }
 if(r.dlp_ingress){
  result+='<p class="alert">Girdi DLP uyarısı: '+Object.entries(r.dlp_ingress).map(([k,v])=>'<code>'+esc(k)+' ('+v+')</code>').join(" ")+'</p>'
 }
 if(r.url_violations?.length){
  result+='<p class="alert">URL/SSRF engeli: '+r.url_violations.map(v=>'<code>'+esc(v)+'</code>').join(" ")+'</p>'
 }
 if(r.taint){
  const cls=r.taint.severity==="INJECTION_SUSPECT"?"BLOCK":"MONITOR"
  const label=r.taint.severity==="INJECTION_SUSPECT"?"Şüpheli yönlendirme tespit edildi":"Oturum güvenilmeyen içerik okudu"
  result+='<p><span class="pill '+cls+'">'+label+'</span> Kaynak: <code>'+esc(r.taint.source_tool)+'</code>'+(r.taint.signals?.length?' · '+r.taint.signals.map(s=>'<code>'+esc(s)+'</code>').join(" "):"")+'</p>'
 }
 if(f){
 result+='<p>Önceki çağrılar</p>'+table(["1 dk","10 dk","1 saat","24 saat"],[[f.calls_60,f.calls_600,f.calls_3600??"—",f.calls_86400??"—"]])+
 '<p>10 dakikada '+f.denied_600+' ret · '+f.errors_600+' hata · Bu ajanla '+f.agent_calls+' istek</p>'
 if(limits)result+='<small>Farklı kaynak için izleme '+limits.monitor+', onay '+limits.review+', üst sınır '+limits.orders+'. İstek sınırı '+limits.calls+'.</small>'
 if(f.active_periods!=null)result+='<p>'+(f.usual_calls==null?"Kişisel karşılaştırma için en az altı etkin dönem gerekli.":"Geçmiş "+f.active_periods+" etkin dönemde 10 dakikalık ortanca "+f.usual_calls+" çağrı.")+'</p>'
 if(f.unusual_volume)result+='<p class="alert">Hacim kişinin olağan düzeyini geçti. Bu işaret kararı değiştirmedi.</p>'
 }
 return result+"</div>"
}
function clearPrivate(){
 alertFeed=null;latestAlert=0
 if(typeof fwResult!=="undefined")fwResult=null
 mlCalibration=null
 activityFilter={agent:"",user:"",hours:"24"}
}
function badge(){
 const mobile=document.querySelector('#sectionNav option[value="alerts"]')
 if(mobile)mobile.textContent="Bildirimler"+(alertFeed?.unread?" ("+alertFeed.unread+")":"")
 const label=document.querySelector('nav [data-id="alerts"]')
 if(label)label.innerHTML='<span>Bildirimler</span>'+(alertFeed?.unread?'<span class="navCount">'+alertFeed.unread+'</span>':'')
}
async function pollEvents(){
 if(!state||state.user.role==="support"||document.hidden||working||timerRunning||$("detail").open)return
 const before=state
 timerRunning=true
 try{
  await updateWatch(before)
  if(before!==state||working)return
  const data=await api("insights/alerts")
  if(before!==state||working)return
  const current=data.items[0]?.id||0
  if(alertFeed&&current>latestAlert&&current>data.cursor)toast("Yeni bildirim · "+(status[data.items[0].kind]||"İşlem"))
  latestAlert=current;alertFeed=data;badge()
  if(view==="metrics"&&!$("detail").open&&!document.querySelector("#activityFilter:focus-within")){
    const fresh=await api("insights/activity?"+new URLSearchParams(Object.entries(activityFilter).filter(([,v])=>v)))
    if(before===state&&!working&&view==="metrics"&&!$("detail").open&&!document.querySelector("#activityFilter:focus-within")){
      state.activity=fresh
      const root=$("liveActivity")
      if(root&&!root.contains(document.activeElement))root.innerHTML=metrics()
    }
  }
  if(view==="alerts"&&!$("detail").open){
    const container=$("liveFeed")
    if(container&&!container.contains(document.activeElement))container.innerHTML=alertsPage()
    if($("feedTime"))$("feedTime").textContent="Son kontrol · "+new Date().toLocaleTimeString("tr-TR")
  }
 }catch{if($("feedTime"))$("feedTime").textContent="Bağlantı kesildi. Yeniden deneniyor."}
 finally{timerRunning=false}
}
setInterval(pollEvents,5000)
