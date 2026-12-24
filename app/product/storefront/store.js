"use strict"
const $=id=>document.getElementById(id)
const clean=v=>String(v).replace(/[&<>"']/g,x=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"})[x])
const money=n=>new Intl.NumberFormat("tr-TR",{style:"currency",currency:"TRY",minimumFractionDigits:0}).format(n/100)
const time=t=>new Date(t*1000).toLocaleString("tr-TR",{dateStyle:"short",timeStyle:"short"})
const colors={gold:["#f5e4ad","#ecad36","#754621"],blue:["#cce0ea","#3b7495","#142e4b"],rose:["#f6d3c4","#db6246","#7c291e"],green:["#c9d8bd","#45856c","#143f33"],sand:["#f5dfc3","#b48357","#573c2c"],lilac:["#ddd8e9","#8068a8","#372b59"]}
function bag(name,roast,grams,color){
 const [,hue,deep]=colors[color]
 return `<ellipse cx="164" cy="286" rx="112" ry="10" fill="#23160f" opacity=".14"/>
 <path d="M55 17H244L249 53L242 74L255 274L230 287H54L45 273L60 70L51 45Z" fill="${deep}"/>
 <path d="M55 17H230L234 50L227 71L230 287H54L49 269L62 70L52 47Z" fill="${hue}"/>
 <path d="M54 28H231M57 42H232M61 68H226M56 274H229" stroke="${deep}" stroke-width="2" opacity=".4"/>
 <path d="M56 29H231M61 70H220L60 80M226 74L216 246L229 254M51 267L71 234L56 279" opacity=".18" fill="#fff" stroke="#fff"/>
 <rect x="76" y="85" width="137" height="157" fill="#fff6df"/>
 <g fill="${deep}" text-anchor="middle" font-family="Georgia, serif">
 <text x="144" y="127" font-size="40" font-weight="bold" letter-spacing="-2">kıyı</text>
 <circle cx="145" cy="153" r="16" fill="${hue}"/>
 <path d="M76 157Q98 138 127 158T181 157T213 158V183H76Z"/>
 <path d="M76 165Q98 146 127 166T181 165T213 166M76 173Q98 154 127 174T181 173T213 174" fill="none" stroke="#fff6df" stroke-width="1.8"/>
 <text x="144" y="208" font-weight="bold" font-size="${name.length>13?12:17}">${clean(name.slice(0,16))}</text>
 <text x="144" y="229" font-size="10" font-family="sans-serif">${clean(roast)} · ${grams} g</text></g>`
}
$("art").innerHTML=`<svg viewBox="0 0 600 505" preserveAspectRatio="xMidYMax slice" xmlns="http://www.w3.org/2000/svg">
<circle cx="413" cy="135" r="85" fill="#ffdd91"/>
<path d="M0 161Q68 140 151 194T372 222T600 150V505H0Z" fill="#729c8a"/>
<path d="M0 195Q77 176 164 220T600 200V505H0Z" fill="#1f6564"/>
<g stroke="#c9e1d1" stroke-width="3" fill="none"><path d="M0 237Q145 215 304 251T600 226M0 271Q88 240 247 276T600 247M0 300Q103 270 290 308T600 298"/></g>
<path fill="#e8b889" d="M0 363Q147 287 333 348T600 327V505H0Z"/>
<path d="M0 412Q95 330 250 396T600 367V505H0Z" fill="#f7dbb2"/>
<g transform="translate(278 112) rotate(9 135 272) scale(.99)">${bag("Yelken","Orta",250,"blue")}</g>
<g transform="translate(70 99) rotate(-7 145 250) scale(1.18)">${bag("Gün Işığı","Açık",250,"gold")}</g>
<g transform="translate(419 423) rotate(22)" fill="#563829" stroke="#bd8661" stroke-width="2"><ellipse rx="14" ry="21"/><path d="M0-20Q-8 0 0 20"/><ellipse cx="49" cy="-4" rx="15" ry="21"/><path d="M48-25Q41-3 49 17"/></g>
<path d="M68 76q13-7 23 5q9-14 22-11M161 51q8-4 15 3q7-8 15-6" stroke="#27554a" stroke-width="3" fill="none"/></svg>`
let catalog=[],filter="Tümü",working=false,active=""
let sandbox=false,initialized=false
const storage={
 get(k,d){try{return JSON.parse(sessionStorage.getItem((sandbox?"kiyi-test-":"kiyi-")+k))??d}catch{return d}},
 put(k,v){try{sessionStorage.setItem((sandbox?"kiyi-test-":"kiyi-")+k,JSON.stringify(v));return true}catch{return false}}
}
let cart={},pending=null
async function api(path,data){
 const res=await fetch("/v1/shop/"+path,data?{method:"POST",headers:{"Content-Type":"application/json","X-AgentGate":"1"},body:JSON.stringify(data)}:{})
 let body=await res.json()
 if(!res.ok){let err=new Error(body.detail||"İstek tamamlanamadı.");err.status=res.status;throw err}
 return body
}
function render(){
 storage.put("cart",cart)
 $("qty").textContent=Object.values(cart).reduce((sum,n)=>sum+n,0)
 $("filters").innerHTML=["Tümü","Açık","Orta","Koyu"].map(f=>`<button aria-pressed="${filter===f}" data-filter="${f}">${f}</button>`).join("")
 $("products").innerHTML=catalog.filter(p=>filter==="Tümü"||p.roast===filter).map(p=>`
 <article><div class="visual"><svg viewBox="0 0 410 327" aria-hidden="true"><rect width="410" height="327" fill="${colors[p.color][0]}"/>
 <g transform="translate(60 13)">${bag(p.title,p.roast,p.grams,p.color)}</g></svg><span class="tag">${p.roast} kavrum</span></div>
 <h3>${clean(p.title)}</h3><p>${clean(p.notes)}</p><small>${p.grams} g · ${p.stock>0?p.stock+" paket stokta":"Tükendi"}</small>
 <div class="inline"><strong>${money(p.price)}</strong><button data-add="${p.id}" ${!p.stock||!$("closed").hidden?"disabled":""}>Sepete ekle ＋</button></div></article>`).join("")||"<p>Bu seçimde kahve yok.</p>"
}
async function load(){
 const [items,info]=await Promise.all([api("catalog"),api("availability")])
 if(initialized&&sandbox!==!!info.sandbox)return location.reload()
 if(!initialized){
  sandbox=!!info.sandbox
  cart=storage.get("cart",{});pending=storage.get("pending",null);initialized=true
  if(sandbox){
   document.title="TEST · Kıyı Kahve"
   document.querySelector(".intro p").textContent="iyzico test mağazası · Gerçek kart kullanma. Burada tahsilat ve teslimat yapılmaz."
   document.querySelector(".kicker").textContent="KIYI KAHVE  /  TEST ORTAMI"
   document.querySelector("footer span").textContent="Kıyı Kahve · iyzico test ortamı"
  }
 }
 catalog=items;$("closed").hidden=info.accepting
 if(!pending)for(const id in cart)if(!catalog.some(p=>p.id===+id))delete cart[id]
 render()
}
function sheet(title,html){
 $("notice").textContent=""
 $("title").textContent=title
 $("inside").innerHTML=html
 if(!$("sheet").open)$("sheet").showModal()
}
function lines(){
 return catalog.filter(p=>cart[p.id]).map(p=>({product:p.id,price:p.price,version:p.version,quantity:cart[p.id]}))
}
function showCart(){
 render()
 const rows=lines()
 if(pending)return sheet("Siparişi doğrula",`<p>Son gönderimin sonucunu kontrol etmek için aynı takip koduyla tekrar deneyin. Yeni sipariş oluşturulmaz.</p><textarea readonly aria-label="Takip kodu">${clean(pending.token)}</textarea><button class="ink" id="buy">Sonucu kontrol et</button>`)
 if(!rows.length)return sheet("Sepetim",'<p>Sepetin boş.</p><button class="ink" id="continue">Kahvelere dön</button>')
 const over=rows.some(l=>l.quantity>catalog.find(x=>x.id===l.product).stock)||rows.reduce((a,l)=>a+l.quantity,0)>24
 sheet("Sepetim",rows.map(l=>{
 const p=catalog.find(x=>x.id===l.product)
 return `<div class="inline"><div>${clean(p.title)} <small>${p.grams} g · ${money(l.price*l.quantity)}</small></div>
 <div><button data-minus="${p.id}" aria-label="Azalt">−</button>${l.quantity}<button data-add="${p.id}" aria-label="Artır" ${l.quantity>=Math.min(p.stock,12)?"disabled":""}>＋</button></div></div>`}).join("")+
 `<div class="inline"><strong>Toplam</strong><strong>${money(rows.reduce((s,l)=>s+l.price*l.quantity,0))}</strong></div>
 <p>${sandbox?"iyzico test ödemesi · Sadece test kartı kullan. Stok 30 dakika ayrılır.":"Dükkândan teslim · Ödeme teslimde yapılır. Bu yerel mağazada kart bilgisi istenmez."}</p>
 ${over?'<p class="warn">Stok veya 24 paket sınırı aşıldı. Miktarı azalt.</p>':""}
 <button class="ink" id="buy" ${over||!$("closed").hidden?"disabled":""}>${$("closed").hidden?(sandbox?"Test siparişi oluştur":"Siparişi onayla"):"Sipariş alımı kapalı"}</button> <button id="continue">Alışverişe dön</button>`)
}
function paymentNotice(p){
 if(!p)return ""
 if(p.state==="paid")return '<p class="confirm">iyzico test ödemesi doğrulandı. Gerçek tahsilat yapılmadı.</p>'
 if(p.state==="expired")return '<p class="warn">Test süresi doldu. Stok serbest bırakıldı.</p>'
 if(p.state==="failed")return '<p class="warn">Test ödemesi tamamlanamadı. Stok geri verildi. Test ayarlarını kontrol edip yeniden sipariş oluşturabilirsin.</p>'
 return `<p>Gerçek kart kullanma. Testten sonra bu sekmeye dönüp durumu yenile. Stok ${time(p.expires)} tarihine kadar ayrıldı.</p>`+
 (p.url?`<a class="ink" rel="noopener noreferrer" target="_blank" href="${clean(p.url)}">iyzico test ekranını aç ↗</a>`:'<p>Ödeme bağlantısı için durumu yenile.</p>')
}
function display(order,token){
 active=token
 storage.put("receipt",token)
 sheet("Sipariş #"+order.id,`<div class="confirm"><strong>${order.label}</strong><br>${time(order.created)}</div>`+
 paymentNotice(order.payment)+order.lines.map(l=>`<div class="inline"><span>${l.quantity} × ${clean(l.title)} · ${l.grams} g</span>${money(l.price*l.quantity)}</div>`).join("")+
 `<div class="inline"><strong>Toplam</strong>${money(order.total)}</div>
 <ol>${order.history.map(x=>`<li>${time(x.time)} · ${x.label}</li>`).join("")}</ol>
 ${["completed","cancelled","awaiting"].includes(order.status)?"":`<div class="confirm">Teslimde görevliye göster<br><strong>${token.slice(-10).toUpperCase()}</strong></div>`}
 <label>Özel takip kodun<textarea aria-label="Takip kodu" readonly rows="3">${token}</textarea></label>
 <small>Bu kodu sakla. Sadece bu sekmede hatırlanır.${sandbox?"":" Kodla sorgulama ve hazırlık öncesi iptal yapılabilir."}</small>
 <button class="ink" id="check">Durumu yenile</button>${!sandbox&&order.status==="new"?'<button id="cancel">İptal et</button>':""}
 <button id="other">Başka sipariş</button><button id="forget">Kodu unut</button>`)
}
function trackForm(){
 sheet("Sipariş takibi",'<form id="track"><label>Özel takip kodu<textarea name="token" minlength="64" maxlength="64" required rows="3"></textarea></label><button class="ink">Siparişi bul</button></form>')
}
async function track(token){display(await api(sandbox?"iyzico/check":"track",{token}),token)}
async function buy(){
 if(!pending){
  const token=Array.from(crypto.getRandomValues(new Uint8Array(32)),x=>x.toString(16).padStart(2,"0")).join("")
  pending={token,lines:lines(),method:sandbox?"iyzico_test":"cash"}
  if(!storage.put("pending",pending)){pending=null;throw Error("Siparişi güvenle takip etmek için sekme depolamasını açın.")}
 }
 let result
 try{result=await api("order",pending)}
 catch(e){
  if(e.status===409||e.status===422){pending=null;storage.put("pending",null);await load()}
  showCart();throw e
 }
 const token=pending.token
 pending=null;cart={}
 storage.put("pending",null);render();display(result,token)
 await load()
}
async function run(fn){
 if(working)return
 working=true
 try{await fn()}catch(e){
 if(!$("sheet").open)sheet("İşlem tamamlanamadı",'<button id="reload">Yeniden yükle</button>')
 $("notice").textContent=e instanceof TypeError?"Bağlantı kesildi. Tekrar dene.":e.message
 }finally{working=false}
}
document.addEventListener("click",e=>{
 const b=e.target.closest("button")
 if(!b||b.type==="submit"&&b.form)return
 run(async()=>{
 const d=b.dataset
 if(d.filter){filter=d.filter;return render()}
 if(d.add||d.minus){
  if(pending)return showCart()
  const p=catalog.find(p=>p.id===+(d.add||d.minus))
  const n=(cart[p.id]||0)+(d.add?1:-1)
  if(!n||p.stock===0)delete cart[p.id];else cart[p.id]=Math.min(n,p.stock,12)
  return showCart()
 }
 switch(b.id){
 case "cart":if(!initialized)await load();return showCart()
 case "buy":return buy()
 case "continue":case "close":return $("sheet").close()
 case "reload":return location.reload()
 case "follow":{if(!initialized)await load();const t=storage.get("receipt","");return t?track(t):trackForm()}
 case "other":return trackForm()
 case "check":return track(active)
 case "cancel":if(confirm("Sipariş iptal edilsin mi?")){display(await api("cancel",{token:active}),active);await load()}break
 case "forget":active="";storage.put("receipt","");return trackForm()
 }
 })
})
document.addEventListener("submit",e=>{e.preventDefault();run(()=>track(e.target.elements.token.value.trim().toLowerCase()))})
$("sheet").onclose=()=>{$("inside").replaceChildren();active=""}
run(async()=>{await load();if(pending)showCart()})
