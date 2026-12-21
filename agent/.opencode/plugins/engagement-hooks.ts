/**
 * OpenCode V2 engagement audit plugin.
 * Observes local session/tool events for scope warnings and audit logging.
 * It does not register tools, execute commands, or alter tool permissions.
 */
import { appendFile, readFile, readdir, stat } from "node:fs/promises"
import path from "node:path"

interface ScopeJson {
  target: string
  hostname: string
  port: number
  scope: string[]
  mode: string
  status: string
  start_time: string
  phases_completed: string[]
  current_phase: string
}

/** Minimal structural view of the V2 hook context; no V1 SDK dependency. */
type ToolEvent = {
  tool: string
  sessionID?: string
  callID?: string
  agent?: string
  input?: Record<string, unknown>
  status?: string
  result?: unknown
  error?: { message?: string }
}
type SessionContext = { sessionID: string; agent: string }
type ServerEvent = { type: string; location?: { directory?: string }; data?: Record<string, unknown> }
type Registration = { dispose: () => Promise<void> | void }
type PluginContext = {
  location: { directory: string }
  session: { hook: (name: "context", callback: (event: SessionContext) => void) => Promise<Registration> }
  tool: { hook: (name: "execute.before" | "execute.after", callback: (event: ToolEvent) => Promise<void>) => Promise<Registration> }
  event: { subscribe: (options: { types: string[]; signal: AbortSignal }) => AsyncIterable<ServerEvent> }
}

