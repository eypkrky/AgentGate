"use strict"

function toolOverview(){
 const admin=state.user.role==="admin"
 const count=state.grants.length
 const label=admin?"Yetkileri yönet":"Araçları aç"
 return block("Ajan araçları",'<div class="inlineSummary"><div class="row">'+pill("SUCCESS",state.tools.length+" araç")+
  pill("MONITOR",count+" etkin yetki")+'</div>'+button("go",label,"tools","ghost")+'</div>',
  admin?"Her ajana ihtiyacı olan işlem ve kaynak için süreli erişim verin.":
  "Ajanınız için tanımlanmış bir işlemi seçin. Yetki ve kota çalıştırmadan önce denetlenir.")
}

function toolPanel(){
 const admin=state.user.role==="admin"
 const active=state.agents.filter(a=>a.active&&a.expiry>Date.now()/1000)
 const cards=state.tools.map(t=>'<article class="toolCard"><div class="toolCardTop"><code>'+esc(t.name)+'</code>'+pill(t.minimum)+'</div><h3>'+esc(t.title)+'</h3>'+
  '<div class="toolCardFoot"><span class="mutedText">'+(t.json_args?"JSON parametre":t.write?"İçerik onayı":"Sabit hedef")+'</span>'+
  (admin&&active.length?button("grantAdd","Yetki ver",t.name,""):"")+'</div></article>').join("")
 const note=admin&&!active.length?block("Önce bir ajan ekleyin",
  button("go","Kullanıcılar","team")+button("go","Ajanlar","agents"),
  "Bir destek hesabı davet edin. Ardından çalışanı bir ajana bağlayın."):""
 const folder=admin&&state.folder_name?'<p>Dosya alanı <code>'+esc(state.folder_name)+
  '</code> · Tam yol açık terminalde görünür. İlk deneme için <code>ornek.txt</code> kullanabilirsiniz.</p>':""
 const rows=state.grants.map(g=>{
  const agent=active.find(a=>a.id===g.agent)
  const tool=state.tools.find(t=>t.name===g.tool)
  const access=tool&&agent?pill(g.review?"APPROVAL":tool.minimum):pill("BLOCK","Kapalı")
  return [esc(agent?.name||"Pasif ajan"),'<code>'+esc(g.tool)+'</code><small class="toolRef">'+esc(g.resource)+'</small>',access,fmt(g.expiry),
   button("grantInfo","Ayrıntı",g.id)+(admin?button("grantRemove","Geri al",g.id,"danger"):
    agent&&tool?button("grantRun",g.review?"Onay iste":"Çalıştır",g.id,""):"")]
 })
 const archive='<div class="panelMetaBar">'+folder+'<div class="row">'+(state.versions_enabled?button("go","Sürüm geçmişi","versions","ghost"):"")+
  (state.quarantine_enabled?button("go","Karantinayı aç","quarantine","ghost"):"")+'</div></div>'
 return note+'<div class="toolCatalog">'+cards+'</div>'+archive+
  block("Etkin yetkiler",rows.length?table(["Ajan","Araç ve kaynak","Denetim","Bitiş","İşlem"],rows):
    empty(admin?"Bir araç seçip ilk yetkiyi verin.":"Henüz size atanmış bir araç yetkisi yok."),
    "Yalnızca AgentGate üzerinden gönderilen işlemler denetlenir. Kayıtlı olmayan araçlar engellenir.")
}

