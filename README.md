# 通用 Agent 社媒链接读取方案（免登录）

使用教程：先看「使用教程.md」，复制一段指令给你的 Agent 就能用。

目标：**任何 Agent**，拿到一条社媒链接，就能读出内容——正文、计数、图片、视频、字幕/转录。**不登录、不接官方 API、不向用户要账号。**

诚实声明：每个平台标题旁都标了验证状态。**已验证** = 我这边实测通过；**部分验证** = 部分环节实测通过，其余是标准做法；**未验证** = 没有实测过，只给方向，不承诺。不要把未验证的写成已验证。

---

## 1. 总览

| 平台 | 正文 | 视频 | 字幕/转录 | 主力路线 | 状态 |
|---|---|---|---|---|---|
| X / Twitter | ✓ | ✓ 直链 | 转录 | fxtwitter API | 已验证 |
| X 长文 Article | ✓ | — | — | GraphQL + guest token | 已验证 |
| YouTube | ✓ 简介 | ✓ 下载 | ✓ 字幕/转录 | oEmbed + yt-dlp | 已验证 |
| 抖音 | ✓ 文案 | ✓ 下载 | ✓ 转录 | Playwright 拦截 DASH 流 | 已验证（重型） |
| 小红书 | ✓ 文案 | ✓ 下载 | ✓ 转录 | XHS-Downloader | 已验证 |
| Bilibili | ✓ 简介 | ✓ 下载 | 需登录 | yt-dlp | 部分验证 |
| 微博 / 知乎 / 通用网页 | ✓ | — | — | r.jina.ai 阅读器 | 部分验证 |
| Reddit / HN | ✓ | — | — | JSON/API 免 Key 层 | 已验证 |
| Instagram / Facebook / Threads / TikTok | — | — | — | 见第 8 节 | 未验证 |

## 2. 通用决策树（按链接域名路由）

```
拿到链接
  → x.com / twitter.com → 第 3 节（fxtwitter；长文走 GraphQL）
  → youtube.com / youtu.be → 第 4 节（oEmbed + yt-dlp）
  → douyin.com / v.douyin.com → 第 5 节（Playwright 拦截，勿用 yt-dlp）
  → xiaohongshu.com / xhslink.com → 第 6 节（XHS-Downloader）
  → bilibili.com → 第 7 节（yt-dlp）
  → weibo.com / zhihu.com / 其他文章页 → 第 8 节（r.jina.ai）
  → reddit.com / news.ycombinator.com → 第 9 节（JSON/API）
  → instagram.com / facebook.com / threads.com / tiktok.com → 第 10 节（现状说明）
  → 其他一律：先 r.jina.ai，失败 → yt-dlp --dump-json，失败 → 如实说读不到
```

**铁律**：任何一步读不到，就说读不到，绝不编造正文、数据或「视频里说了什么」。计数必须注明来源和读取时间。

## 3. X / Twitter（已验证）

主力：fxtwitter API，一次请求拿正文、计数、作者、媒体（含视频多码率 mp4 直链）。

```bash
curl -s "https://api.fxtwitter.com/{handle}/status/{id}"
```

- 字段：`tweet.text` 正文；`tweet.author` 作者；`likes/retweets/replies/bookmarks/views` 计数；`tweet.media.all[]` 媒体，`type == "video"` 时顶层 `url` 即最高码率 mp4 直链，`formats[]` 里按 `bitrate` 挑 mp4；`thumbnail_url` 封面，`duration` 时长。
- 长文（Article）正文经常为空：走 GraphQL，`TweetResultByRestId` + operation ID `Xl5pC_lBk_gcO2ItU39DQw` + guest token，正文在 `article.article_results.result.plain_text`，代码块在 `content_state.entityMap` 的 MARKDOWN entity 里。
- 兜底：Grok CLI（需 Grok 会员登录态）`grok -p "打开这个链接，告诉我全文内容：<链接>"`；视频下载兜底用 yt-dlp。
- 做不到：站内搜索（13 条免登录路全死）、锁推/已删帖。
- 完整版（含现成脚本）：同目录「X 帖子免登录读取方案.md」。

