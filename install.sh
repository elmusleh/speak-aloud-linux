#!/bin/bash

# ─────────────────────────────────────────────
#  Speak a Loud Universal — Installer
# ─────────────────────────────────────────────

set -e

BOLD="\033[1m"
GREEN="\033[1;32m"
YELLOW="\033[1;33m"
CYAN="\033[1;36m"
RESET="\033[0m"

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

echo ""
echo -e "${CYAN}${BOLD}╔══════════════════════════════════════════════════╗${RESET}"
echo -e "${CYAN}${BOLD}║   Speak a Loud Universal — One-Click Installer   ║${RESET}"
echo -e "${CYAN}${BOLD}╚══════════════════════════════════════════════════╝${RESET}"
echo ""

# ── Step 1: System packages ──────────────────
echo -e "${BOLD}[1/7] Installing system dependencies...${RESET}"
sudo apt update -qq

# Check if mpv is already installed
if command -v mpv &> /dev/null; then
    echo -e "${GREEN}✓ mpv already installed${RESET}"
    MPV_INSTALL=""
else
    echo -e "${YELLOW}mpv not found, will install${RESET}"
    MPV_INSTALL="mpv"
fi

# Install packages with validation (libmpv2 enables single-process in-process playback inside tts-daemon)
PACKAGES=(pipx xsel yad socat wl-clipboard tesseract-ocr python3-pil python3-pip python3-pyqt6 python3-pyqt6.qtsvg file libmpv2)
[ -n "$MPV_INSTALL" ] && PACKAGES+=("$MPV_INSTALL")
echo "Installing packages: ${PACKAGES[*]}"

if sudo apt install -y "${PACKAGES[@]}"; then
    echo -e "${GREEN}✓ System packages installed successfully${RESET}"
else
    echo -e "${YELLOW}⚠ Some packages may have failed to install${RESET}"
    # Check critical packages
    MISSING_CRITICAL=""
    for pkg in pipx mpv xsel; do
        if ! command -v "$pkg" &>/dev/null; then
            MISSING_CRITICAL="$MISSING_CRITICAL $pkg"
        fi
    done
    if [ -n "$MISSING_CRITICAL" ]; then
        echo -e "${YELLOW}⚠ Critical packages missing:$MISSING_CRITICAL${RESET}"
        echo -e "Please install them manually: ${CYAN}sudo apt install$MISSING_CRITICAL${RESET}"
    fi
fi

# ── Step 2: edge-tts ─────────────────────────
echo -e "${BOLD}[2/6] Installing Python packages...${RESET}"
pipx ensurepath --force > /dev/null 2>&1
export PATH="$HOME/.local/bin:$PATH"
pipx install 'edge-tts>=7.3.1' 2>/dev/null || pipx upgrade edge-tts

# Verify edge-tts is actually callable
if command -v edge-tts &>/dev/null; then
    echo -e "${GREEN}✓ edge-tts ready${RESET}"
else
    echo -e "${YELLOW}⚠ edge-tts not in PATH. You may need to:${RESET}"
    echo -e "  ${CYAN}source ~/.profile && export PATH=\"\$HOME/.local/bin:\$PATH\"${RESET}"
fi

# Optional: pystray + pynput + langdetect for tray icon, media keys, and language detection
for pkg in pystray pynput langdetect; do
    if ! python3 -c "import $pkg" 2>/dev/null; then
        echo "Installing $pkg..."
        if python3 -m pip install --user "$pkg" 2>/dev/null; then
            echo -e "${GREEN}✓ $pkg installed (user)${RESET}"
        elif python3 -m pip install --break-system-packages "$pkg" 2>/dev/null; then
            echo -e "${GREEN}✓ $pkg installed (system)${RESET}"
        else
            echo -e "${YELLOW}⚠ $pkg install failed — optional feature disabled${RESET}"
        fi
    fi
done
echo ""

# ── Step 3: Config files ─────────────────────
echo -e "${BOLD}[3/6] Setting up config files...${RESET}"
mkdir -p ~/.config/tts_settings

[ ! -f ~/.config/tts_settings/voice ]        && echo "en-US-ChristopherNeural" > ~/.config/tts_settings/voice
[ ! -f ~/.config/tts_settings/arabic_voice ] && echo "ar-SA-HamedNeural"       > ~/.config/tts_settings/arabic_voice
[ ! -f ~/.config/tts_settings/german_voice ] && echo "de-DE-ConradNeural"      > ~/.config/tts_settings/german_voice
[ ! -f ~/.config/tts_settings/rate ]         && echo "+50%"                    > ~/.config/tts_settings/rate
[ ! -f ~/.config/tts_settings/arabic_rate ]  && echo "+30%"                    > ~/.config/tts_settings/arabic_rate
[ ! -f ~/.config/tts_settings/german_rate ]  && echo "+30%"                    > ~/.config/tts_settings/german_rate
[ ! -f ~/.config/tts_settings/global_speed ] && echo "1.0"                     > ~/.config/tts_settings/global_speed
[ ! -f ~/.config/tts_settings/show_floating_player ] && echo "yes"             > ~/.config/tts_settings/show_floating_player
[ ! -f ~/.config/tts_settings/enable_replay ]        && echo "yes"             > ~/.config/tts_settings/enable_replay

