"use strict"

let fwResult=null

function firewallPanel(){
 const isAdmin=state.user.role==="admin"
 const rules=state.fwRules?.rules||[]
 const guardrails=state.fwRules?.guardrails||[]
 const taints=state.fwTaints?.items||[]

 const agentOptions='<select name="agent_id">'+option("","Tüm ajanlar")+
   (state.agents||[]).map(a=>option(a.id,a.name)).join("")+'</select>'
 const guardBadges=guardrails.map(g=>'<code>'+esc(g)+'</code>').join(" ")
 const createForm=isAdmin?block("Yeni güvenlik duvarı kuralı",form("fwRuleForm",
  '<div class="columns">'+
   field("Kural adı",entry("name","Kritik dosya engeli","text",'minlength="2" maxlength="80"'))+
   field("Öncelik (düşük = önce)",entry("priority","","number",'value="100" min="1" max="10000"'))+
   field("Araç deseni (glob)",entry("tool_pattern","files.*","text",'value="*" maxlength="80"'))+
   field("Kaynak deseni (glob)",entry("resource_pattern","*","text",'value="*" maxlength="120"'))+
   field("Karar (yalnız yükseltir)",select("action",option("BLOCK","Engelle")+option("APPROVAL","Onay iste")+option("MONITOR","İzle")+option("ALLOW","İzin ver")))+
   field("DLP kipi",select("dlp_mode",option("REDACT","Maskele")+option("BLOCK","Engelle")+option("MONITOR","İzle")+option("OFF","Kapalı")))+
   field("Ajan kapsamı",agentOptions)+
   field("Yalnız kirli (tainted) oturumlarda uygula",'<input class="checkInput" name="tainted_only" type="checkbox">')+
  '</div>',
  "Kuralı kaydet"),
  "Kurallar aracın zorunlu en düşük denetim düzeyini hiçbir zaman düşüremez."):""

 const ruleRows=rules.map(r=>[
  r.priority,
  '<strong>'+esc(r.name)+'</strong>'+(r.agent_id?'<small>'+esc(state.agents?.find(a=>a.id===r.agent_id)?.name||r.agent_id)+'</small>':"")+(r.tainted_only?' <small class="pill MONITOR">Kirli oturum</small>':""),
  '<code>'+esc(r.tool_pattern)+'</code> / <code>'+esc(r.resource_pattern)+'</code>',
  pill(r.action),
  '<code>'+esc(r.dlp_mode)+'</code>',
  r.enabled?pill("SUCCESS","Etkin"):pill("BLOCKED","Kapalı"),
  isAdmin?button("fwToggle",r.enabled?"Kapat":"Aç",r.id+"/"+(!r.enabled))+button("fwDelete","Sil",r.id,"danger"):"—"
 ])

 const simResult=fwResult?
  '<div class="risk"><strong>Simülasyon · '+pill(fwResult.decision)+'</strong>'+
   '<p>Karar kodu <code>'+esc(fwResult.code)+'</code></p>'+
   '<p>Araç tabanı: <code>'+esc(fwResult.tool_minimum)+'</code> · DLP kipi: <code>'+esc(fwResult.rule.dlp_mode)+'</code>'+
   (fwResult.rule.guardrail?' · Koruma deseni: <code>'+esc(fwResult.rule.guardrail)+'</code>':"")+
   (fwResult.rule.rule_name?' · Eşleşen kural: <strong>'+esc(fwResult.rule.rule_name)+'</strong>':"")+'</p>'+
   (Object.keys(fwResult.dlp_findings||{}).length?'<p>DLP bulguları: '+Object.entries(fwResult.dlp_findings).map(([k,v])=>'<code>'+esc(k)+' ('+v+')</code>').join(" ")+'</p>':"")+
   (fwResult.injection_signals?.length?'<p>Yönlendirme sinyalleri: '+fwResult.injection_signals.map(s=>'<span class="pill BLOCK">'+esc(s)+'</span>').join(" ")+'</p>':"")+
   (fwResult.semantic_injection?.enabled?'<p>Anlamsal yönlendirme skoru: '+pill(fwResult.semantic_injection.flagged?"BLOCK":"ALLOW",fwResult.semantic_injection.score.toFixed(2))+(fwResult.semantic_injection.concepts?.length?' '+fwResult.semantic_injection.concepts.map(c=>'<code>'+esc(c)+'</code>').join(" "):"")+(fwResult.semantic_injection.truncated?' <small>(İlk '+fwResult.semantic_injection.scanned_chars+' / '+fwResult.semantic_injection.total_chars+' karakter tarandı)</small>':"")+'</p>':"")+
   (fwResult.url_violations?.length?'<p>URL/SSRF ihlalleri: '+fwResult.url_violations.map(s=>'<span class="pill BLOCK">'+esc(s)+'</span>').join(" ")+'</p>':"")+
  '</div>':""

 const simulator=block("Kural ve DLP simülatörü (Dry-Run)",
  form("fwEvalForm",
   '<div class="tri">'+
    field("Araç",entry("tool","files.read","text",'maxlength="80"'))+
    field("Kaynak",'<input name="resource" maxlength="120" placeholder=".env veya notlar.txt">')+
    field("Oturum",select("severity",option("CLEAN","Normal")+option("UNTRUSTED","Güvenilmeyen veri")+option("INJECTION_SUSPECT","Şüpheli yönlendirme")))+
    field("Ajan kapsamı",agentOptions)+
    field("Yetki ayrıca onay gerektiriyor",'<input class="checkInput" name="review" type="checkbox">')+
   '</div>'+
   field("Örnek içerik (isteğe bağlı · kaydedilmez)",'<textarea name="sample_text" rows="3" maxlength="65536" placeholder="DLP veya prompt injection denemesi için örnek metin..."></textarea>'),
   "Simüle et")+simResult,
  "Araç çalıştırılmaz. Gerçek erişim yetkisi, dosya durumu, parametre doğrulaması, kota ve davranış geçmişi simülasyona dahil değildir.")

 const taintRows=taints.map(t=>[
  '<code>'+esc(t.session.slice(0,10))+'</code>',
  person(t.user),
  pill(t.severity==="INJECTION_SUSPECT"?"BLOCK":"MONITOR",t.severity==="INJECTION_SUSPECT"?"Şüpheli yönlendirme":"Güvenilmeyen veri"),
  '<code>'+esc(t.source_tool)+'</code> '+esc(t.source_resource),
  (t.signals||[]).length?t.signals.map(s=>'<code>'+esc(s)+'</code>').join(" "):"—",
  t.reads,
  isAdmin?button("fwClearTaint","Temizle",t.session,"danger"):"—"
 ])

 return block("Yerleşik korumalar",
  '<div class="row">'+pill("SUCCESS","DLP Sır / PII")+pill("SUCCESS","Prompt Injection")+pill("SUCCESS","Session Taint")+pill("SUCCESS","SSRF / URL")+'</div>'+
  '<p class="guardList">Her zaman engellenen desenler: '+guardBadges+'</p>',
  "Bu temel korumalar özel kurallarla kapatılamaz.")+
  createForm+
  block("Özel güvenlik duvarı kuralları · "+rules.length,
   (rules.length?table(["Öncelik","Kural","Desen","Karar","DLP","Durum","İşlem"],ruleRows):empty("Henüz özel güvenlik duvarı kuralı eklenmedi.")),
   "Kurallar öncelik sırasına göre değerlendirilir.",
   '<a href="'+apiBase+'/v1/firewall/export" download class="btnLink">JSON indir</a>'+(isAdmin?button("fwHistory","Kural geçmişi")+button("fwImportOpen","İçe aktar","","ghost"):""))+
  simulator+
  block("Kirli oturumlar (Session Taint) · "+taints.length,
   taints.length?table(["Oturum","Kullanıcı","Seviye","Son kaynak","Sinyaller","Okuma","İşlem"],taintRows):empty("Şu an güvenilmeyen veriyle işaretlenmiş oturum yok."),
   "Güvenilmeyen veri okuyan oturumlarda yazma/komut işlemleri onaya, şüpheli yönlendirme tespit edilen oturumlarda ise engele yükseltilir.")
}