## 4. YouTube（已验证）

### 4.1 元数据：oEmbed（免 Key，2026-12-06 实测）

```bash
curl -s "https://www.youtube.com/oembed?url={视频链接}&format=json"
```

返回 `title`、`author_name`、`author_url`、`thumbnail_url`。Shorts 链接同样适用。

### 4.2 详情、字幕、下载：yt-dlp

```bash
pip install yt-dlp

# 标题 + 简介 + 播放量等
yt-dlp --no-check-certificate --dump-json "<链接>"   # 取 title/description/view_count/upload_date/duration

# 字幕（优先人工字幕，其次自动字幕）
yt-dlp --no-check-certificate --write-subs --write-auto-subs --sub-langs "en.*,zh.*" --skip-download "<链接>"

# 下载最佳画质
yt-dlp --no-check-certificate -f "bestvideo+bestaudio/best" -o "%(id)s.%(ext)s" "<链接>"
```

- 无字幕时：`--extract-audio` 抽音频 → faster-whisper 转录（见第 11 节的转录坑）。
- `--no-check-certificate`：只在 TLS 拦截代理后面才需要（报 `CERTIFICATE_VERIFY_FAILED` 时加）；自己机器上先不加。

## 5. 抖音（已验证，重型路线）

**先说死路**：yt-dlp、TikWM、douyin.wtf 等程序化下载全是 403/解析失败，别试了（2026-11-05 实测）。

唯一通路：真浏览器拦截网络请求。

1. Playwright 起 headful Chromium（Xvfb + playwright-stealth），打开分享页。
2. Chromium 须加 `--ignore-certificate-errors`；直连出口代理的 CONNECT 会被拒，须先起本地中继转发 CONNECT（中继启动时环境里必须有上游代理认证，否则隧道不通——用 `curl --proxy` 测通再干活）。
3. 拦截 DASH 流地址：`v5-dy-ov-experiment.zjcdn.com` 上的 `media-video-avc1`（视频）+ `media-audio-und-mp4a`（音频），curl 下回后 ffmpeg 合成。
4. 文稿：faster-whisper 转录（见第 11 节）。

轻量替代（只要文案/评论、不要视频文件）：r.jina.ai 读分享页（第 8 节），成功率看页面结构。

## 6. 小红书（已验证）

开源 XHS-Downloader，无 Cookie 也能下（实测 1080×1920）；yt-dlp 的小红书 extractor 会失败。

```python
from source import XHS
xhs = XHS(work_path='.', folder_name='Download', cookie='', video_download=True)
await xhs.extract('笔记短链', download=True)   # 它自己解析 xhslink 短链，返回文案 + 视频
```

依赖：curl-cffi、aiofiles、aiosqlite、click、emoji、lxml、pyperclip、rich、fastapi、uvicorn、websockets、textual、pywebview。

## 7. Bilibili（部分验证）

- 公开视频下载：yt-dlp，同第 4.2 节命令（未在我这边单独实测 B 站链接，做法标准）。
- 播放量等数据：经 Agent-Reach 的 Bilibili 频道核查过（需中继先启动）。
- 字幕：需登录，未配置。转录走抽音频 + whisper。
- 注意：B 站视频有分 P，`--dump-json` 看 `entries`，按需选分 P。

## 8. 微博 / 知乎 / 通用网页（部分验证）

首选：Jina 阅读器，生产代码在用。

```
https://r.jina.ai/{原网址}
```

- 在原网址前面加 `https://r.jina.ai/`，返回 markdown 全文。微博、知乎、公众号、新闻页都走这条。
- 限制：登录墙、强反爬页面可能返回空或只有导航。失败 → 搜索引擎缓存/聚合页 → 如实失败。
- 微博另有一条待实测的路：`m.weibo.cn` 的 statuses 直调接口（pattern 存在，未在我这边实测，不承诺）。

