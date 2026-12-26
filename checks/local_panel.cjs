// Optional Windows smoke test. Edge requests stay inside a temporary FastAPI TestClient.
"use strict"
const assert = require("node:assert/strict")
const {spawn} = require("node:child_process")
const {createInterface} = require("node:readline")
const {chromium} = require("playwright-core")

function startFixture() {
  const fixture = spawn(".venv/Scripts/python.exe", ["-B", "-u", "-m", "checks.local_panel"], {
    stdio: ["pipe", "pipe", "inherit"],
    windowsHide: true,
    env: {...process.env, PYTHONUTF8:"1"}
  })
  const queue = []
  let stopped
  function failed(error) {
    stopped = error
    for(const task of queue.splice(0)) task.reject(error)
  }
  fixture.on("error", failed)
  fixture.stdin.on("error", failed)
  fixture.on("close", code => {
    failed(new Error("Panel test process stopped (" + code + ")"))
    if(code !== 0) process.exitCode = 1
  })
  createInterface({input:fixture.stdout}).on("line", line => {
    const task = queue.shift()
    try { task.resolve(JSON.parse(line)) }
    catch(error) { task.reject(error) }
  })
  function send(message) {
    return new Promise((resolve,reject) => {
      if(stopped) return reject(stopped)
      queue.push({resolve,reject})
      fixture.stdin.write(JSON.stringify(message)+"\n")
    })
  }
  return {send,close:()=>fixture.stdin.end()}
}

async function exercise(page,send) {
  const errors=[]
  page.on("pageerror",e=>errors.push(e.message))
  page.setDefaultTimeout(12000)
  await page.route("**/*", async route=>{
    const req=route.request(), url=new URL(req.url())
    if(url.origin!=="http://agentgate.test")return route.abort()
    const res=await send({path:url.pathname+url.search,method:req.method(),body:req.postData()})
    await route.fulfill({...res,body:Buffer.from(res.body,"base64")})
  })
  await page.goto('http://agentgate.test')
  const loc=s=>page.locator(s)
  const click=async s=>{await loc(s).click();await loc('[aria-busy=true]').waitFor({state:'detached'})}
  const cmd=async (act,id)=>click('[data-act="'+act+'"]'+(id?'[data-id="'+id+'"]':'')+':visible')
  await loc('#login [name=name]').fill('manager')
  await loc('#login [name=password]').fill('test-only-password-91')
  await click('#login button')
  await click('#watchStatus + button')
  await cmd('watchScan')
  const desktop=loc(".watchRow").filter({hasText:"Claude Desktop"})
  assert.match(await desktop.innerText(),/Yalnızca gözlem/)
  assert.equal(await desktop.locator("button").count(),0)
  assert.match(await loc(".watchRow").filter({hasText:"Claude Code"}).innerText(),/Yerel bin, npm/)
  console.log('OK installation sources, desktop observation only')

  await cmd('watchProject')
  await cmd('watchPreview','codex-install')
  await cmd('watchCancel')
  await cmd('watchPreview','codex-install')
  await cmd('watchApply')
  await cmd('watchProject')
  assert.equal(await loc('.watchMatrix tbody tr').count(),3)
  assert.match(await loc('.watchMatrix tbody tr').nth(1).innerText(),/Ayar hazır/)
  assert.match(await loc('.watchSelected').innerText(),/Proje B/)
  await click('.watchMatrix tbody tr:nth-child(2) button')
  assert.match(await loc('.watchSelected').innerText(),/Proje A/)
  assert.equal(await loc('[data-id=codex-remove]').count(),1)
  console.log('OK login scan choose preview cancel install project matrix switch')

  async function checkWidth(width){
    await page.setViewportSize({width,height:980})
    const dims=await page.evaluate(()=>[document.documentElement.scrollWidth,window.innerWidth])
    assert.ok(dims[0]<=dims[1],String(dims))
  }
  await click('.watchMatrix tbody tr:first-child button')
  await cmd('watchPreview','codex-install')
  assert.match(await loc('.watchWarning').innerText(),/Proje A/)
  assert.doesNotMatch(await loc('.watchWarning').innerText(),/Proje B/)
  await cmd('watchApply')
  assert.equal(await loc('.watchDuplicate').count(),1)
  await click('.watchMatrix tbody tr:nth-child(2) button')
  assert.match(await loc('.watchDuplicate').innerText(),/Kullanıcı/)
  console.log('OK preview overlap and both directions')

  async function probe(){
    assert.ok((await send({probe:true})).ok)
  }
  await probe()
  await cmd('watchObserve','observe-codex')
  assert.match(await loc('.watchObserve').innerText(),/Çağrı bekleniyor/)
  await probe()
  await loc('.watchObserve').filter({hasText:'Engelleme kararı'}).waitFor({timeout:15000})
  assert.match(await loc('.watchObserve').innerText(),/Codex.*Dosya/)
  assert.match(await loc('.watchObserve').innerText(),/Engelleme kararı/)
  await cmd('watchObserve','observe-stop')
  await cmd('watchObserve','observe-antigravity')
  await probe()
  await cmd('watchScan')
  assert.match(await loc('.watchObserve').innerText(),/Antigravity.*bekleniyor/)
  if(process.argv.includes('--timeout')){
    await loc('.watchObserve').filter({hasText:'60 saniyede çağrı alınmadı'}).waitFor({timeout:75000})
    console.log('OK 60s automatic timeout in Edge')
    await cmd('watchObserve','observe-antigravity')
  }
  await cmd('watchObserve','observe-stop')
  assert.match(await loc('.watchObserve').innerText(),/Yeni kontrol çağrısı/)
  console.log('OK fresh signed observation, only selected agent, cancel, reset')

  await checkWidth(1366)
  await cmd('theme')
  await checkWidth(375)
  console.log('OK dark 1366 and light 375 layout')
  await page.setViewportSize({width:1366,height:965})
  await cmd("watchPreview","codex-remove")
  await cmd('watchApply')
  assert.equal(await loc('[data-id=codex-install]').count(),1)
  assert.deepEqual(errors,[])
  console.log('OK project removal and no page errors')
}

async function verify() {
  const browser = await chromium.launch({channel:"msedge",headless:true})
  const fixture = startFixture()
  try {
    const page=await browser.newPage({viewport:{width:1366,height:965},serviceWorkers:"block"})
    await exercise(page,fixture.send)
  } finally {
    await browser.close()
    fixture.close()
  }
}
verify().catch(error=>{console.error(error);process.exitCode=1})
