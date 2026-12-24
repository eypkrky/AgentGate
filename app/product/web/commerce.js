"use strict"
let shopStage="open",shopOffset=0, selectedOrder=null, selectedProduct=null
const money=n=>new Intl.NumberFormat("tr-TR",{style:"currency",currency:"TRY",minimumFractionDigits:0}).format(n/100)
const linkShop='<a class="shopLink" href="/shop/" target="_blank" rel="noopener">Mağazayı aç ↗</a>'
const summaryCards=items=>'<div class="metrics">'+items.map(([k,v])=>'<section><small>'+esc(k)+'</small><strong>'+esc(v)+'</strong></section>').join("")+'</div>'
function choicesFor(name,items,value){
 return '<select name="'+name+'">'+Object.entries(items).map(([id,title])=>'<option value="'+esc(id)+'" '+(id===value?'selected':'')+'>'+esc(title)+'</option>').join("")+'</select>'
}
function merchant(){
 const s=state.merchant
 const stages={open:"Açık",...(s.sandbox?{awaiting:"Ödeme bekliyor"}:{}),new:"Yeni",processing:"Hazırlanıyor",ready:"Hazır",completed:"Teslim edildi",cancelled:"İptal edildi",all:"Tümü"}
 const filters=Object.entries(stages).map(([id,label])=>button("shopFilter",label,id,shopStage===id?"ok":"ghost")).join("")
 return summaryCards([["Açık sipariş",s.open],s.sandbox?["iyzico testi","Tahsilat yok"]:["Tahsilat · son 24 saat",money(s.paid)],["Satışta",s.products.filter(p=>p.active).length],["Stok ≤ 5",s.products.filter(p=>p.active&&p.stock<=5).length]])+
 block("Siparişler · "+s.count,'<div class="steps">'+filters+'</div>'+
 table(["Sipariş","Geliş","Durum","Tutar","İşlem"],s.orders.map(o=>["#"+o.id,fmt(o.created),pill(o.status==="completed"?"SUCCESS":o.status==="cancelled"?"BLOCKED":"APPROVAL",o.label),money(o.total),
 button("shopOpen","Yönet",o.id)+button("shopAssign","Destek ata",o.id)]))+
 '<div class="row">'+(shopOffset?button("shopPrev","Önceki"):"")+(s.count>shopOffset+30?button("shopNext","Sonraki"):"")+'</div>','<span class="steps">'+linkShop+button("shopToggle",s.accepting?"Yeni siparişleri durdur":"Sipariş alımını aç","",s.accepting?"danger":"ok")+'</span>'+(s.accepting?(s.sandbox?"iyzico test mağazası. Gerçek teslimat yapılmaz.":"Ödeme dükkânda alınır."):"Mağaza yeni siparişlere kapalı."))+
 block("Ürün ve stok",button("shopProduct","Ürün ekle",0,"")+table(["Ürün","Kavrum","Paket","Fiyat","Stok","Durum",""],s.products.map(p=>[esc(p.title),esc(p.roast),p.grams+" g",money(p.price),p.stock,p.active?"Satışta":"Gizli",button("shopProduct","Düzenle",p.id)])))
}
function shopOrder(o){
 const next={new:["processing","Hazırlamaya başla"],processing:["ready","Teslime hazır"],ready:["completed","Teslimatı kaydet"]}
 const action=next[o.status]
 const receipt=o.lines.map(l=>'<p>'+l.quantity+' × '+esc(l.title)+' · '+l.grams+' g · '+money(l.quantity*l.price)+'</p>').join("")
 let content='<p>'+esc(o.label)+' · '+fmt(o.updated)+'</p>'+receipt+'<strong>Toplam '+money(o.total)+'</strong>'
 if(o.method==="iyzico_test")content+='<p>iyzico testi · '+(o.status==="awaiting"?"Onay bekleniyor.":o.status==="cancelled"?"Test kapandı.":"Ödeme doğrulandı. Gerçek para alınmaz.")+'</p>'
 if(action){
  const verify=o.status==="ready"?field("Müşterinin 10 karakterlik teslim kodu",entry("pickup","","text",'minlength="10" maxlength="10" autocomplete="off"'))+(o.method==="iyzico_test"?"":field("Ödemeyi tahsil ettim",'<input class="checkInput" type="checkbox" name="collected" required>')):""
  content+=form("shopAdvance",'<input type="hidden" name="status" value="'+action[0]+'">'+verify,action[1])+(o.method==="iyzico_test"?"":button("shopCancel","Siparişi iptal et",o.id,"danger"))
 }
 dialog("Sipariş #"+o.id,content)
}
function shopProduct(p){
 const input=(k,v,attrs="",t="text")=>entry(k,"",t,'value="'+esc(v)+'" '+attrs)
 dialog(p.id?"Ürünü düzenle":"Yeni ürün",form("shopEdit",
 field("Ürün adı",input("title",p.title,'maxlength="70" minlength="2"'))+
 field("Tadım notları",input("notes",p.notes,'maxlength="150" minlength="2"'))+
 '<div class="columns">'+field("Kavurma",choicesFor("roast",{"Açık":"Açık","Orta":"Orta","Koyu":"Koyu"},p.roast))+
 field("Ambalaj",choicesFor("color",{blue:"Deniz",gold:"Güneş",rose:"Mercan",green:"Yaprak",sand:"Kum",lilac:"Leylak"},p.color))+
 field("Gram",input("grams",p.grams,'min="10" max="5000"',"number"))+
 field("Fiyat · TL",input("price",p.price/100,'min="0.01" max="50000" step="0.01"',"number"))+
 field("Stok",input("stock",p.stock,'min="0" max="1000000"',"number"))+
 field("Görünürlük",choicesFor("active",{true:"Satışta",false:"Gizli"},String(p.active)))+'</div>',"Kaydet"))
}
async function shopAction(action,id){
 if(action==="shopToggle"){
  if(!confirm(state.merchant.accepting?"Yeni sipariş alımı durdurulsun mu? Mevcut siparişler etkilenmez.":"Yeni siparişler kabul edilsin mi?"))return
  await api("shop/availability?accepting="+!state.merchant.accepting,{})
 }
 if(action==="shopFilter"){shopStage=id;shopOffset=0}
 if(action==="shopNext")shopOffset+=30
 if(action==="shopPrev")shopOffset=Math.max(0,shopOffset-30)
 if(action==="shopProduct"){
  selectedProduct=state.merchant.products.find(p=>p.id===+id)||{id:0,version:0,title:"",notes:"",roast:"Orta",color:"green",grams:250,price:0,stock:0,active:false}
  return shopProduct(selectedProduct)
 }
 if(action==="shopOpen"){selectedOrder=state.merchant.orders.find(o=>o.id===+id);return shopOrder(selectedOrder)}
 if(action==="shopAssign"){
  if(!state.users.some(u=>u.role==="support"&&u.active))return dialog("Önce destek hesabı ekleyin",empty("Kullanıcılar bölümünden destek çalışanı davet edin ve Ajanlar bölümünden ona bir ajan bağlayın."))
  return dialog("Sipariş #"+id+" · Destek",form("shopLink",'<input type="hidden" name="order_id" value="'+esc(id)+'">'+field("Sorumlu",owners("user"))+field("Süre · saat",entry("hours","","number",'min="1" max="168" value="8"')),"Görev ata"))
 }
 if(action==="shopCancel"){
  if(!confirm("Sipariş iptal edilip ürünler stoğa iade edilecek. Devam edilsin mi?"))return
  await api("shop/orders/"+selectedOrder.id,{status:"cancelled",expected:selectedOrder.status})
  $("detail").close()
 }
 return refresh()
}
async function shopSubmit(id,d){
 if(id==="shopLink")await api("assignments",{order_id:+d.order_id,user:d.user,hours:+d.hours})
 if(id==="shopAdvance")await api("shop/orders/"+selectedOrder.id,{status:d.status,expected:selectedOrder.status,pickup:d.pickup||"",collected:d.collected==="on"})
 if(id==="shopEdit")await api("shop/products/"+selectedProduct.id,{...d,version:selectedProduct.version,stock:+d.stock,grams:+d.grams,price:Math.round(+d.price*100),active:d.active==="true"})
 $("detail").close()
 await refresh()
 toast(id==="shopLink"?"Destek görevi atandı.":"Değişiklik kaydedildi.")
}
