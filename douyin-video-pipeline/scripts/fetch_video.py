"""下载抖音视频 (无水印母版) 并落盘为 source_raw.mp4。

抖音 web 端 play_addr 母版本来就不含抖音水印 (抖音水印是客户端保存本地时叠加的),
所以要处理的只有作者自带的账号角标。
"""
import asyncio, json, os, sys, argparse

import httpx  # noqa: F401  (保留依赖声明)
from playwright.async_api import async_playwright

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")


async def get_info(vid, out):
    detail = {}
    async with async_playwright() as p:
        browser = await p.chromium.launch(
            headless=True,
            args=["--disable-blink-features=AutomationControlled", "--no-sandbox"])
        ctx = await browser.new_context(user_agent=UA, viewport={"width": 1280, "height": 900},
                                        locale="zh-CN", timezone_id="Asia/Shanghai")
        await ctx.add_init_script("""
            Object.defineProperty(navigator,'webdriver',{get:()=>undefined});
            window.chrome={runtime:{}};
        """)
        page = await ctx.new_page()

        async def on_resp(r):
            if "aweme/v1/web/aweme/detail" in r.url:
                try:
                    b = await r.json()
                    if b.get("aweme_detail"):
                        detail.update(b["aweme_detail"])
                except Exception:
                    pass

        page.on("response", on_resp)
        await page.goto(f"https://www.douyin.com/video/{vid}",
                        wait_until="domcontentloaded", timeout=60000)
        for _ in range(15):
            await page.wait_for_timeout(1500)
            if detail:
                break
        cookies = await ctx.cookies()
        await browser.close()
    return detail, cookies


def pick_urls(detail):
    vi = detail.get("video") or {}
    out = []
    for key in ("play_addr", "play_addr_h264", "download_addr", "play_api",
                "bit_rate", "play_addr_265"):
        v = vi.get(key)
        if isinstance(v, dict):
            for u in (v.get("url_list") or []):
                out.append((key, u))
        elif isinstance(v, list):
            for it in v:
                if isinstance(it, dict):
                    for u in (it.get("url_list") or []):
                        out.append((key + ":" + str(it.get("gear_name", "")), u))
                    if it.get("play_api"):
                        out.append((key + ":api", it["play_api"]))
    return out


async def download(vid, urls, cookies, out):
    referer = f"https://www.douyin.com/video/{vid}"
    async with async_playwright() as p:
        browser = await p.chromium.launch(
            headless=True,
            args=["--disable-blink-features=AutomationControlled", "--no-sandbox"])
        ctx = await browser.new_context(user_agent=UA, locale="zh-CN")
        await ctx.add_cookies([
            {"name": c["name"], "value": c["value"], "domain": c["domain"], "path": c["path"]}
            for c in cookies if c["name"]
        ])
        page = await ctx.new_page()
        done = False
        for kind, u in urls:
            if u.startswith("blob:") or not u.startswith("http"):
                continue
            if not any(d in u for d in ("douyinvod.com", "douyinstatic.com", "douyin.com/aweme")):
                continue
            try:
                resp = await ctx.request.get(u, headers={"Referer": referer})
                if resp.status != 200:
                    print(f"[skip] {kind} status={resp.status}")
                    continue
                body = await resp.body()
                if len(body) < 100_000:
                    print(f"[skip] {kind} too small {len(body)}")
                    continue
                path = os.path.join(out, "source_raw.mp4")
                with open(path, "wb") as f:
                    f.write(body)
                print(f"[OK] {kind} -> source_raw.mp4 ({len(body)/1048576:.1f} MB)")
                done = True
                break
            except Exception as e:
                print(f"[err] {kind}: {type(e).__name__} {str(e)[:140]}")
        await browser.close()
        return done


async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("vid")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    os.makedirs(args.out, exist_ok=True)
    detail, cookies = await get_info(args.vid, args.out)
    if not detail:
        print("no detail — JS 挑战未通过, 重试或换网络")
        sys.exit(1)

    json.dump({"detail": detail, "cookies": cookies},
              open(os.path.join(args.out, "douyin_detail.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)

    d = detail
    au = d.get("author") or {}
    st = d.get("statistics") or {}
    vi = d.get("video") or {}
    meta = {
        "标题": d.get("desc"),
        "作者": au.get("nickname"),
        "时长秒": round((d.get("duration") or 0) / 1000, 2),
        "参数": f"{vi.get('width')}x{vi.get('height')}",
        "互动": {"点赞": st.get("digg_count"), "评论": st.get("comment_count"),
                 "转发": st.get("share_count"), "收藏": st.get("collect_count")},
        "话题": [t.get("hashtag_name") for t in (d.get("text_extra") or []) if t.get("hashtag_name")],
        "分类": [t.get("tag_name") for t in (d.get("video_tag") or []) if t.get("tag_name")],
    }
    json.dump(meta, open(os.path.join(args.out, "meta.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    print(f"[meta] {meta['作者']} | {meta['时长秒']}s | {meta['参数']}")

    urls = pick_urls(detail)
    print(f"候选播放地址 {len(urls)} 条")
    if not await download(args.vid, urls, cookies, args.out):
        print("所有地址下载失败")
        sys.exit(1)


if __name__ == "__main__":
    asyncio.run(main())