echo -e "${GREEN}✓ Config files ready at ~/.config/tts_settings/${RESET}"
echo ""

# ── Step 4: Make scripts executable ──────────
echo -e "${BOLD}[4/7] Setting permissions...${RESET}"
chmod +x "$SCRIPT_DIR/speak.sh"
chmod +x "$SCRIPT_DIR/speak-pause.sh"
chmod +x "$SCRIPT_DIR/speak-stop.sh"
chmod +x "$SCRIPT_DIR/tts-settings"
chmod +x "$SCRIPT_DIR/tts-settings.sh"
chmod +x "$SCRIPT_DIR/tts-settings.py"
chmod +x "$SCRIPT_DIR/tts-daemon.py"
chmod +x "$SCRIPT_DIR/tts_hud.py"
chmod +x "$SCRIPT_DIR/tts_text_processor.py"
chmod +x "$SCRIPT_DIR/tts_synth_worker.py"
chmod +x "$SCRIPT_DIR/tts_ocr.py"
chmod +x "$SCRIPT_DIR/get-selected-text.py"
chmod +x "$SCRIPT_DIR/setup-tts-shortcuts.sh"
chmod +x "$SCRIPT_DIR/speak_aloud_cli.py"
mkdir -p "$HOME/.local/bin" "$SCRIPT_DIR/bin"
ln -sfn "$SCRIPT_DIR/speak_aloud_cli.py" "$HOME/.local/bin/speak-aloud"
if command -v mpv >/dev/null 2>&1; then
    ln -sfn "$(command -v mpv)" "$SCRIPT_DIR/bin/tts-mpv"
fi
python3 "$SCRIPT_DIR/tts_text_processor.py" --sync-settings 2>/dev/null || true
echo -e "${GREEN}✓ Scripts are executable, speak-aloud CLI linked (~/.local/bin/speak-aloud), and settings schema initialized${RESET}"
echo ""

# ── Step 5: Desktop entry & Systemd User Service ────────────────────
echo -e "${BOLD}[5/7] Adding to app menu and systemd user service...${RESET}"
DESKTOP_FILE="$HOME/.local/share/applications/speak-aloud.desktop"
mkdir -p "$HOME/.local/share/applications"
mkdir -p "$HOME/.local/share/icons/hicolor/scalable/apps"
mkdir -p "$HOME/.local/share/icons/hicolor/16x16/apps"
mkdir -p "$HOME/.local/share/icons/hicolor/32x32/apps"
mkdir -p "$HOME/.local/share/icons/hicolor/48x48/apps"
mkdir -p "$HOME/.local/share/icons/hicolor/64x64/apps"
mkdir -p "$HOME/.local/share/icons/hicolor/128x128/apps"
mkdir -p "$HOME/.local/share/icons/hicolor/256x256/apps"

# Generate and install multi-size PNG icons from SVG
python3 "$SCRIPT_DIR/tools/icon_png.py"

# Install all PNG sizes into their matching hicolor directories
for size in 16 32 48 64 128 256; do
    png_src="$SCRIPT_DIR/assets/speak-aloud-${size}x${size}.png"
    png_dst="$HOME/.local/share/icons/hicolor/${size}x${size}/apps/speak-aloud.png"
    if [ -f "$png_src" ]; then
        cp "$png_src" "$png_dst"
        echo -e "  ${GREEN}✓${RESET} Installed ${size}x${size} PNG icon"
    fi
done

# Install the default 48x48 PNG for backward compatibility (as speak-aloud.png)
if [ -f "$SCRIPT_DIR/assets/speak-aloud.png" ]; then
    cp "$SCRIPT_DIR/assets/speak-aloud.png" "$HOME/.local/share/icons/hicolor/48x48/apps/speak-aloud.png"
    echo -e "  ${GREEN}✓${RESET} Installed default 48x48 PNG icon"
fi

# Copy SVG to scalable apps directory
cp "$SCRIPT_DIR/assets/speak-aloud.svg" "$HOME/.local/share/icons/hicolor/scalable/apps/speak-aloud.svg"

