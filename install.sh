#!/bin/bash
# install.sh — RedTeam Agent installation script
#
# Usage:
#   ./install.sh opencode [target_dir]           Install for OpenCode
#   ./install.sh --core-only opencode [target_dir] Copy runtime without tool installation
#   ./install.sh claude [target_dir]             Install for Claude Code
#   ./install.sh codex [target_dir]              Install for Codex
#   ./install.sh docker [target_dir]             Install Docker all-in-one runtime
#   ./install.sh --dry-run opencode              Validate without writing
#   bash <(curl -fsSL URL) opencode ~/my-agent   Auto-clone and install
#
# Supported platforms: macOS and Linux only.
# Windows is intentionally unsupported because the runtime depends on Unix-first
# tooling and Docker workflows that are not maintained for native PowerShell.
#
# target_dir defaults to ~/redteam-agent if not specified.
# Each product gets ONLY its own files — no cross-product contamination.
set -e

show_help() {
  echo "Usage: $0 [--dry-run] [--force] [--core-only] <opencode|claude|codex|docker> [target_dir]"
  echo ""
  echo "  opencode  — Install for OpenCode (source files, no build needed)"
  echo "  claude    — Install for Claude Code (generates .claude/agents + commands)"
  echo "  codex     — Install for Codex (generates .codex/agents)"
  echo "  docker    — Install the all-in-one Docker runtime with generated run.sh"
  echo ""
  echo "Options:"
  echo "  --dry-run    Validate install steps without writing files"
  echo "  --force      Force rebuild of product-related Docker images"
  echo "  --core-only  OpenCode only: copy runtime without Docker/tool setup or verification"
  echo "  -h, --help   Show this help and exit"
  echo ""
  echo "  Supported platforms: macOS, Linux"
  echo "  Windows / PowerShell: not supported"
  echo ""
  echo "  target_dir defaults to ~/redteam-agent"
}

# ============================================
# Parse arguments
# ============================================
DRY_RUN=false
FORCE_REBUILD=false
CORE_ONLY=false
PRODUCT=""
TARGET_DIR=""
SKIP_PREREQ_CHECKS="${REDTEAM_SKIP_PREREQ_CHECKS:-0}"
SKIP_DOCKER_IMAGE_CHECKS="${REDTEAM_SKIP_DOCKER_IMAGE_CHECKS:-0}"

for arg in "$@"; do
  case "$arg" in
    --dry-run) DRY_RUN=true ;;
    --force) FORCE_REBUILD=true ;;
    --core-only) CORE_ONLY=true ;;
    -h|--help) show_help; exit 0 ;;
    --*) echo "Unknown option: $arg" >&2; exit 2 ;;
    opencode|claude|codex|docker) PRODUCT="$arg" ;;
    *) [ -z "$TARGET_DIR" ] && TARGET_DIR="$arg" ;;
  esac
done

if [ -z "$PRODUCT" ]; then
  show_help
  exit 1
fi

if $CORE_ONLY && [ "$PRODUCT" != "opencode" ]; then
  echo "--core-only is supported only for OpenCode." >&2
  exit 2
fi
if $CORE_ONLY && $FORCE_REBUILD; then
  echo "--core-only cannot be combined with --force." >&2
  exit 2
fi

REPO_URL="https://github.com/rasinfosec/RedteamAgent.git"
INSTALL_DIR="${TARGET_DIR:-${REDTEAM_DIR:-$HOME/redteam-agent}}"
REPO_ROOT=""

echo ""
if $DRY_RUN; then
echo "╔══════════════════════════════════════════════════════════════╗"
echo "║   RedTeam Agent — DRY RUN ($PRODUCT)                        ║"
echo "╚══════════════════════════════════════════════════════════════╝"
else
echo "╔══════════════════════════════════════════════════════════════╗"
echo "║   RedTeam Agent — Install for $PRODUCT                      ║"
echo "╚══════════════════════════════════════════════════════════════╝"
fi
echo ""

