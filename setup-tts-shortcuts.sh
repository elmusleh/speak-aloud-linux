#!/bin/bash

# Setup TTS keyboard shortcuts for Cinnamon (with copy-paste instructions for GNOME/KDE/Hyprland/Sway)
# This script configures custom keyboard shortcuts for TTS functionality

set -e

# Colors for output
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

# TTS shortcut configurations (parallel arrays)
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SHORTCUT_NAMES=(
    "Speak Selection"
    "Stop Speech"
    "Pause / Resume Speech"
    "Toggle Queue Mode"
    "TTS Settings Studio"
    "OCR Screen Region"
    "Tuck / Expand TTS Player"
    "Dodge TTS Player Corner"
)
SHORTCUT_COMMANDS=(
    "${SCRIPT_DIR}/speak.sh"
    "${SCRIPT_DIR}/speak-stop.sh"
    "${SCRIPT_DIR}/speak-pause.sh"
    "${SCRIPT_DIR}/speak.sh --hud toggle-queue-mode"
    "${SCRIPT_DIR}/tts-settings.sh"
    "${SCRIPT_DIR}/speak.sh --ocr"
    "${SCRIPT_DIR}/speak.sh --hud toggle-edge-peek"
    "${SCRIPT_DIR}/speak.sh --hud dodge-corner"
)
SHORTCUT_BINDINGS=(
    "['<Super>s']"
    "['<Shift><Super>s']"
    "['<Super>p']"
    "['<Super>q']"
    "['<Super>t']"
    "['<Alt><Super>o']"
    "['<Super>h']"
    "['<Shift><Super>d']"
)

KEYBINDINGS_SCHEMA="org.cinnamon.desktop.keybindings"
CUSTOM_SCHEMA="org.cinnamon.desktop.keybindings.custom-keybinding"

# Function to find next available custom slot
find_next_slot() {
    local custom_list
    custom_list=$(gsettings get "$KEYBINDINGS_SCHEMA" custom-list)

    local next_num=0
    while echo "$custom_list" | grep -q "'custom${next_num}'"; do
        next_num=$((next_num + 1))
    done

    echo "custom${next_num}"
}

# Function to find an existing slot by shortcut name (for idempotency)
find_slot_by_name() {
    local name="$1"
    local custom_list slot existing_name
    custom_list=$(gsettings get "$KEYBINDINGS_SCHEMA" custom-list)

    for slot in $(echo "$custom_list" | grep -o "custom[0-9]\+"); do
        local path="/org/cinnamon/desktop/keybindings/custom-keybindings/${slot}/"
        existing_name=$(gsettings get "${CUSTOM_SCHEMA}:${path}" name 2>/dev/null | tr -d "'")
        if [[ "$existing_name" == "$name" ]]; then
            echo "$slot"
            return 0
        fi
    done
    return 1
}

# Function to append a slot to custom-list (safe GVariant manipulation)
append_to_custom_list() {
    local slot="$1"
    local current_list new_list
    current_list=$(gsettings get "$KEYBINDINGS_SCHEMA" custom-list)

    # Already present? Nothing to do.
    if echo "$current_list" | grep -q "'${slot}'"; then
        return 0
    fi

    if [[ "$current_list" == "[]" || "$current_list" == "@as []" ]]; then
        new_list="['${slot}']"
    else
        new_list="${current_list%]}, '${slot}']"
    fi

    gsettings set "$KEYBINDINGS_SCHEMA" custom-list "$new_list"
}

# Function to add or update a custom shortcut
add_shortcut() {
    local name="$1"
    local command="$2"
    local binding="$3"
    local slot action

    if slot=$(find_slot_by_name "$name"); then
        action="Updating"
    else
        slot=$(find_next_slot)
        action="Adding"
    fi

    local path="/org/cinnamon/desktop/keybindings/custom-keybindings/${slot}/"

    echo -e "${GREEN}${action} shortcut: ${name}${NC}"
    echo "  Slot: ${slot}"
    echo "  Command: ${command}"
    echo "  Binding: ${binding}"

    gsettings set "${CUSTOM_SCHEMA}:${path}" name "'${name}'"
    gsettings set "${CUSTOM_SCHEMA}:${path}" command "'${command}'"
    gsettings set "${CUSTOM_SCHEMA}:${path}" binding "${binding}"

    append_to_custom_list "$slot"

    echo -e "${GREEN}✓ Shortcut configured successfully${NC}"
}

# Main execution
echo -e "${YELLOW}=== TTS Keyboard Shortcuts Setup ===${NC}"
echo ""

