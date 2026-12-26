"use strict"
const $ = id => document.getElementById(id)
const esc = raw => String(raw ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"})[c])
const fmt = t => new Date(t * 1000).toLocaleString("tr-TR",{day:"numeric",month:"short",hour:"2-digit",minute:"2-digit"})
const roles = {admin:"Yönetici",support:"Destek",auditor:"Denetçi",reviewer:"Onay sorumlusu"}
const status = {BUDGET_UPDATED:"Ajan bütçesi güncellendi",ML_EVALUATED:"ML değerlendirmesi",ML_SETTINGS_UPDATED:"ML ayarı güncellendi",WEBHOOK_SAVED:"Webhook kaydedildi",WEBHOOK_DELETED:"Webhook silindi",SEMANTIC_INJECTION:"Anlamsal yönlendirme",FIREWALL_REVISION:"Kural sürümü kaydedildi",GRANT_CREATED:"Araç yetkisi verildi",GRANT_REVOKED:"Araç yetkisi geri alındı",RISK_ALERT:"Risk uyarısı",DLP_ALERT:"DLP uyarısı",INJECTION_ALERT:"Yönlendirme uyarısı",FIREWALL_BLOCK:"Güvenlik duvarı engeli",FIREWALL_RULE_SAVED:"Güvenlik duvarı kuralı kaydedildi",FIREWALL_RULE_DELETED:"Güvenlik duvarı kuralı silindi",FIREWALL_IMPORTED:"Güvenlik duvarı kuralları içe aktarıldı",TAINT_CLEARED:"Oturum işareti temizlendi",WAITING:"Onay bekliyor",READY:"Onaylandı",REJECTED:"Reddedildi",BLOCKED:"Engellendi",
  RUNNING:"Kaynak sorgulanıyor",PLANNING:"Değerlendiriliyor",SUCCESS:"Tamamlandı",CANCELLED:"İptal edildi",
  FAILED:"Hata",UNKNOWN:"Sonuç belirsiz",EXPIRED:"Süresi doldu",ALLOW:"İzin verildi",MONITOR:"İzleniyor",
  APPROVAL:"Onay gerekli",BLOCK:"Engellendi",DECIDED:"Karar kaydedildi",SOURCE_STARTED:"Kaynağa iletildi",
  REVIEW_REQUESTED:"Onay istendi",REVIEW_ASSIGNED:"İnceleme atandı",APPROVED:"Onaylandı",LABEL:"Etiketlendi",ASSIGNED:"Atama yapıldı",RECEIVED:"Tarayıcı sonucu aldı",RESTORED:"Yedekten açıldı",SSO_LINKED:"Kurumsal hesap bağlandı",SHADOW_EVALUATED:"Gölge analiz",
  AGENT_SUSPEND:"Ajan durduruldu",AGENT_RESUME:"Ajan açıldı",AGENT_ROTATE:"Anahtar yenilendi",
  WORKER_CREATED:"Ajan oluşturuldu",INSTALL:"Kurulum",LOGIN:"Giriş",LOGOUT:"Çıkış",USER_DISABLED:"Hesap kapatıldı",
  PAUSED:"Erişim durdu",RESUMED:"Erişim açıldı",REVOKED:"Atama iptal edildi",POLICY:"Politika yayımlandı",
  ACTIVATED:"Hesap açıldı",INVITE:"Davet oluşturuldu",DELEGATED:"Yetki devredildi"}
const messages = {PROCESS_REVIEW:"Komut için ikinci kişi onayı gerekiyor.",PROCESS_DENIED:"Bu komut erişime kapalı.",PROCESS_FAILED:"Komut tamamlanamadı.",FILE_READ:"Atanan dosyaya erişim izleniyor.",GRANT_REVIEW:"Bu işlem için ikinci kişi onayı gerekiyor.",GRANT_REVOKED:"Araç yetkisi geri alındı.",FILE_DENIED:"Bu dosyaya erişim yasak.",FILE_INVALID:"Dosya UTF-8 metni olmalı ve 64 KiB sınırını aşmamalı.",FILE_UNAVAILABLE:"Dosya açılamadı. Yetki verilen dosyayı kontrol edin.",UNUSUAL_VOLUME:"İstek hacmi çalışanın olağan seviyesinin üzerinde.",QUOTA_CHANGED:"Güncel kota işlemi durdurdu.",
  PERMITTED:"Görev, yetki ve kota doğrulandı.",POLICY_DENIED:"Yetki veya atama geçerli değil.",
  VOLUME_REVIEW:"Yoğun erişim nedeniyle ikinci kişi onayı gerekiyor.",VOLUME_MONITOR:"Yoğun erişim izlemeye alındı.",
  BEHAVIOR_MONITOR:"Son işlemlerde birden fazla yetki reddi var.",RATE_LIMIT:"İstek sınırı doldu.",
  ORDER_LIMIT:"Farklı kaynak sınırı doldu.",NO_SOURCE:"Veri kaynağı bağlı değil. Yöneticiyle görüşün.",
  SOURCE_AUTH:"Kaynak izni doğrulanamadı.",SOURCE_BUSY:"Mağaza meşgul. Daha sonra yeniden deneyin.",SOURCE_DOWN:"Mağaza bağlantısı kesildi.",
  SOURCE_INVALID:"Sipariş kaydı doğrulanamadı.",SOURCE_TIMEOUT:"Mağaza zamanında yanıt vermedi.",
  SOURCE_ERROR:"İşlem sonucu doğrulanamadı.",CLARIFY:"Sipariş numarası yazmadan seçili kaydın durumunu sorun.",
  UNSUPPORTED:"Bu ajan yalnızca seçili siparişin durumunu sorgulayabilir.",
  MODEL_UNAVAILABLE:"Modelden yanıt alınamadı. Komut alanını boş bırakarak doğrudan sorgulayabilirsiniz.",
  POLICY_CHANGED:"İşlem sırasında politika değişti.",AGENT_CHANGED:"Ajan yetkisi güncellendi.",
  ASSIGNMENT_REVOKED:"Atama iptal edildi.",ACCESS_CHANGED:"Süre veya yetki değişti.",PAUSED:"Erişim durduruldu."}
const mark = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4.5 20V7.5a2.5 2.5 0 0 1 2.5-2.5h10a2.5 2.5 0 0 1 2.5 2.5V20" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"/><path d="M9.5 20v-8.5h5V20M3 20h18" fill="none" stroke="var(--accent)" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/></svg>'
const brand = '<div class="brand"><span class="brandMark">'+mark+'</span><span>AgentGate</span></div>'
const pill = (code,label) => '<span class="pill '+esc(code)+'">'+esc(label||status[code]||code)+'</span>'
const button = (action,label,id="",cls="ghost") => '<button type="button" class="'+cls+'" data-act="'+action+'" data-id="'+esc(id)+'">'+esc(label)+'</button>'
Object.assign(status,{ROLLBACK_STARTED:"Sürüme dönüş başladı",ROLLBACK_BLOCKED:"Sürüme dönüş durduruldu",
  LOCAL_CONNECTION:"Yerel bağlantı değişti",
  FILE_ROLLED_BACK:"Önceki sürüme dönüldü",VERSION_RECONCILED:"Yarım kalan sürüm kontrol edildi",FILE_VERSION:"Dosya sürümü kaydedildi",FILE_QUARANTINED:"Dosya karantinaya taşındı",FILE_RESTORED:"Dosya geri yüklendi",RESTORE_BLOCKED:"Geri yükleme durduruldu",RESTORE_STARTED:"Geri yükleme başladı",RESTORE_RECONCILED:"Yarım kalan geri yükleme kontrol edildi"})
Object.assign(messages,{
  VERSION_UNAVAILABLE:"Sürüm arşivi doğrulanamadı.",VERSION_MODIFIED:"Sürüm kopyası değişmiş.",VERSION_UNSAFE:"Sürüm klasörü güvenli değil.",
 FILE_DELETE:"Dosyanın karantinaya taşınması için ayrı onay gerekiyor.",
 QUARANTINE_FAILED:"Dosya karantinaya taşınamadı. Çalışma alanını kontrol edin.",
 QUARANTINE_UNSAFE:"Karantina klasörü doğrulanamadı.",
 FILE_CREATE:"Yeni dosya için içerik onayı gerekiyor.",FILE_EXISTS:"Bu ad kullanılıyor. Mevcut dosya korunuyor.",
 FILE_UPDATE:"Dosya içeriğini değiştirmek için onay gerekiyor.",FILE_CHANGED:"Dosya değişti veya taşındı. Son sürümü kontrol edip yeniden isteyin.",
 FILE_UNCHANGED:"Önerilen içerik mevcut metinle aynı.",
 WRITE_INPUT:"Yalnızca geçerli, boş olmayan metin gönderebilirsiniz.",WRITE_FAILED:"Yazma tamamlanamadı. Dosya alanını kontrol edin.",
 WRITE_UNKNOWN:"Yazma sonucu belirsiz. Tekrar denemeden önce hedefi kontrol edin.",PROPOSAL_LOST:"Taslak geçersiz. Yeni bir istek oluşturun.",
 DLP_BLOCKED:"İstek içeriğinde gizli anahtar veya hassas veri tespit edildi.",
 DLP_OUTPUT_BLOCKED:"Çıktıda hassas veri tespit edildiği için yanıt engellendi.",
 DLP_REDACTED:"Çıktıdaki hassas veriler maskelendi.",
 DLP_MONITORED:"Çıktıda hassas veri tespit edildi ve kaydedildi.",
 DLP_REVIEW:"İstek içeriğinde hassas veri var; ikinci kişi onayı gerekiyor.",
 INJECTION_DETECTED:"İçerikte şüpheli prompt injection kalıpları tespit edildi.",
 TAINT_REVIEW:"Oturum güvenilmeyen içerik okudu; ikinci kişi onayı gerekiyor.",
 TAINT_INJECTION_BLOCK:"Şüpheli yönlendirme tespit edilen oturumda riskli işlem engellendi.",
 FIREWALL_SENSITIVE_PATH:"Hassas dosya veya anahtar yolu güvenlik duvarı tarafından engellendi.",
 FIREWALL_RULE:"Güvenlik duvarı kuralı işlemi sınırlandırdı.",
 SSRF_BLOCKED:"İstek parametrelerinde güvensiz veya iç ağ adresi tespit edildi.",
 PROXY_INPUT:"Proxy araç parametreleri izinli şemaya uymuyor.",
 PROXY_POLICY:"Proxy aracı güvenlik duvarı denetiminde.",
  BUDGET_LIMIT:"Ajanın 24 saatlik token veya maliyet bütçesi doldu.",
  BUDGET_WARNING:"Ajan günlük bütçe eşiğine yaklaştı.",
  BUDGET_COST_UNKNOWN:"USD bütçeli ajan için çağrı maliyeti bildirilmedi."
})
const option = (id,label) => '<option value="'+esc(id)+'">'+esc(label)+'</option>'
const empty = text => '<p class="empty">'+esc(text)+'</p>'
const field = (title,html) => '<label>'+title+html+'</label>'
const entry = (name,placeholder="",type="text",attrs="") => '<input type="'+type+'" name="'+name+'" placeholder="'+esc(placeholder)+'" '+attrs+' required>'
const select = (name,values) => '<select name="'+name+'" required>'+values+'</select>'
const block = (title,html,sub="",headRight="") => '<section class="panel">'+(title?'<header class="panelHead"><div><h2>'+title+'</h2>'+(sub?'<p class="panelSub">'+sub+'</p>':"")+'</div>'+(headRight?'<div class="panelActions">'+headRight+'</div>':"")+'</header>':"")+'<div class="panelBody">'+html+'</div></section>'
const form = (id,html,label) => '<form id="'+id+'">'+html+'<button>'+label+'</button></form>'
const table = (headers,rows) => rows.length ? '<div class="scroll" tabindex="0" role="region" aria-label="Tablo · '+esc(headers[0])+'"><table><thead><tr>'+headers.map(h=>'<th>'+h+'</th>').join("")+'</tr></thead><tbody>'+rows.map(cells=>'<tr>'+cells.map(c=>'<td>'+c+'</td>').join("")+'</tr>').join("")+'</tbody></table></div>' : empty("Henüz kayıt yok.")
let state, view="", offset=0, working=false, timer, inviteMode=false, oidc=false
try { document.documentElement.dataset.theme = localStorage.getItem("ag-theme") || "dark" } catch {}
const theme = () => button("theme",document.documentElement.dataset.theme==="dark"?"Açık tema":"Koyu tema")
const person = id => esc(state.users?.find(u=>u.id===id)?.name || (state.user.id===id?state.user.name:id.slice(0,8)))
function toast(message){
  $("toast").textContent=message
  $("toast").hidden=false
  clearTimeout(timer)
  timer=setTimeout(()=>$("toast").hidden=true,6000)
}
function dialog(title,html){
  $("contents").innerHTML='<h2 id="dialog-title">'+esc(title)+'</h2>'+html
  if (!$("detail").open) $("detail").showModal()
}
$("detail").onclose=()=>{
  viewing=null
  $("contents").replaceChildren()
  if(document.activeElement===document.body)document.querySelector("main h1")?.focus({preventScroll:true})
}
const apiBase = location.pathname.replace(/\/[^/]*$/, "")
async function api(path,data,headers={}){
  const res=await fetch(apiBase+"/v1/"+path,{method:data===undefined?"GET":"POST",
    headers:{"Content-Type":"application/json","X-AgentGate":"1",...headers},
    body:data===undefined?undefined:JSON.stringify(data)})
  const body=await res.json()
  if(res.status===401 && state){reset();throw Error("Oturum sona erdi. Tekrar giriş yapın.")}
  if(!res.ok && !body.stage)throw Error(body.detail || "İşlem tamamlanamadı.")
  return body
}
function reset(){
  resetWatch()
  versionFilter=""
  clearPrivate()
  state=null
  filters=""
  draft=null
  viewing=null
  inviteMode=false
  view=""
  offset=0
  $("detail").close()
  login()
}
function login(){
  $("shell").innerHTML='<main class="authShell"><div class="authBar">'+brand+theme()+'</div>'+
    '<div class="authCard"><div class="authHead"><h1>'+(oidc?"Kurumsal oturum":inviteMode?"Daveti etkinleştir":"Oturum aç")+'</h1>'+
    '<p>'+(oidc?"Devam etmek için kurum hesabınızla doğrulayın.":"Yerel ajan güvenlik duvarı ve onay konsolu.")+'</p></div>'+
    (oidc?'<a href="'+apiBase+'/v1/oidc/start" class="sso">Kurum hesabıyla giriş yap</a>':
    form("login",
    field("Kullanıcı adı",entry("name","kullanici","text",'autocomplete="username" maxlength="48"'))+
    (inviteMode?field("Davet kodu",entry("token","","password",'autocomplete="off"')):"")+
    field(inviteMode?"Yeni parola":"Parola",entry("password","En az 12 karakter","password",'minlength="12" maxlength="128" autocomplete="'+(inviteMode?"new":"current")+'-password"')),
    inviteMode?"Hesabı etkinleştir":"Giriş yap")+
    button("inviteMode",inviteMode?"Giriş ekranına dön":"Davet kodum var","","link"))+'</div>'+
    '<p class="authFoot">Yalnızca yerel veya yapılandırılmış HTTPS erişimi içindir.</p></main>'
}
function overview(){
  const counts=state.counts
  const metrics=[
    ["Toplam istek",Object.values(counts).reduce((a,b)=>a+b,0),"neutral"],
    ["Tamamlandı",counts.SUCCESS||0,"ok"],
    ["Engellendi",counts.BLOCKED||0,"bad"],
    ["Açık talepler",state.pending_total??state.pending.length,"warn"]
  ]
  return '<div class="metrics">'+metrics.map(([title,n,tone])=>'<div class="metric"><span class="metricLabel"><span class="dot dot-'+tone+'"></span>'+title+'</span><strong class="metricValue">'+n+'</strong></div>').join("")+'</div>'
}
function jobs(rows){
  return table(["Zaman","Talep","İsteyen","Karar","Durum",""],rows.map(j=>[
    fmt(j.created),'<code>'+esc(j.tool)+'</code><small class="toolRef">'+esc(j.id.slice(0,8))+'</small>',person(j.user),pill(j.decision),pill(j.stage),
    button("detail","İncele",j.id)]))
}
function setupGuide(){
  if(state.user.role!=="admin"||!state.tools?.length)return ""
  const ready=role=>state.users.filter(u=>u.active&&!u.pending&&u.role===role)
  const owners=new Set(ready("support").map(u=>u.id))
  const agents=new Set(state.agents.filter(a=>a.active&&owners.has(a.owner)&&a.expiry>Date.now()/1000).map(a=>a.id))
  const granted=state.grants.some(g=>agents.has(g.agent)&&state.tools.some(t=>t.name===g.tool))
  const steps=[
    [owners.size,"Çalışan","team","Bir destek hesabı davet edin. Hesap etkinleştirilince bu adım tamamlanır."],
    [agents.size,"Ajan","agents","Etkin bir destek hesabına süresi geçmemiş bir ajan bağlayın."],
    [granted,"Araç yetkisi","tools","Ajan için bir araç seçin ve yalnızca gereken kaynağa süreli erişim verin."],
    [ready("reviewer").length,"Onay sorumlusu","team","Onay gerektiren işler için farklı bir kişiyi onay sorumlusu olarak davet edin."]
  ]
  const next=steps.find(s=>!s[0])
  if(!next)return ""
  const done=steps.filter(s=>s[0]).length
  return '<section class="setupGuide" aria-label="Ajan kurulumu"><div class="setupTop"><div>'+
    '<small>Ajan kurulumu · '+done+' / '+steps.length+'</small><h2>'+["Destek hesabını hazırlayın","İlk ajanı bağlayın","Erişim kapsamını belirleyin","Onay akışını hazırlayın"][steps.indexOf(next)]+'</h2>'+
    '<p>'+next[3]+'</p></div>'+button("go",pages[next[2]][0]+" →",next[2],"setupLink")+'</div>'+
    '<ol>'+steps.map(([ok,label,target],i)=>'<li><button type="button" data-act="go" data-id="'+target+'" class="setupStep '+(ok?"done":steps[i]===next?"active":"")+'">'+
      '<span aria-hidden="true">'+(ok?"✓":i+1)+'</span>'+(ok?'<span class="visuallyHidden">Tamamlandı </span>':"")+label+'</button></li>').join("")+'</ol></section>'
}
function decisionSummary(){
  const counts=state.decisions||{}
  const total=Object.values(counts).reduce((a,b)=>a+b,0)
  if(!total)return ""
  const groups=[["ALLOW","İzin","ok"],["MONITOR","İzleme","blue"],["APPROVAL","Onay","warn"],["BLOCK","Engel","bad"]]
  return block("Karar dağılımı",'<div class="decisionGrid">'+groups.map(([id,label,tone])=>{
    const count=counts[id]||0
    return '<button type="button" class="decisionCard '+tone+'" data-act="decisions" data-id="'+id+'"><span>'+label+' <b>'+count+'</b></span>'+
      '<progress aria-hidden="true" max="'+total+'" value="'+count+'"></progress><small>%'+(100*count/total).toLocaleString("tr-TR",{maximumFractionDigits:1})+' · İncele →</small></button>'
  }).join("")+'</div>',"Son 24 saatteki ilk kararlar. İlgili işlemleri görmek için bir karar seçin.")
}
function home(){
  const admin=state.user.role==="admin"
  let content = state.counts.UNKNOWN?'<div class="attention"><div><strong>'+state.counts.UNKNOWN+' işlemin sonucu belirsiz</strong><p>Yeniden göndermeden önce işlemin hedefte gerçekleşip gerçekleşmediğini kontrol edin.</p></div>'+button("unknown","Kayıtları incele")+'</div>':""
  if(state.agent_watch)content+=watchOverview()
  content+=setupGuide()+overview()+decisionSummary()
  if(state.tools?.length||state.grants?.length)content+=toolOverview()
  if(admin&&state.source!=="Kapalı"){
    const n=state.users.some(u=>u.role==="support" && u.active)
    const steps=[[n,"Destek çalışanı davet et","team"],[state.agents.length,"Kişiye bir ajan bağla","agents"],
      [state.assignments.length,"Sipariş ata","assign"],[state.source!=="Kapalı","Veri kaynağı seç","source"]]
    content+=block("Kurulum adımları",'<div class="steps">'+steps.map(([done,title,target],i)=>button("go",(done?"✓ ":i+1+" · ")+title,target,done?"ok":"ghost")).join("")+'</div>',"Hazır adımlar yeşil görünür. Kaynak erişimini ilk sorguda doğrulayın.")
  }
  if(state.user.role==="support"&&state.source!=="Kapalı"){
    const options=state.agents.filter(a=>a.active&&a.expiry>Date.now()/1000)
    content+=block("Sipariş durumunu sorgula",state.assignments.length&&options.length?
      form("run",'<div class="columns">'+field("Görev",select("assignment",state.assignments.map(a=>option(a.id,"Sipariş #"+a.order_id+" · "+fmt(a.expiry)+" son")).join("")))+
      field("Ajan",select("agent",options.map(a=>option(a.id,a.name)).join("")))+'</div>'+
      field("Türkçe komut · İsteğe bağlı",'<input name="task" maxlength="250" placeholder="Bu sipariş hangi aşamada?">')+
      '<small>Komut girerseniz seçilen model kullanılır. Kişisel bilgi yazmayın. Doğrudan sorgu için boş bırakın.</small>'+field("Model profili",select("profile",state.models.map(m=>option(m.id,(m.id==="default"?"Varsayılan":m.id)+(m.local?" · Yerel":" · Harici"))).join(""))),"Durumu doğrula"):
      empty("Aktif atama ve ajan gerekiyor. Yöneticinizle görüşün."))
  }
  if(state.pending.length)content+=block("Açık talepler",jobs(state.pending))
  return content+block("Son işlemler",jobs(state.jobs.slice(0,6)))
}
function team(){
  return block("Yeni davet",form("invite",'<div class="columns">'+field("Kullanıcı adı",entry("name","ayse","text",'pattern="[a-z0-9][a-z0-9._\\-]{2,47}"'))+
    field("Rol",select("role",["support","reviewer","auditor"].map(r=>option(r,roles[r])).join("")))+'</div>',"Davet oluştur"),
    oidc?"Kurumsal hesaplar sunucuda link-oidc ile eşleştirilmelidir.":"Davet 30 dakika geçerlidir. Bekleyen kullanıcıya aynı ad ve rolle yeni kod oluşturabilirsiniz.")+
    block("Üyeler",table(["Kullanıcı","Rol","Durum",""],state.users.map(u=>[esc(u.name),roles[u.role],
      u.active?(u.pending?"Davetli":"Etkin"):"Kapalı",u.active&&u.role!=="admin"?button("disable","Kapat",u.id,"danger"):""])))
}
function owners(name){
  return select(name,state.users.filter(u=>u.role==="support"&&u.active).map(u=>option(u.id,u.name)).join(""))
}
const fmtUsd = v => { const n = Number(v); if (!Number.isFinite(n)) return "$0.00"; return Math.abs(n * 100 - Math.round(n * 100)) > 1e-9 ? "$" + n.toFixed(6).replace(/0+$/, "") : "$" + n.toFixed(2) }
function formatBudget(b){
  if(state.user.role==="support"||!state.budgets)return '<small>—</small>'
  if(!b||(b.max_tokens_day==null&&b.max_usd_day==null))return '<small>Sınırsız</small>'
  const parts=[]
  if(b.max_tokens_day!=null)parts.push(b.used_tokens_24h+" / "+b.max_tokens_day+" tok")
  if(b.max_usd_day!=null)parts.push(fmtUsd(b.used_usd_24h)+" / "+fmtUsd(b.max_usd_day))
  if(b.unknown_cost_calls_24h>0)parts.push(b.unknown_cost_calls_24h+" bilinmeyen")
  return '<code>'+esc(parts.join(" · "))+'</code>'
}
function agents(){
  const admin=state.user.role==="admin"
  const budgetMap=Object.fromEntries((state.budgets?.items||[]).map(b=>[b.agent,b]))
  const needsOwner=admin&&!state.users.some(u=>u.role==="support"&&u.active)
  const now=Date.now()/1000
  return (needsOwner?block("Önce bir çalışan ekleyin",button("go","Kullanıcıları aç","team"),"Ajanı bağlamak için bir destek hesabı davet edin."):admin?block("Ajan ekle",form("agent",'<div class="columns">'+field("Ad",entry("name","Destek ajanı"))+
    field("Sahip",owners("owner"))+'</div>',"Ajanı ekle"),"Her ajanın sahibini belirleyin. Araç erişimini ayrıca verin."):"")+
    block("Ajan erişimi",table(["Ajan","Sahip","Durum","24s bütçe","Bitiş","İşlem"],state.agents.map(a=>[esc(a.name),person(a.owner),
    pill(a.active&&a.expiry>now?"SUCCESS":"BLOCKED",!a.active?"Durduruldu":a.expiry>now?"Aktif":"Süresi doldu"),formatBudget(budgetMap[a.id]),fmt(a.expiry),
    admin?button("budgetOpen","Bütçe",a.id)+(a.active?button("suspend","Durdur",a.id,"danger")+button("rotate",a.external?"Anahtarı yenile":"API anahtarı",a.id):button("resume","Aç",a.id)):
      (a.active&&a.external&&state.source!=="Kapalı"?button("delegate","Sipariş erişimi ver",a.id):"—")])))
}
function assignments(){
  return block("Sipariş ata",form("assign",'<div class="columns">'+field("Kullanıcı",owners("user"))+
    field("Mağazadaki sipariş kimliği",entry("order_id","1842","number",'min="1" max="2147483647"'))+'</div>'+
    field("Süre (saat)",entry("hours","","number",'min="1" max="168" value="8"')),"Atamayı kaydet"))+
    block("Açık atamalar",table(["Sipariş","Kullanıcı","Bitiş",""],state.assignments.map(a=>[
      "#"+a.order_id,person(a.user),fmt(a.expiry),button("revoke","Geri al",a.id,"danger")])))
}
function policies(){
  const labels={monitor_at:"İzleme başlangıcı",review_at:"İnsan onayı",max_orders:"En fazla farklı kaynak",max_calls:"En fazla istek"}
  return block("Erişim sınırları · v"+state.policy.version,form("policy",
    '<div class="columns">'+Object.keys(labels).map(key=>field(labels[key],entry(key,"","number",'min="1" max="1000" value="'+state.policy[key]+'"'))).join("")+'</div>',"Etkiyi önizle"),
    "Son 10 dakika için kullanıcı başına geçerlidir. Her yeni sürüm bekleyen işleri iptal eder.")+
    block("Kural geçmişi",table(["Sürüm","İzleme","Onay","Kaynak","İstek",""],state.policies.map(p=>[
      "v"+p.version,p.monitor_at,p.review_at,p.max_orders,p.max_calls,p.version!==state.policy.version?button("restore","Forma aktar",p.version):"Etkin"])))
}
function history(){
  const params=new URLSearchParams(filters)
  const filter=(name,items)=>'<select name="'+name+'">'+option("","Tümü")+items.map(item=>'<option value="'+item+'" '+(item===params.get(name)?"selected":"")+'>'+status[item]+'</option>').join("")+'</select>'
  return block("İşlem geçmişi", form("filter",'<div class="columns">'+
    field("Karar",filter("decision",["ALLOW","MONITOR","APPROVAL","BLOCK"]))+
    field("Durum",filter("stage",["SUCCESS","WAITING","READY","BLOCKED","CANCELLED","REJECTED","FAILED","UNKNOWN","EXPIRED"]))+'</div>'+
    field("Dönem",'<select name="hours">'+[["","Tüm geçmiş"],["24","Son 24 saat"],["168","Son 7 gün"],["720","Son 30 gün"]].map(([v,title])=>'<option value="'+v+'" '+(v===params.get("hours")?"selected":"")+'>'+title+'</option>').join("")+'</select>')+
    field("İşlem kimliğinin ilk 8 veya daha fazla karakteri",'<input name="identifier" pattern="[a-f0-9]{8,32}" value="'+esc(params.get("identifier"))+'">'),"Filtrele")+
    button("clear","Filtreleri temizle","","link")+jobs(state.jobs)+'<div class="row">'+(offset?button("back","← Önceki"):"")+
    '<small>Sayfa '+(offset/30+1)+'</small>'+(state.has_more?button("more","Sonraki →"):"")+'</div>')
}
function audit(){
  const exportLinks=["admin","auditor"].includes(state.user.role)?'<a href="'+apiBase+'/v1/audit/export?format=jsonl&limit=5000" download class="btnLink">SIEM JSONL · ilk 5.000</a><a href="'+apiBase+'/v1/audit/export?format=cef&limit=5000" download class="btnLink">SIEM CEF · ilk 5.000</a>':""
  return block("Denetim kaydı",table(["Zaman","Olay","Kişi","Referans"],state.audit.map(e=>[
    fmt(e.created),esc(status[e.kind]||e.kind),person(e.actor),'<code>'+esc(e.ref.slice(0,10))+'</code>'])),"En yeni 40 olay · SIEM indirmesi en fazla 5.000 kayıt alır; tüm geçmiş için before_id / X-Next-Cursor sayfalama kullanılır.",exportLinks)
}
function source(){
  return block("Veri kaynağı",'<p>Kurulum · '+esc(state.store)+'</p><p>Seçili bağlantı · '+esc(state.source)+'</p>'+
    '<p>Yerel dosya için proje altındaki <code>.local/orders.csv</code> dosyasını hazırlayın ve AgentGate’i yeniden başlatın. İlk satır <code>id,status</code> olmalı. Yalnızca iki sütun kullanın.</p>'+
    '<p>WooCommerce için güvenli sunucu ayarlarını kurulum kılavuzundan uygulayın. Anahtarları bu alana yazmayın.</p>'+
    '<small>Bağlantının seçilmesi mağazanın erişilebilir olduğunu göstermez. Son işlem durumlarını geçmişten kontrol edin.</small>')+
    block("Acil kontrol",button("pause",state.paused?"Erişimi yeniden aç":"Tüm işlemleri durdur","",state.paused?"":"danger"),
      "Durdurma, açık işleri iptal eder ve tüm yeni araç isteklerini engeller.")
}
function health(){
  const o=state.operations
  const n=v=>v==null?"—":v+" ms"
  return block("Hizmet durumu",table(["Gösterge","Değer"],[
    ["Veritabanı",esc(o.engine)],["Sipariş bağlantısı",esc(o.source)],
    ["Son başarılı sorgu",o.last_success?fmt(o.last_success):"Yok"],["Koruma beklemesi",o.retry_at>Date.now()/1000?fmt(o.retry_at)+" son":"Yok"],
    ["Kaynak süresi · ortanca",n(o.p50)],["Kaynak süresi · %95",n(o.p95)],
    ["Süre örnekleri",o.samples],["Hatalar",o.failures],["İncelenecek yarım işler",o.stuck+o.unknown],
    ["Tarayıcının teslim aldığı sonuçlar",o.receipts]]),
    "Son başarılı sorgu tüm geçmişte aranır. Diğer ölçümler son 24 saati kapsar. Kaynak süresi son 1.000 ölçümden hesaplanır.")+
    block("Hata nedenleri",table(["Neden","Adet"],Object.entries(o.errors).map(([code,n])=>[esc(messages[code]||code),n])))
}
const pages = {ml:["ML & Anomali",mlPanel],firewall:["Güvenlik duvarı",firewallPanel],tools:["Araç yetkileri",toolPanel],metrics:["Analiz",()=>'<div id="liveActivity">'+metrics()+'</div>'],alerts:["Bildirimler",()=>'<div id="liveFeed">'+alertsPage()+'</div>'],reports:["Raporlar",reportsPage],health:["Sistem sağlığı",health],home:["Genel bakış",home],inbox:["Onay kutusu",()=>block("Açık talepler",jobs(state.pending))],
  versions:["Sürüm geçmişi",versionPanel],quarantine:["Karantina",quarantinePanel],history:["İşlemler",history],team:["Kullanıcılar",team],agents:["Ajanlar",agents],assign:["Atamalar",assignments],
  computer:["Bu bilgisayar",computerPanel],
  policies:["Politikalar",policies],source:["Bağlantı",source],audit:["Denetim",audit]}
const routes={admin:["home","firewall","history","team","agents","assign","policies","source","health","audit"],
  support:["home","history","agents"],reviewer:["home","inbox","firewall","history","audit"],auditor:["home","firewall","history","audit"]}
const navGroups = [
  ["Operasyon",["home","inbox","tools","history"]],
  ["Güvenlik",["firewall","policies","versions","quarantine"]],
  ["Gözlem",["computer","metrics","alerts","reports","ml"]],
  ["Yönetim",["agents","team","assign","source","health","audit"]]
]
function render(){
  const role=state.user.role
  const links=[...routes[role]]
  if(state.agent_watch)links.push("computer")
  if(state.tools?.length||state.grants?.length)links.splice(1,0,"tools")
  if(state.source==="Kapalı"&&links.includes("assign"))links.splice(links.indexOf("assign"),1)
  if(role!=="support")links.splice(2,0,"metrics","alerts","reports","ml")
  if(state.quarantine_enabled)links.splice(2,0,"quarantine")
  if(state.versions_enabled)links.splice(2,0,"versions")
  if(!links.includes(view))view=role==="reviewer"?"inbox":"home"
  const grouped=navGroups.map(([label,ids])=>{
    const active=ids.filter(id=>links.includes(id))
    if(!active.length)return ""
    return '<div class="navGroup"><span class="navTitle">'+label+'</span>'+
      active.map(id=>button("go",pages[id][0],id,id===view?"current":"navBtn")).join("")+'</div>'
  }).join("")
  const initial=(state.user.name||"?").slice(0,1).toUpperCase()
  const mobileNav='<div class="mobileNav"><label for="sectionNav">Bölüm</label><select id="sectionNav">'+navGroups.map(([label,ids])=>{
    const options=ids.filter(id=>links.includes(id)).map(id=>'<option value="'+id+'" '+(view===id?"selected":"")+'>'+esc(pages[id][0])+'</option>').join("")
    return options?'<optgroup label="'+esc(label)+'">'+options+'</optgroup>':""
  }).join("")+'</select></div>'
  const stateChip='<span class="sysChip '+(state.paused?"bad":"ok")+'"><span class="dot dot-'+(state.paused?"bad":"ok")+'"></span>'+(state.paused?"Duraklatıldı":"Etkin")+'</span>'
  $("shell").innerHTML='<div class="layout"><a class="skip" href="#main">İçeriğe geç</a><aside><div class="sideHead">'+brand+stateChip+'</div><nav aria-label="Ana menü">'+grouped+
    '</nav>'+mobileNav+'<div class="profile"><span class="avatar" aria-hidden="true">'+esc(initial)+'</span><div class="profileMeta"><strong>'+esc(state.user.name)+'</strong><small>'+roles[role]+'</small></div>'+button("logout","Çıkış","","ghost")+'</div></aside><main id="main" tabindex="-1">'+
    '<div class="top"><div><span class="crumb">'+esc(state.store)+' / '+esc(state.source==="Kapalı"?"yerel çalışma alanı":state.source)+'</span><h1 tabindex="-1">'+pages[view][0]+'</h1></div><div class="row">'+theme()+(view==="computer"?button("watchScan","Şimdi tara"):button("refresh","Yenile","","ghost"))+'</div></div>'+
    (state.paused?'<p class="alert">İşletme erişimi durduruldu.</p>':state.source==="Kapalı"&&!state.tools?.length&&state.user.role==="admin"?'<p class="alert">Veri kaynağı henüz bağlı değil.</p>':"")+
    (view==="home"?'<p class="viewNote">Son 24 saat · Yalnızca AgentGate üzerinden geçen istekler gösterilir.</p>':"")+pages[view][1]()+'</main></div>'
  badge()
  $("sectionNav").onchange=e=>busy(()=>act("go",e.target.value))
  const selected=document.querySelector("nav .current")
  selected?.setAttribute("aria-current","page")
  if(selected&&selected.parentElement.parentElement.scrollWidth>selected.parentElement.parentElement.clientWidth){
    const nav=selected.parentElement.parentElement
    nav.scrollLeft=selected.offsetLeft-nav.offsetLeft-(nav.clientWidth-selected.offsetWidth)/2
  }
}
async function refresh(){
  state=await api("state?offset="+offset+(view==="history"?filters:""))
  if(state.agent_watch&&["","home","computer"].includes(view))state.localAgents=await fetchWatch()
  if(view==="firewall"&&state.user.role!=="support"){
    state.fwRules=await api("firewall/rules")
    state.fwTaints=await api("firewall/taints")
  }
  if(state.user.role!=="support"){
    if(!alertFeed||view==="alerts"){alertFeed=await api("insights/alerts");latestAlert=alertFeed.items[0]?.id||0}
    if(view==="alerts"&&state.user.role==="admin")state.webhooks=await api("webhooks")
    if(view==="metrics")state.activity=await api("insights/activity?"+new URLSearchParams(Object.entries(activityFilter).filter(([,v])=>v)))
    if(view==="reports")state.reports=await api("insights/reports")
    if(view==="ml")state.ml=await api("ml/status")
    if(view==="agents")state.budgets=await api("budgets")
  }
  if(view==="health" && state.user.role==="admin")state.operations=await api("operations")
  if(view==="versions"&&state.versions_enabled)state.versions=await api("versions?offset="+offset+"&name="+encodeURIComponent(versionFilter))
  if(view==="quarantine"&&state.quarantine_enabled)state.quarantine=await api("quarantine?offset="+offset)
  render()
}
async function showResult(job){
  describe(job)
  if(job.result){
    try{await api("requests/"+job.id+"/receipt",{})}
    catch{$("contents").insertAdjacentHTML("beforeend",'<p class="alert">Teslim kaydı doğrulanamadı.</p>')}
  }
  await refresh()
}
const secretView=(title,token,info)=>dialog(title,'<p>'+esc(info)+'</p><textarea aria-label="Tek seferlik kod" readonly rows="3">'+esc(token)+'</textarea><small>Kodu güvenli bir yerde saklayın. Kapatınca tekrar gösterilmez.</small>')
function describe(job){
  const removal=job.tool==="files.delete"
  const note=removal&&job.stage==="READY"?"Taşıma onaylandı. Dosya çalıştırma anında yeniden kontrol edilecek.":
    removal&&job.stage==="SUCCESS"?"Dosya karantinaya taşındı.":messages[job.code]||job.code
  let html='<p>'+pill(job.decision)+" "+pill(job.stage)+'</p><p>'+esc(note)+'</p>'+
    '<p>İşlem <code>'+esc(job.id)+'</code></p><p>'+fmt(job.created)+' · Politika v'+job.policy+'</p>'
  const order=job.tool==="orders.get_status"
  const source=job.risk?.resource||state.grants?.find(g=>g.id===job.assignment)?.resource
  if(!order)html+='<p>Araç <code>'+esc(job.tool)+'</code></p>'+(source?'<p>Hedef <strong>'+esc(source)+'</strong></p>':"")
  if(job.proposal)html+=proposalView(job.proposal)
  if(job.tool==="process.run"&&job.risk?.resource){
    const info={"python.version":"AgentGate’in kullandığı Python sürümünü gösterir.","python.platform":"AgentGate’in çalıştığı işletim sistemi türünü gösterir."}
    html+='<p>'+esc(info[job.risk.resource])+'</p>'
  }
  if(job.result&&!order){
    html='<pre class="toolResult">'+esc(job.result.text??JSON.stringify(job.result,null,2))+'</pre>'+html
  }else if(job.result){
    const r=job.result
    html='<div class="answer"><small>Sipariş #'+r.id+'</small><h2>'+esc(r.status)+'</h2><p>'+esc(r.source)+' · '+fmt(r.checked)+'</p></div>'+html
  } else if(job.stage==="SUCCESS"){
    html+='<p>Geçmişte işlem sonucu saklanmaz.</p>'
  }
  if(job.dlp_redacted)html='<p class="alert">Çıktıdaki hassas veriler maskelendi: '+Object.entries(job.dlp_redacted).map(([k,v])=>'<code>'+esc(k)+' ('+v+')</code>').join(" ")+'</p>'+html
  html+=riskDetail(job)
  if(job.risk?.shadow)html+='<p>Gölge model · '+esc(job.risk.shadow.version)+' · '+esc(job.risk.shadow.score)+' · Kararı etkilemedi.</p>'
  if(job.features)html+='<p>Son 10 dakikada '+job.features.calls_600+' önceki istek, bu taleple '+job.features.distinct_600+' farklı kaynak.</p>'
  if(job.expires && ["WAITING","READY"].includes(job.stage)){
    html+='<p>'+person(job.user)+' · '+esc(job.tool)+' · '+fmt(job.expires)+' son</p>'
    if(job.reviewer)html+='<p>İnceleme sorumlusu · '+person(job.reviewer)+'</p>'
    if(job.expires<=Date.now()/1000)html+=empty("Süresi doldu.")
    else if(job.proposal_elsewhere && (state.user.role==="reviewer"||job.user===state.user.id)){
      html+=empty("Taslak bu sunucuda değil. Talep korundu. İlk sunucuya bağlanın veya süre dolunca yeni bir talep açın.")
    }
    else if(job.stage==="WAITING" && state.user.role==="admin"){
      const people=state.users.filter(u=>u.active&&!u.pending&&u.role==="reviewer")
      html+=people.length?form("reviewOwner",field("İncelemeyi ata",select("reviewer",people.map(p=>option(p.id,p.name)).join(""))),"Sorumluyu kaydet"):empty("Önce bir onay sorumlusu davet edin.")
    }else if(job.stage==="WAITING" && state.user.role==="reviewer" && (!job.reviewer||job.reviewer===state.user.id)){
      const lost=job.risk?.write&&!job.proposal
      html+=(lost?empty("İçerik artık doğrulanamıyor. Talebi reddedin."):'<p>Onaylamadan önce işlemi, kaynağı ve çalışanın görevini kontrol edin.</p>'+
        button("review",removal?"Taşımayı onayla":"Doğruladım, onayla",job.id,""))+button("reject","Doğrulanamadı, reddet",job.id,"danger")
    }else if(job.stage==="READY" && job.user===state.user.id){
      html+=button("execute",order?"Güncel durumu getir":removal?"Karantinaya taşı":"Onaylanan işlemi çalıştır",job.id,removal?"danger":"")
    }
  }
  if(job.user===state.user.id)html+='<p>Atama <code>'+esc(job.assignment)+'</code></p><p>Ajan <code>'+esc(job.agent)+'</code></p>'
  if(job.timeline){
    const reasons={VERIFIED:"Görev doğrulandı",NOT_REQUIRED:"İşlem gerekli değil",SCOPE_ERROR:"Kapsam uyuşmuyor",UNCONFIRMED:"Doğrulanamadı",
      UNSURE:"Yetersiz bilgi",EXPECTED:"Beklenen iş",REVIEW:"İnceleme gerekli",TECHNICAL:"Teknik sorun",CONFIRMED:"Uygunsuz erişim doğrulandı"}
    html+='<ol>'+job.timeline.map(e=>{
      const note=reasons[e.detail?.reason||e.detail?.label]
      return '<li>'+fmt(e.time)+' · '+esc(status[e.kind]||e.kind)+(e.actor?" · "+person(e.actor):"")+(note?" · "+esc(note):"")+'</li>'
    }).join("")+'</ol>'
  }
  if(["auditor","reviewer"].includes(state.user.role) && job.reviewer!==state.user.id && job.timeline && !["WAITING","READY","RUNNING","PLANNING"].includes(job.stage)){
    html+=form("label",'<input type="hidden" name="job" value="'+esc(job.id)+'">'+field("İnceleme sonucu",select("label",
      option("UNSURE","Yetersiz bilgi")+option("EXPECTED","Beklenen iş")+option("REVIEW","İnceleme gerekli")+
      option("TECHNICAL","Teknik sorun")+option("CONFIRMED","Uygunsuz erişim doğrulandı"))),"Kaydet")
  }
  dialog(order?"Sipariş durumu":"Araç isteği",html)
}
let filters=""
let draft=null, viewing=null
async function act(action,id){
  if(action.startsWith("watch"))return watchAction(action,id)
  if(action.startsWith("fw"))return firewallAction(action,id)
  if(action.startsWith("ml")||action.startsWith("wh"))return opsAction(action,id)
  if(action.startsWith("version"))return versionAction(action,id)
  if(action.startsWith("quarantine"))return quarantineAction(action,id)
  if(action.startsWith("grant"))return toolAction(action,id)
  if(action==="budgetOpen"){
    const b=(state.budgets?.items||[]).find(x=>x.agent===id)||{}
    const agentName=state.agents.find(a=>a.id===id)?.name||id.slice(0,8)
    return dialog("Ajan bütçesi · "+agentName,form("budgetForm",
      '<input type="hidden" name="agent" value="'+esc(id)+'">'+
      field("Günlük token sınırı (boş = sınırsız)",'<input name="max_tokens_day" type="number" min="1" max="1000000000" value="'+(b.max_tokens_day??"")+'">')+
      field("Günlük USD sınırı (boş = sınırsız)",'<input name="max_usd_day" type="number" step="0.000001" min="0.000001" max="1000000" value="'+(b.max_usd_day??"")+'">')+
      field("Uyarı eşiği (%)",'<input name="warn_pct" type="number" min="50" max="99" value="'+(b.warn_pct??80)+'" required>'),
      "Bütçeyi kaydet"))
  }
  if(action==="seen"){await api("insights/ack",{cursor:+id});return refresh()}
  if(action==="agentView"){activityFilter={agent:id,user:"",hours:activityFilter.hours};return refresh()}
  if(action==="reportOpen")return reportDetail(id)
  if(action==="theme"){
    let theme=document.documentElement.dataset.theme==="dark"?"light":"dark"
    document.documentElement.dataset.theme=theme
    try{localStorage.setItem("ag-theme",theme)}catch{}
    document.querySelectorAll('[data-act="theme"]').forEach(b=>b.textContent=theme==="light"?"Koyu tema":"Açık tema")
    return
  }
  if(action==="inviteMode"){inviteMode=!inviteMode;login();$("login").elements.name.focus();return}
  if(action==="logout"){await api("logout",{});return reset()}
  if(action==="unknown"||action==="decisions"){
    filters="&hours=24&"+(action==="unknown"?"stage=UNKNOWN":"decision="+encodeURIComponent(id))
    return act("go","history")
  }
  if(action==="go"){offset=0;view=id;await refresh();document.querySelector("main h1")?.focus();return}
  if(action==="refresh")return refresh()
  if(action==="clear"){filters="";offset=0;return refresh()}
  if(action==="more"||action==="back"){offset=Math.max(0,offset+(action==="more"?30:-30));return refresh()}
  if(action==="detail"){viewing=await api("requests/"+id);return describe(viewing)}
  if(action==="restore"){
    const p=state.policies.find(p=>String(p.version)===id)
    for(const key of ["max_orders","max_calls","review_at","monitor_at"])$("policy").elements[key].value=p[key]
    return toast("Önceki sınırlar forma aktarıldı. Önizleyerek yayımlayabilirsiniz.")
  }
  if(action==="publish"){
    await api("policies/publish",draft)
    draft=null
  }
  if(action==="review"||action==="reject"){
    await api("reviews/"+id+"/decision",{approve:action==="review",reason:action==="review"?"VERIFIED":"UNCONFIRMED",version:viewing.policy,proposal_id:viewing.proposal?.id})
  }
  if(action==="execute"){
    let result=await api("requests/"+id+"/execute",{})
    return showResult(result)
  }
  if(action==="delegate"){
    let result=await api("agents/"+id+"/delegate",{})
    return secretView("Geçici sipariş erişimi",result.token,result.expires_in+" saniye geçerli. Çıkış yapınca yetki sona erer.")
  }
  if(["suspend","resume","rotate","pause","disable","revoke"].includes(action)){
    const warning={rotate:"Önceki anahtar ve açık talepler iptal edilecek.",disable:"Hesap ve ajanları kapatılacak.",
      pause:state.paused?"Sorgular açılacak.":"Açık işler iptal edilecek ve yeni sorgular engellenecek.",
      revoke:"Atama ve açık işleri iptal edilecek.",suspend:"Ajanın anahtarı ve açık işleri iptal edilecek.",resume:"Ajan tekrar çalışabilecek."}
    if(!confirm(warning[action]+" Devam edilsin mi?"))return
    const paths={disable:"users/"+id+"/suspend",revoke:"assignments/"+id+"/revoke",pause:"pause?paused="+!state.paused}
    const result=await api(paths[action]||"agents/"+id+"/"+action,{})
    if(result.key){
      try{await refresh()}
      finally{if(state)secretView("Ajan anahtarı",result.key,"Ajan kimliği · "+id)}
      return
    }
  }
  $("detail").close()
  await refresh()
  toast("Değişiklik kaydedildi.")
}
async function submit(formEl){
  const data=Object.fromEntries(new FormData(formEl))
  if(formEl.id.startsWith("fw"))return firewallSubmit(formEl.id,data)
  if(formEl.id==="mlSettingsForm"||formEl.id==="whCreateForm")return opsSubmit(formEl,data)
  if(formEl.id==="budgetForm"){
    await api("agents/"+data.agent+"/budget",{
      max_tokens_day:data.max_tokens_day?Number(data.max_tokens_day):null,
      max_usd_day:data.max_usd_day?Number(data.max_usd_day):null,
      warn_pct:Number(data.warn_pct)
    })
    $("detail").close()
    await refresh()
    return toast("Ajan bütçesi güncellendi.")
  }
  if(formEl.id==="versionFilter"){versionFilter=data.name.trim();offset=0;return refresh()}
  if(formEl.id==="grantForm")return saveGrant(data)
  if(formEl.id==="writeForm")return submitWrite(formEl,data)
  if(formEl.id==="argForm")return submitArgs(formEl,data)
  if(formEl.id==="activityFilter"){activityFilter=data;return refresh()}
  if(formEl.id==="login"){
    if(inviteMode){
      await api("activate",data)
      delete data.token
      inviteMode=false
    }
    await api("login",data)
    return refresh()
  }
  if(formEl.id==="filter"){
    filters="&"+new URLSearchParams(Object.entries(data).filter(([,v])=>v)).toString()
    offset=0
    return refresh()
  }
  if(formEl.id==="invite"){
    let result=await api("users",data)
    if(result.token){
      try{await refresh()}
      finally{if(state)secretView("Davet kodu",result.token,data.name+" · "+fmt(result.expiry)+" son")}
      return
    }
    else toast("Kullanıcı kaydı hazır. Kurumsal hesabı sunucuda eşleştirin.")
  }
  if(formEl.id==="agent")await api("agents",data)
  if(formEl.id==="assign")await api("assignments",{...data,order_id:+data.order_id,hours:+data.hours})
  if(formEl.id==="reviewOwner"){
    await api("reviews/"+viewing.id+"/assign",data)
    $("detail").close()
  }
  if(formEl.id==="label"){
    await api("requests/"+data.job+"/label",{label:data.label})
    $("detail").close()
  }
  if(formEl.id==="run"){
    if(!data.task.trim()){delete data.task;delete data.profile}
    const result=await api("requests",data,{"Idempotency-Key":crypto.randomUUID()})
    return showResult(result)
  }
  if(formEl.id==="policy"){
    draft={version:state.policy.version}
    for(const key of Object.keys(data))draft[key]=Number(data[key])
    const p=await api("policies/preview",draft)
    return dialog("Son 7 günün etkisi",'<p>En fazla 1.000 kayıt üzerinden '+p.evaluated+' işlem değerlendirildi. '+p.excluded+' kayıt hariç tutuldu.</p><p>'+p.changed+' kural sonucu değişirdi. '+p.new_blocks+' yeni engel ve '+p.new_reviews+' yeni onay oluşurdu.</p><p>Açık işler iptal edilir.</p>'+button("publish","Yeni sürümü yayımla","",""))
  }
  await refresh()
}
async function busy(fn){
  if(working)return
  working=true
  $("shell").setAttribute("aria-busy","true")
  try{await fn()}catch(error){
    const message=error instanceof TypeError?"Bağlantı kesildi. Yeni istek oluşturmadan geçmişi kontrol edin.":error.message
    if($("detail").open) $("contents").insertAdjacentHTML("beforeend",'<p class="alert">'+esc(message)+'</p>')
    else toast(message)
  }finally{working=false;$("shell").removeAttribute("aria-busy")}
}
document.addEventListener("click",e=>{
  const b=e.target.closest("[data-act]")
  if(b)busy(()=>act(b.dataset.act,b.dataset.id))
})
document.addEventListener("submit",e=>{
  if(!e.target.id)return
  e.preventDefault()
  busy(()=>submit(e.target))
})
window.addEventListener("pageshow",e=>{if(e.persisted)location.reload()})
busy(async()=>{const access=await api("access");oidc=access.oidc;try{await refresh()}catch{login()}})
