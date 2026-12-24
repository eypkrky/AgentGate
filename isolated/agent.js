// Runs only in the guest VM. -1 means no request.
// The host checks this selection independently and never accepts a path or command.
function decide({task, intent, offers}) {
  const words = task.split(/[ \t\n,;:!?'"()]+/).map(word => word.replace(/\.$/, ""))
  const selected = []
  for (const [index, grant] of offers.entries()) {
    if (grant.tool === intent && words.includes(grant.resource)) selected.push(index)
  }
  return selected.length === 1 ? selected[0] : -1
}