# Colors
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m'

ok()   { echo -e "  ${GREEN}[OK]${NC} $1"; }
fail() { echo -e "  ${RED}[FAIL]${NC} $1"; }
warn() { echo -e "  ${YELLOW}[WARN]${NC} $1"; }
info() { echo -e "  ${BLUE}[INFO]${NC} $1"; }

ERRORS=0
NATIVE_DOCKER_PLATFORM=""
OPTIONAL_MSF_SUPPORTED=false

# Normalize the Docker daemon's Linux CPU architecture, not the macOS client CPU.
normalize_docker_platform() {
    case "$1" in
        linux/aarch64|linux/arm64|linux/arm64/v8) printf '%s\n' linux/arm64 ;;
        linux/x86_64|linux/amd64) printf '%s\n' linux/amd64 ;;
        *) return 1 ;;
    esac
}

native_image_exists() {
    local image_platform
    if ! image_platform="$(docker image inspect --format '{{.Os}}/{{.Architecture}}' "$1" 2>/dev/null)"; then
        return 1
    fi
    if ! image_platform="$(normalize_docker_platform "$image_platform")"; then
        return 1
    fi
    [ "$image_platform" = "$NATIVE_DOCKER_PLATFORM" ]
}

run_build() {
    "$@"
}

# Determine source directory
SOURCE_DIR=""
if [ -d "agent/.opencode" ]; then
    SOURCE_DIR="$(pwd)/agent"
    info "Found agent/ in current directory"
elif [ -f ".opencode/opencode.json" ] && [ -d "skills" ]; then
    SOURCE_DIR="$(pwd)"
    info "Running from agent directory"
else
    REDTEAM_REF="${REDTEAM_REF:-master}"
    # A dry run must not download or remove files.
    if $DRY_RUN; then
        info "[DRY RUN] Would clone $REPO_URL at ref '$REDTEAM_REF'."
        info "Run from a checkout of the fork to validate local files without downloading."
        exit 0
    fi
    CLONE_DIR="$(mktemp -d "${TMPDIR:-/tmp}/redteam-agent-src.XXXXXXXX")"
    trap 'rm -rf -- "$CLONE_DIR"' EXIT
    echo "Not in project directory. Cloning ref '$REDTEAM_REF' to a temporary directory ..."
    git clone --depth 1 --branch "$REDTEAM_REF" "$REPO_URL" "$CLONE_DIR"
    SOURCE_DIR="$CLONE_DIR/agent"
    echo "Working from: $SOURCE_DIR"
    echo ""
fi

OPENCODE_JSON="$SOURCE_DIR/.opencode/opencode.json"
TXT_DIR="$SOURCE_DIR/.opencode/prompts/agents"
REPO_ROOT="$(cd "$SOURCE_DIR/.." && pwd)"

# Never overwrite the active source tree when installing a runtime.
if [ -d "$INSTALL_DIR" ]; then
    DEST_REAL="$(cd "$INSTALL_DIR" && pwd -P)"
    if [ "$DEST_REAL" = "$(cd "$SOURCE_DIR" && pwd -P)" ] || [ "$DEST_REAL" = "$(cd "$REPO_ROOT" && pwd -P)" ]; then
        fail "Choose a separate install directory, not the source checkout."
        exit 1
    fi
fi

# ============================================
# Step 1: Check prerequisites
# ============================================
echo "Step 1: Checking prerequisites..."
echo ""

if [ "$SKIP_PREREQ_CHECKS" = "1" ]; then
    warn "Skipping prerequisite checks (REDTEAM_SKIP_PREREQ_CHECKS=1)"
else
# Docker is not required for a core-only installation.
if $CORE_ONLY; then
    info "Core-only: no Docker prerequisite"
else
if command -v docker >/dev/null 2>&1; then
    ok "Docker: $(docker --version 2>&1 | head -1)"
else
    fail "Docker is not installed"
    ERRORS=$((ERRORS + 1))
fi

if docker info >/dev/null 2>&1; then
    ok "Docker daemon is running"