async function toolAction(action,id){
 if(action==="grantAdd"){
  const tool=state.tools.find(t=>t.name===id)
  const agents=state.agents.filter(a=>a.active&&a.expiry>Date.now()/1000)
  const target=tool.options?.length?select("resource",tool.options.map(n=>option(n,n)).join("")):
    entry("resource",tool.hint,"text",'maxlength="120" autocomplete="off"')
  const review=tool.minimum==="APPROVAL"?'<p>Her istekte ayrı kişi onayı gerekir.</p>':
    field("Her çalıştırmada onay iste",'<input class="checkInput" name="review" type="checkbox">')
  return dialog(tool.title,form("grantForm",'<input type="hidden" name="tool" value="'+esc(tool.name)+'">'+
    field("Ajan ve sahibi",select("agent",agents.map(a=>option(a.id,a.name+" · "+(state.users.find(u=>u.id===a.owner)?.name||""))).join("")))+
    field("İzin verilen kaynak",target)+
    (tool.name.startsWith("files.")?"<small>Tek bir dosya adı girin. İngilizce harf, rakam, alt çizgi ve tire kullanın. Uzantı .txt veya .md, boyut en fazla 64 KiB.</small>":"")+
    (tool.name==="files.create"?"<p>Yeni bir ad seçin. Bu yetki mevcut dosyanın üzerine yazamaz.</p>":"")+
    (tool.name==="files.update"?"<p>Yalnızca mevcut dosyanın tamamını değiştirir. Onay sorumlusu eski ve yeni metni görebilir. Ajan için okuma yetkisi ayrıdır.</p>":"")+
    (tool.name==="files.delete"?"<p>Her taşıma için ayrı onay gerekir. Dosya çalışma alanından kaldırılır ve karantinada saklanır. Yalnızca yönetici geri yükleyebilir.</p>":"")+
    (tool.name==="process.run"?"<small>python.version Python sürümünü, python.platform işletim sistemi türünü gösterir. Ek parametre kabul edilmez.</small>":"")+
    field("Süre (saat)",entry("hours","","number",'value="1" min="1" max="168"'))+review,"Yetkiyi kaydet"))
 }
 const g=state.grants.find(x=>x.id===id)
 if(!g)throw Error("Yetki bulunamadı. Listeyi yenileyin.")
 if(action==="grantInfo"){
  const external=state.agents.some(a=>a.id===g.agent&&a.active&&a.external)
  const delegation=state.user.role!=="support"?"":external?
   '<p>Harici ajana yalnız bu işlem ve kaynak için veya tüm etkin yetkileri için güvenlik duvarı erişimi verin.</p>'+
   button("grantDelegate","Geçici erişim ver",id,"")+
   button("grantDelegateAll","Tüm yetkiler (MCP Firewall)",id,"ghost"):
   '<p>Harici bağlantı için yöneticinizin ajan anahtarı oluşturması gerekir.</p>'
  return dialog("Araç yetkisi",'<strong>'+esc(g.tool)+'</strong> · '+esc(g.resource)+
   '<p>Ajan kimliği <code class="toolRef">'+esc(g.agent)+'</code></p><p>Atama kimliği <code class="toolRef">'+esc(g.id)+'</code></p><small>Bitiş · '+fmt(g.expiry)+'</small>'+delegation)
 }
 if(action==="grantDelegate"){
  const result=await api("agents/"+g.agent+"/delegate",{assignment:g.id})
  return secretView("Geçici erişim",result.token,g.tool+" · "+g.resource+" · "+result.expires_in+" saniye geçerli. Çıkış yapınca sona erer.")
 }
 if(action==="grantDelegateAll"){
  const result=await api("agents/"+g.agent+"/delegate",{all_grants:true})
  return secretView("Güvenlik duvarı MCP erişimi",result.token,"Tüm etkin araç yetkileri · "+result.expires_in+" saniye geçerli. Çıkış yapınca sona erer.")
 }
 if(action==="grantRemove"){
  if(!confirm("Bu yetki geri alınacak ve açık istekleri iptal edilecek. Devam edilsin mi?"))return
  await api("grants/"+id+"/revoke",{})
  await refresh()
  return toast("Yetki geri alındı.")
 }
 if(action==="grantRun"){
  const toolDef=state.tools.find(t=>t.name===g.tool)
  if(g.tool==="files.delete"){
   if(!confirm(g.resource+" dosyasını karantinaya taşımak için onay istensin mi?"))return
  }else if(toolDef?.json_args)return argForm(g)
  else if(toolDef?.write)return writeForm(g)
  const job=await api("requests",{agent:g.agent,assignment:g.id,tool:g.tool},{"Idempotency-Key":crypto.randomUUID()})
  return showResult(job)
 }
}

function argForm(g){
 const title=state.tools.find(t=>t.name===g.tool)?.title||g.tool
 dialog(title,'<p>Hedef <strong>'+esc(g.resource)+'</strong></p>'+
  '<p>İzin verilen parametreleri JSON nesnesi olarak girin.</p>'+
  form("argForm",'<input type="hidden" name="assignment" value="'+esc(g.id)+'">'+
   field("Parametreler (JSON)",'<textarea name="arguments" rows="6" maxlength="16384" spellcheck="false" autocomplete="off" required>{}</textarea>'),
   "İsteği gönder"))
 const formEl=$("argForm")
 const input=formEl.elements.namedItem("arguments")
 input.oninput=()=>{delete formEl.dataset.key;input.setCustomValidity("")}
 input.focus()
}

