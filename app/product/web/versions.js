"use strict"

let versionFilter=""
const versionKinds={ROLLBACK:"Geri alındı",BASE:"İlk düzenleme öncesi",CREATE:"Oluşturuldu",UPDATE:"Düzenlendi"}
const versionStates={
 READ_ONLY:["APPROVAL","Salt okunur","Dosyaya yazma izni yok."],
 BUSY:["APPROVAL","İşlem sürüyor","Geri yükleme tamamlandığında listeyi yenileyin."],
 CURRENT:["SUCCESS","Güncel","Dosyanın çalışma alanındaki son sürümü."],
 AVAILABLE:["MONITOR","Önceki sürüm","Vurgulanan bölümleri karşılaştırın."],
 IDENTICAL:["SUCCESS","Aynı içerik","Bu sürüm güncel dosyayla birebir aynı."],
 OTHER_LINEAGE:["APPROVAL","Eski dosya","Bu ad artık başka bir dosya geçmişine bağlı."],
 CHANGED:["APPROVAL","Dışarıda değişti","Çalışma alanındaki dosya kayıtla eşleşmiyor."],
 MISSING:["APPROVAL","Dosya yok","Dosya okunamadı. Taşındıysa karantinayı kontrol edin."],
 DAMAGED_HEAD:["BLOCK","Güncel kopya eksik","Güncel sürümün arşiv kopyası doğrulanamadı."],
 DAMAGED:["BLOCK","Arşiv hatası","Kopya eksik veya değişmiş. Arşiv yedeğini kontrol edin."]
}

function versionName(item){
 if(!item.archive_tool)return item.name
 const label={"files.create":"Oluşturma alanı","files.update":"Düzenleme alanı"}[item.archive_tool]||item.archive_tool
 return label+" · "+item.name
}

function versionPanel(){
 const page=state.versions
 const search=form("versionFilter",'<label>Dosya adı<input name="name" autocomplete="off" maxlength="80" placeholder="notlar.txt" value="'+
  esc(versionFilter)+'"></label>'+(versionFilter?button("versionClear","Tümünü göster","","link"):""),"Filtrele")
 const list=page.items.map(item=>{
  const [kind,label]=versionStates[item.status]
  const agent=item.agent&&state.agents?.find(a=>a.id===item.agent)
  const who=item.actor?" · "+person(item.actor)+(agent?" / "+esc(agent.name):""):""
  return '<article class="heldFile"><div><strong>'+esc(versionName(item))+'</strong> · v'+item.number+
   '<small>'+versionKinds[item.kind]+who+'</small><small>'+fmt(item.created)+' · '+
   item.size.toLocaleString("tr-TR")+' bayt</small></div>'+pill(kind,label)+
   button("versionOpen",item.status==="AVAILABLE"?"Karşılaştır":"İncele",item.id)+'</article>'
 }).join("")
 const pager=page.total>page.page_size?'<div class="row">'+
  (page.offset?button("versionPage","Önceki",page.offset-page.page_size):"")+
  '<small>'+(page.offset+1)+'–'+(page.offset+page.items.length)+' / '+page.total+'</small>'+
  (page.offset+page.items.length<page.total?button("versionPage","Sonraki",page.offset+page.page_size):"")+'</div>':""
 return block("Dosya sürümleri · "+page.total,search+
  (list||empty(versionFilter?"Bu ada ait sürüm bulunamadı.":"İlk onaylı dosya işlemi tamamlandığında sürümler burada görünecek."))+pager,
  "En yeni kayıtlar üstte görünür. Bir dosya ilk kez düzenlendiğinde eski içeriği de saklanır.")+
  '<p class="archiveNote">Yalnızca yöneticiler sürüm içeriklerini görebilir. Aynı adla yeniden oluşturulan dosyaların sürümleri ayrı tutulur.</p>'
}

async function versionAction(action,id){
 if(action==="versionPage"){offset=Number(id);return refresh()}
 if(action==="versionClear"){versionFilter="";offset=0;return refresh()}
 if(action==="versionOpen"){
  const v=await api("versions/"+id)
  const [kind,label,note]=versionStates[v.status]
  const title=versionName(v)+" · v"+v.number
  const controls=v.current_id?'<div class="quarantineNotice">v'+v.number+' içeriği v'+(v.current_number+1)+
   ' olarak kaydedilecek. Güncel sürüm korunacak. Bu dosyanın eski ajan yetkileri kapatılacak ve açık istekleri iptal edilecek.</div>'+
   button("versionUndo","v"+v.number+" sürümüne dön",v.id+"/"+v.current_id,""):""
  const preview=proposalView(v.preview,"Arşiv · v"+v.number,"Güncel · v"+v.current_number)
  return dialog(title,'<div class="row">'+pill(kind,label)+'<small>'+fmt(v.created)+' · '+versionKinds[v.kind]+
   '</small></div><p>'+esc(note)+'</p>'+preview+controls)
 }
 if(action==="versionUndo"){
  const [target,current]=id.split("/")
  const restored=await api("versions/"+target+"/rollback",{current_id:current})
  $("detail").close()
  offset=0
  await refresh()
  toast(versionName(restored)+" için v"+restored.number+" oluşturuldu. Kapatılan yetki sayısı "+restored.revoked+".")
 }
}