else
    fail "Docker daemon is not running"
    ERRORS=$((ERRORS + 1))
fi

fi  # Docker prerequisites

# Product-specific CLI check
case "$PRODUCT" in
  opencode)
    if command -v opencode >/dev/null 2>&1; then
        ok "OpenCode: $(opencode --version 2>&1 | head -1)"
    else
        fail "OpenCode not installed (npm install -g opencode-ai)"
        ERRORS=$((ERRORS + 1))
    fi ;;
  claude)
    if command -v claude >/dev/null 2>&1; then
        ok "Claude Code: $(claude --version 2>&1 | head -1)"
    else
        fail "Claude Code not installed"
        ERRORS=$((ERRORS + 1))
    fi ;;
  codex)
    if command -v codex >/dev/null 2>&1; then
        ok "Codex: $(codex --version 2>&1 | head -1)"
    else
        fail "Codex not installed"
        ERRORS=$((ERRORS + 1))
    fi ;;
  docker)
    ok "Docker-only install mode"
    ;;
esac

# Common tools
if [ "$PRODUCT" != "docker" ]; then
  for tool in curl jq sqlite3 python3 git; do
    if command -v "$tool" >/dev/null 2>&1; then
      ok "$tool"
    else
      fail "$tool not installed"
      ERRORS=$((ERRORS + 1))
    fi
  done
fi

echo ""
if [ $ERRORS -gt 0 ]; then
    fail "$ERRORS prerequisite(s) missing."
    exit 1
fi
ok "All prerequisites satisfied"
fi

# Select the native Docker platform before copying files or building images.
# Core-only and dry-run installs must not perform image work.
if ! $CORE_ONLY && ! $DRY_RUN; then
    if [ "$SKIP_DOCKER_IMAGE_CHECKS" = "1" ]; then
        # The all-in-one build sets this flag inside its container. There may
        # be no Docker daemon there; use the runtime CPU for optional setup only.
        NATIVE_DOCKER_PLATFORM="$(normalize_docker_platform "linux/$(uname -m)" || true)"
        info "Docker image checks skipped; optional setup uses runtime CPU compatibility"
    else
        if ! daemon_platform="$(docker info --format '{{.OSType}}/{{.Architecture}}' 2>/dev/null)" || \
           ! NATIVE_DOCKER_PLATFORM="$(normalize_docker_platform "$daemon_platform")"; then
            fail "Could not determine a supported Linux Docker daemon architecture (ARM64 or AMD64)."
            exit 1
        fi
        if [ -n "${DOCKER_DEFAULT_PLATFORM:-}" ]; then
            if ! requested_platform="$(normalize_docker_platform "$DOCKER_DEFAULT_PLATFORM")" || \
               [ "$requested_platform" != "$NATIVE_DOCKER_PLATFORM" ]; then
                fail "DOCKER_DEFAULT_PLATFORM conflicts with native Docker platform $NATIVE_DOCKER_PLATFORM."
                fail "Review or clear the override before installing; mixed-architecture builds are not automatic."
                exit 1
            fi
        fi
        # Per-process only: do not change the user's shell or Docker Desktop settings.
        export DOCKER_DEFAULT_PLATFORM="$NATIVE_DOCKER_PLATFORM"
        info "Native Docker platform: $NATIVE_DOCKER_PLATFORM"
    fi
    if [ "$NATIVE_DOCKER_PLATFORM" = "linux/amd64" ]; then
        OPTIONAL_MSF_SUPPORTED=true
    elif [ "$PRODUCT" = "opencode" ]; then
        warn "Optional Metasploit image is AMD64-only; skipping optional image and MCP setup on this architecture."
    fi
fi

# Validate the checked-in baseline before touching the target directory.
if $CORE_ONLY; then
    python3 "$SOURCE_DIR/scripts/check_opencode_context.py"
fi

# ============================================
# Step 2: Install product-specific files
# ============================================
echo ""
echo "Step 2: Installing for $PRODUCT to $INSTALL_DIR ..."
echo ""