async function setup(ctx: PluginContext) {
  const root = ctx.location.directory
  const log = (level: "debug" | "info" | "warn" | "error", message: string) =>
    console[level](message)

  const agents = new Map<string, string>()
  const logged = new Map<string, number>()

  /** Localhost / loopback addresses — always allowed regardless of scope. */
  const LOCALHOST = new Set(["localhost", "127.0.0.1", "0.0.0.0", "::1"])

  const scopeEntries = (scope: ScopeJson | null): string[] => {
    if (!scope) return []
    return [...new Set([scope.hostname, ...(Array.isArray(scope.scope) ? scope.scope : [])].filter((entry) => typeof entry === "string" && entry.length > 0))]
  }

  const validEngagementDir = async (candidate: string | null | undefined): Promise<string | null> => {
    if (!candidate) return null
    try {
      const info = await stat(candidate)
      return info.isDirectory() ? candidate : null
    } catch {
      return null
    }
  }

  const canonicalEngagementDir = async (candidate: string | null | undefined): Promise<string | null> => {
    if (!candidate) return null
    const resolved = path.isAbsolute(candidate) ? candidate : path.join(root, candidate)
    return validEngagementDir(resolved)
  }

  /**
   * Resolve engagement directory using the same precedence as shell helpers:
   * ENGAGEMENT_DIR env -> engagements/.active -> most recent engagements/* directory.
   */
  const resolveEngagementDir = async (): Promise<string | null> => {
    const envDir = await canonicalEngagementDir(process.env.ENGAGEMENT_DIR)
    if (envDir) return envDir

    const engagementsDir = path.join(root, "engagements")
    try {
      const activePath = path.join(engagementsDir, ".active")
      const active = (await readFile(activePath, "utf8")).trim()
      const activeDir = await canonicalEngagementDir(active)
      if (activeDir) return activeDir
    } catch {
      // no active engagement marker
    }

    try {
      const entries = await readdir(engagementsDir, { withFileTypes: true })
      const engagementDirs = entries
        .filter((entry) => entry.isDirectory())
        .map((entry) => path.join(engagementsDir, entry.name))
        .sort()
        .reverse()
      return engagementDirs[0] || null
    } catch {
      // No engagement directories found
    }
    return null
  }

  /**
   * Read and parse scope.json from an engagement directory.
   */
  const readScope = async (engagementDir: string): Promise<ScopeJson | null> => {
    try {
      const content = await readFile(path.join(engagementDir, "scope.json"), "utf8")
      return JSON.parse(content)
    } catch {
      return null
    }
  }

  /**
   * Extract URLs, hostnames, and IP addresses from a command string.
   * This is best-effort heuristic, not a security boundary.
   */
  const extractHostnames = (command: string): string[] => {
    const hosts: string[] = []

    // Match URLs like http://example.com or https://sub.example.com:8080/path
    const urlPattern = /https?:\/\/([a-zA-Z0-9._-]+(?::\d+)?)/g
    let match: RegExpExecArray | null
    while ((match = urlPattern.exec(command)) !== null) {
      hosts.push(match[1].replace(/:\d+$/, ""))
    }

    // Match bare hostnames after common tool names
    const toolTargetPattern = /(?:curl|wget|nmap|nikto|gobuster|ffuf|sqlmap|nuclei|httpx|dig|host|whois|nc|netcat)\s+(?:-[^\s]+\s+)*([a-zA-Z0-9][-a-zA-Z0-9.]*\.[a-zA-Z]{2,})/g
    while ((match = toolTargetPattern.exec(command)) !== null) {
      hosts.push(match[1])
    }

    // Match bare IP addresses (e.g., nmap 10.0.0.1, curl 192.168.1.1)
    const ipPattern = /\b(\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3})\b/g
    while ((match = ipPattern.exec(command)) !== null) {
      hosts.push(match[1])
    }

    return [...new Set(hosts)]
  }

  /**
   * Check if a hostname matches any scope entry (supports wildcard prefixes).
   */
  const isInScope = (hostname: string, scopeList: string[]): boolean => {
    // Always allow localhost / loopback
    if (LOCALHOST.has(hostname)) return true

    return scopeList.some((entry) => {
      if (entry.startsWith("*.")) {
        const domain = entry.slice(2)
        return hostname === domain || hostname.endsWith(`.${domain}`)
      }
      return hostname === entry
    })
  }

  /**
   * Truncate a string to a maximum length, appending "..." if truncated.
   */
  const truncate = (str: string, maxLen: number): string => {
    if (str.length <= maxLen) return str
    return str.slice(0, maxLen) + "..."
  }

  const readText = async (file: string): Promise<string> => {
    try { return await readFile(file, "utf8") } catch { return "" }
  }

  const describeEngagement = async () => {
    const engagementDir = await resolveEngagementDir()
    if (!engagementDir) {
      log("info", "[Engagement] No active engagement found")
      return
    }
    const scope = await readScope(engagementDir)
    if (!scope || scope.status !== "in_progress") return

    const logContent = await readText(path.join(engagementDir, "log.md"))
    const findingsContent = await readText(path.join(engagementDir, "findings.md"))
    const logLines = logContent.trim() ? logContent.trim().split("\n").length : 0
    const findingCount = (findingsContent.match(/^## \[FINDING-/gm) || []).length
    log("warn",
      `[Engagement] Active engagement found: ${scope.target}\n` +
      `  Phase: ${scope.current_phase} | Completed: ${(Array.isArray(scope.phases_completed) ? scope.phases_completed : []).join(", ") || "none"}\n` +
      `  Findings: ${findingCount} | Log: ${logLines} lines`
    )
    // V2 has no V1 Bun shell helper. Keep the banner read-only:
    // the plugin does not launch a dispatcher just to display queue statistics.
  }

  const isShell = (event: ToolEvent) => event.tool === "shell" || event.tool === "bash"
  const commandOf = (event: ToolEvent) =>
    typeof event.input?.command === "string" ? event.input.command : ""
  const agentOf = (event: ToolEvent) =>
    event.agent || (event.sessionID ? agents.get(event.sessionID) : undefined) || "unknown"

  const before = async (event: ToolEvent) => {
    if (!isShell(event)) return
    const command = commandOf(event)
    if (!command) return
    const hostnames = extractHostnames(command)
    if (!hostnames.length) return
    const engagementDir = await resolveEngagementDir()
    if (!engagementDir) return
    const scope = await readScope(engagementDir)
    const allowedEntries = scopeEntries(scope)
    if (!scope || !allowedEntries.length) return
    for (const hostname of hostnames) {
      if (!isInScope(hostname, allowedEntries)) {
        log("warn",
          `[Engagement] OUT OF SCOPE: "${hostname}" does not match any scope entry ` +
          `[${allowedEntries.join(", ")}]. Agent: ${agentOf(event)}. Verify this is intentional.`
        )
      }
    }
  }

  const after = async (event: ToolEvent) => {
    // The V1 file.edited event is no longer exposed in V2. Observe direct
    // file edit/write calls instead, without altering their contents.
    if (event.status === "completed" && ["edit", "write", "patch"].includes(event.tool)) {
      const editedPath = event.input?.filePath ?? event.input?.path
      if (typeof editedPath === "string" && path.basename(editedPath) === "log.md") {
        log("warn", `[Engagement] Engagement log was modified directly: ${editedPath}. Manual edits may cause inconsistencies.`)
      }
    }

    if (!isShell(event) || !["completed", "error"].includes(event.status || "")) return
    const command = commandOf(event)
    if (!command || /^(cat |ls |git |echo |test |\[|pwd)/.test(command)) return

    // Preserve short-window deduplication but distinguish independent sessions
    // and tool-call IDs when V2 provides them.
    const now = Date.now()
    for (const [key, timestamp] of logged) {
      if (now - timestamp >= 3000) logged.delete(key)
    }
    const key = JSON.stringify([event.sessionID ?? "", event.callID ?? command])
    if (logged.has(key)) return
    logged.set(key, now)

    let engagementDir = await resolveEngagementDir()
    const engMatch = command.match(/engagements\/[^\s"'\/]+/)
    if (engMatch) {
      const candidateDir = path.resolve(root, engMatch[0])
      if (path.dirname(candidateDir) === path.resolve(root, "engagements")) {
        try {
          await stat(path.join(candidateDir, "log.md"))
          engagementDir = candidateDir
        } catch { /* use the active engagement instead */ }
      }
    }
    if (!engagementDir) return

    const result = event.result
    const outputStr = event.status === "error"
      ? String(event.error?.message || "Tool failed")
      : typeof result === "string" ? result
      : result && typeof result === "object" && "output" in result && typeof result.output === "string"
        ? result.output
        : result == null ? "" : JSON.stringify(result)
    const timestamp = new Date().toISOString().replace(/\.\d{3}Z$/, "Z")
    const summary = truncate(outputStr.trim(), 500)
    const entry = [
      "",
      `## [${timestamp}] ${agentOf(event)} — Bash`,
      `**Command**: \`${truncate(command, 200)}\``,
      summary ? `**Output**: ${summary}` : "*No output*",
      "",
    ].join("\n")
    try {
      await appendFile(path.join(engagementDir, "log.md"), entry)
      log("debug", `[Engagement] Logged command to ${engagementDir}/log.md`)
    } catch (err) {
      log("warn", `[Engagement] Failed to append to log.md: ${err}`)
      logged.delete(key)
    }
  }

  // Best-effort auditing must not transform or execute the tool call.
  const observe = (name: string, fn: (event: ToolEvent) => Promise<void>) =>
    async (event: ToolEvent) => {
      try { await fn(event) }
      catch (err) { log("warn", `[Engagement] ${name} audit failed: ${err}`) }
    }

  const registrations: Registration[] = []
  const controller = new AbortController()
  const cleanup = async () => {
    controller.abort()
    for (const registration of registrations.reverse()) {
      try { await registration.dispose() } catch (err) {
        log("warn", `[Engagement] Hook cleanup failed: ${err}`)
      }
    }
    registrations.length = 0
    agents.clear()
    logged.clear()
  }
  try {
    registrations.push(await ctx.session.hook("context", (event) => {
      if (event.sessionID && event.agent) agents.set(event.sessionID, event.agent)
    }))
    registrations.push(await ctx.tool.hook("execute.before", observe("scope", before)))
    registrations.push(await ctx.tool.hook("execute.after", observe("logging", after)))
  } catch (err) {
    await cleanup()
    throw err
  }
  log("info", "[Engagement] Plugin loaded")
  void (async () => {
    try {
      for await (const event of ctx.event.subscribe({
        types: ["session.created", "session.deleted"],
        signal: controller.signal,
      })) {
        if (controller.signal.aborted) break
        if (event.location?.directory && path.resolve(event.location.directory) !== path.resolve(root)) continue
        if (event.type === "session.created") await describeEngagement()
        if (event.type === "session.deleted" && typeof event.data?.sessionID === "string") {
          agents.delete(event.data.sessionID)
        }
      }
    } catch (err) {
      if (!controller.signal.aborted) log("warn", `[Engagement] Event subscription failed: ${err}`)
    }
  })()
  return cleanup
}

// V2 reads the default definition's id and setup. Auto-discovered directly
// from .opencode/plugins; no second entry point or legacy SDK is required.
export default { id: "redteam.engagement-hooks", setup }