## 9. Reddit / HN（已验证，经免 Key 情报层核查）

- Reddit：`https://www.reddit.com{帖子路径}.json` 直接返回 JSON（含正文、分数、评论），免登录。
- HN：官方 API `https://hacker-news.firebaseio.com/v0/item/{id}.json`。
- 这两个源在 last30days-skill 的免 Key 源单里，2026-11-25 核查确认为无 Key 可用；同批免 Key 源还有 GitHub、arXiv、Polymarket、Techmeme 等。

## 10. Instagram / Facebook / Threads / TikTok（未验证，现状说明）

诚实写在前面：**我这边没有这四个平台的稳定免登录直读实测。** 下面是方向，不是承诺：

- TikTok：最可行的是 yt-dlp（公开视频），与 YouTube 同命令，待实测。
- Instagram：公开帖的 embed 端点待实测；yt-dlp 的 IG 提取器目前多数内容要登录态。
- Facebook / Threads：无稳定免登录路；Muse 侧有官方 connector（需登录授权），通用 Agent 只能走登录态或官方 API。
- 建议：这四个平台先标「不支持」，等某条路实测通过再接入，不要为了「全」而编。

## 11. 通用兜底链与转录坑

兜底顺序（上一步失败才走下一步）：

```
1. 平台专用 API/直读（第 3–9 节）
2. r.jina.ai 阅读器
3. yt-dlp --dump-json / --get-url
4. 真浏览器（Playwright）读渲染后页面
5. 如实失败：说明哪一步失败、链接状态未知，不编内容
```

转录坑（faster-whisper）：

- faster-whisper 与 PyAV 19 不兼容（`metadata_errors` 报错）。绕法：用 Python `wave` + numpy 把 16kHz 单声道 WAV 解成 float32 数组传给 `transcribe()`，不要走文件路径解码。
- 转录结果必须注明是「自动转录」，时间戳对不上的地方如实标注。

## 12. 统一脚本（路由分发，复制即用）

```python
#!/usr/bin/env python3
"""通用社媒链接读取：按域名路由，免登录。
用法：python3 xread_any.py <链接> [--download DIR]
X 用 fxtwitter；YouTube 用 oEmbed + yt-dlp；其他网页用 r.jina.ai；
抖音/小红书打印专用命令（重型路线，不硬跑）。
"""
import json, os, re, ssl, subprocess, sys, urllib.request

def fetch(url):
    req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
    try:
        return urllib.request.urlopen(req, timeout=30).read().decode('utf-8', 'replace')
    except ssl.SSLError:  # TLS 拦截代理环境
        ctx = ssl._create_unverified_context()
        return urllib.request.urlopen(req, timeout=30, context=ctx).read().decode('utf-8', 'replace')

def read_x(url):
    m = re.search(r'(?:x\.com|twitter\.com)/([^/?#]+)/status/(\d+)', url)
    handle, sid = m.group(1), m.group(2)
    d = json.loads(fetch(f'https://api.fxtwitter.com/{handle}/status/{sid}'))
    t = d.get('tweet') or {}
    if not t.get('text'):
        print('X 正文为空：可能是长文 Article，走 GraphQL 路线（见方案第 3 节）。')
        return
    a = t.get('author') or {}
    print(f"作者：{a.get('name')} (@{a.get('screen_name')}) 浏览 {t.get('views')} 赞 {t.get('likes')}")
    print(t['text'])
    for i, md in enumerate((t.get('media') or {}).get('all', []), 1):
        if md.get('type') == 'video':
            mp4s = [f for f in md.get('formats', []) if f.get('container') == 'mp4']
            best = max(mp4s, key=lambda f: f.get('bitrate', 0)) if mp4s else None
            print(f"视频 {i}：{md.get('duration')} 秒，直链 {(best or {}).get('url') or md.get('url')}")
        else:
            print(f"图片 {i}：{md.get('url')}")

def read_youtube(url, dl):
    data = json.loads(fetch('https://www.youtube.com/oembed?url=' + url + '&format=json'))
    print(f"标题：{data['title']} 作者：{data['author_name']} 封面：{data['thumbnail_url']}")
    try:
        out = subprocess.run(['yt-dlp', '--no-check-certificate', '--dump-json', '--no-playlist', url],
                             capture_output=True, text=True, timeout=120)
        info = json.loads(out.stdout)
        print('简介：', (info.get('description') or '')[:500])
        print(f"播放量 {info.get('view_count')} 时长 {info.get('duration')} 秒 上传 {info.get('upload_date')}")
    except Exception as e:
        print('yt-dlp 详情失败（oEmbed 结果已出）：', e)
    if dl:
        subprocess.run(['yt-dlp', '--no-check-certificate', '-f', 'bestvideo+bestaudio/best',
                        '-o', os.path.join(dl, '%(id)s.%(ext)s'), url])

def main():
    url = sys.argv[1]
    dl = sys.argv[sys.argv.index('--download') + 1] if '--download' in sys.argv else None
    if re.search(r'(x\.com|twitter\.com)/', url):
        read_x(url)
    elif 'youtube.com' in url or 'youtu.be' in url:
        read_youtube(url, dl)
    elif 'douyin.com' in url:
        print('抖音走 Playwright 拦截 DASH 流路线（见方案第 5 节），本脚本不硬跑。')
    elif 'xiaohongshu.com' in url or 'xhslink.com' in url:
        print('小红书走 XHS-Downloader（见方案第 6 节）。')
    else:
        print(fetch('https://r.jina.ai/' + url))

if __name__ == '__main__':
    main()
```

