'use strict'
const $ = s => document.querySelector(s)
const all = s => [...document.querySelectorAll(s)]
const tr = document.documentElement.lang === 'tr'
const msg = (turkish, english) => tr ? turkish : english
const menu = $('#menu')
function showMenu(open) {
  menu.setAttribute('aria-expanded', String(open))
  $('#nav').classList.toggle('open', open)
}
menu.onclick = () => showMenu(menu.getAttribute('aria-expanded') !== 'true')
document.addEventListener('click', event => {
  if (!menu.contains(event.target)) showMenu(false)
})
document.addEventListener('keydown', event => {
  if (event.key === 'Escape' && menu.getAttribute('aria-expanded') === 'true') {
    showMenu(false)
    menu.focus()
  }
})
const valid = ['#main','#top','#demo','#setup','#console']
function syncLanguageLink() {
  const hash = valid.includes(location.hash) ? location.hash : ''
  $('#language').hash = hash
}
syncLanguageLink()
window.addEventListener('hashchange', syncLanguageLink)

function wireGroup(selector, prefix) {
  const buttons = all(selector)
  const select = id => {
    buttons.forEach((button, i) => {
      button.setAttribute('aria-pressed', String(i === id))
      $('#' + prefix + i).hidden = i !== id
    })
  }
  buttons.forEach((button, i) => {
    button.onclick = () => select(i)
    button.onkeydown = e => {
      if (!['ArrowLeft','ArrowRight','ArrowUp','ArrowDown'].includes(e.key)) return
      e.preventDefault()
      const delta = ['ArrowRight','ArrowDown'].includes(e.key) ? 1 : -1
      const next = (i + delta + buttons.length) % buttons.length
      select(next)
      buttons[next].focus()
    }
  })
}
wireGroup('[data-case]', 'case-')
wireGroup('[data-shot]', 'shot-')
const reviewer = $('#case-1')
const statusTitle = $('#case-1 h3 span')
const statusBody = $('#case-1 .outcome p')
const original = [statusTitle.textContent, statusBody.textContent]
const reset = $('.again')
all('[data-answer]').forEach(btn => {
  btn.onclick = () => {
    const approve = btn.dataset.answer === 'yes'
    reviewer.dataset.color = approve ? 'green' : 'red'
    statusTitle.textContent = approve ? msg('Değişiklik uygulandı','Edit applied') : msg('Değişiklik reddedildi','Edit rejected')
    statusBody.textContent = approve
      ? msg('Onaydan sonra yetkiler ve dosya sürümü tekrar kontrol edildi. Örnekteki lansman günü cuma oldu.', 'Permissions and the file version were checked again after approval. The sample launch is now on Friday.')
      : msg('Örnek dosya değişmedi. Lansman günü hâlâ pazartesi.', 'The sample file is unchanged. The launch is still on Monday.')
    $('.decisionBtns').hidden = true
    reset.hidden = false
    reset.focus({preventScroll:true})
  }
})
reset.onclick = () => {
  reviewer.dataset.color = 'gold'
  statusTitle.textContent = original[0]
  statusBody.textContent = original[1]
  $('.decisionBtns').hidden = false
  reset.hidden = true
  $('[data-answer]').focus({preventScroll:true})
}

const videoDialog = $('#video')
const player = $('video')
$('#watch').onclick = event => {
  if (event.ctrlKey || event.metaKey || event.shiftKey || !videoDialog.showModal) return
  event.preventDefault()
  if (!player.getAttribute('src')) player.src = event.currentTarget.href
  videoDialog.showModal()
  player.play().catch(() => { /* Keep native controls available. */ })
}
videoDialog.onclose = () => {
  player.pause()
  if (player.readyState) player.currentTime = 0
}
all('.enlarge').forEach(button => {
  button.onclick = () => {
    const image = button.querySelector('img')
    const enlarged = image.cloneNode()
    enlarged.loading = 'eager'
    $('#lightbox strong').textContent = image.alt
    $('.zoom').replaceChildren(enlarged)
    $('#lightbox').showModal()
    $('.zoom').scrollTo(0, 0)
  }
})
all('dialog').forEach(dialog => {
  dialog.querySelector('.dismiss').onclick = () => dialog.close()
  dialog.onclick = event => {
    if (event.target !== dialog) return
    const rect = dialog.getBoundingClientRect()
    if (event.clientX < rect.left || event.clientX > rect.right || event.clientY < rect.top || event.clientY > rect.bottom) dialog.close()
  }
})
const copy = $('.copy')
const copyLabel = $('.copy span')
const copyText = copyLabel.textContent
copyLabel.setAttribute('aria-live','polite')
let copyTimeout
copy.onclick = async () => {
  let copied = false
  try {
    await navigator.clipboard.writeText($('#code').textContent)
    copied = true
  } catch {
    const range = document.createRange()
    range.selectNodeContents($('#code'))
    const selection = window.getSelection()
    selection.removeAllRanges()
    selection.addRange(range)
    try { copied = document.execCommand('copy') } catch {}
    if (copied) selection.removeAllRanges()
  }
  copyLabel.textContent = copied ? msg('Kopyalandı','Copied') : msg('Metin seçildi','Text selected')
  clearTimeout(copyTimeout)
  copyTimeout = setTimeout(() => {copyLabel.textContent = copyText}, 2600)
}
