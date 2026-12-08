#!/usr/bin/env bash
set -euo pipefail

REPO_DIR="$(cd "$(dirname "$0")/.." && pwd)"
APP_PATH="$REPO_DIR/MusicDL.app"
CONTENTS="$APP_PATH/Contents"
MACOS_DIR="$CONTENTS/MacOS"
RES_DIR="$CONTENTS/Resources"

rm -rf "$APP_PATH"
mkdir -p "$MACOS_DIR" "$RES_DIR"

# Generate a clean macOS AppIcon.icns using Quartz/Pillow or CoreGraphics via Python + iconutil
ICONSET_DIR="$(mktemp -d)/AppIcon.iconset"
mkdir -p "$ICONSET_DIR"

PYTHON_FOR_ICON="${REPO_DIR}/.venv/bin/python"
if [ ! -x "$PYTHON_FOR_ICON" ]; then
  PYTHON_FOR_ICON="$(command -v python3)"
fi

"$PYTHON_FOR_ICON" - "$ICONSET_DIR" <<'PYEOF'
import os
import sys
import math

iconset_dir = sys.argv[1]

# Try Quartz (available via pyobjc in .venv) for crisp antialiased vector icon
try:
    import Quartz
    from CoreFoundation import CFURLCreateFromFileSystemRepresentation

    def render_icon(size: int, out_path: str):
        cs = Quartz.CGColorSpaceCreateDeviceRGB()
        ctx = Quartz.CGBitmapContextCreate(
            None, size, size, 8, size * 4, cs,
            Quartz.kCGImageAlphaPremultipliedLast,
        )
        s = float(size)
        pad = s * 0.08
        rect_w = s - 2 * pad
        radius = rect_w * 0.22

        # Rounded squircle background (#E53E24 vermilion)
        path = Quartz.CGPathCreateWithRoundedRect(
            Quartz.CGRectMake(pad, pad, rect_w, rect_w),
            radius, radius, None,
        )
        Quartz.CGContextAddPath(ctx, path)
        Quartz.CGContextClip(ctx)

        # Subtle vertical studio gradient
        grad = Quartz.CGGradientCreateWithColorComponents(
            cs,
            [
                0.93, 0.29, 0.17, 1.0,  # top
                0.82, 0.18, 0.11, 1.0,  # bottom
            ],
            [0.0, 1.0],
            2,
        )
        Quartz.CGContextDrawLinearGradient(
            ctx, grad,
            Quartz.CGPointMake(0, s),
            Quartz.CGPointMake(0, 0),
            0,
        )

        # Crisp white musical eighth-note glyph
        Quartz.CGContextSetRGBFillColor(ctx, 1.0, 1.0, 1.0, 1.0)
        Quartz.CGContextSetRGBStrokeColor(ctx, 1.0, 1.0, 1.0, 1.0)
        Quartz.CGContextSetLineWidth(ctx, s * 0.068)
        Quartz.CGContextSetLineCap(ctx, Quartz.kCGLineCapRound)
        Quartz.CGContextSetLineJoin(ctx, Quartz.kCGLineJoinRound)

        # Left and right note heads
        r_head = s * 0.095
        lx, ly = s * 0.36, s * 0.32
        rx, ry = s * 0.65, s * 0.37
        Quartz.CGContextFillEllipseInRect(ctx, Quartz.CGRectMake(lx - r_head, ly - r_head, r_head * 2, r_head * 2))
        Quartz.CGContextFillEllipseInRect(ctx, Quartz.CGRectMake(rx - r_head, ry - r_head, r_head * 2, r_head * 2))

        # Stems + top beam
        stem_lx = lx + r_head * 0.65
        stem_rx = rx + r_head * 0.65
        top_ly = s * 0.66
        top_ry = s * 0.72

        Quartz.CGContextBeginPath(ctx)
        Quartz.CGContextMoveToPoint(ctx, stem_lx, ly)
        Quartz.CGContextAddLineToPoint(ctx, stem_lx, top_ly)
        Quartz.CGContextAddLineToPoint(ctx, stem_rx, top_ry)
        Quartz.CGContextAddLineToPoint(ctx, stem_rx, ry)
        Quartz.CGContextStrokePath(ctx)

        img = Quartz.CGBitmapContextCreateImage(ctx)
        url = CFURLCreateFromFileSystemRepresentation(None, out_path.encode("utf-8"), len(out_path.encode("utf-8")), False)
        dest = Quartz.CGImageDestinationCreateWithURL(url, "public.png", 1, None)
        Quartz.CGImageDestinationAddImage(dest, img, None)
        Quartz.CGImageDestinationFinalize(dest)

    sizes = [
        (16, "icon_16x16.png"),
        (32, "icon_16x16@2x.png"),
        (32, "icon_32x32.png"),
        (64, "icon_32x32@2x.png"),
        (128, "icon_128x128.png"),
        (256, "icon_128x128@2x.png"),
        (256, "icon_256x256.png"),
        (512, "icon_256x256@2x.png"),
        (512, "icon_512x512.png"),
        (1024, "icon_512x512@2x.png"),
    ]
    for sz, fname in sizes:
        render_icon(sz, os.path.join(iconset_dir, fname))
