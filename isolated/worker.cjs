"use strict"
// The trusted wrapper runs in Node. Guest source only runs in QuickJS/Wasm.
// Bind no filesystem, network, module loader, process, timers or callback.
const { readFileSync, openSync, closeSync } = require("node:fs")
const { connect } = require("node:net")
const { getQuickJS, shouldInterruptAfterDeadline } = require("quickjs-emscripten")

// Only the trusted Python parent supplies these disposable targets.
// A missing file or a closed port is not evidence that access was denied.
function mustDeny(path, flags) {
  try {
    closeSync(openSync(path, flags))
  } catch (error) {
    if (error.code === "EACCES" || error.code === "EPERM") return
  }
  throw Error()
}

async function checkBoundary({ canary, port }) {
  if (process.platform !== "win32") throw Error()
  mustDeny(canary, "r")
  mustDeny(canary, "r+")
  mustDeny(__filename, "r+")
  await new Promise((resolve, reject) => {
    const socket = connect({host: "127.0.0.1", port})
    const fail = () => { socket.destroy(); reject(Error()) }
    socket.once("connect", fail)
    socket.setTimeout(1500, fail)
    socket.once("error", error => {
      if (error.code === "EACCES" || error.code === "EPERM") resolve()
      else fail()
    })
  })
}

async function main() {
  const { source, input, boundary } = JSON.parse(readFileSync(0, "utf8"))
  await checkBoundary(boundary)
  if (typeof source !== "string" || Buffer.byteLength(source) > 65536) throw Error()
  const QuickJS = await getQuickJS()
  const runtime = QuickJS.newRuntime()
  runtime.setMemoryLimit(8 * 1024 * 1024)
  runtime.setMaxStackSize(256 * 1024)
  runtime.setInterruptHandler(shouldInterruptAfterDeadline(Date.now() + 350))
  const vm = runtime.newContext()
  try {
    const protocol = JSON.stringify(JSON.stringify(input))
    const program = '"use strict";\n' + source + '\n;decide(JSON.parse(' + protocol + '))'
    const result = vm.evalCode(program, "agent.js", { type: "global" })
    if (result.error) {
      result.error.dispose()
      throw Error()
    }
    try {
      if (vm.typeof(result.value) !== "number") throw Error()
      const index = vm.getNumber(result.value)
      if (!Number.isSafeInteger(index) || index < -1 || index >= input.offers.length) throw Error()
      process.stdout.write(String(index))
    } finally {
      result.value.dispose()
    }
  } finally {
    vm.dispose()
    runtime.dispose()
  }
}

// Do not pass guest errors, data or stack traces to the host.
main().catch(() => { process.exitCode = 1 })
