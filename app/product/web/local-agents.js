"use strict"

const watchTime = ts => ts ? new Date(ts*1000).toLocaleTimeString("tr-TR") : "—"

let watchScope="user", watchGeneration=0
const watchClients={codex:"Codex",claude:"Claude Code",antigravity:"Antigravity"}
const watchCommands={install:"Bağlantı kur",pair:"Eşleştir",remove:"Kaldır",show:"Tanımı gör"}

function resetWatch(){
  watchScope="user"
  watchGeneration++
}

async function fetchWatch(scan=false,scope=watchScope){
  try{
    return await api("local-agents"+(scan?"/scan":"")+"?scope="+encodeURIComponent(scope),scan?{}:undefined)
  }catch(error){
    if(!state||scan||scope!==watchScope)throw error
    return {status:"offline"}
  }
}

function watchSummary(data){
  const messages={
    offline:"Yerel takibe ulaşılamıyor",
    starting:"İlk tarama bekleniyor",
    stale:"Son tarama güncel değil",
    error:"Windows taraması tamamlanamadı"
  }
  const ok=data?.status==="ok"
  const installed=data?.inventory?.filter(row=>row.installed).length||0
  const title=ok?data.active.length+" açık uygulama"+(data.discovered?" · "+installed+" kurulum izi":""):messages[data?.status]||messages.offline
  const detail=ok?"Süreçler · "+watchTime(data.checked)+(data.discovered?"　 Kurulumlar · "+watchTime(data.discovered):" · Kurulum taraması kullanılamıyor."):"Güncel durum bilinmiyor. Otomatik olarak tekrar denenecek."
  return '<div class="watchStatus'+(ok?"":" interrupted")+'"><strong>'+esc(title)+'</strong><p>'+esc(detail)+'</p></div>'
}

function watchOverview(){
  return '<div class="watchOverview"><div id="watchStatus">'+watchSummary(state.localAgents)+'</div>'+
    button("go","Bu bilgisayarı incele","computer")+'</div>'
}

const watchKinds={file:"Dosya",shell:"Komut",network:"Ağ",other:"Diğer araç",invalid:"Geçersiz istek",
  request_action:"MCP · İşlem talebi",check_action:"MCP · Durum sorgusu",execute_approved:"MCP · Onaylı işlem"}

function watchObservation(data){
  if(data.observation===undefined)return ""
  const step=data.observation
  const name=watchClients[step?.client]
  let title="Yeni kontrol çağrısı bekle"
  let hint="Bir istemci seçin. Sonraki 60 saniyede o istemciden gelen ilk kontrol burada görünür. Panel araç çalıştırmaz."
  let controls=Object.entries(watchClients).map(([id,label])=>button("watchObserve",label,"observe-"+id)).join("")
  if(step){
    if(step.status==="waiting"){
      title=name+" · Çağrı bekleniyor · "+step.seconds+" sn"
      hint="İstemcide bir deneme işlemi başlatın. Tüm projelerden gelen kontroller dinleniyor. Bu sayfa 5 saniyede bir yenilenir."
      controls=button("watchObserve","Beklemeyi durdur","observe-stop")
    }else{
      if(step.status==="received"){
        title=name+" · "+watchTime(step.time)+" · "+watchKinds[step.category]
        hint=(step.decision==="block"?"Engelleme kararı verildi.":"MCP kontrolüne bırakıldı.")+
          " Bu kayıt hangi projenin çağrı yaptığını veya istemcinin kararı uyguladığını göstermez."
      }else{
        title=name+" · 60 saniyede çağrı alınmadı"
        hint="İstemcinin doğru projeyi açtığını ve kancaya güvendiğini kontrol edin. Deneme sırasında bir araç çağrısı gerekir."
      }
      controls=button("watchObserve","Tekrar bekle","observe-"+step.client)+button("watchObserve","Kapat","observe-stop")
    }
  }
  return '<div class="watchObserve"><div><strong>'+esc(title)+'</strong><small>'+esc(hint)+'</small></div>'+
    '<div class="watchActions" role="group" aria-label="Yeni kontrol çağrısı">'+controls+'</div></div>'
}

