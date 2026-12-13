const start = document.querySelector('#start')
const stop = document.querySelector('#stop')
const output = document.querySelector('pre')

start.onclick = () => {
  start.disabled = true
  stop.disabled = false
  output.textContent = 'Loading the local runtime…'
  const worker = new Worker('/worker.js', { type: 'module', credentials: 'omit' })
  const timer = setTimeout(() => finish('Stopped after 30 seconds.'), 30000)
  function finish(message) {
    worker.terminate()
    clearTimeout(timer)
    start.disabled = false
    stop.disabled = true
    output.textContent = message
  }
  stop.onclick = () => finish('Stopped by user.')
  worker.onerror = (event) => finish('Worker failed. ' + event.message)
  worker.onmessage = (event) => finish(event.data)
}
