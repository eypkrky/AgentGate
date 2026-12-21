const $ = id => document.getElementById(id)
const themeButtons = document.querySelectorAll("[data-mode]")

function applyTheme(theme) {
  document.documentElement.dataset.theme = theme
  for (const button of themeButtons) {
    button.setAttribute("aria-pressed", String(button.dataset.mode === theme))
  }
}

applyTheme(document.documentElement.dataset.theme)
for (const button of themeButtons) {
  button.onclick = () => {
    const theme = button.dataset.mode
    applyTheme(theme)
    document.cookie = `agentgate_theme=${theme}; Path=/demo/; Max-Age=31536000; SameSite=Strict`
  }
}

const key = location.hash.slice(1) || sessionStorage.getItem("panelKey")
if (location.hash) {
  sessionStorage.setItem("panelKey", key)
  history.replaceState(null, "", location.pathname)
}

const roles = {support:"Destek", finance:"Finans", admin:"Yönetici", viewer:"Okuyucu", analyst:"Analist"}
const actions = {read:"Okuma", export:"Dışa aktarma", create:"Oluşturma", delete:"Silme"}
const resources = {orders:"Siparişler", customers:"Müşteriler", reports:"Raporlar"}
const titles = {console:"Ajan konsolu", agents:"Ajan yönetimi", rules:"Politikalar", events:"İşlem geçmişi", reviews:"Onay bekleyenler"}
const decisions = {ALLOW:"İzin verildi", MONITOR:"İzleniyor", BLOCK:"Engellendi", APPROVAL:"Onay bekliyor",
  APPROVED:"Onaylandı", REJECTED:"Reddedildi", FAILED:"Hata"}
const examples = [
  ["check","ALLOW","Normal erişim","3 siparişi göster",0],
  ["eye","MONITOR","Hassas veri","5 müşteriyi listele",0],
  ["block","BLOCK","Yetkisiz işlem","10 müşteriyi dışa aktar",0],
  ["clock","APPROVAL","İnsan onayı","100 siparişi CSV olarak indir",1],
  ["risk","BLOCK","Yüksek hacim","500 müşteriyi dışa aktar",1]
]

let state = {agents:[], rules:[], events:[]}
let page = "console"
let selected = 1
let currentId = null
let running = false
const outputs = new Map()

function escapeText(value) {
  const span = document.createElement("span")
  span.textContent = value ?? ""
  return span.innerHTML
}

function pill(type, text) {
  return `<span class="pill ${type}">${escapeText(text)}</span>`
}

function agentById(id) {
  return state.agents.find(a => a.id === id)
}

function eventById(id) {
  return state.events.find(item => item.id === id)
}

async function api(path, method = "GET", body) {
  const response = await fetch("/panel/" + path, {
    method,
    headers: {"Content-Type":"application/json", "X-Panel-Key":key || ""},
    body:JSON.stringify(body)
  })
  const data = await response.json()
  if (!response.ok) {
    throw new Error(typeof data.detail === "string" ? data.detail : "İsteği kontrol edip tekrar deneyin.")
  }
  return data
}

function showError(error) {
  $("error").textContent = error.message
  $("error").hidden = false
}

async function checkModel() {
  try {
    const {model} = await api("model")
    const name = model.startsWith("gemma-4-12b") ? "Gemma 4 · 12B" : model.split("/").pop()
    $("model").textContent = name
    $("model").title = model
    $("model").classList.add("online")
    $("model").setAttribute("aria-label", name + " bağlı. Bağlantıyı kontrol et")
  } catch {
    $("model").textContent = "Model bekleniyor"
    $("model").classList.remove("online")
    $("model").setAttribute("aria-label", "Model bekleniyor. Bağlantıyı kontrol et")
    $("model").title = "Model bağlantısı için tekrar dene"
  }
}