function guardResults(data){
  const rows=data.decisions?.length?'<ol class="watchEvents">'+data.decisions.map(event=>
    '<li><time>'+esc(new Date(event.time*1000).toLocaleString("tr-TR"))+'</time><span><b>'+
    esc(watchClients[event.client])+'</b> · '+esc(watchKinds[event.category])+'</span>'+
    (event.decision==="block"?'<span class="guardDeny">Engelleme kararı</span>':'<span class="guardPass">MCP kontrolüne bırakıldı</span>')+
    '</li>').join("")+'</ol>':empty(data.status==="offline"?"Kararlar alınamadı.":"Henüz bağlı bir istemciden kontrol isteği gelmedi.")
  return block("İşlem öncesi kontroller",rows,"Son 30 karar gösterilir. Bir karar yalnızca ilgili çağrı için geçerlidir. MCP işleminin sonucunu İşlemler ekranından kontrol edin.")
}

const watchModes={
  absent:["Tanım yok",""],
  ready:["Ayar hazır","ready"],
  unpaired:["Anahtar eksik","warn"],
  conflict:["Farklı ayarlar var","warn"],
  invalid_key:["Anahtar geçersiz","warn"],
  missing_runtime:["Çalıştırıcı eksik","warn"],
  unavailable:["Konum kullanılamıyor","warn"]
}

function watchPresence(row){
  if(row.processes)return row.processes+" süreç · "+watchTime(row.since)+" itibarıyla"
  if(row.processes===null)return "Çalışma durumu bilinmiyor"
  return row.installed===null?"Açık süreç yok · Kurulum bilinmiyor":row.installed?"Açık süreç yok":"Eşleşme yok"
}

function watchSources(row){
  if(!row.installed)return ""
  const labels={program:"Programlar",local:"Yerel bin",cargo:"Cargo",npm:"npm",alias:"Windows diğer adı"}
  const sources=(row.sources||[]).map(kind=>labels[kind]).filter(Boolean)
  return '<small>Kurulum izi'+(sources.length?" · "+esc(sources.join(", ")):" bulundu")+'</small>'
}

const watchScopes=c=>[{id:"user",name:"Bu kullanıcı · Tüm projeler"},...c.projects]

function watchToolbar(data){
  const c=data.connections
  if(!c)return watchScope!=="user"?button("watchDefault","Kullanıcı kapsamına dön"):""
  const options=watchScopes(c)
  return '<div class="watchTools"><label for="watchScope">Ayar kapsamı</label>'+
    '<select id="watchScope">'+options.map(o=>'<option value="'+esc(o.id)+'"'+(o.id===c.scope?' selected':'')+'>'+
      esc(o.id==="user"?o.name:"Proje · "+o.name)+'</option>').join("")+'</select>'+
    button("watchProject","＋ Proje seç")+'</div>'
}

function watchMatrix(c){
  if(!c.overview||!c.projects.length)return ""
  const names=Object.entries(watchClients)
  const header='<thead><tr><th scope="col">Kapsam</th>'+names.map(([,name])=>
    '<th scope="col">'+esc(name)+'</th>').join("")+'</tr></thead>'
  const rows=watchScopes(c).map(({id,name})=>{
    const selected=id===c.scope
    const title='<button type="button" class="ghost" data-act="watchScope" data-id="'+esc(id)+
      '" aria-pressed="'+selected+'">'+esc(id==="user"?name:"Proje · "+name)+'</button>'
    const cells=names.map(([client,label])=>{
      const [mode,tone]=watchModes[c.overview[id]?.[client]]||watchModes.unavailable
      return '<td><span class="watchColumn" aria-hidden="true">'+esc(label)+'</span>'+
        '<span class="watchTag '+tone+'">'+esc(mode)+'</span></td>'
    }).join("")
    return '<tr'+(selected?' class="watchSelected"':'')+'><th scope="row">'+title+'</th>'+cells+'</tr>'
  }).join("")
  return block("Kapsamlara göre bağlantılar",'<table class="watchMatrix" aria-label="Kapsamlara göre bağlantılar">'+
    header+'<tbody>'+rows+'</tbody></table>',
    "Bu oturumda seçtiğiniz projeler gösterilir. Ayarları yönetmek için kapsam adına tıklayın.")
}

