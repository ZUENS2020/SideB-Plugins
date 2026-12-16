# Side B · 插件市场

[播放器](https://github.com/ZUENS2020/SideBStudio) · [开发文档](https://github.com/ZUENS2020/SideBStudio/blob/main/sdk/README.md) · [机器可读索引](index.json)

在 Side B 打开「设置 → 插件 → 插件市场」，选择需要的功能。市场入口需要支持市场的新客户端。使用旧版本时，可从[对应版本的插件压缩包](https://github.com/ZUENS2020/SideBStudio/releases)中选择 .sbp 从文件安装。

| 功能 | 插件 |
|---|---|
| 本地音频 | NCM、FFmpeg 转码 |
| 歌词 | 本地歌词、译文对齐、网易云导出文件、LRCLIB 时间轴、自定义歌词后缀和逐行 JSON |
| 扩展 | JavaScript 引擎、查找同一艺人、曲目信息卡、鸢尾主题和听歌面板 |
| Windows x64 | VST3 效果器 |

插件默认没有网络授权。安装 LRCLIB 后需在客户端单独允许 lrclib.net。FFmpeg 插件需要系统提供 ffmpeg 与 ffprobe。

## 发布与校验

本仓库存放 Side B 项目构建的插件。索引内的 manifest 为原始清单字符串，sha256 对应 packages 目录下以摘要命名的 .sbp。旧平台构建保留，客户端只接受匹配当前版本信任清单的原生包。无 Python 或 Node 运行时。

维护者在审核来源后运行 `python catalog.py <插件包或发行版插件 ZIP> ...`，将索引与包一起提交。原生包必须与对应播放器同一批构建。插件市场不会读取曲库、音频或用户账号。

## 鸢尾界面示例

在支持市场的客户端启用 JavaScript 引擎，并安装「鸢尾 · 听歌面板」。它提供配色、侧栏尺寸、首页卡片圆角及自定义主页入口。点击听歌面板后才运行脚本。进度与音量通过原生滑杆绑定，不需要脚本定时刷新。