# ── Generate desktop entry ───────────────────────────────────────
cat > "$DESKTOP_FILE" <<EOF
[Desktop Entry]
Name=Speak a Loud
Comment=Text-to-Speech settings
Exec=$SCRIPT_DIR/tts-settings
Icon=speak-aloud
StartupWMClass=Speak a Loud
Type=Application
Terminal=false
Categories=AudioVideo;Audio;Utility;
Keywords=tts;speech;text-to-speech;audio;read aloud;
EOF

# Guard: fail if the generated .desktop would use Exec=bash (process identity regression)
echo -e "${BOLD}[5a/7] CI Guard: Verifying .desktop launcher...${RESET}"
if grep -qE "^Exec=bash" "$DESKTOP_FILE" 2>/dev/null; then
    echo -e "${RED}ERROR: Desktop entry uses 'bash' as launcher; process monitors would show generic 'bash'${RESET}" >&2
    echo -e "${RED}           instead of 'tts-settings'. Fix: use direct executable path.${RESET}" >&2
    echo -e "${RED}         See docs/agents/process-identity.md for guidance.${RESET}" >&2
    rm -f "$DESKTOP_FILE"
    exit 1
fi

# Validate the desktop file syntax
if command -v desktop-file-validate >/dev/null 2>&1; then
    desktop-file-validate "$DESKTOP_FILE" 2>/dev/null || {
        echo -e "${YELLOW}⚠ desktop-file-validate reported issues (may be cosmetic)${RESET}"
    }
fi

# ── Refresh icon cache ─────────────────────────────────────
echo -e "${BOLD}[5b/7] Refreshing icon cache...${RESET}"
if command -v gtk-update-icon-cache >/dev/null 2>&1; then
    gtk-update-icon-cache -q -t "$HOME/.local/share/icons/hicolor" 2>/dev/null || true
    echo -e "  ${GREEN}✓${RESET} Icon cache refreshed"
else
    echo -e "  ${YELLOW}⚠${RESET} gtk-update-icon-cache not available (skip cache refresh)"
fi

SYSTEMD_USER_DIR="$HOME/.config/systemd/user"
mkdir -p "$SYSTEMD_USER_DIR"
cat > "$SYSTEMD_USER_DIR/speak-aloud-daemon.service" <<EOF
[Unit]
Description=Speak a Loud Universal — Tray, Floating HUD & Async TTS Synthesis Daemon
After=graphical-session.target pipewire.service pulseaudio.service
PartOf=graphical-session.target

[Service]
Type=simple
WorkingDirectory=$SCRIPT_DIR
ExecStart=/usr/bin/python3 $SCRIPT_DIR/tts-daemon.py
Restart=on-failure
RestartSec=2
Environment="PATH=$HOME/.local/bin:/usr/local/bin:/usr/bin:/bin"

[Install]
WantedBy=graphical-session.target default.target
EOF

if command -v systemctl &>/dev/null; then
    systemctl --user daemon-reload 2>/dev/null || true
    systemctl --user enable speak-aloud-daemon.service 2>/dev/null || true
fi
echo -e "${GREEN}✓ App menu entry and speak-aloud-daemon.service configured${RESET}"
echo ""


# ── Step 6: Keyboard shortcuts (Cinnamon) ────
echo -e "${BOLD}[6/6] Keyboard shortcuts...${RESET}"

SHORTCUTS_CONFIGURED=0

add_or_update_shortcut() {
    local name="$1" command="$2" binding="$3"
    local schema="org.cinnamon.desktop.keybindings"
    local list slot num existing_cmd

    list=$(gsettings get "$schema" custom-list)

    # Look for an existing slot with the same command (idempotent update)
    for slot in $(echo "$list" | grep -o "custom[0-9]*"); do
        local path="/org/cinnamon/desktop/keybindings/custom-keybindings/${slot}/"
        existing_cmd=$(gsettings get "${schema}.custom-keybinding:${path}" command 2>/dev/null | sed "s/^'//;s/'$//")
        if [ "$existing_cmd" = "$command" ]; then
            gsettings set "${schema}.custom-keybinding:${path}" name "$name"
            gsettings set "${schema}.custom-keybinding:${path}" binding "$binding"
            echo -e "  ${GREEN}✓ Updated:${RESET} $name (${slot})"
            return 0
        fi
    done

    # Find next free slot number
    num=0
    while echo "$list" | grep -q "'custom${num}'"; do
        num=$((num + 1))
    done
    slot="custom${num}"

    local path="/org/cinnamon/desktop/keybindings/custom-keybindings/${slot}/"
    gsettings set "${schema}.custom-keybinding:${path}" name "$name"
    gsettings set "${schema}.custom-keybinding:${path}" command "$command"
    gsettings set "${schema}.custom-keybinding:${path}" binding "$binding"

    # Append slot to custom-list
    if [ "$list" = "[]" ] || [ "$list" = "@as []" ]; then
        gsettings set "$schema" custom-list "['${slot}']"
    else
        local replacement=", '${slot}']"
        gsettings set "$schema" custom-list "${list//]/$replacement}"
    fi
    echo -e "  ${GREEN}✓ Added:${RESET} $name (${slot})"
}