const revisionLabels={BASE:"Başlangıç",CREATE:"Yeni kural",TOGGLE:"Durum değişikliği",DELETE:"Silme",IMPORT:"İçe aktarma",RESTORE:"Geri alma"}

function ruleSummary(rule){
 if(!rule)return '<small>Yok</small>'
 return '<strong>'+esc(rule.action)+'</strong> · '+(rule.enabled?"Etkin":"Kapalı")+
  ' · Öncelik '+rule.priority+'<br><code>'+esc(rule.tool_pattern)+' / '+esc(rule.resource_pattern)+
  '</code><br>DLP · '+esc(rule.dlp_mode)+'<br>'+(rule.tainted_only?"İşaretli oturumlar":"Her oturum")+
  '<br>'+(rule.agent_id?'Ajan · '+esc(rule.agent_id):"Tüm ajanlar")
}

async function firewallAction(action,id){
 if(action==="fwHistory"){
  const history=await api("firewall/history"+(id?"?before="+encodeURIComponent(id):""))
  const rows=history.items.map(r=>["v"+r.version,revisionLabels[r.operation]+(r.source?" · v"+r.source:""),
   r.actor==="system"?"Sistem":person(r.actor),fmt(r.created),r.total,button("fwCompare","Karşılaştır",r.version)])
  dialog("Kural geçmişi",'<div class="ruleHistory">'+table(["Sürüm","İşlem","Yapan","Zaman","Kural",""],rows)+
   '<div class="row">'+(id?button("fwHistory","En yeni"):"")+(history.next?button("fwHistory","Daha eski",history.next):"")+'</div></div>')
  $("detail").scrollTop=0
  return
 }
 if(action==="fwCompare"){
  const v=await api("firewall/history/"+id)
  const changes=v.changes.map(c=>'<article><strong>'+esc(c.name)+'</strong> · '+
   (c.before?(c.after?"Değişecek":"Kaldırılacak"):"Eklenecek")+
   '<div class="ruleDiff"><div><small>Şimdi · v'+v.current+'</small>'+ruleSummary(c.before)+'</div>'+
   '<div><small>Seçilen · v'+v.target+'</small>'+ruleSummary(c.after)+'</div></div></article>').join("")
  dialog("Kural karşılaştırması",'<div class="ruleHistory">'+button("fwHistory","Geçmişe dön")+
   (changes?'<p>'+v.changes.length+' kural değişecek. Sonuçta '+v.total+' özel kural olacak.</p>'+changes+
    '<div class="quarantineNotice">'+(v.total===0?"Tüm özel kurallar kaldırılacak. ":"")+
    'Etkilenen açık istekler iptal edilecek. Mevcut sürüm geçmişte kalacak.</div>'+
    button("fwRestore","v"+v.target+" sürümüne dön",v.target+"/"+v.current,"danger"):
    '<p>Güncel sürümle kural farkı yok.</p>')+'</div>')
  $("detail").scrollTop=0
  return
 }
 if(action==="fwRestore"){
  const [target,current]=id.split("/")
  if(!confirm("v"+target+" kuralları yeni bir sürüm olarak uygulansın mı?"))return
  const result=await api("firewall/history/"+target+"/restore",{current:Number(current)})
  fwResult=null
  $("detail").close()
  await refresh()
  return toast("v"+result.version+" kaydedildi. İptal edilen istek sayısı "+result.cancelled+".")
 }
 if(action==="fwImportOpen"){
  return dialog("Güvenlik duvarı kurallarını içe aktar",
   form("fwImportForm",
    field("Kip",select("mode",option("merge","Birleştir (aynı isimli kuralları güncelle)")+option("replace","Tümünü değiştir")))+
    field("Kural paketi (JSON)",'<textarea name="bundle" rows="10" maxlength="2000000" spellcheck="false" autocomplete="off" placeholder=\'{"schema":"agentgate.firewall.v1","rules":[...]}\' required></textarea>'),
    "Kuralları içe aktar"))
 }
 if(action==="fwToggle"){
  const [ruleId,next]=id.split("/")
  await api("firewall/rules/"+ruleId+"/toggle",{enabled:next==="true"})
  fwResult=null
  await refresh()
  return toast("Kural güncellendi.")
 }
 if(action==="fwDelete"){
  if(!confirm("Bu güvenlik duvarı kuralı silinsin mi?"))return
  await api("firewall/rules/"+id+"/delete",{})
  fwResult=null
  await refresh()
  return toast("Kural silindi.")
 }
 if(action==="fwClearTaint"){
  if(!confirm("Bu oturumun kirli veri işareti temizlensin mi?"))return
  await api("firewall/taints/"+id+"/clear",{})
  fwResult=null
  await refresh()
  return toast("Oturum işareti temizlendi.")
 }
}

