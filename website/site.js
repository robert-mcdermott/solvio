const one = (selector) => document.querySelector(selector)
const menu = one('#menu')
menu.onclick = () => {
  const open = menu.getAttribute('aria-expanded') === 'true'
  menu.setAttribute('aria-expanded', String(!open))
  one('#main-nav').classList.toggle('open', !open)
}
const chapters = one('.chapters details')
if (chapters) {
  const media = matchMedia('(max-width: 820px)')
  const adapt = () => {
    chapters.open = !media.matches
  }
  media.onchange = adapt
  adapt()
}

const steps = document.querySelectorAll('.steps button')
for (const button of steps) {
  const panel = document.getElementById(button.getAttribute('aria-controls'))
  panel.hidden = button.getAttribute('aria-pressed') !== 'true'
  button.onclick = () => {
    for (const item of steps) {
      item.setAttribute('aria-pressed', String(item === button))
      document.getElementById(item.getAttribute('aria-controls')).hidden = item !== button
    }
  }
}
const filters = one('.filters')
if (filters) {
  const buttons = filters.querySelectorAll('button')
  const shots = document.querySelectorAll('.tiles figure')
  for (const button of buttons) {
    button.onclick = () => {
      const category = button.dataset.filter
      for (const item of buttons) item.setAttribute('aria-pressed', String(item === button))
      for (const shot of shots) shot.hidden = !!category && shot.dataset.category !== category
      if (document.querySelector(':target[hidden]'))
        history.replaceState(null, '', location.pathname + location.search)
    }
  }
  filters.hidden = false
  window.addEventListener('hashchange', () => {
    const target = document.querySelector('.tiles :target[hidden]')
    if (target) {
      buttons[0].click()
      target.scrollIntoView()
    }
  })
}

const zoom = one('#zoom')
const viewer = one('.viewer')
const prev = one('#prev')
const next = one('#next')
const position = one('#position')
function showImage(links, index) {
  const original = links[index].querySelector('img')
  one('#image-title').textContent =
    links[index]
      .closest('figure')
      .querySelector('figcaption a')
      ?.textContent.replace('→', '')
      .trim() || ''
  const img = new Image()
  img.src = original.currentSrc || original.src
  img.alt = original.alt
  const actual = one('#actual')
  actual.textContent = 'Actual size'
  actual.onclick = img.onclick = () => {
    const full = img.classList.toggle('full')
    actual.textContent = full ? 'Fit to window' : 'Actual size'
    viewer.focus()
  }
  viewer.replaceChildren(img)
  viewer.scrollTo(0, 0)
  prev.hidden = next.hidden = position.hidden = links.length < 2
  position.textContent = index + 1 + ' / ' + links.length
  prev.onclick = () => showImage(links, (index + links.length - 1) % links.length)
  next.onclick = () => showImage(links, (index + 1) % links.length)
}
zoom.onkeydown = (event) => {
  if (prev.hidden || viewer.querySelector('.full') || event.altKey || event.metaKey) return
  if (event.key === 'ArrowLeft') prev.click()
  if (event.key === 'ArrowRight') next.click()
}
for (const link of document.querySelectorAll('.expand')) {
  link.onclick = (event) => {
    event.preventDefault()
    const section = link.closest('.highlights, .spotlight, .showcase, article, .tour')
    const links = Array.from(section.querySelectorAll('figure:not([hidden]) .expand'))
    showImage(links, links.indexOf(link))
    zoom.showModal()
  }
}
const dialog = one('#find')
const field = dialog.querySelector('input')
const results = one('.matches')
const statusText = dialog.querySelector('[role=status]')
let entries
function search() {
  if (!entries) return
  const words = field.value.toLowerCase().trim().split(/\s+/).filter(Boolean)
  const matches = entries
    .map((item) => {
      const title = item.title.toLowerCase()
      const content = (item.page + ' ' + item.text).toLowerCase()
      let score = 0
      for (const word of words) {
        if (title.includes(word)) score += 5
        else if (content.includes(word)) score++
        else return null
      }
      return { item, score }
    })
    .filter(Boolean)
    .sort((a, b) => b.score - a.score)
  results.replaceChildren()
  statusText.textContent = words.length
    ? matches.length + ' matching sections'
    : 'Browse sections or type to filter'
  for (const { item } of matches) {
    const a = document.createElement('a')
    a.href = item.href
    const section = document.createElement('small')
    section.textContent = item.page
    a.append(section, item.title)
    a.onclick = () => dialog.close()
    results.append(a)
  }
}
one('#search').onclick = async () => {
  dialog.showModal()
  field.select()
  if (!entries) {
    statusText.textContent = 'Loading guides…'
    try {
      const response = await fetch('assets/search.json')
      entries = await response.json()
    } catch {
      statusText.textContent = 'Search unavailable. Open a guide from the navigation above.'
      return
    }
  }
  search()
}
field.oninput = search
field.onkeydown = (event) => {
  if (event.key === 'Enter') {
    event.preventDefault()
    results.querySelector('a')?.click()
  }
  if (event.key === 'ArrowDown') {
    event.preventDefault()
    results.querySelector('a')?.focus()
  }
}
results.onkeydown = (event) => {
  if (['ArrowUp', 'ArrowDown'].includes(event.key)) {
    event.preventDefault()
    const next =
      event.key === 'ArrowUp'
        ? event.target.previousElementSibling
        : event.target.nextElementSibling
    ;(next || field).focus()
  }
}
document.addEventListener('keydown', (event) => {
  if (event.key === 'Escape' && menu.getAttribute('aria-expanded') === 'true') menu.click()
  if (
    event.key === '/' &&
    !document.querySelector('dialog[open]') &&
    !event.metaKey &&
    !event.ctrlKey
  ) {
    event.preventDefault()
    one('#search').click()
  }
})