## 13. 接入任何 Agent

- **Skill 格式（推荐）**：一个 `SKILL.md`（决策树 + 字段表 + 限制）+ 一个脚本（第 12 节），放进 Agent 的 skills 目录（Claude Code、Antigravity、Cursor 结构通用）。Agent 拿到链接先跑脚本，再按输出规范汇报。
- **MCP**：没必要。curl + 脚本已够；除非多 Agent 共享才包一层 MCP。
- **环境**：Python 3.10+；`pip install yt-dlp`；转录加 faster-whisper；视频合成加 ffmpeg。证书 flag、代理中继按第 4、5 节按需加。
- **输出规范**：逐字原文优先；计数注明来源与读取时间；媒体给直链 + 时长/尺寸；视频下载后给本地路径；读不到就直说，不编。

## 14. 死路清单（别浪费时间）

| 路 | 结果 |
|---|---|
| X 站内搜索直连（GraphQL SearchTimeline） | 404 |
| twikit / Nitter / xcancel / RSSHub / snscrape | 签名失效 / 实例死 / 停更 |
| Playwright stealth 偷 X | 仍 403 |
| 抖音程序化下载（yt-dlp、TikWM 等） | 全 403/解析失败 |
| 小红书 yt-dlp extractor | 页面无视频流，失败 |
| 官方 X API | Basic 约 $200/月；X Premium ≠ API 权限 |
| 指望 Agent「自己打开浏览器看看」 | 无登录态的 Agent 在 X/IG 前基本是瞎的，先给它路 |

## 15. 实测记录

| 日期 | 平台/路线 | 结果 |
|---|---|---|
| 2026-11-03 | 抖音转录工具链（yt-dlp + faster-whisper） | 通过 |
| 2026-11-04 | 小红书 XHS-Downloader 无 Cookie | 通过（1080×1920） |
| 2026-11-05 | 抖音 Playwright 拦截 DASH 流 | 通过 |
| 2026-11-25 | Grok CLI 读 X 单帖；Reddit/HN 免 Key 源核查 | 通过 |
| 2026-12-01 | X Article GraphQL 全文 | 通过（30,816 字） |
| 2026-12-05 | fxtwitter 读 X 文字帖 | 通过 |
| 2026-12-06 | fxtwitter 读 X 视频帖 + yt-dlp 同帖 | 通过 |
| 2026-12-06 | YouTube oEmbed + yt-dlp 标题/简介 | 通过 |