async function firewallSubmit(formId,data){
 if(formId==="fwRuleForm"){
  await api("firewall/rules",{
   name:data.name,
   agent_id:data.agent_id||null,
   priority:Number(data.priority),
   enabled:true,
   tool_pattern:data.tool_pattern,
   resource_pattern:data.resource_pattern,
   tainted_only:data.tainted_only==="on",
   action:data.action,
   dlp_mode:data.dlp_mode
  })
  fwResult=null
  await refresh()
  return toast("Güvenlik duvarı kuralı kaydedildi.")
 }
 if(formId==="fwImportForm"){
  let parsed
  try{parsed=JSON.parse(data.bundle)}catch{throw Error("Geçerli bir JSON kural paketi girin.")}
  if(parsed?.schema!=="agentgate.firewall.v1"||!Array.isArray(parsed.rules)||!parsed.rules.length)
   throw Error("İşlem durduruldu. Geçerli şema ve en az bir kural gerekiyor.")
  if(data.mode==="replace"&&!confirm("Mevcut "+state.fwRules.rules.length+" kuralın yerine paketteki "+parsed.rules.length+" kural konulacak. Devam edilsin mi?"))return
  const result=await api("firewall/import",{...parsed,mode:data.mode})
  $("detail").close()
  fwResult=null
  await refresh()
  return toast(result.imported+" güvenlik duvarı kuralı içe aktarıldı.")
 }
 if(formId==="fwEvalForm"){
  fwResult=await api("firewall/evaluate",{
   tool:data.tool,
   resource:data.resource||"",
   severity:data.severity,
   review:data.review==="on",
   agent_id:data.agent_id||null,
   sample_text:data.sample_text||""
  })
  render()
  const controls=$("fwEvalForm").elements
  for(const name of ["tool","resource","severity","agent_id"])controls.namedItem(name).value=data[name]
  controls.namedItem("review").checked=data.review==="on"
  $("fwEvalForm").nextElementSibling?.scrollIntoView({block:"nearest"})
 }
}
