"use strict"
// A standalone client. It knows nothing about AgentGate's credentials or MCP.
// The model classification is a hint. Check the exact resource independently.
const { readFileSync } = require("node:fs")
const request = JSON.parse(readFileSync(0, "utf8"))
if (request.protocol !== "agentgate/1") process.exit(1)
const { task, intent, offers } = request
const words = task.split(/[\s,;:!?'"()]+/).map(word => word.replace(/\.$/, ""))
const matches = []
for (const [index, offer] of offers.entries()) {
  if (offer.tool === intent && words.includes(offer.resource)) matches.push(index)
}
process.stdout.write(matches.length === 1 ? "SELECT " + matches[0] + "\n" : "SKIP\n")