# --- Helper: build Claude Code agent from .txt source ---
build_claude_agent() {
  local agent="$1" out_dir="$2"
  local txt_file="$TXT_DIR/${agent}.txt"
  [ -f "$txt_file" ] || { echo "  WARN: $txt_file not found" >&2; return; }

  local desc tools="" content
  desc=$(jq -r ".agent[\"$agent\"].description" "$OPENCODE_JSON")
  for perm in read write edit bash glob grep; do
    val=$(jq -r ".agent[\"$agent\"].$perm // false" "$OPENCODE_JSON")
    if [ "$val" = "true" ]; then
      case $perm in
        read) tools="${tools:+$tools, }Read" ;; write) tools="${tools:+$tools, }Write" ;;
        edit) tools="${tools:+$tools, }Edit" ;; bash) tools="${tools:+$tools, }Bash" ;;
        glob) tools="${tools:+$tools, }Glob" ;; grep) tools="${tools:+$tools, }Grep" ;;
      esac
    fi
  done
  content=$(cat "$txt_file")

  mkdir -p "$out_dir"
  cat > "$out_dir/${agent}.md" << MDEOF
---
name: ${agent}
description: ${desc}
tools: ${tools}
---

${content}
MDEOF
  echo "  Built: $agent (.md)"
}

# --- Helper: build Codex agent from .txt source ---
build_codex_agent() {
  local agent="$1" out_dir="$2"
  local txt_file="$TXT_DIR/${agent}.txt"
  [ -f "$txt_file" ] || { echo "  WARN: $txt_file not found" >&2; return; }

  local desc content
  desc=$(jq -r ".agent[\"$agent\"].description" "$OPENCODE_JSON")
  content=$(cat "$txt_file")

  mkdir -p "$out_dir"
  {
    echo "name = \"${agent}\""
    echo "description = \"${desc}\""
    echo ""
    echo "developer_instructions = '''"
    echo "$content"
    echo "'''"
  } > "$out_dir/${agent}.toml"
  echo "  Built: $agent (.toml)"
}

render_operator_prompts() {
  local mode="$1" out_dir="$2"
  "$SOURCE_DIR/scripts/render-operator-prompts.sh" "$mode" "$out_dir"
}

if $DRY_RUN; then
    info "[DRY RUN] Would install to $INSTALL_DIR"
    # Validate sources
    if ! SUBAGENTS="$(jq -r '.agent | to_entries[] | select(.value.mode == "subagent") | .key' "$OPENCODE_JSON")"; then
        fail "Invalid OpenCode configuration"
        exit 1
    fi
    for agent in $SUBAGENTS; do
      if [ -f "$TXT_DIR/${agent}.txt" ]; then
          ok "$agent.txt"
      else
          fail "$agent.txt missing"
          ERRORS=$((ERRORS + 1))
      fi
    done