function watchDuplicate(c,client){
  if(!c?.overview||!client)return ""
  const present=id=>["ready","unpaired"].includes(c.overview[id]?.[client])
  if(!present("user"))return ""
  const projects=c.projects.filter(p=>(c.scope==="user"||p.id===c.scope)&&present(p.id))
  if(!projects.length)return ""
  const text=c.scope==="user"?"Aynı tanım "+projects.length+" projede de var.":"Kullanıcı ayarlarında da tanımlı."
  return '<small class="watchDuplicate">'+esc(text)+' İki kez denetlenebilir.</small>'
}

function watchRow(data,row){
  const id=row.client
  const label=watchClients[id]||row.name
  const recent=id?data.decisions?.find(e=>e.client===id):null
  const [mode,tone]=id&&data.connections?
    watchModes[data.connections.clients[id]]||watchModes.unavailable:["Yalnızca gözlem",""]
  const actions=data.connections?.actions?.[id]||[]
  const subtitle=recent?(recent.decision==="block"?"Son ret":"Son MCP geçişi")+" · "+fmt(recent.time):"Son 30 kararda kayıt yok"
  const glyph={codex:">_",claude:"Cl",antigravity:"Ag"}[id]||label.slice(0,2)
  return '<li class="watchRow"><div class="watchIdentity"><span aria-hidden="true" class="watchGlyph '+(id||"")+'">'+esc(glyph)+'</span>'+
    '<div><strong>'+esc(label)+'</strong><small class="'+(row.processes?"watchRunning":"")+'">'+esc(watchPresence(row))+'</small>'+watchSources(row)+'</div></div>'+
    '<div class="watchMode"><span class="watchTag '+tone+'">'+esc(mode)+'</span>'+
      (id?'<small>'+esc(subtitle)+'</small>':'')+watchDuplicate(data.connections,id)+'</div>'+
      '<div class="watchActions">'+actions.map(action=>'<button type="button" data-act="watchPreview" data-id="'+id+'-'+action+
      '" class="'+(action==="install"||action==="pair"?"watchConnect":"ghost")+'" aria-label="'+esc(label+" · "+watchCommands[action])+'">'+
      watchCommands[action]+'</button>').join("")+'</div></li>'
}

function watchList(data,managed){
  const rows=(data.inventory||[]).filter(row=>Boolean(row.client&&data.connections)===managed)
  if(!rows.length)return ""
  return '<ul class="watchRows">'+rows.map(row=>watchRow(data,row)).join("")+'</ul>'
}

