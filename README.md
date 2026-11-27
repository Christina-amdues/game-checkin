# 游戏打卡

一个 Windows 桌面小工具，用来记录每天的游戏签到，自动算连续天数。
界面是毛玻璃风格，可以用任意图片当背景。

![界面截图](docs/screenshot.png)

## 功能

- 多游戏清单，每天点一下记录打卡
- 自动统计 **连续 / 最长 / 累计** 天数，断一天归零
- 最近 7 天用圆点显示，一眼看出断在哪
- 毛玻璃背景：任意图片，自动虚化、亮暗自适应文字
- 数据存本地 JSON，不联网、不后台常驻

## 运行

### 方式一：直接用打包好的 exe

从 [Releases](../../releases) 下载 zip，解压后双击 `游戏打卡.exe`。

> `游戏打卡.exe` 必须和 `_internal` 文件夹放在一起，不能单独拿走。

### 方式二：从源码运行

需要 Python 3.10+ 和 Pillow：

```bash
pip install pillow
python game_checkin.pyw
```

Windows 上也可以直接双击 `启动打卡.bat`。

## 换背景图

三种方式，任选：

1. 在程序里右键空白处 →「更换背景图…」，会记在 `settings.json`
2. 改 `game_checkin.pyw` 开头的 `BACKGROUND_IMAGE`
3. 手动写 `settings.json`：`{"background": "D:\\图片\\bg.jpg"}`

图片会等比铺满窗口、居中裁切；删掉图片会自动退回内置的深色渐变。

## 数据

打卡记录存在程序同目录的 `data.json`，格式见 [data.example.json](data.example.json)。
每次操作立刻存盘；文件损坏时会自动备份成 `.bak` 再从空开始。

## 自定义外观

玻璃的虚化强度、白度、面板留白、行高等都放在 `game_checkin.pyw` 开头的常量区，
说明见 [自定义背景与特效.txt](自定义背景与特效.txt)。

## 自己打包 exe

```bash
pip install pyinstaller
py -m PyInstaller --noconfirm --onedir --noconsole --name GameCheckin --icon icon.ico ^
    --exclude-module numpy --exclude-module pandas --exclude-module matplotlib game_checkin.pyw
```

产物在 `dist/GameCheckin/`。

## 许可

[MIT](LICENSE)
