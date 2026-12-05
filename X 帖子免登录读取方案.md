# Antigravity 读取 X（推特）帖子方案：免登录读正文 + 视频

目标：给 Antigravity 一个链接，它就能读出帖子正文、计数和媒体；帖子带视频时，能拿到视频直链并下载下来。**全程不登录、不向 X 要账号**，这是硬原则。

验证状态：下面每条路线都是我这边实测通过的，实测记录见第 7 节。今天（2026-12-06）刚又验过视频帖。

---

## 1. 结论先说

- **正文 + 图片 + 视频直链**：走路线 A（fxtwitter API），一次 JSON 请求全拿到，**这是主力**。
- **视频下载 / 字幕 / 转录**：路线 A 的直链直接 curl 下载即可；要字幕或转录走路线 B（yt-dlp + faster-whisper）。
- **fxtwitter 读不到时**（极少数）：走路线 C（Grok CLI，需 Grok 会员登录态）。
- **X 长文（Article）**：fxtwitter 经常只返回空正文，走路线 D（GraphQL + guest token）。
- **做不到的事**：Antigravity 不能直接搜 X（站内搜索的免登录路全死了，见第 6 节）。只能读「给定的链接」。要发现新帖，先用搜索引擎 `site:x.com` 找链接，再把链接喂进来验原文。

## 2. 决策树（Agent 按这个顺序走）

```
拿到一个 x.com / twitter.com 帖子链接
  → 从链接里解析出 handle 和 status id
  → 路线 A：GET https://api.fxtwitter.com/{handle}/status/{id}
      → code 200 且 tweet.text 非空：完成
          → 有 media.type == "video"：取 mp4 直链，curl 下载
          → 有 media.type == "photo"：取 url，即图片直链
      → text 为空，且帖子是长文（Article）：走路线 D
      → 报错 / 空结果：链接有误、帖子已删、或账号锁推 → 如实说读不到
      → 其他失败：走路线 C（Grok CLI）兜底
```

## 3. 路线 A：fxtwitter API（主力，免登录）

### 3.1 请求

```bash
curl -s "https://api.fxtwitter.com/{handle}/status/{id}"
```

- 无需任何 Key、Cookie、登录态，普通 GET 即可。
- 链接解析正则：`(x\.com|twitter\.com)/([^/?#]+)/status/(\d+)`，取第 2 组为 handle，第 3 组为 id。链接里常带 `?s=20` 这类参数，解析时先去掉 query 部分。

### 3.2 返回结构（实测字段，一字不差）

顶层：`{"code": 200, "message": "OK", "tweet": {...}}`。

`tweet` 里实测有的字段：

| 字段 | 说明 |
|---|---|
| `text` | 正文全文（显示文本，链接已展开为真实 URL） |
| `raw_text` | 原始正文，备用 |
| `author` | 作者对象：`screen_name`、`name`、`followers`、`following`、`description` 等 |
| `likes` / `retweets` / `replies` / `bookmarks` / `quotes` / `views` | 计数（`views` 是浏览量） |
| `created_at` / `created_timestamp` | 发布时间 |
| `lang` | 语言代码 |
| `media` | 媒体对象，见 3.3 |
| `possibly_sensitive` | 是否可能敏感 |
| `is_note_tweet` | 是否超长帖 |

### 3.3 媒体结构（视频的关键）

`tweet.media.all` 是一个数组，每项结构如下（2026-12-06 对一条 10 秒视频帖实测）：

```json
{
  "id": "2125183869502803968",
  "type": "video",
  "url": "https://video.twimg.com/amplify_video/.../vid/avc1/1808x1206/....mp4?tag=29",
  "thumbnail_url": "https://pbs.twimg.com/amplify_video_thumb/.../img/....jpg",
  "duration": 10.051,
  "width": 1808,
  "height": 1206,
  "format": "video/mp4",
  "formats": [
    {"url": "...m3u8?tag=29", "container": "m3u8"},
    {"url": ".../vid/avc1/404x270/....mp4?tag=29", "bitrate": 256000, "container": "mp4", "codec": "h264"},
    {"url": ".../vid/avc1/538x360/....mp4?tag=29", "bitrate": 832000, "container": "mp4", "codec": "h264"},
    {"url": ".../vid/avc1/1078x720/....mp4?tag=29", "bitrate": 2176000, "container": "mp4", "codec": "h264"},
    {"url": ".../vid/avc1/1808x1206/....mp4?tag=29", "bitrate": 10368000, "container": "mp4", "codec": "h264"}
  ]
}
```

取视频的规则：

- `type == "video"` 时，顶层 `url` 就是**最高码率的 mp4 直链**，直接下载即可。
- 要省流量：从 `formats[]` 里选 `container == "mp4"` 且 `bitrate` 最大的那条；不要选 m3u8（那是流地址，不是文件）。
- `type == "photo"` 时，`url` 就是图片直链。
- 动图（GIF）在 X 内部也是按视频走的，`type` 同样是 `"video"`。
- `duration` 是秒，`thumbnail_url` 是封面图。