if gsettings list-schemas 2>/dev/null | grep -q "org.cinnamon.desktop.keybindings"; then
    echo -e "This will register these shortcuts in Cinnamon:"
    echo -e "  ${CYAN}Super+S${RESET} Speak Selection   ${CYAN}Super+P${RESET} Pause/Resume   ${CYAN}Super+Shift+S${RESET} Stop"
    echo -e "  ${CYAN}Super+T${RESET} TTS Settings"
    read -r -p "Set up Cinnamon keyboard shortcuts automatically? [Y/n] " REPLY
    case "$REPLY" in
        [nN]*)
            echo -e "${YELLOW}Skipped. You can add them manually (see table below).${RESET}"
            ;;
        *)
            add_or_update_shortcut "Speak Selection"    "$SCRIPT_DIR/speak.sh"            "['<Super>s']"
            add_or_update_shortcut "Pause / Resume"     "$SCRIPT_DIR/speak-pause.sh"      "['<Super>p']"
            add_or_update_shortcut "Stop Speech"        "$SCRIPT_DIR/speak-stop.sh"       "['<Shift><Super>s']"
            add_or_update_shortcut "TTS Settings (CLI)" "$SCRIPT_DIR/tts-settings"     "['<Super>t']"
            SHORTCUTS_CONFIGURED=1
            echo -e "${GREEN}✓ Keyboard shortcuts configured${RESET}"
            ;;
    esac
else
    echo -e "${YELLOW}Cinnamon not detected — add shortcuts manually in your DE settings (see table below).${RESET}"
fi
echo ""

# ── Done ─────────────────────────────────────
echo -e "${GREEN}${BOLD}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${RESET}"
echo -e "${GREEN}${BOLD}  Installation complete!${RESET}"
echo -e "${GREEN}${BOLD}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${RESET}"
echo ""
echo -e "${BOLD}Launch the app:${RESET}"
echo -e "  • ${CYAN}App Menu → Speak a Loud${RESET} (TTS settings)"
echo -e "  • ${CYAN}speak-aloud${RESET} — unified CLI dashboard & controls (${CYAN}speak-aloud help${RESET})"
echo ""
if [ "$SHORTCUTS_CONFIGURED" -eq 1 ]; then
    echo -e "${GREEN}✓ Keyboard shortcuts are configured.${RESET}"
    echo -e "  ${YELLOW}Log out and back in (or press Alt+F2 then type 'r') for shortcuts to activate.${RESET}"
else
    echo -e "${BOLD}Add these keyboard shortcuts manually:${RESET}"
    echo -e "  ${CYAN}Linux Mint: System Settings → Keyboard → Shortcuts → Custom Shortcuts${RESET}"
    echo -e "  ${CYAN}GNOME:      Settings → Keyboard → Keyboard Shortcuts → Custom${RESET}"
    echo -e "  ${CYAN}KDE:        System Settings → Shortcuts → Custom Shortcuts${RESET}"
    echo ""
    echo -e "  ${YELLOW}Name                 │ Command                                          │ Shortcut${RESET}"
    echo -e "  ${YELLOW}─────────────────────┼──────────────────────────────────────────────────┼──────────────────${RESET}"
    echo -e "  Speak Selection      ${YELLOW}│${RESET} $SCRIPT_DIR/speak.sh ${YELLOW}│${RESET} Super + S"
    echo -e "  Pause / Resume       ${YELLOW}│${RESET} $SCRIPT_DIR/speak-pause.sh ${YELLOW}│${RESET} Super + P"
    echo -e "  Stop Speech          ${YELLOW}│${RESET} $SCRIPT_DIR/speak-stop.sh ${YELLOW}│${RESET} Super + Shift + S"
    echo -e "  TTS Settings (CLI)   ${YELLOW}│${RESET} $SCRIPT_DIR/tts-settings ${YELLOW}│${RESET} Super + T"
fi
echo ""
echo -e "  ${BOLD}Quick start:${RESET}"
echo -e "  • ${CYAN}Super + S${RESET}  — highlight text anywhere, press to hear it"
echo -e "  • ${CYAN}Super + T${RESET}  — open TTS settings (voices, rates, pauses)"
echo -e "  • ${CYAN}Super + P${RESET}  — pause or resume mid-playback"
echo -e "  • Arabic and English segments are detected and spoken with separate voices"
echo ""
