#!/usr/bin/env bash
# Install SereinWeather for the current user.
set -euo pipefail

ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
BIN_DIR="${XDG_BIN_HOME:-$HOME/.local/bin}"
APPS_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
NIRI_CONFIG_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/niri"
NIRI_CUSTOM="$NIRI_CONFIG_DIR/__custom__.kdl"

chmod +x "$ROOT/sereinweather"
mkdir -p "$BIN_DIR" "$APPS_DIR" "$NIRI_CONFIG_DIR"

ln -sfn "$ROOT/sereinweather" "$BIN_DIR/sereinweather"
ln -sfn "$ROOT/sereinweather" "$BIN_DIR/serein"
install -m 0644 "$ROOT/sereinweather.desktop" "$APPS_DIR/sereinweather.desktop"

# Remove artifacts from the app's previous working name.
rm -f "$BIN_DIR/niri-weather" "$APPS_DIR/niri-weather.desktop"
if grep -q ">>> niri-weather >>>" "$NIRI_CUSTOM" 2>/dev/null; then
    cp "$NIRI_CUSTOM" "$NIRI_CUSTOM.bak.sereinweather"
    tmp="$(mktemp)"
    awk '
        /\/\/ >>> niri-weather >>>/ { skip = 1; next }
        /\/\/ <<< niri-weather <<</ { skip = 0; next }
        !skip { print }
    ' "$NIRI_CUSTOM" >"$tmp"
    mv "$tmp" "$NIRI_CUSTOM"
    echo "已移除旧名称的 niri 配置块（备份：$NIRI_CUSTOM.bak.sereinweather）。"
fi

if grep -q ">>> sereinweather >>>" "$NIRI_CUSTOM" 2>/dev/null; then
    echo "niri 窗口规则与快捷键已存在，跳过。"
else
    cat >>"$NIRI_CUSTOM" <<'KDL'

// >>> sereinweather >>>
// SereinWeather：默认卡进 niri 平铺布局；在卡片菜单里可切浮动
window-rule {
    match app-id=r"^dev\.auroralhesperus\.SereinWeather$"
    default-column-width { fixed 432; }
    open-focused true
    opacity 1.0
    geometry-corner-radius 26
    clip-to-geometry true
    draw-border-with-background false
    // 窗口几乎不透明，关掉 blur 减少合成器开销
    background-effect {
        blur false
    }
}

binds {
    Mod+Shift+W repeat=false hotkey-overlay-title="SereinWeather" { spawn "sereinweather"; }
}
// <<< sereinweather <<<
KDL
    echo "已写入 niri 窗口规则与 Mod+Shift+W 快捷键。"
fi

if command -v niri >/dev/null 2>&1; then
    if niri validate >/dev/null 2>&1; then
        niri msg action load-config-file >/dev/null 2>&1 || true
        echo "niri 配置已重新加载。"
    else
        echo "警告：niri 配置校验失败，请手动检查 $NIRI_CUSTOM" >&2
    fi
fi

echo
echo "安装完成："
echo "  启动/隐藏：sereinweather   （短命令：serein；快捷键：Mod+Shift+W）"
echo "  程序位置：  $BIN_DIR/sereinweather -> $ROOT/sereinweather"
echo "  桌面入口：  $APPS_DIR/sereinweather.desktop"