function watchResults(data){
  const c=data.connections, seen=watchList(data,false)
  let body=watchSummary(data)
  if(c){
    const scope=c.scope==="user"?"Kullanıcı ayarları tüm projeleri etkileyebilir.":"Düğmeler yalnızca seçilen projenin ayarını yönetir."
    body+=block("Denetim bağlantıları",watchList(data,true)+watchObservation(data)+
      '<p class="watchHelp">'+scope+' Ayar hazır olduğunda istemcide kancayı inceleyip etkinleştirin. Son kontrol saati tüm kapsamlardan gelen son 30 karara dayanır.</p>',
      "Süreç adı, uygulamanın denetlendiğini doğrulamaz. Her bağlantıyı istemcide ayrıca kontrol edin.")+watchMatrix(c)
  }
  if(seen)body+=block("Keşfedilen diğer uygulamalar",seen,"Bu uygulamalarda yalnızca süreç veya kurulum bilgisi gösterilir.")
  const timeline=data.events?.length?'<ol class="watchEvents">'+data.events.map(event=>
    '<li><time>'+esc(new Date(event.time*1000).toLocaleString("tr-TR"))+'</time><span><b>'+esc(event.name)+'</b> '+
    (event.kind==="seen"?"görüldü":"artık görünmüyor")+'</span></li>').join("")+'</ol>':empty("Bu oturumda henüz gözlem yok.")
  return body+guardResults(data)+block("Son değişiklikler",timeline,"Son 30 gözlem yalnızca bellekte tutulur.")
}

function computerPanel(){
  const data=state.localAgents
  return '<div id="watchToolbar">'+watchToolbar(data)+'</div><div id="watchResults">'+watchResults(data)+'</div>'+
    block("Tarama kapsamı",'<p>Açık süreçler 5 saniyede, bilinen kullanıcı kurulumları 60 saniyede bir kontrol edilir. Komut satırları taranmaz.</p>'+
      '<p>Tarayıcı sekmeleri, kısa süreli işler ve genel Python veya Node.js süreçleri gözden kaçabilir. Claude adı tek başına Claude Code kimliğini doğrulamaz.</p>'+
      '<details><summary>Aranan uygulama adları</summary><p class="watchNames">'+(data.catalog||[]).map(x=>'<code>'+esc(x)+'</code>').join(" ")+'</p></details>')
}

function paintWatch(data){
  const last=state.localAgents?.connections
  state.localAgents=data
  if(view==="home"){
    if($("watchStatus"))$("watchStatus").innerHTML=watchSummary(data)
    return
  }
  const root=$("watchResults"), tools=$("watchToolbar")
  if(!root||!tools)return
  if(!data.connections||last?.scope!==data.connections.scope||
    JSON.stringify(last?.projects)!==JSON.stringify(data.connections.projects))tools.innerHTML=watchToolbar(data)
  const focus=root.contains(document.activeElement)?document.activeElement.dataset.id:null
  const observing=document.activeElement?.dataset.act==="watchObserve"
  root.innerHTML=watchResults(data)
  if(focus){
    const next=Array.from(root.querySelectorAll("button")).find(b=>b.dataset.id===focus)
    const fallback=observing?root.querySelector('[data-act="watchObserve"]'):null
    ;(next||fallback)?.focus({preventScroll:true})
  }
}