async function submitArgs(formEl,data){
 const g=state.grants.find(x=>x.id===data.assignment)
 if(!g)throw Error("Yetki bulunamadı.")
 let parsed
 try{parsed=JSON.parse(data.arguments)}catch{throw Error("Geçerli bir JSON nesnesi girin.")}
 if(!parsed||typeof parsed!=="object"||Array.isArray(parsed))throw Error("Parametreler bir JSON nesnesi olmalı.")
 formEl.dataset.key||=crypto.randomUUID()
 const job=await api("requests",{agent:g.agent,assignment:g.id,tool:g.tool,arguments:parsed},
  {"Idempotency-Key":formEl.dataset.key})
 return showResult(job)
}

function writeForm(g){
 const title=state.tools.find(t=>t.name===g.tool).title
 dialog(title,'<p>Hedef <strong>'+esc(g.resource)+'</strong></p>'+
  (g.tool==="files.update"?"<p>Metnin tamamını girin. Yeni içerik mevcut metnin yerini alır. Dosya sonradan değişirse yeni bir istek gerekir.</p>":"")+
  '<p>İçeriğin tamamı ikinci bir kişi tarafından incelenir. Onaydan sonra işlemi ayrıca çalıştırın.</p>'+
  form("writeForm",'<input type="hidden" name="assignment" value="'+esc(g.id)+'">'+
   field("Dosyaya yazılacak metin",'<textarea name="text" rows="9" maxlength="65536" spellcheck="false" autocomplete="off" required></textarea>')+
   '<small id="writeSize">0 / 65.536 bayt · UTF-8</small>',"İncelemeye gönder"))
 const formEl=$("writeForm")
 const input=formEl.elements.namedItem("text")
 input.oninput=()=>{
  const size=new TextEncoder().encode(input.value).length
  $("writeSize").textContent=size.toLocaleString("tr-TR")+" / 65.536 bayt · UTF-8"
  input.setCustomValidity(size>65536?"Metin 64 KiB sınırını aşıyor.":input.value.trim()?"":"Boş metin gönderilemez.")
  delete formEl.dataset.key
 }
 input.focus()
}

async function submitWrite(formEl,data){
 const g=state.grants.find(x=>x.id===data.assignment)
 if(!g)throw Error("Yetki bulunamadı.")
 formEl.dataset.key||=crypto.randomUUID()
 const job=await api("requests",{agent:g.agent,assignment:g.id,tool:g.tool,arguments:{text:data.text}},
  {"Idempotency-Key":formEl.dataset.key})
 return showResult(job)
}

function proposalView(p,nextTitle="Yazılacak metin",oldTitle="Mevcut metin"){
 if(p.kind==="arguments")return '<div class="proposal"><h3>Onaylanacak araç parametreleri (JSON)</h3><small>'+
  p.bytes.toLocaleString("tr-TR")+' bayt · UTF-8</small><pre class="toolResult" tabindex="0">'+esc(p.text)+'</pre></div>'
 if(p.kind==="quarantine")return '<div class="quarantineNotice"><strong>Dosya çalışma alanından kaldırılacak</strong>'+
  '<p>'+p.bytes.toLocaleString("tr-TR")+' bayt · Son değişiklik '+fmt(p.modified)+'</p>'+
  '<small>İçerik karantinada saklanır. Yalnızca yönetici geri yükleyebilir. Dosya değişirse yeni onay gerekir.</small></div>'
 const lines=text=>text.match(/[^\r\n]*(?:\r\n|\r|\n)|[^\r\n]+$/g)||[]
 const old=lines(p.before??""),next=lines(p.text)
 let head=0,tail=0
 const size=Math.min(old.length,next.length)
 while(head<size&&old[head]===next[head])head++
 while(tail<size-head&&old[old.length-tail-1]===next[next.length-tail-1])tail++
 const pane=(title,bytes,parts)=>{
  const end=parts.length-tail
  const body=esc(parts.slice(0,head).join(""))+
   (end>head?"<mark>"+esc(parts.slice(head,end).join(""))+"</mark>":"")+esc(parts.slice(end).join(""))
  const endings=new Set(parts.map(line=>line.match(/(\r\n|\n|\r)$/)?.[0]).filter(Boolean))
  const format=endings.size>1?"Karma":endings.has("\r\n")?"CRLF":endings.has("\n")?"LF":endings.has("\r")?"CR":"Tek satır"
  return '<div class="proposal"><h3>'+title+'</h3><small>'+bytes.toLocaleString("tr-TR")+
   ' bayt · UTF-8 · '+format+'</small><pre class="toolResult" tabindex="0">'+body+'</pre></div>'
 }
 const proposed=pane(nextTitle,p.bytes,next)
 if(p.before===undefined)return proposed
 return '<div class="proposalCompare">'+pane(oldTitle,p.previous_bytes,old)+proposed+'</div>'+
  (head===old.length&&head===next.length?"<small>Metin aynı. UTF-8 başlangıç işareti farklı.</small>":
   '<small>İlk fark '+(head+1)+'. satırda. Vurgulanan bölüm ilk farktan son farka kadar uzanır.</small>')
}