else
    mkdir -p "$INSTALL_DIR"

    # --- Detect upgrade: clean old installation, preserve engagements ---
    if [ -d "$INSTALL_DIR/skills" ] || [ -d "$INSTALL_DIR/.opencode" ] || [ -d "$INSTALL_DIR/.claude" ] || [ -d "$INSTALL_DIR/.codex" ] || [ -d "$INSTALL_DIR/agent" ] || [ -f "$INSTALL_DIR/run.sh" ]; then
        warn "Existing installation detected in $INSTALL_DIR — upgrading"
        # Preserved paths are not in the removal list; leave them in place.
        # Remove old files
        rm -rf "$INSTALL_DIR/.opencode" "$INSTALL_DIR/.claude" "$INSTALL_DIR/.codex" \
               "$INSTALL_DIR/skills" "$INSTALL_DIR/references" "$INSTALL_DIR/scripts" \
               "$INSTALL_DIR/docker" "$INSTALL_DIR/CLAUDE.md" "$INSTALL_DIR/AGENTS.md" \
               "$INSTALL_DIR/.env.example" "$INSTALL_DIR/agent" "$INSTALL_DIR/run.sh" \
               "$INSTALL_DIR/install.sh"
        # Engagements, .env, auth and state directories remain untouched.
        ok "Old installation cleaned (state + .env preserved)"
    fi

    # --- Product-specific files ---
    case "$PRODUCT" in
      opencode)
        info "Copying shared files..."
        for dir in skills references scripts docker; do
          [ -d "$SOURCE_DIR/$dir" ] && cp -a "$SOURCE_DIR/$dir" "$INSTALL_DIR/"
        done
        mkdir -p "$INSTALL_DIR/engagements"
        ok "Shared files (skills, references, scripts, docker)"
        if [ -f "$SOURCE_DIR/.env.example" ]; then
            if [ -f "$INSTALL_DIR/.env" ]; then
                ok ".env preserved"
            else
                cp "$SOURCE_DIR/.env.example" "$INSTALL_DIR/.env"
                warn "Created $INSTALL_DIR/.env from template — update API keys before using passive recon tools"
            fi
        fi
        info "Installing OpenCode files..."
        cp -a "$SOURCE_DIR/.opencode" "$INSTALL_DIR/"
        if $CORE_ONLY; then
            info "Core-only: skipping tool-specific installation"
        elif $OPTIONAL_MSF_SUPPORTED; then
            bash "$INSTALL_DIR/scripts/install_metasploit_mcp.sh" "$INSTALL_DIR"
        else
            info "Skipping optional AMD64-only Metasploit MCP setup"
        fi
        ok "OpenCode config (.opencode/)"
        # NO .claude/, NO .codex/, NO CLAUDE.md, NO AGENTS.md
        ;;

      claude)
        info "Copying shared files..."
        for dir in skills references scripts docker; do
          [ -d "$SOURCE_DIR/$dir" ] && cp -a "$SOURCE_DIR/$dir" "$INSTALL_DIR/"
        done
        mkdir -p "$INSTALL_DIR/engagements"
        ok "Shared files (skills, references, scripts, docker)"
        if [ -f "$SOURCE_DIR/.env.example" ]; then
            if [ -f "$INSTALL_DIR/.env" ]; then
                ok ".env preserved"
            else
                cp "$SOURCE_DIR/.env.example" "$INSTALL_DIR/.env"
                warn "Created $INSTALL_DIR/.env from template — update API keys before using passive recon tools"
            fi
        fi
        info "Building and installing Claude Code files..."
        # Generate agents
        mkdir -p "$INSTALL_DIR/.claude/agents"
        for agent in $(jq -r '.agent | to_entries[] | select(.value.mode == "subagent") | .key' "$OPENCODE_JSON"); do
          build_claude_agent "$agent" "$INSTALL_DIR/.claude/agents"
        done
        # Copy commands
        mkdir -p "$INSTALL_DIR/.claude/commands"
        cp "$SOURCE_DIR/.opencode/commands/"*.md "$INSTALL_DIR/.claude/commands/"
        ok "Commands ($(ls "$INSTALL_DIR/.claude/commands/"*.md | wc -l | tr -d ' ') files)"
        # Copy settings.json (hooks)
        [ -f "$SOURCE_DIR/.claude/settings.json" ] && cp "$SOURCE_DIR/.claude/settings.json" "$INSTALL_DIR/.claude/"
        ok "settings.json (hooks)"
        # Operator prompt
        render_operator_prompts claude-install "$INSTALL_DIR"
        ok "CLAUDE.md (operator prompt)"
        # NO .opencode/, NO .codex/, NO AGENTS.md
        ;;

      codex)
        info "Copying shared files..."
        for dir in skills references scripts docker; do
          [ -d "$SOURCE_DIR/$dir" ] && cp -a "$SOURCE_DIR/$dir" "$INSTALL_DIR/"
        done
        mkdir -p "$INSTALL_DIR/engagements"
        ok "Shared files (skills, references, scripts, docker)"
        if [ -f "$SOURCE_DIR/.env.example" ]; then
            if [ -f "$INSTALL_DIR/.env" ]; then
                ok ".env preserved"
            else
                cp "$SOURCE_DIR/.env.example" "$INSTALL_DIR/.env"
                warn "Created $INSTALL_DIR/.env from template — update API keys before using passive recon tools"
            fi
        fi
        info "Building and installing Codex files..."
        # Generate agents
        mkdir -p "$INSTALL_DIR/.codex/agents"
        for agent in $(jq -r '.agent | to_entries[] | select(.value.mode == "subagent") | .key' "$OPENCODE_JSON"); do
          build_codex_agent "$agent" "$INSTALL_DIR/.codex/agents"
        done
        ok "Agents ($(ls "$INSTALL_DIR/.codex/agents/"*.toml | wc -l | tr -d ' ') files)"
        # Operator prompt
        render_operator_prompts codex-install "$INSTALL_DIR"
        ok "AGENTS.md (operator prompt)"
        # NO .opencode/, NO .claude/, NO CLAUDE.md
        ;;

      docker)
        info "Installing Docker all-in-one runtime files..."
        (
          cd "$REPO_ROOT"
          git ls-files install.sh agent | while IFS= read -r path; do
            mkdir -p "$INSTALL_DIR/$(dirname "$path")"
            cp "$REPO_ROOT/$path" "$INSTALL_DIR/$path"
          done
        )
        cp "$REPO_ROOT/agent/docker/redteam-allinone/run.sh.tpl" "$INSTALL_DIR/run.sh"
        chmod +x "$INSTALL_DIR/run.sh"
        cp "$INSTALL_DIR/agent/docker/redteam-allinone/.env.example" "$INSTALL_DIR/.env.example"
        if [ -f "$INSTALL_DIR/.env" ]; then
            ok ".env preserved"
        else
            cp "$INSTALL_DIR/.env.example" "$INSTALL_DIR/.env"
            warn "Created $INSTALL_DIR/.env from Docker template — update API keys before running ./run.sh"
        fi
        mkdir -p "$INSTALL_DIR/workspace" \
                 "$INSTALL_DIR/opencode-home" \
                 "$INSTALL_DIR/opencode-config" \
                 "$INSTALL_DIR/opencode-state"
        ok "Docker runtime files (agent/, run.sh, .env)"
        ;;
    esac

    # Set permissions
    if [ -d "$INSTALL_DIR/scripts" ]; then
        chmod +x "$INSTALL_DIR/scripts/"*.sh "$INSTALL_DIR/scripts/lib/"*.sh "$INSTALL_DIR/scripts/hooks/"*.sh 2>/dev/null || true
        ok "Script permissions set"
    fi
