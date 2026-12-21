const paths = {
  console: '<rect x="3" y="4" width="18" height="16" rx="3"/><path d="M7 9l3 3-3 3m6 0h4"/>',
  history: '<path d="M3 4v6h6M3 10a9 9 0 1 1 2 8M12 7v5l3 2"/>',
  inbox: '<path d="M3 13l3-9h12l3 9v5a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2zM3 13h5l2 3h4l2-3h5"/>',
  sun: '<circle cx="12" cy="12" r="4"/><path d="M12 2v2m0 16v2M2 12h2m16 0h2M5 5l1.5 1.5m11 11L19 19M5 19l1.5-1.5m11-11L19 5"/>',
  moon: '<path d="M21 13a9 9 0 1 1-10-10 7.5 7.5 0 0 0 10 10Z"/>',
  refresh: '<path d="M20 5v5h-5M4 19v-5h5M4 9a8.5 8.5 0 0 1 16 1M4 14a8.5 8.5 0 0 0 16 1"/>',
  close: '<path d="M6 6l12 12M6 18L18 6"/>',
  plus: '<path d="M5 12h14M12 5v14"/>',
  arrow: '<path d="M6 18L18 6M7 6h11v11"/>',
  download: '<path d="M12 3v12m-5-5 5 5 5-5M4 16v4h16v-4"/>',
  chevron: '<path d="M9 5l7 7-7 7"/>',
  bot: '<rect x="3" y="7" width="18" height="14" rx="4"/><path d="M12 7V3H9M8 13v2m8-2v2M1 12v4m22-4v4"/>',
  play: '<path d="M6 4l13 8-13 8z" fill="currentColor"/>',
  support: '<path d="M3 15v-4a9 9 0 0118 0v6q0 4-6 4h-3"/><rect x="3" y="11" width="4" height="7" rx="2"/><rect x="17" y="11" width="4" height="7" rx="2"/>',
  finance: '<path d="M3 20h18M3 9h18L12 3 3 9zm3 3v5m6-5v5m6-5v5"/>',
  shield: '<path d="M12 2L4 5v6q0 7 8 11 8-4 8-11V5zM9 12l2 2 4-5"/>',
  flow: '<rect x="3" y="3" width="7" height="7" rx="2"/><rect x="14" y="14" width="7" height="7" rx="2"/><path d="M6.5 10v4a3.5 3.5 0 003.5 3.5h4M14 6h4v4"/>',
  pulse: '<path d="M2 12h5l3-9 4 18 3-9h5"/>',
  tool: '<path d="M8 6l-6 6 6 6m8-12 6 6-6 6M14 4l-4 16"/>',
  check: '<circle cx="12" cy="12" r="9"/><path d="M8 12l3 3 5-6"/>',
  eye: '<path d="M2 12q10-16 20 0-10 16-20 0z"/><circle cx="12" cy="12" r="3"/>',
  block: '<circle cx="12" cy="12" r="9"/><path d="M6 6l12 12"/>',
  clock: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l4 2"/>',
  risk: '<path d="M10 4L2 18q-1 3 2 3h16q3 0 2-3L14 4q-2-3-4 0zM12 9v4m0 4h.01"/>'
}

function icon(name) {
  return `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"
    stroke-linejoin="round" stroke-linecap="round" aria-hidden="true">${paths[name]}</svg>`
}

document.querySelectorAll("[data-icon]").forEach(el => el.innerHTML = icon(el.dataset.icon))