function watchPreview(info){
  const {client,scope,action,definition,target,token}=info
  const title=watchClients[client]+" · "+watchCommands[action]
  const overlaps=info.overlaps||[]
  const others=overlaps.map(id=>id==="user"?"Bu kullanıcı · Tüm projeler":
    state.localAgents.connections.projects.find(p=>p.id===id)?.name||"Seçili proje")
  const warning=others.length?'<div class="watchWarning" role="note"><strong>Bir çağrı iki kez denetlenebilir</strong>'+
    '<p>Aynı ajan için başka bir kapsamda da tanım var. Tek kontrol için bir kapsam seçin.</p>'+
    '<div>'+esc(others.join(" · "))+'</div></div>':""
  const keyNote=action==="install"&&info.creates_key?
    '<p>Ortak anahtar oluşturulacak. Anahtarı bekleyen diğer tanımlar da çalışmaya başlayabilir.</p>':""
  const note={
    install:"Doğrudan dosya, komut ve diğer araç çağrıları durdurulur. Önce güvenilir AgentGate MCP sunucusunu bağlayın. AgentGate açık kalmalıdır.",
    pair:"Ortak eşleştirme anahtarı yeniden oluşturulacak. Bu anahtarı kullanan diğer tanımlar da yeniden çalışabilir.",
    remove:"Yalnızca bu dosyadaki değişmemiş AgentGate tanımı kaldırılır. Ortak anahtar korunur. İstemciyi yeniden başlatın.",
    show:"Aşağıdaki tanım AgentGate tarafından üretilir. Mevcut ayarlarınız değiştirilmez. Ayarlar farklıysa ayrı bir proje seçebilirsiniz."
  }[action]
  const step={codex:"Codex içinde /hooks ile tanımı inceleyin.",claude:"Claude Code içinde /hooks ile tanımı inceleyin.",
    antigravity:"Antigravity içinde agentgate kancasını ve doğrudan MCP araçlarını doğrulayın."}[client]
  const consent=token?'<div class="watchConfirm">'+button("watchCancel","Vazgeç")+
    button("watchApply",action==="remove"?"Kaldırmayı onayla":action==="pair"?"Eşleştirmeyi onayla":"Kurulumu onayla",token,"")+'</div>':""
  dialog(title,'<div class="watchPreview"><strong>'+(scope==="user"?"Bu kullanıcı · Tüm projeler":"Seçilen proje")+'</strong>'+
    '<code class="watchTarget">'+esc(target)+'</code>'+warning+'<p>'+esc(note)+'</p>'+keyNote+
    (action!=="remove"?'<p>'+esc(step)+'</p>':'')+
    '<details'+(token?'':' open')+'><summary>AgentGate tanımı</summary><pre>'+esc(definition)+'</pre></details>'+
    (token?'<small>Önizleme 2 dakika geçerli. Dosya değişirse işlem durur.</small>':'')+consent+'</div>')
}

async function watchAction(action,id){
  if(!state?.agent_watch||view!=="computer")return
  watchGeneration++
  if(action==="watchCancel")return $("detail").close()
  if(action==="watchObserve"){
    const client=id==="observe-stop"?null:id.slice("observe-".length)
    const result=await api("local-agents/observe",{client})
    paintWatch({...state.localAgents,...result})
    return
  }
  if(action==="watchPreview"){
    const [client,op]=id.split("-")
    return watchPreview(await api("local-agents/preview",{client,action:op,scope:watchScope}))
  }
  let message="",scope=watchScope
  if(action==="watchApply"){
    const result=await api("local-agents/apply",{token:id,confirmed:true})
    $("detail").close()
    message=watchClients[result.client]+(result.action==="remove"?" tanımı kaldırıldı. İstemciyi yeniden başlatın.":" ayarı hazır. İstemcide kancayı doğrulayın.")
    if(result.audit_saved===false)message+=" Dikkat, denetim kaydı yazılamadı."
  }else if(action==="watchProject"){
    toast("Windows penceresinden denetlenecek proje klasörünü seçin.")
    const selected=await api("local-agents/project",{})
    if(!selected.scope)return toast("Klasör seçimi iptal edildi.")
    scope=selected.scope
    message="Proje seçildi. Ayarları değiştirmek için bir istemci seçin."
  }else if(action==="watchDefault")scope="user"
  else if(action==="watchScope")scope=id
  const data=await fetchWatch(action==="watchScan",scope)
  watchScope=scope
  paintWatch(data)
  if(action==="watchScope"||action==="watchDefault")$("watchScope")?.focus()
  if(message)toast(message)
  else if(action==="watchScan")toast(data.status==="ok"?"Tarama tamamlandı.":"Süreç taraması tamamlanamadı.")
}

document.addEventListener("change",event=>{
  const control=event.target
  if(control.id!=="watchScope")return
  const choice=control.value
  control.value=watchScope
  busy(()=>watchAction("watchScope",choice))
})

async function updateWatch(before){
  if(!before.agent_watch||!["computer","home"].includes(view))return
  const page=view,generation=watchGeneration
  const data=await fetchWatch()
  if(before!==state||view!==page||working||generation!==watchGeneration||$("detail").open)return
  paintWatch(data)
}