print_non_cinnamon_instructions() {
    local de="${XDG_CURRENT_DESKTOP:-unknown}"
    echo -e "${YELLOW}Cinnamon desktop environment not detected (detected: ${de}).${NC}"
    echo "Automatic gsettings setup is for Cinnamon. Use the copy-paste instructions below for your desktop:"
    echo ""
    echo -e "${GREEN}--- GNOME (Settings -> Keyboard -> View and Customize Shortcuts -> Custom Shortcuts) ---${NC}"
    echo "  Super+S         : ${SCRIPT_DIR}/speak.sh"
    echo "  Shift+Super+S   : ${SCRIPT_DIR}/speak-stop.sh"
    echo "  Super+P         : ${SCRIPT_DIR}/speak-pause.sh"
    echo "  Super+Q         : ${SCRIPT_DIR}/speak.sh --hud toggle-queue-mode"
    echo "  Super+T         : ${SCRIPT_DIR}/tts-settings.sh"
    echo "  Alt+Super+O     : ${SCRIPT_DIR}/speak.sh --ocr"
    echo "  Super+H         : ${SCRIPT_DIR}/speak.sh --hud toggle-edge-peek"
    echo "  Shift+Super+D   : ${SCRIPT_DIR}/speak.sh --hud dodge-corner"
    echo ""
    echo -e "${GREEN}--- KDE Plasma (System Settings -> Keyboard -> Shortcuts -> Add New -> Command or Script) ---${NC}"
    echo "  Meta+S          : ${SCRIPT_DIR}/speak.sh"
    echo "  Meta+Shift+S    : ${SCRIPT_DIR}/speak-stop.sh"
    echo "  Meta+P          : ${SCRIPT_DIR}/speak-pause.sh"
    echo "  Meta+Q          : ${SCRIPT_DIR}/speak.sh --hud toggle-queue-mode"
    echo "  Meta+T          : ${SCRIPT_DIR}/tts-settings.sh"
    echo "  Meta+Alt+O      : ${SCRIPT_DIR}/speak.sh --ocr"
    echo "  Meta+H          : ${SCRIPT_DIR}/speak.sh --hud toggle-edge-peek"
    echo "  Meta+Shift+D    : ${SCRIPT_DIR}/speak.sh --hud dodge-corner"
    echo ""
    echo -e "${GREEN}--- Hyprland (~/.config/hypr/hyprland.conf) ---${NC}"
    cat << EOF
bind = SUPER, S, exec, ${SCRIPT_DIR}/speak.sh
bind = SUPER SHIFT, S, exec, ${SCRIPT_DIR}/speak-stop.sh
bind = SUPER, P, exec, ${SCRIPT_DIR}/speak-pause.sh
bind = SUPER, Q, exec, ${SCRIPT_DIR}/speak.sh --hud toggle-queue-mode
bind = SUPER, T, exec, ${SCRIPT_DIR}/tts-settings.sh
bind = SUPER ALT, O, exec, ${SCRIPT_DIR}/speak.sh --ocr
bind = SUPER, H, exec, ${SCRIPT_DIR}/speak.sh --hud toggle-edge-peek
bind = SUPER SHIFT, D, exec, ${SCRIPT_DIR}/speak.sh --hud dodge-corner
EOF
    echo ""
    echo -e "${GREEN}--- Sway (~/.config/sway/config) ---${NC}"
    cat << EOF
bindsym Mod4+s exec ${SCRIPT_DIR}/speak.sh
bindsym Mod4+Shift+s exec ${SCRIPT_DIR}/speak-stop.sh
bindsym Mod4+p exec ${SCRIPT_DIR}/speak-pause.sh
bindsym Mod4+q exec ${SCRIPT_DIR}/speak.sh --hud toggle-queue-mode
bindsym Mod4+t exec ${SCRIPT_DIR}/tts-settings.sh
bindsym Mod4+Mod1+o exec ${SCRIPT_DIR}/speak.sh --ocr
bindsym Mod4+h exec ${SCRIPT_DIR}/speak.sh --hud toggle-edge-peek
bindsym Mod4+Shift+d exec ${SCRIPT_DIR}/speak.sh --hud dodge-corner
EOF
}

# Check if running on Cinnamon
if ! command -v gsettings >/dev/null 2>&1 || ! gsettings list-schemas 2>/dev/null | grep -q "^${KEYBINDINGS_SCHEMA}$"; then
    print_non_cinnamon_instructions
    exit 0
fi

# Add each shortcut
for i in "${!SHORTCUT_NAMES[@]}"; do
    add_shortcut "${SHORTCUT_NAMES[$i]}" "${SHORTCUT_COMMANDS[$i]}" "${SHORTCUT_BINDINGS[$i]}"
    echo ""
done

echo -e "${GREEN}=== Setup Complete ===${NC}"
echo "You can now use the following shortcuts:"
echo "  • Super+S: Speak Selection"
echo "  • Shift+Super+S: Stop Speech"
echo "  • Super+P: Pause / Resume Speech"
echo "  • Super+Q: Toggle Queue Mode"
echo "  • Super+T: TTS Settings Studio"
echo "  • Alt+Super+O: OCR Screen Region"
echo "  • Super+H: Tuck / Expand Floating Player to Screen Edge"
echo "  • Shift+Super+D: Dodge Floating Player to Opposite Corner"
echo ""
echo "To verify: open 'cinnamon-settings keyboard' and check the Custom Shortcuts tab"