async function saveGrant(data){
 await api("grants",{...data,hours:Number(data.hours),review:data.review==="on"})
 $("detail").close()
 await refresh()
 toast("Araç yetkisi kaydedildi.")
}

const quarantineLabels={
 AVAILABLE:["SUCCESS","Doğrulandı","Dosya özgün adıyla çalışma alanına geri taşınacak."],
 FILE_EXISTS:["APPROVAL","Ad kullanımda","Çalışma alanında bu ad kullanılıyor. Oradaki dosyayı başka bir adla saklayın ve listeyi yenileyin."],
 QUARANTINE_MODIFIED:["BLOCK","İçerik değişti","Dosya kayıtla eşleşmiyor. Geri yükleme engellendi."],
 QUARANTINE_MISSING:["BLOCK","Kopya eksik","Karantina klasörünü ve dosya yedeğini kontrol edin."],
 QUARANTINE_UNSAFE:["BLOCK","Doğrulanamadı","Karantina kopyası doğrulanamadığı için geri yükleme engellendi."],
 RESTORE_CHECK:["BLOCK","Kontrol gerekli","Hedefi ve karantina klasörünü kontrol edin. İşlemi tekrarlamayın."]
}

function quarantinePanel(){
 const q=state.quarantine
 const list=q.items.map(item=>{
  const [kind,label]=quarantineLabels[item.status]||quarantineLabels.QUARANTINE_UNSAFE
  return '<article class="heldFile"><div><strong>'+esc(item.name)+'</strong><small>'+
   item.size.toLocaleString("tr-TR")+' bayt · '+fmt(item.created)+' · '+esc(item.id.slice(0,8))+
   (item.interrupted?" · Kesinti kaydı":"")+'</small></div>'+pill(kind,label)+
   button("quarantineInfo",item.status==="AVAILABLE"?"Geri yükle":"Ayrıntı",item.id,"ghost")+'</article>'
 }).join("")
 const pages=q.total>q.page_size?'<div class="row">'+
  (q.offset?button("quarantinePage","Önceki",q.offset-q.page_size):"")+
  '<small>'+(q.offset+1)+'–'+(q.offset+q.items.length)+' / '+q.total+'</small>'+
  (q.offset+q.items.length<q.total?button("quarantinePage","Sonraki",q.offset+q.page_size):"")+'</div>':""
 return block("Kaldırılan dosyalar · "+q.total,(list||empty("Karantinada dosya yok."))+pages,
  "Her kopya ayrı saklanır. Geri yükleme öncesinde dosya içeriği doğrulanır. Aynı adlı dosyanın üzerine yazılmaz.")+
  '<p class="archiveNote">Yalnızca yöneticiler geri yükleyebilir. İşlem tamamlandığında o dosya adına bağlı eski araç yetkileri kapatılır.</p>'
}

async function quarantineAction(action,id){
 if(action==="quarantinePage"){offset=Number(id);return refresh()}
 const item=state.quarantine.items.find(x=>x.id===id)
 if(!item)throw Error("Kayıt bulunamadı. Listeyi yenileyin.")
 const available=item.status==="AVAILABLE"
 if(action==="quarantineInfo"){
  const [,label,note]=quarantineLabels[item.status]||quarantineLabels.QUARANTINE_UNSAFE
  return dialog(available?"Dosyayı geri yükle":label,
   '<p class="toolRef"><strong>'+esc(item.name)+'</strong></p><p>'+item.size.toLocaleString("tr-TR")+
   ' bayt · '+fmt(item.created)+'</p><small class="toolRef">Kayıt · '+esc(item.id)+'</small><p>'+esc(note)+'</p>'+
   (available?'<div class="quarantineNotice">Bu dosya adına verilen ajan yetkileri kapatılacak ve açık istekler iptal edilecek. Gerekirse yeniden yetki verebilirsiniz.</div>'+
    button("quarantineRestore","Geri yüklemeyi onayla",id,""):""))
 }
 if(action==="quarantineRestore"&&available){
  const result=await api("quarantine/"+id+"/restore",{})
  $("detail").close()
  await refresh()
  toast(result.name+" geri yüklendi. Kapatılan yetki sayısı "+result.revoked+".")
 }
}