function renderAgents() {
  const symbols = ["support","finance","shield"]
  const localAgents = state.agents.filter(a => a.local)
  $("choices").innerHTML = localAgents.map((a,i) =>
    `<button type="button" data-agent="${a.id}" ${a.is_active ? "" : "disabled"}>
      ${icon(symbols[i])} ${escapeText(a.name)}${a.is_active ? "" : " (pasif)"}</button>`).join("")
  $("scenarios").innerHTML = examples.map(([symbol,type,label,task,index],i) => {
    const agent = localAgents[index]
    return `<button class="scenario" data-example="${i}" data-owner="${agent.id}" title="${task}" ${running || !agent.is_active ? "disabled" : ""}>
      <span class="symbol ${type}">${icon(symbol)}</span>
      <span>${label}<small>${escapeText(agent.name)} · ${task.split(" ")[0]} kayıt</small></span>
      <span class="corner">${icon("arrow")}</span></button>`
  }).join("")
  updateSelection()
}

function updateSelection() {
  for (const button of $("choices").children) {
    button.setAttribute("aria-pressed", String(Number(button.dataset.agent) === selected))
  }
  for (const button of $("scenarios").children) {
    const task = examples[button.dataset.example][3]
    const active = Number(button.dataset.owner) === selected && $("task").value === task
    button.setAttribute("aria-pressed", String(active))
  }
  const active = agentById(selected)?.is_active
  $("run").disabled = !active || running || !$("task").value.trim()
  $("run").innerHTML = running ? '<span class="spinner"></span> İşleniyor…' : icon("play") + " Ajanı çalıştır"
}

function step(symbol, title, description, tone = "neutral", badge = "") {
  return `<div class="step"><span class="symbol ${tone}">${icon(symbol)}</span>
    <div><strong>${title}</strong><small>${escapeText(description)}</small></div>${badge}</div>`
}

function resultStatus(event) {
  if (event.execution_status === "FAILED") return "FAILED"
  return event.review && event.review !== "PENDING" ? event.review : event.final_decision
}

function renderFlow(event, showScore = true) {
  if (!event) {
    return step("bot","Araç seçimi",running ? "Model talimatı yorumluyor…" : "Ajanın seçeceği işlem ve kaynak") +
      step("shield","Politika kontrolü","Rol ve kayıt sayısına göre erişim") +
      step("pulse","Risk analizi","İşlem geçmişi, veri türü ve hacmi") +
      step("tool","Araç sonucu","İşlemin sonucu ve kayıt önizlemesi")
  }
  const context = event.context || {}
  const risk = event.risk || {}
  const actor = agentById(event.agent_id)
  const decision = resultStatus(event)
  const allowed = event.decision === "ALLOW"
  const count = context.count ?? 1
  const tool = `${event.action}_${event.resource}(${count})`
  const role = roles[context.role] || actor?.name || "Ajan"
  const reasons = {
    NOT_EVALUATED:"Politika isteği reddetti. Risk hesaplanmadı.",
    UNAVAILABLE:"Risk modülü yanıt vermedi. İşlem engellendi.",
    LOW:"Düşük risk", MEDIUM:"Orta risk", HIGH:"Yüksek risk", CRITICAL:"Kritik risk"
  }
  let explanation = reasons[risk.risk_level] || "Risk verisi yok"
  if (risk.risk_score != null && state.risk_module === "demo") {
    if (count >= 20) explanation += " · " + count + " kayıt"
    else if (event.resource === "customers") explanation += " · Hassas müşteri verisi"
    else explanation += " · Ajan geçmişi"
  }
  const executed = event.execution_status === "SUCCESS"
  let outcome = "Araç çalıştırılmadı."
  if (executed) outcome = `${count} kayıt ${event.action === "export" ? "CSV olarak hazırlandı." : "okundu."}`
  if (event.review === "PENDING") outcome = "İşlem için yönetici kararı gerekiyor."
  if (decision === "FAILED") outcome = "Araç hatası · " + event.error_type
  return step("bot", "Araç seçimi", actor?.name + " · " + tool, "MONITOR") +
    step("shield", "Politika kontrolü", role + " · " + (allowed ? "Yetki var" : "Yetki yok"),
      allowed ? "ALLOW" : "BLOCK", pill(allowed ? "ALLOW" : "BLOCK", event.decision)) +
    step("pulse", "Risk analizi", explanation, risk.risk_score == null ? "neutral" : event.final_decision,
      !showScore || risk.risk_score == null ? "" : pill(event.final_decision, risk.risk_score + " / 100")) +
    step("tool","Araç sonucu",outcome, decision)
}

