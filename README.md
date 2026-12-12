# SereinWeather · niri 天气窗口

一个为 [niri](https://github.com/YaLTeR/niri) 打造的玻璃拟态天气窗口。界面参考手机天气 App 的排版：大幅当前温度、每日预报曲线、逐小时预报，并针对 niri 的平铺列与浮动窗口重新排布，提供深色 / 浅色两套配色。

## 特性
- **为 niri 而生**：默认作为普通平铺窗口卡进 niri 布局，固定列宽 432，可和其他窗口并排；在卡片菜单里或按 `Mod+T` 可切换为浮动窗口。无 CSD、透明圆角与阴影交给 niri 合成。
- **一键唤起 / 隐藏**：`Mod+Shift+W`。再次触发会隐藏面板；在面板隐藏时触发会重新显示并刷新过期数据。
- **平铺 / 浮动可切换**：卡片右上角 `⋯` 菜单里有「浮动 / 平铺切换」，也可以直接用 niri 的 `Mod+T`。
- **两套主题**：墨蓝玻璃（深色）与暖米白（浅色），右上角太阳 / 月亮按钮切换，也可以进入设置页切换，选择会记住。
- **设置页**：右上角齿轮、`Ctrl+,` 或 `sereinweather --settings` 打开。包含外观、API、关于三个标签页。
- **每日预报**：7 天天气、最高 / 最低温曲线、降水概率；标签页可切换到 **空气质量**（US AQI、PM2.5）与 **风况**（风速、风向）。
- **逐小时预报**：未来 24 小时可横向滚动（鼠标滚轮即可），展示温度曲线、降水概率条；同样支持空气质量 / 风况标签页。
- **城市搜索**：点击左上角城市名，输入任意城市（中英文均可）即可切换；使用 Open-Meteo Geocoding。
- **实时数据**：Open-Meteo 免费 API，无需密钥；显示时每 10 分钟自动刷新，隐藏后再次唤起时若数据超过 5 分钟也会先刷新。断网时自动回退到上一次缓存并在标题旁提示。
- **单实例切换**：通过 `$XDG_RUNTIME_DIR` 下的 Unix socket 通信，不依赖 D-Bus / 会话总线。

## 安装

依赖 GTK4 + PyGObject + pycairo（Arch）：

```bash
sudo pacman -S gtk4 python-gobject python-cairo
```

然后在本目录执行：

```bash
./install.sh
```

脚本会：

1. 把 `sereinweather` 链接到 `~/.local/bin/sereinweather`，并附带短命令 `serein`；
2. 安装桌面入口 `sereinweather.desktop`；
3. 在 `~/.config/niri/__custom__.kdl` 中追加平铺窗口规则与 `Mod+Shift+W` 快捷键（已存在则跳过；旧名称的规则块会自动迁移）；
4. 校验并重新加载 niri 配置。

### 手动运行

```bash
./sereinweather     # 或 serein
```

也可以把窗口规则和快捷键自己加到 niri 配置中：

```kdl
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
```

> niri 的全局规则里通常有 `opacity 0.9` 与 blur，所以这里显式写了 `opacity 1.0`。圆角半径与 app 内绘制的 26px 保持一致，避免被全局的 16px 圆角二次裁剪。

## 使用

| 操作 | 说明 |
| --- | --- |
| `Mod+Shift+W` | 显示 / 隐藏面板 |
| `sereinweather` / `serein` | 终端启动 |
| 点击城市名 | 打开城市搜索，支持中英文 |
| 右上角太阳 / 月亮 | 切换深色 / 浅色主题 |
| 右上角刷新 | 立即更新天气 |
| 右上角齿轮 / `Ctrl+,` | 打开设置页 |
| 卡片右上角 `⋯` | 刷新、浮动 / 平铺切换、切换主题、设置、更改城市 |
| `天气情况 / 空气质量 / 风况` | 切换每日、逐小时卡片的内容，选择会记住 |
| `Esc` | 设置页返回天气；天气页隐藏面板 |
| `--settings` / `--settings=api` / `--settings=about` | 打开设置页并定位标签（已运行时会通过 socket 唤起） |
| 鼠标滚轮（逐小时卡片上） | 横向浏览未来 24 小时 |

隐藏面板时程序会留在后台；再次按 `Mod+Shift+W` 会通过 socket 唤醒它。关闭窗口（右上角 ×）则完全退出。平铺状态下隐藏再唤起时，niri 可能把它作为新列插入，位置会变化。

## 设置页

- **外观**：在浅色 / 深色之间切换，立即生效并保存；同一页还有「立即刷新」和「浮动 / 平铺」按钮。
- **API**：默认使用 Open-Meteo，无需 Key。可以分别修改天气预报、空气质量、城市搜索三个端点，并填写可选的 API Key。
  - 自定义端点必须返回与 Open-Meteo 相同结构的 JSON。
  - API Key 会以 `apikey` 查询参数附加到请求，只保存在本机配置文件中（文件权限 600）。
  - 空气质量 API 可以留空，此时空气质量和 AQI 栏目显示为暂无数据。
  - 点击「恢复默认」会填回 Open-Meteo 地址，点击「保存并刷新」才生效。
- **关于**：版本、作者、数据来源、引擎、应用 ID 与配置文件路径，以及 Open-Meteo / niri 链接。

命令行也可以直接打开对应标签：

```bash
sereinweather --settings
sereinweather --settings=api
sereinweather --settings=about
```

如果应用已经在运行（包括隐藏在后台），命令会通过 socket 唤起窗口并切到对应页面，不会启动第二个实例。

## 配置与缓存

| 路径 | 内容 |
| --- | --- |
| `~/.config/sereinweather/config.json` | 城市坐标、主题、每日 / 逐小时标签页、API 端点与 Key |
| `~/.cache/sereinweather/last.json` | 最近一次成功的 API 响应，断网时回退 |
| `$XDG_RUNTIME_DIR/sereinweather-<uid>.sock` | 单实例切换用的 Unix socket |

首次启动会自动读取并迁移旧的 `~/.config/niri-weather/config.json` 与缓存。

配置示例：

```json
{
  "location": {
    "name": "北京",
    "latitude": 39.9075,
    "longitude": 116.39723,
    "admin1": "北京市",
    "country": "中国"
  },
  "theme": "dark",
  "daily_mode": "weather",
  "hourly_mode": "weather",
  "api": {
    "forecast_url": "https://api.open-meteo.com/v1/forecast",
    "air_url": "https://air-quality-api.open-meteo.com/v1/air-quality",
    "geocode_url": "https://geocoding-api.open-meteo.com/v1/search",
    "api_key": ""
  }
}
```

## 项目结构

```text
.
├── main.py                  # GTK4 窗口、卡片、交互、单实例
├── weather_api.py           # Open-Meteo 请求、WMO 天气码、AQI、缓存
├── weather_canvas.py        # 天空、每日 / 逐小时图表
├── weather_icons.py         # Cairo 天气图标
├── weather_theme.py         # 深 / 浅两套配色与 GTK CSS
├── config.py                # 配置读写与旧版本迁移
├── sereinweather            # 启动器
├── sereinweather.desktop    # 桌面入口
├── install.sh               # 安装脚本
└── screenshots/
```

## 卸载

```bash
rm -f ~/.local/bin/sereinweather ~/.local/bin/serein \
      ~/.local/share/applications/sereinweather.desktop
```

再删除 `~/.config/niri/__custom__.kdl` 中 `>>> sereinweather >>>` 到 `<<< sereinweather <<<` 之间的内容，并执行 `niri msg action load-config-file`。可选删除 `~/.config/sereinweather`、`~/.cache/sereinweather`，以及旧的 `~/.config/niri-weather` 与 `~/.cache/niri-weather`。

## 性能

- **天空静态层缓存**：渐变、星点、山脊、雾和顶部压暗只在尺寸 / 主题 / 天气变化时绘制一次，缓存为一张 `ImageSurface`；雨雪动画每帧只画粒子，不再重绘整片天空。
- **动画按需暂停**：窗口隐藏、进入设置页或切到无降水的天气时，天空定时器会停止；回到天气页再恢复。
- **并行请求**：空气质量接口与天气预报接口同时发出，减少一次刷新等待的时间。
- **懒加载设置页**：设置 / API / 关于界面只在第一次打开时构建。
- **减少合成器开销**：窗口几乎不透明，niri 规则里对该窗口关闭了 `blur`，避免合成器持续模糊背景。

在本机上空闲时进程 CPU 接近 0%，雨雪动画约 0.2% 单核占用（实测），由天空缓存 + 粒子层完成。

## 致谢

本程序的设计来源为：

- [StatIndet的quickshell](https://github.com/StatIndet/quickshell/tree/main)
- [微风天气](https://github.com/breezy-weather/breezy-weather)

## 数据来源

- 天气、逐小时、每日预报、空气质量与城市搜索均来自 [Open-Meteo](https://open-meteo.com/)。
- 天气码采用 WMO 标准；空气质量使用美国 AQI（US AQI）。
- 请遵守 Open-Meteo 的使用条款；商业用途需查看其许可说明。

## 说明

- 应用 ID 为 `dev.auroralhesperus.SereinWeather`，niri 窗口规则据此匹配；修改时需同步修改 `config.py` 与 `__custom__.kdl`。
- 界面按 432 宽设计，平铺时高度跟随 niri 的 tile 高度；浮动时默认 432 × 792。若屏幕较矮，可自行调整 `main.py` 中的 `set_default_size` 与画布高度，或给窗口加滚动容器。