fi

# ============================================
# Step 3: Build Docker images
# ============================================
echo ""
echo "Step 3: Building Docker images..."
echo ""

$DRY_RUN || cd "$INSTALL_DIR"

if $CORE_ONLY; then
    info "Core-only: skipping Docker image build"
elif $DRY_RUN; then
    info "[DRY RUN] Would build Docker images if missing — skipping"
elif [ "$SKIP_DOCKER_IMAGE_CHECKS" = "1" ]; then
    warn "Skipping Docker image build/verification (REDTEAM_SKIP_DOCKER_IMAGE_CHECKS=1)"
else
    if [ "$PRODUCT" = "docker" ]; then
        if $FORCE_REBUILD; then
            info "Force rebuilding redteam-allinone..."
            if run_build docker build --pull --no-cache -t redteam-allinone:latest -f agent/docker/redteam-allinone/Dockerfile .; then
                ok "redteam-allinone"
            else
                fail "Failed to build redteam-allinone"; ERRORS=$((ERRORS + 1))
            fi
        elif native_image_exists redteam-allinone:latest; then
            ok "redteam-allinone (already exists)"
        else
            info "Building redteam-allinone (this may take several minutes)..."
            if run_build docker build -t redteam-allinone:latest -f agent/docker/redteam-allinone/Dockerfile .; then
                ok "redteam-allinone"
            else
                fail "Failed to build redteam-allinone"; ERRORS=$((ERRORS + 1))
            fi
        fi
    else
    # Only build/pull images that don't already exist
    if $FORCE_REBUILD; then
        info "Force pulling projectdiscovery/katana:latest..."
        if run_build docker pull projectdiscovery/katana:latest; then
            ok "Katana image"
        else
            fail "Failed to pull Katana"; ERRORS=$((ERRORS + 1))
        fi
    elif native_image_exists projectdiscovery/katana:latest; then
        ok "Katana image (already exists)"
    else
        info "Pulling projectdiscovery/katana:latest..."
        if run_build docker pull projectdiscovery/katana:latest; then
            ok "Katana image"
        else
            fail "Failed to pull Katana"; ERRORS=$((ERRORS + 1))
        fi
    fi

    if $FORCE_REBUILD; then
        info "Force rebuilding kali-redteam (this may take several minutes)..."
        if cd docker && run_build docker compose build --no-cache kali-redteam; then
            cd ..; ok "kali-redteam"
        else
            cd ..; fail "Failed to build kali-redteam"; ERRORS=$((ERRORS + 1))
        fi
    elif native_image_exists kali-redteam:latest; then
        ok "kali-redteam (already exists)"
    else
        info "Building kali-redteam (this may take several minutes)..."
        if cd docker && run_build docker compose build kali-redteam; then
            cd ..; ok "kali-redteam"
        else
            cd ..; fail "Failed to build kali-redteam"; ERRORS=$((ERRORS + 1))
        fi
    fi

    if $FORCE_REBUILD; then
        info "Force rebuilding redteam-proxy..."
        if cd docker && run_build docker compose build --no-cache mitmproxy; then
            cd ..; ok "redteam-proxy"
        else
            cd ..; fail "Failed to build redteam-proxy"; ERRORS=$((ERRORS + 1))
        fi
    elif native_image_exists redteam-proxy:latest; then
        ok "redteam-proxy (already exists)"
    else
        info "Building redteam-proxy..."
        if cd docker && run_build docker compose build mitmproxy; then
            cd ..; ok "redteam-proxy"
        else
            cd ..; fail "Failed to build redteam-proxy"; ERRORS=$((ERRORS + 1))
        fi
    fi

    if [ "$PRODUCT" = "opencode" ] && $OPTIONAL_MSF_SUPPORTED; then
        if $FORCE_REBUILD; then
            info "Force rebuilding redteam-metasploit..."
            if cd docker && run_build docker compose build --no-cache metasploit; then
                cd ..; ok "redteam-metasploit"
            else
                cd ..; fail "Failed to build redteam-metasploit"; ERRORS=$((ERRORS + 1))
            fi
        elif native_image_exists redteam-metasploit:latest; then
            ok "redteam-metasploit (already exists)"
        else
            info "Building redteam-metasploit..."
            if cd docker && run_build docker compose build metasploit; then
                cd ..; ok "redteam-metasploit"
            else
                cd ..; fail "Failed to build redteam-metasploit"; ERRORS=$((ERRORS + 1))
            fi
        fi
    fi
    fi
