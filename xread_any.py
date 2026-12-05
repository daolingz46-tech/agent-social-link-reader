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
