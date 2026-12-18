# Side B · 插件索引

[播放器](https://github.com/ZUENS2020/SideBStudio) · [官方插件](https://github.com/ZUENS2020/SideB-Official-Plugins) · [基础合集](https://github.com/ZUENS2020/SideB-Essentials) · [索引](index.json)

插件作者维护自己的公开 GitHub 仓库。在 Side B 打开「设置 → 插件 → 插件市场」时，播放器读取这份索引。点击安装后才从作者的指定提交下载一个 .sbp，检查 SHA-256、清单、平台与API 2 原生包签名。安装不授予网络访问权限。

## 聚合歌词

[聚合歌词](https://github.com/ZUENS2020/SideB-Official-Plugins#聚合歌词) 需要 JavaScript 引擎 2.0.0 或更新版本。请先更新引擎，安装插件后按需授权网易云音乐和 LRCLIB。

## 版本兼容

插件可以使用 `compatibility.host` 限制播放器版本，并在 `requires` 中为所需的能力指定版本范围。参见 [SDK 版本约束](https://github.com/ZUENS2020/SideB-SDK#版本约束)。索引保留每个历史构建的原始清单，旧客户端仍能选择可识别的版本。不能修改已发布的版本记录来追加要求。

## 提交插件

1. 在作者仓库中提交 .sbp。用 git rev-parse HEAD 取得已推送的完整 40 位小写提交号。包需由 Git 直接托管，不能是 LFS 指针、标签或浮动分支。
2. Fork 本仓库，在根目录运行下面的命令。替换示例的作者、仓库、提交号与路径。
3. 提交 index.json 并发起 PR，附上源码、功能、许可、权限用途和测试说明。维护者需要核对发布者身份、源码与包的对应关系。CI 不执行插件。

~~~sh
python catalog.py --add OWNER/REPO FULL_COMMIT_SHA dist/plugin.sbp
python catalog.py --verify
~~~

## 版本规则

每个 ID 绑定一个作者仓库。每个版本使用 X.Y.Z，revision 为同版本下递增的构建号，各平台独立添加。已收录记录保持不可变。客户端先检查兼容性，再按版本数字与构建号选择最新可用包。保留原始 manifest 字符串可核对原生清单指纹。仓库、提交号和路径共同锁定发行文件，摘要不能代替作者审核。

索引不托管插件文件。仅接收 API 2 清单。用 `python official.py <发行提交> <源码提交>` 从已验签的官方发行目录生成独立候选索引。人工复核后再更新正式索引。

## 下架记录

客户端只读取 index.json。已下架的 SDK 示例留在 retired.json 供历史版本核验，其 ID 保留，不参与市场搜索、安装和更新。测试夹具只在开发环境生成。

## 许可

本仓库的原创代码采用 [GNU AGPL v3.0 only](https://github.com/ZUENS2020/SideB-Plugins/blob/main/LICENSE)。第三方组件、素材及索引指向的外部项目保留各自许可。