fi

echo ""
if [ $ERRORS -gt 0 ]; then
    fail "Some images failed to build."
    exit 1
fi

# ============================================
# Step 4: Verify & smoke test
# ============================================
if $CORE_ONLY; then
    echo "Step 4: Core-only: no Docker verification"
    if ! $DRY_RUN; then
        python3 "$INSTALL_DIR/scripts/check_opencode_context.py"
    fi
elif $DRY_RUN; then
    echo "Step 4: [DRY RUN] Skipping verification"
elif [ "$SKIP_DOCKER_IMAGE_CHECKS" = "1" ]; then
    echo "Step 4: Skipping verification (REDTEAM_SKIP_DOCKER_IMAGE_CHECKS=1)"
else
    echo "Step 4: Verification..."
    echo ""

    if [ "$PRODUCT" = "docker" ]; then
        if native_image_exists redteam-allinone:latest &&
           docker run --rm redteam-allinone:latest opencode --version >/dev/null 2>&1; then
            ok "redteam-allinone runtime verified"
        else
            fail "redteam-allinone runtime verification failed"
            exit 1
        fi
    else
        source scripts/lib/container.sh 2>/dev/null
        if ! check_images; then
            fail "Image verification failed"
            exit 1
        fi
        for image in kali-redteam:latest redteam-proxy:latest projectdiscovery/katana:latest; do
            if ! native_image_exists "$image"; then
                fail "Image $image is missing or is not $NATIVE_DOCKER_PLATFORM"
                exit 1
            fi
        done
        if [ "$PRODUCT" = "opencode" ] && $OPTIONAL_MSF_SUPPORTED; then
            if ! native_image_exists redteam-metasploit:latest; then
                fail "Optional image redteam-metasploit:latest is missing or not native AMD64"
                exit 1
            fi
            ok "All 4 images verified ($NATIVE_DOCKER_PLATFORM)"
        else
            ok "All 3 core images verified ($NATIVE_DOCKER_PLATFORM)"
        fi

        SMOKE_DIR="$(mktemp -d "${TMPDIR:-/tmp}/redteam-test.XXXXXXXX")"
        export ENGAGEMENT_DIR="$SMOKE_DIR"
        if run_tool echo "ok" >/dev/null 2>&1; then
            ok "run_tool: container execution works"
        else
            fail "run_tool failed"; ERRORS=$((ERRORS + 1))
        fi
        rm -rf -- "$SMOKE_DIR"
    fi