下载命令（无需登录）：

```bash
curl -L -o video.mp4 "<上面取到的 mp4 直链>"
```

### 3.4 现成脚本（复制即用）

```python
#!/usr/bin/env python3
"""读一条 X 帖子：正文 + 计数 + 媒体（含视频直链），免登录。
用法：python3 xread.py <x.com 帖子链接> [--download DIR]
"""
import json, re, sys, urllib.request, os

def parse_url(url):
    m = re.search(r'(?:x\.com|twitter\.com)/([^/?#]+)/status/(\d+)', url)
    if not m:
        raise SystemExit('链接里找不到 handle 和 status id')
    return m.group(1), m.group(2)

def main():
    url, dl = sys.argv[1], None
    if '--download' in sys.argv:
        dl = sys.argv[sys.argv.index('--download') + 1]
    handle, sid = parse_url(url)
    api = f'https://api.fxtwitter.com/{handle}/status/{sid}'
    req = urllib.request.Request(api, headers={'User-Agent': 'Mozilla/5.0'})
    d = json.load(urllib.request.urlopen(req, timeout=30))
    t = d.get('tweet') or {}
    if d.get('code') != 200 or not t:
        raise SystemExit(f'fxtwitter 读不到：code={d.get("code")}（链接有误 / 已删 / 锁推）')
    a = t.get('author') or {}
    print(f"作者：{a.get('name')} (@{a.get('screen_name')})，粉丝 {a.get('followers')}")
    print(f"时间：{t.get('created_at')}，浏览 {t.get('views')}，赞 {t.get('likes')}，转 {t.get('retweets')}，评 {t.get('replies')}，收藏 {t.get('bookmarks')}")
    print('--- 正文 ---')
    print(t.get('text') or '')
    for i, m in enumerate((t.get('media') or {}).get('all', []), 1):
        print(f'--- 媒体 {i}：{m.get("type")}，{m.get("width")}x{m.get("height")}，时长 {m.get("duration")} 秒 ---')
        if m.get('type') == 'video':
            mp4s = [f for f in m.get('formats', []) if f.get('container') == 'mp4']
            best = max(mp4s, key=lambda f: f.get('bitrate', 0)) if mp4s else None
            vurl = (best or {}).get('url') or m.get('url')
            print('视频直链：', vurl)
            print('封面：', m.get('thumbnail_url'))
            if dl and vurl:
                os.makedirs(dl, exist_ok=True)
                out = os.path.join(dl, f'{sid}_{i}.mp4')
                urllib.request.urlretrieve(vurl, out)
                print('已下载：', out)
        else:
            print('图片直链：', m.get('url'))
    if not t.get('text'):
        print('注意：正文为空，可能是 X 长文（Article），走第 5 节的 GraphQL 路线。')

if __name__ == '__main__':
    main()
```

### 3.5 限制

- 必须给精确链接，不能搜。
- 锁推账号、已删帖子读不到（返回错误或空），不要硬编。
- X 长文（Article）正文经常为空，见第 5 节。
- fxtwitter 是第三方服务，哪天挂了就走路线 B/C。

## 4. 路线 B：yt-dlp（视频下载 / 字幕 / 转录兜底）

```bash
pip install yt-dlp

# 只取直链（不下载）
yt-dlp --no-check-certificate --get-url "<x.com 帖子链接>"

# 下载最佳画质
yt-dlp --no-check-certificate -f "bestvideo+bestaudio/best" -o "%(id)s.%(ext)s" "<x.com 帖子链接>"

# 顺带下字幕（如果帖子带字幕）
yt-dlp --no-check-certificate --write-subs --write-auto-subs --sub-langs "en.*,zh.*" "<x.com 帖子链接>"

# 只要音频，转录用
yt-dlp --no-check-certificate --extract-audio --audio-format wav "<x.com 帖子链接>"
```

说明：

- 公开帖子无需登录即可下载。
- `--no-check-certificate`：只在 TLS 拦截代理后面才需要（我这台虚拟机的出口代理会换证书，报 `CERTIFICATE_VERIFY_FAILED`）。在自己机器上先不加，报证书错再加。
- 转录：音频抽出来后用 faster-whisper 转文字。注意 faster-whisper 与 PyAV 19 不兼容的坑：不要走文件路径解码，用 Python 的 `wave` + numpy 把 16kHz 单声道 WAV 解成 float32 数组传给 `transcribe()`。
- 这条路线 2026-12-06 实测通过：同一条视频帖，`--get-url` 正常返回 video.twimg.com 的流地址。

## 5. 路线 C：Grok CLI（fxtwitter 失败时的兜底）

前提：有 Grok 会员并已登录（`grok` 命令行，登录态在 `~/.grok/auth.json`）。我这边 2026-11-25 已登录并实测通过。