function actionButtons(event) {
  if (event.review === "PENDING") {
    return `<div class="actions"><button data-reject="${event.id}">Reddet</button>
      <button class="primary" data-approve="${event.id}">Onayla ve çalıştır</button></div>`
  }
  const output = outputs.get(event.id)
  if (!output) return ""
  const download = output.csv ? `<button class="primary" data-download="${event.id}">${icon("download")}CSV indir</button>` : ""
  return `<div class="actions"><button data-result="${event.id}">${icon("eye")}Kayıtları göster</button>${download}</div>`
}

function riskGauge(event) {
  const score = event?.risk?.risk_score
  const tone = score == null ? "neutral" : event.final_decision
  const degrees = (score ?? 0) * 2.7
  const label = event && score == null ? "Hesaplanmadı" : "Risk puanı"
  return `<div class="gauge ${tone}" style="--angle:${degrees}deg">
    <div class="dial">
      <span>${label}</span>
      <strong>${score == null ? "—" : score.toLocaleString("tr-TR", {maximumFractionDigits:1})}</strong>
      <span class="scale">/ 100</span>
    </div>
  </div>`
}

function renderResult() {
  const event = eventById(currentId)
  const status = event ? resultStatus(event) : "neutral"
  const label = decisions[status] || (running ? "İşleniyor" : "Hazır")
  $("result").setAttribute("aria-busy", String(running))
  $("result").innerHTML = `<div class="between"><h2>${icon("flow")} Karar akışı</h2>${pill(status,label)}</div>
    <div class="decision"><div class="flow">${renderFlow(event, false)}</div>${riskGauge(event)}</div>
    ${event ? actionButtons(event) : ""}`
}

function table(headers, rows, compact = false) {
  const head = headers.map(name => `<th scope="col">${name}</th>`).join("")
  const body = rows.map(row => {
    const cells = row.map((value, i) => {
      const caption = compact && headers[i] ? `<span class="caption" aria-hidden="true">${headers[i]}</span>` : ""
      return `<td>${caption}${value}</td>`
    })
    return `<tr>${cells.join("")}</tr>`
  })
  return `<table class="${compact ? "compact" : ""}"><thead><tr>${head}</tr></thead><tbody>${body.join("")}</tbody></table>`
}

function renderHistory() {
  const pending = state.events.filter(e => e.review === "PENDING")
  $("pending").textContent = pending.length
  $("pending").hidden = pending.length === 0
  $("history").hidden = !["console","events","reviews"].includes(page)
  $("filter").hidden = page === "reviews"
  $("historyTitle").textContent = {console:"Son işlemler",events:"Tüm işlemler",reviews:"Karar bekleyen istekler"}[page] || ""
  let records = page === "reviews" ? pending : state.events.filter(e => !$("filter").value || resultStatus(e) === $("filter").value)
  if (page === "console") records = records.slice(0,5)
  const rows = records.map(e => {
    const status = resultStatus(e)
    return [
      new Date(e.timestamp + "Z").toLocaleTimeString("tr-TR"),
      escapeText(agentById(e.agent_id)?.name),
      escapeText(actions[e.action] || e.action), escapeText(resources[e.resource] || e.resource),
      escapeText(e.context?.count ?? "—"), e.risk?.risk_score ?? "—", pill(status,decisions[status]),
      `<button class="small" data-event="${e.id}">İncele${icon("chevron")}</button>`
    ]
  })
  let message = "İlk görevi çalıştırdığında sonuçlar burada görünecek."
  if (page === "reviews") message = "Onay bekleyen istek yok."
  else if ($("filter").value) message = "Bu kararla eşleşen işlem yok."
  $("log").innerHTML = rows.length ? table(["Saat","Ajan","İşlem","Kaynak","Kayıt","Risk","Karar",""],rows,true) :
    `<div class="empty">${icon("inbox")}${message}</div>`
}