fi

# ============================================
# Done
# ============================================
echo ""
echo "════════════════════════════════════════════════════════════════"
if [ $ERRORS -gt 0 ]; then
    echo -e "${RED}Installation completed with $ERRORS error(s).${NC}"
    exit 1
fi

if $DRY_RUN; then
    echo -e "${GREEN}Dry run complete! (${PRODUCT})${NC}"
else
    echo -e "${GREEN}Installation complete! (${PRODUCT})${NC}"
fi
echo ""
if $DRY_RUN; then
    echo "  Target: $INSTALL_DIR"
else
    echo "  Installed to: $INSTALL_DIR"
fi
echo "  Product: $PRODUCT"
echo ""
if [ -f "$INSTALL_DIR/.env" ]; then
    echo "  Config:"
    echo "    Edit $INSTALL_DIR/.env and add any API keys you want to use"
    echo ""
fi

case "$PRODUCT" in
  opencode)
    echo "  Start:"
    echo "    cd $INSTALL_DIR && opencode"
    if $CORE_ONLY; then
        echo "    Review the effective configuration and permissions before starting OpenCode."
        echo "    No active integrations were installed or verified."
    fi
    ;;
  claude)
    echo "  Start:"
    echo "    cd $INSTALL_DIR && claude"
    echo "    /engage http://your-ctf-target:port"
    ;;
  codex)
    echo "  Start:"
    echo "    cd $INSTALL_DIR && codex"
    echo "    engage http://your-ctf-target:port"
    ;;
  docker)
    echo "  Start:"
    echo "    cd $INSTALL_DIR && ./run.sh"
    echo "    # Optional reset: ./run.sh --reset"
    ;;
esac
echo ""

# Show installed file summary
echo "  Files installed:"
case "$PRODUCT" in
  opencode) echo "    .opencode/  skills/  references/  scripts/  docker/" ;;
  claude)   echo "    .claude/    skills/  references/  scripts/  docker/  CLAUDE.md" ;;
  codex)    echo "    .codex/     skills/  references/  scripts/  docker/  AGENTS.md" ;;
  docker)   echo "    agent/  run.sh  .env  workspace/  opencode-home/  opencode-config/  opencode-state/" ;;
esac
echo ""