```bash
grok -p "打开这个链接，告诉我全文内容：<x.com 帖子链接>"
```

- 单条帖子实测：读出的正文与 fxtwitter 逐字一致，计数更新鲜。
- 未实测：X 搜索、X 长文阅读。别指望它搜 X。
- 注意：这是走你自己的 Grok 会员登录态，不是免登录。按你的规矩，只有你明确选这条路才用。

## 6. 路线 D：X 长文（Article）专用 GraphQL

只在帖子是 X Article 且路线 A 返回空正文时用。核心是 guest token + 一个带文章字段的 operation：

1. 拿 guest token：`POST https://api.x.com/1.1/guest/activate.json`，带标准 bearer，返回 `guest_token`。
2. 调 `TweetResultByRestId`，operation ID 用带文章字段的版本 `Xl5pC_lBk_gcO2ItU39DQw`（yt-dlp 内置的 `2ICDjqPd81tulZcYrtpTuQ` 编译时不含 article 字段，拿不到正文）。
3. features 用 twikit 的 `TWEET_RESULT_BY_REST_ID_FEATURES`，关键两项必须开：`responsive_web_twitter_article_tweet_consumption_enabled: true`、`articles_preview_enabled: true`。
4. fieldToggles：`{"withArticleRichContentState": true, "withArticlePlainText": true}`。
5. 正文位置：`data.tweetResult.result.article.article_results.result.plain_text`；真正的提示词/代码块不在 plain_text 里，在 `content_state.entityMap` 的 MARKDOWN 类型 entity 的 `data.markdown` 里；图片在 `media_entities[].media_info.original_img_url`。

注意：operation ID 会过期（X 的搜索 queryId 就曾 404）。如果返回 404，先重新推导 queryId，别死磕旧值。2026-12-01 实测通过（Dan Koe 置顶长文 30,816 字全文）。

## 7. 死路清单（别浪费时间）

| 路 | 结果 |
|---|---|
| X 站内搜索直连（GraphQL SearchTimeline） | 404，已死 |
| twikit | 事务签名初始化失败，已死 |
| Nitter 各实例 / xcancel / RSSHub | offline / 451 / 302，已死 |
| snscrape | 停更，与 Python 3.12 不兼容 |
| Playwright stealth + 代理 | 仍 403，0 个 GraphQL 请求 |
| Brave HTML 搜索 | 429 |
| 官方 X API | Basic 约 $200/月；X Premium 会员 ≠ API 权限 |
| 搜索引擎 `site:x.com` | 能找链接、看标题和片段，但读不到全文，只能当「发现链接」的入口 |

## 8. 接入 Antigravity 的做法

推荐：**Skill + 脚本**，不用搭 MCP。

1. 在项目里建 `.agent/skills/x-reader/SKILL.md`，把第 2 节决策树、第 3 节字段表、第 3.5 节限制原样写进去。
2. 把 3.4 节的 `xread.py` 放进项目 `bin/`（或 tools/），Skill 里写明：拿到 x.com 链接 → 先跑 `python3 xread.py <链接>`。
3. Agent 的输出规范：
   - 先给逐字原文，再给计数与媒体清单；
   - 视频下载后给本地路径 + 时长，不要只给一个 URL 就算完；
   - 读不到就直说读不到（链接有误 / 已删 / 锁推 / 服务挂了），**不编造、不猜测正文**；
   - 要转录视频里说的话：先 yt-dlp 抽音频，再 faster-whisper，不要声称「看了视频」却没下载。
4. Windows 上的注意：curl 是系统自带的；Python 3.10+；yt-dlp 用 `pip install yt-dlp`；证书 flag 按第 4 节按需加。
5. 如果 Antigravity 跑在有 TLS 拦截代理的机器上（比如云端沙箱），curl 和 Python 请求都可能报证书错：curl 加 `-k`，Python 请求加 `ssl._create_unverified_context()`，或走 yt-dlp 的 `--no-check-certificate`。

## 9. 实测记录

| 日期 | 路线 | 内容 | 结果 |
|---|---|---|---|
| 2026-11-25 | Grok CLI | 单条 X 帖子 | 通过，正文与 fxtwitter 逐字一致 |
| 2026-12-01 | GraphQL | Dan Koe 置顶 Article（30,816 字） | 通过，全文 + 图片 |
| 2026-12-03 | fxtwitter | 红莲魔尊资源清单帖（纯文字 + 2 图） | 通过，星数逐项验过 |
| 2026-12-05 | fxtwitter | 同上帖复查 | 通过，浏览量 45,313 → 58,135 |
| 2026-12-06 | fxtwitter | 娜娜酱视频帖（10 秒视频） | 通过，`media.all[0].type == "video"`，mp4 直链 + 多码率 variants 全在 |
| 2026-12-06 | yt-dlp | 同一条视频帖 | 通过（加 `--no-check-certificate`），`--get-url` 返回流地址 |