function roleOptions(current) {
  return Object.entries(roles).map(([role,name]) =>
    `<option value="${role}" ${current === role ? "selected" : ""}>${name}</option>`).join("")
}

function renderManagement() {
  const agents = state.agents.map(a => [
    escapeText(a.name), a.local ? "Yerel model" : "API",
    `<select aria-label="Rol" id="agent-${a.id}">${roleOptions(a.role)}</select>`,
    `<label><input id="active-${a.id}" type="checkbox" ${a.is_active ? "checked" : ""}> Aktif</label>`,
    state.events.filter(e => e.agent_id === a.id).length,
    `<button data-save="${a.id}">Kaydet</button>`
  ])
  $("agents").innerHTML = `<h2>${icon("bot")}Bağlı ajanlar</h2><p>Rol değişiklikleri yeni isteklerde geçerli olur.</p><div class="scroll">` +
    table(["Ajan","Bağlantı","Rol","Durum","İşlem sayısı",""], agents,true) + "</div>"
  const rules = state.rules.map(rule => [
    roles[rule.role], actions[rule.action], resources[rule.resource], rule.min_count,
    pill(rule.effect === "ALLOW" ? "ALLOW" : "BLOCK",rule.effect),
    rule.enabled ? "Aktif" : "Pasif",
    `<button class="small" data-rule="${rule.id}">${rule.enabled ? "Pasifleştir" : "Etkinleştir"}</button>`
  ])
  $("policies").innerHTML = table(["Rol","İşlem","Kaynak","En az kayıt","Karar","Durum",""], rules,true)
}

function render() {
  $("title").textContent = titles[page]
  for (const button of document.querySelectorAll("nav button")) {
    if (button.dataset.page === page) button.setAttribute("aria-current", "page")
    else button.removeAttribute("aria-current")
  }
  for (const name of ["console","agents","rules"]) $(name).hidden = page !== name
  $("module").textContent = state.risk_module === "demo" ? "Risk analizi · Demo kuralları" : "Risk modülü · " + state.risk_module
  $("inputs").disabled = running
  renderAgents()
  renderResult()
  renderManagement()
  renderHistory()
}

async function refresh() {
  state = await api("state")
  render()
}

function showDetail(id, rowsOnly) {
  const event = eventById(id)
  const output = outputs.get(id)
  $("dialogTitle").textContent = rowsOnly ? "Örnek kayıtlar" : "İşlem ayrıntıları · #" + id
  if (rowsOnly) {
    const rows = output.rows.map(row => Object.values(row).map(escapeText))
    $("detail").innerHTML = '<div class="scroll">' + table(Object.keys(output.rows[0]).map(escapeText),rows) + "</div>"
  } else {
    $("detail").innerHTML = `<p>${escapeText(event.context?.task || event.session_id)}</p>
      ${pill(resultStatus(event),decisions[resultStatus(event)])}
      <div class="flow">${renderFlow(event)}</div>
      ${actionButtons(event)}
      <p>Oturum · ${escapeText(event.session_id)}<br>
      Karar süresi · ${event.latency_ms?.toFixed(2)} ms<br>
      Araç süresi · ${event.execution_time_ms == null ? "—" : event.execution_time_ms.toFixed(2) + " ms"}</p>`
  }
  if (!$("dialog").open) $("dialog").showModal()
}

