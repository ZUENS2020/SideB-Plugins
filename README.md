# Side B · 插件索引

[播放器](https://github.com/ZUENS2020/SideBStudio) · [官方插件](https://github.com/ZUENS2020/SideB-Official-Plugins) · [基础合集](https://github.com/ZUENS2020/SideB-Essentials) · [索引](index.json)

插件作者维护自己的公开 GitHub 仓库。在 Side B 打开「设置 → 插件 → 插件市场」时，播放器读取这份索引。点击安装后才从作者的指定提交下载一个 .sbp，检查 SHA-256、清单、平台与API 2 原生包签名。安装不授予网络访问权限。

## 音乐来源

`kind: provider` 使用 API 2 的独立音乐协议。远端清单须声明协议版本、登录方式、操作、联网域名与 JavaScript 依赖。2.1 的只读目录可声明 `declarative: true`，省略脚本和引擎依赖。音乐来源按需安装，安装不会自动连接账号。域名与权限变更后需要重新授权。首次上架须使用兼容的 SDK 打包，待目标客户端验证完成后再固定到作者的发布提交。

## 聚合歌词

[聚合歌词](https://github.com/ZUENS2020/SideB-Official-Plugins#聚合歌词) 需要 JavaScript 引擎 2.0.0 或更新版本。请先更新引擎，安装插件后按需授权网易云音乐和 LRCLIB。

## 版本兼容

插件可以使用 `compatibility.host` 限制播放器版本，并在 `requires` 中为所需的能力指定版本范围。参见 [SDK 版本约束](https://github.com/ZUENS2020/SideB-SDK#版本约束)。索引保留每个历史构建的原始清单，旧客户端仍能选择可识别的版本。不能修改已发布的版本记录来追加要求。

同一个 ID 的多个版本可以在索引里共存。市场列表展示推荐版本，依赖入口可以指向满足范围的其他版本。同一版本仅最新修订参与依赖解析。校验器会检查每个有效版本的宿主范围、能力、命名依赖和互斥项能否同时满足。比如两个依赖分支都用同一个库，必须能选出一个共同版本。

## 依赖与冲突

2.1 的插件可以并列声明三种关系。协议和完整示例见 [SDK](https://github.com/ZUENS2020/SideB-SDK/blob/main/sdk/composition.md)。

| 字段 | 含义 |
| --- | --- |
| `requires` | 要求某项能力，可由任意兼容插件提供 |
| `depends` | 要求指定 ID 的插件及版本范围 |
| `conflicts` | 与指定 ID 和版本互斥，任一方声明即生效 |

本地运行 `python -I catalog.py` 和 `python -m unittest test_graph`。检查器为每个版本尝试寻找可同时满足宿主范围、依赖和互斥约束的组合。会拒绝无解的菱形依赖、循环和缺少必要版本的提案。两个插件提供同一主题属性时，由用户选择优先项，无需声明互斥。

新声明必须先在作者仓库发布成包，再以完整提交号添加到索引。不要改写旧条目或为本地草稿占用版本号。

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


## 原生界面扩展

索引校验器支持 `js-ui` 的 `appearance.style`。带新控件的包应声明 `compatibility.host` 为 `>=2.0.9` 或更高。发布者在自己的仓库托管打包文件，由索引锁定提交和文件摘要。

- 播放栏、封面与歌词插槽只能包含宿主支持的原生组件。提交时检查边界、重叠、主题范围和播放按钮。
- 原页面布局使用 placements[].layout，支持 page-home、page-library、page-recent、page-artists、page-albums、page-album、page-songs 和 page-source。具体页面优先于通用曲库布局。
- 音乐来源可在主页和侧栏声明入口，使用 page-source 定制自己的账号页。来源无权修改其他账号或全局主题。
- 脚本动态返回的页面由播放器在运行时验证。收录前请测试启用、更新、禁用和默认布局恢复。

测试示例只放在 SDK 中。

## 侧栏和虚拟目录

- js-ui 可用 appearance.navigation 排列侧栏分区、分组、内置路由及同包入口。只定制侧栏时可以省略 placements。
- provider.vfs 支持 remote 多根目录与 directory 只读目录。后者只允许用户选择一个目录，不允许联网域名、写操作或账号认证。远端仍需声明域名并逐项授权。
- 两者面向 2.0.9。提交前用 SDK 和 catalog.inspect 同时检查包，验证停用后导航恢复和旧挂载失效。SDK 的测试示例不进入市场索引。
