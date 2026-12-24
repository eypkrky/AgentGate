"use strict"
const summaryCards=items=>'<div class="metrics">'+items.map(([k,v])=>'<div class="metric"><span class="metricLabel">'+esc(k)+'</span><strong class="metricValue">'+esc(v)+'</strong></div>').join("")+'</div>'
function choicesFor(name,items,value){
 return '<select name="'+name+'">'+Object.entries(items).map(([id,title])=>'<option value="'+esc(id)+'" '+(id===value?'selected':'')+'>'+esc(title)+'</option>').join("")+'</select>'
}
let alertFeed=null, latestAlert=0, timerRunning=false, activityFilter={agent:"",user:"",hours:"24"}
const decisionKeys=["ALLOW","MONITOR","APPROVAL","BLOCK"]
const total=bar=>decisionKeys.reduce((sum,key)=>sum+(bar[key]||0),0)
function bars(rows,period){
 const peak=Math.max(1,...rows.map(total)),w=720/rows.length
 const chart=rows.map((bar,i)=>{
  const d=new Date(bar.time*1000)
  const label=d.toLocaleString("tr-TR",{timeZone:"Europe/Istanbul",...(period===3600?{hour:"2-digit",minute:"2-digit"}:{day:"numeric",month:"short"})})
  const x=i*w+3,width=w-6
  let y=169
  let parts=decisionKeys.map(key=>{
    const h=150*bar[key]/peak
    y-=h
    return `<rect class="bar-${key}" x="${x}" y="${y}" width="${width}" height="${h}"/>`
  }).join("")
  return `<g><title>${label} · ${decisionKeys.map(key=>status[key]+" "+bar[key]).join(", ")}</title>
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
 'Canlı · 5 saniye · Türkiye saati · Son veri '+fmt(data.current))+
 block("Ajan bazında kullanım",table(["Ajan","Çalışan","Çağrı",""],data.profiles.map(p=>[esc(data.agents[p.agent]||p.agent.slice(0,8)),esc(data.people[p.user]||p.user.slice(0,8)),p.count,button("agentView","Geçmişi aç",p.agent)])))+
 block("Karar ve sonuç nedenleri",table(["Açıklama","Adet"],Object.entries(data.reasons).map(([key,n])=>[esc(messages[key]||key),n])))+
 block("Son 40 çağrı",jobs(data.jobs))
}
function alertsPage(){
 const feed=alertFeed||{items:[],unread:0,cursor:0}
 return block("Son yedi gün · "+feed.unread+" okunmamış",'<div class="row"><small id="feedTime" role="status">5 saniyede bir yenilenir</small>'+
 (feed.unread?button("seen","Tümünü okundu işaretle",feed.items[0]?.id||0):"")+'</div>'+
 feed.items.map(e=>'<div class="signal '+(e.id>feed.cursor?"unread":"")+'"><div><strong>'+esc(status[e.kind]||e.kind)+'</strong><p>'+esc(messages[e.code]||e.code||"")+'</p><small>'+fmt(e.time)+' · '+person(e.actor)+'</small></div>'+(e.ref?button("detail","İncele",e.ref):"")+'</div>').join("")+
 (!feed.items.length?empty("Henüz uyarı yok."):""),"En yeni 50 uyarı burada görünür. Okundu bilgisi hesabınıza özeldir.")
}
function reportsPage(){
 const data=state.reports
 return block("Bugün · "+data.today.day,'<p>'+data.today.requests+' çağrı · '+data.today.agents+' ajan · '+data.today.users+' çalışan</p><a href="/v1/insights/download" download class="shopLink">Raporları JSON olarak indir ↓</a>'+
 table(["Karar","Çağrı"],decisionKeys.map(k=>[pill(k),data.today.decisions[k]||0])))+
 block("Günlük raporlar",table(["Gün","Toplam","Engel","Onay","Hata",""],data.archive.map(d=>[d.day,d.requests,d.decisions.BLOCK||0,d.decisions.APPROVAL||0,d.stages.FAILED||0,button("reportOpen","Ayrıntılar",d.day)])),
 "Türkiye saatiyle 00.06 sonrasında oluşturulur. Uygulama kapalı kaldıysa açılışta son yedi gün tamamlanır. En son 30 rapor gösterilir.")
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
 activityFilter={agent:"",user:"",hours:"24"}
}
function badge(){
 const label=document.querySelector('nav [data-id="alerts"]')
 if(label)label.innerHTML='<span>Bildirimler</span>'+(alertFeed?.unread?'<span class="navCount">'+alertFeed.unread+'</span>':'')
}
async function pollEvents(){
 if(!state||state.user.role==="support"||document.hidden||working||timerRunning||$("detail").open)return
 const before=state
 timerRunning=true
 try{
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