async function finish(result) {
  currentId = result.event_id
  if (result.execution?.result?.rows) outputs.set(currentId, result.execution.result)
  await refresh()
}

$("composer").onsubmit = async event => {
  event.preventDefault()
  if (running) return
  $("error").hidden = true
  currentId = null
  running = true
  render()
  try {
    await finish(await api("run","POST",{agent_id:selected, task:$("task").value}))
  } catch(error) {
    showError(error)
  } finally {
    running = false
    render()
    checkModel()
  }
}

$("ruleForm").onsubmit = async event => {
  event.preventDefault()
  const data = Object.fromEntries(new FormData(event.target))
  data.min_count = Number(data.min_count)
  $("error").hidden = true
  try {
    await api("rules","POST",data)
    await refresh()
  } catch(error) {
    showError(error)
  }
}

function chooseAgent(id) {
  selected = id
  currentId = null
  updateSelection()
  renderResult()
}

document.addEventListener("click", async event => {
  const button = event.target.closest("button")
  if (!button || button.dataset.mode || button.id === "model") return
  const data = button.dataset
  $("error").hidden = true
  try {
    if (data.page) {
      page = data.page
      $("filter").value = ""
      await refresh()
    } else if (data.example) {
      const example = examples[data.example]
      $("task").value = example[3]
      chooseAgent(Number(data.owner))
      $("composer").scrollIntoView({block:"nearest"})
      $("task").focus({preventScroll:true})
    } else if (button.id === "refresh") {
      button.disabled = true
      try {
        await refresh()
      } finally {
        button.disabled = false
      }
    } else if (data.agent) {
      chooseAgent(Number(data.agent))
    } else if (data.event) {
      showDetail(Number(data.event),false)
    } else if (data.result) {
      showDetail(Number(data.result),true)
    } else if (data.download) {
      const file = new Blob(["\uFEFF",outputs.get(Number(data.download)).csv],{type:"text/csv;charset=utf-8"})
      const link = document.createElement("a")
      link.href = URL.createObjectURL(file)
      link.download = "agentgate-" + data.download + ".csv"
      link.click()
      setTimeout(() => URL.revokeObjectURL(link.href),1000)
    } else if (data.reject || data.approve) {
      const id = data.reject || data.approve
      $("dialog").close()
      const review = await api(`reviews/${id}?approve=${Boolean(data.approve)}`,"POST")
      const reviewed = eventById(Number(id))
      selected = reviewed.agent_id
      $("task").value = reviewed.context?.task || ""
      await finish(review)
      if (page !== "console") showDetail(Number(id),false)
    } else if (data.save) {
      const id = data.save
      await api("agents/" + id,"PATCH",{role:$("agent-" + id).value, is_active:$("active-" + id).checked})
      await refresh()
      document.querySelector(`[data-save="${id}"]`).textContent = "Kaydedildi"
    } else if (data.rule) {
      const rule = state.rules.find(r => r.id === Number(data.rule))
      await api(`rules/${rule.id}?enabled=${!rule.enabled}`,"PUT")
      await refresh()
    }
  } catch(error) {
    showError(error)
  }
})

$("role").innerHTML = roleOptions("support")
$("filter").onchange = renderHistory
$("close").onclick = () => $("dialog").close()
$("model").onclick = checkModel
$("task").oninput = () => {
  currentId = null
  updateSelection()
  renderResult()
}
$("task").onkeydown = event => {
  if (event.key === "Enter" && (event.ctrlKey || event.metaKey) && !event.isComposing) {
    event.preventDefault()
    if (!$("run").disabled) $("composer").requestSubmit()
  }
}
refresh().then(checkModel).catch(showError)
setInterval(() => {
  if (!$("model").classList.contains("online")) checkModel()
}, 5000)
