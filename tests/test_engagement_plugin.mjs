// Run with Node.js 22.18+ (TypeScript stripping) using node --test.
// This exercise uses synthetic hook events and temporary files only.
import { test } from "node:test"
import assert from "node:assert/strict"
import { mkdtemp, mkdir, readFile, writeFile, rm, readdir } from "node:fs/promises"
import { tmpdir } from "node:os"
import path from "node:path"
import { setImmediate } from "node:timers/promises"
import plugin from "../agent/.opencode/plugins/engagement-hooks.ts"

async function fixture(t, events = []) {
  const root = await mkdtemp(path.join(tmpdir(), "opencode-audit-"))
  const dir = path.join(root, "engagements", "fixture")
  await mkdir(dir, { recursive: true })
  await writeFile(path.join(root, "engagements", ".active"), "engagements/fixture")
  await writeFile(path.join(dir, "scope.json"), JSON.stringify({
    target: "https://example.test", hostname: "example.test",
    scope: ["*.example.test"], status: "in_progress",
    current_phase: "review", phases_completed: [],
  }))
  await writeFile(path.join(dir, "log.md"), "")
  await writeFile(path.join(dir, "findings.md"), "## [FINDING-001] Fixture")
  const old = process.env.ENGAGEMENT_DIR
  delete process.env.ENGAGEMENT_DIR
  const messages = []
  const consoleMethods = ["debug", "info", "warn", "error"]
  const original = Object.fromEntries(consoleMethods.map(key => [key, console[key]]))
  consoleMethods.forEach(key => { console[key] = (message) => messages.push([key, String(message)]) })
  const hooks = new Map()
  let signal
  async function hook(name, fn) {
    assert(!hooks.has(name), "duplicate hook registration")
    hooks.set(name, fn)
    return { dispose: () => hooks.delete(name) }
  }
  const ctx = {
    location: { directory: root },
    session: { hook },
    tool: { hook },
    event: {
      async *subscribe(options) {
        assert.deepEqual(options.types, ["session.created", "session.deleted"])
        signal = options.signal
        for (const event of events) {
          if (signal.aborted) return
          yield event
        }
      },
    },
  }
  let dispose
  t.after(async () => {
    try { if (dispose) await dispose() }
    finally {
      Object.assign(console, original)
      if (old === undefined) delete process.env.ENGAGEMENT_DIR
      else process.env.ENGAGEMENT_DIR = old
      await rm(root, { recursive: true, force: true })
    }
  })
  dispose = await plugin.setup(ctx)
  await setImmediate()
  return {
    root, dir, hooks, messages, dispose, signal,
    log: () => readFile(path.join(dir, "log.md"), "utf8"),
  }
}

test("one auto-discovered plugin definition, no V1 SDK or configured duplicate", async () => {
  assert.equal(plugin.id, "redteam.engagement-hooks")
  assert.equal(typeof plugin.setup, "function")
  const directory = new URL("../agent/.opencode/plugins/", import.meta.url)
  const entries = (await readdir(directory, { withFileTypes: true }))
    .filter(entry => entry.isDirectory() || /\.(ts|js)$/.test(entry.name))
    .map(entry => entry.name)
  assert.deepEqual(entries, ["engagement-hooks.ts"])
  const config = JSON.parse(await readFile(new URL("../agent/.opencode/opencode.json", import.meta.url), "utf8"))
  assert(!Object.hasOwn(config, "plugin"))
  assert(!(config.plugins ?? []).some(entry => entry === "./plugins" || entry?.package === "./plugins"))
})

test("registers and disposes V2 hooks, detects active engagement without subprocesses", async t => {
  const f = await fixture(t, [{ type: "session.created" }])
  // The event stream reads files asynchronously; wait for completion.
  for (let i = 0; i < 100 && !f.messages.some(([, message]) => message.includes("Active engagement found")); i++) {
    await new Promise(resolve => setTimeout(resolve, 5))
  }
  assert.deepEqual([...f.hooks.keys()], ["context", "execute.before", "execute.after"])
  assert(f.messages.some(([, message]) => message.includes("Plugin loaded")))
  assert(f.messages.some(([, message]) => message.includes("Findings: 1 | Log: 0 lines")))
  await f.dispose()
  assert(f.signal.aborted)
  assert.equal(f.hooks.size, 0)
})

test("observes scope warnings without mutating mock tool input", async t => {
  const f = await fixture(t)
  f.hooks.get("context")({ sessionID: "s1", agent: "reviewer" })
  const event = { tool: "shell", sessionID: "s1", input: { command: "printf https://outside.test" } }
  const snapshot = structuredClone(event)
  await f.hooks.get("execute.before")(event)
  assert.deepEqual(event, snapshot)
  assert(f.messages.some(([level, message]) => level === "warn" && message.includes("OUT OF SCOPE") && message.includes("reviewer")))
  const count = f.messages.length
  await f.hooks.get("execute.before")({ tool: "shell", input: { command: "printf https://sub.example.test" } })
  assert.equal(f.messages.length, count)
})

test("logs shell results, deduplicates by call, preserves separate sessions", async t => {
  const f = await fixture(t)
  f.hooks.get("context")({ sessionID: "s1", agent: "reviewer" })
  f.hooks.get("context")({ sessionID: "s2", agent: "writer" })
  const after = f.hooks.get("execute.after")
  const event = {
    sessionID: "s1", callID: "c1", tool: "shell",
    input: { command: "printf fixture" }, status: "completed", result: { output: "fixture" },
  }
  await after(event)
  await after(event)
  await after({ ...event, sessionID: "s2", callID: "c2", result: { output: "other fixture" } })
  await after({ ...event, callID: "c3", status: "error", error: { message: "fixture failure" } })
  await after({ ...event, callID: "c4", tool: "read" })
  await after({ ...event, callID: "c5", input: { command: "ls" + " fixture" } })
  const log = await f.log()
  assert.equal((log.match(/— Bash/g) || []).length, 3)
  assert.match(log, /reviewer — Bash/)
  assert.match(log, /writer — Bash/)
  assert.match(log, /fixture failure/)
})

test("direct log edits warn and non-shell tool events do not append", async t => {
  const f = await fixture(t)
  await f.hooks.get("execute.after")({
    tool: "edit", status: "completed", input: { filePath: "engagements/fixture/log.md" },
  })
  assert(f.messages.some(([level, message]) => level === "warn" && message.includes("modified directly")))
  assert.equal(await f.log(), "")
})
