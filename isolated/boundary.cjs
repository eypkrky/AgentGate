"use strict"
const { readFileSync, openSync, closeSync } = require("node:fs")
const { connect } = require("node:net")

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

module.exports = checkBoundary

// External agents do not get to attest to their own isolation.
if (require.main === module) {
  checkBoundary(JSON.parse(readFileSync(0, "utf8")))
    .then(() => process.stdout.write("OK"))
    .catch(() => { process.exitCode = 1 })
}