except Exception as err:
    print(f"Skipping custom icon generation: {err}", file=sys.stderr)
PYEOF

if [ -f "$ICONSET_DIR/icon_512x512.png" ]; then
  iconutil -c icns "$ICONSET_DIR" -o "$RES_DIR/AppIcon.icns" || true
fi
rm -rf "$(dirname "$ICONSET_DIR")"

cat > "$CONTENTS/Info.plist" <<'PLIST'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>CFBundleDevelopmentRegion</key>
  <string>zh_CN</string>
  <key>CFBundleDisplayName</key>
  <string>MusicDL Studio</string>
  <key>CFBundleExecutable</key>
  <string>MusicDL</string>
  <key>CFBundleIconFile</key>
  <string>AppIcon</string>
  <key>CFBundleIdentifier</key>
  <string>com.xuzhdo.musicdl.studio</string>
  <key>CFBundleInfoDictionaryVersion</key>
  <string>6.0</string>
  <key>CFBundleName</key>
  <string>MusicDL Studio</string>
  <key>CFBundlePackageType</key>
  <string>APPL</string>
  <key>CFBundleShortVersionString</key>
  <string>1.0.0</string>
  <key>CFBundleVersion</key>
  <string>1</string>
  <key>LSMinimumSystemVersion</key>
  <string>12.0</string>
  <key>NSHighResolutionCapable</key>
  <true/>
  <key>NSAppTransportSecurity</key>
  <dict>
    <key>NSAllowsLocalNetworking</key>
    <true/>
  </dict>
</dict>
</plist>
PLIST

cat > "$MACOS_DIR/MusicDL" <<LAUNCHER
#!/usr/bin/env bash
set -euo pipefail

BUNDLE_PARENT="\$(cd "\$(dirname "\$0")/../../.." && pwd)"
DEFAULT_REPO="$REPO_DIR"
LOG_FILE="\$HOME/Library/Logs/MusicDL.log"

if [ -d "\$BUNDLE_PARENT/musicdl_ui" ]; then
  PROJECT_DIR="\$BUNDLE_PARENT"
elif [ -d "\$DEFAULT_REPO/musicdl_ui" ]; then
  PROJECT_DIR="\$DEFAULT_REPO"
else
  /usr/bin/osascript -e 'display alert "未找到 MusicDL 项目目录" message "请将 MusicDL.app 留在 musicdl 项目目录中，或重新运行 scripts/build_mac_app.sh。"'
  exit 1
fi

PYTHON_BIN="\$PROJECT_DIR/.venv/bin/python"
if [ ! -x "\$PYTHON_BIN" ]; then
  PYTHON_BIN="\$(command -v python3 || true)"
fi

if [ -z "\$PYTHON_BIN" ] || [ ! -x "\$PYTHON_BIN" ]; then
  /usr/bin/osascript -e 'display alert "未找到 Python 运行环境" message "请先在 musicdl 目录中安装依赖环境。"'
  exit 1
fi

cd "\$PROJECT_DIR"
export PYTHONPATH="\$PROJECT_DIR:\${PYTHONPATH:-}"
exec "\$PYTHON_BIN" -m musicdl_ui.app >> "\$LOG_FILE" 2>&1
LAUNCHER

chmod +x "$MACOS_DIR/MusicDL"
echo "Built macOS app bundle at: $APP_PATH"
