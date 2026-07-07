#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
GitHub 每月飙升榜 -> AI 生成中文简介 -> PushPlus 推送
数据源: https://github.com/OpenGithubs/github-monthly-rank
推送: https://www.pushplus.plus
"""
import json
import os
import re
import ssl
import urllib.request
from datetime import datetime, timedelta

PUSHPLUS_API = "https://www.pushplus.plus/send"
SOURCE_REPO = "OpenGithubs/github-monthly-rank"
RAW_BASE = f"https://raw.githubusercontent.com/{SOURCE_REPO}/main"


def fetch_latest_monthly_file():
    """找到最近一个月的榜单文件 YYYY/MM.md"""
    today = datetime.utcnow()
    # 月初榜单刚更新，保险起见优先取上个月
    candidate = today.replace(day=1) - timedelta(days=1)
    for _ in range(6):
        path = candidate.strftime("%Y/%m.md")
        url = f"{RAW_BASE}/{path}"
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                text = r.read().decode("utf-8", errors="ignore")
            print(f"[INFO] found latest monthly file: {path}")
            return text, candidate.strftime("%Y%m")
        except urllib.error.HTTPError as e:
            if e.code == 404:
                candidate = candidate.replace(day=1) - timedelta(days=1)
                continue
            raise
    raise RuntimeError("未找到最近 6 个月的榜单文件")


def parse_monthly_markdown(text):
    """解析月榜 markdown，返回项目列表"""
    rows = []
    # 按区块拆分
    blocks = re.split(r"\n(?=- \*\*榜单增长第\d+名)", text)
    for block in blocks:
        if "榜单增长第" not in block:
            continue
        rank_match = re.search(r"榜单增长第(\d+)名\s*[：\:]\s*([^\*\n]+?)\s*\*\*", block)
        url_match = re.search(r"开源地址\s*[：\:]\s*(https://github\.com/[^\s\)]+)", block)
        stars_match = re.search(r"总星标数量\s*[：\:]\s*([\d,]+)", block)
        growth_match = re.search(r"月Star增长量\s*[：\:]\s*([\d,]+)", block)
        desc_match = re.search(r"项目描述\s*[：\:]\s*([^\n]*)", block)

        if not rank_match or not url_match:
            continue

        name = rank_match.group(2).strip().rstrip("*").strip()
        url = url_match.group(1).strip()
        stars = stars_match.group(1).strip() if stars_match else "-"
        growth = growth_match.group(1).strip() if growth_match else "-"
        description = desc_match.group(1).strip() if desc_match else ""

        rows.append({
            "rank": int(rank_match.group(1)),
            "name": name,
            "url": url,
            "stars": stars,
            "growth": growth,
            "description": description,
        })

    rows.sort(key=lambda x: x["rank"])
    print(f"[INFO] parsed {len(rows)} rows")
    return rows


def github_api_request(path, token=None):
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "Mozilla/5.0",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(f"https://api.github.com/{path}", headers=headers)
    ctx = ssl.create_default_context()
    with urllib.request.urlopen(req, timeout=30, context=ctx) as r:
        return json.loads(r.read().decode("utf-8", errors="ignore"))


def fetch_repo_details(repo_name, token=None):
    """获取仓库详情、topics、语言、README 摘要"""
    try:
        info = github_api_request(f"repos/{repo_name}", token)
        description = info.get("description") or ""
        topics = ", ".join(info.get("topics", []))
        language = info.get("language") or ""

        readme = ""
        try:
            readme_data = github_api_request(f"repos/{repo_name}/readme", token)
            import base64
            readme_bytes = base64.b64decode(readme_data.get("content", ""))
            readme_text = readme_bytes.decode("utf-8", errors="ignore")
            # 简单清理 markdown
            readme_text = re.sub(r"!\[.*?\]\(.*?\)", "", readme_text)
            readme_text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", readme_text)
            readme_text = re.sub(r"[#*`\-_>\|]", "", readme_text)
            readme_text = re.sub(r"\s+", " ", readme_text).strip()
            readme = readme_text[:500]
        except Exception:
            pass

        return {
            "name": repo_name,
            "description": description,
            "topics": topics,
            "language": language,
            "readme": readme,
        }
    except Exception as e:
        print(f"[WARN] fetch_repo_details failed for {repo_name}: {e}")
        return None


def summarize_with_ai(repos):
    """调用 AI API 批量生成中文摘要"""
    api_key = os.environ.get("AI_API_KEY")
    base_url = os.environ.get("AI_BASE_URL", "https://api.deepseek.com")
    model = os.environ.get("AI_MODEL", "deepseek-chat")

    if not api_key:
        print("[WARN] AI_API_KEY 未设置，跳过 AI 摘要")
        return {r["name"]: "热门开源项目，点击查看详情。" for r in repos}

    repo_texts = []
    for idx, r in enumerate(repos, 1):
        text = f"{idx}. 项目名: {r['name']}\n"
        text += f"   英文描述: {r['description'] or '无'}\n"
        if r.get("topics"):
            text += f"   标签: {r['topics']}\n"
        if r.get("language"):
            text += f"   主要语言: {r['language']}\n"
        if r.get("readme"):
            text += f"   README 摘要: {r['readme'][:400]}\n"
        repo_texts.append(text)

    prompt = (
        "你是一个专门给中国小白用户介绍 GitHub 开源项目的中文技术博主。\n\n"
        "任务：根据下面每个项目的英文名、描述和 README 摘要，写一段地道的中文介绍。\n\n"
        "严格要求（必须遵守）：\n"
        "1. 必须用纯中文输出，不允许出现任何英文单词、英文句子、英文缩写。\n"
        "2. 每个项目写 2-3 句话，40-60 个汉字。\n"
        "3. 介绍要自然多样，不能每句都以‘就像’‘好比’‘相当于’开头。\n"
        "4. 可以换着这样开头：直接说功能、讲一个使用场景、用‘简单来说’‘说白了就是’‘它能帮你’等。\n"
        "5. 第一句说它是干什么的，第二句说它能解决什么问题或适合谁用。\n"
        "6. 不要专业术语，不要‘赋能’‘抓手’‘闭环’这类空话。\n"
        "7. 输出格式必须是 JSON，键是项目全名，值是中文介绍。\n\n"
        + "\n".join(repo_texts)
        + "\n\n请严格按照以下 JSON 格式返回，不要有任何额外解释，键必须是项目全名：\n"
        + "{\"owner/repo\": \"40-60字的地道中文介绍\", ...}"
    )

    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": "你是中文开源项目介绍助手，只输出纯中文 JSON，绝对不允许出现英文。"},
            {"role": "user", "content": prompt},
        ],
        "temperature": 0.4,
        "max_tokens": 3000,
    }

    req = urllib.request.Request(
        f"{base_url}/v1/chat/completions",
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={
            "Content-Type": "application/json; charset=utf-8",
            "Authorization": f"Bearer {api_key}",
            "User-Agent": "Mozilla/5.0",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            resp = json.loads(r.read().decode("utf-8", errors="ignore"))
        content = resp["choices"][0]["message"]["content"]
        print(f"[DEBUG] AI raw response preview: {content[:800]}")

        summaries = {}
        code_block = re.search(r"```(?:json)?\s*([\s\S]*?)```", content)
        if code_block:
            try:
                summaries = json.loads(code_block.group(1).strip())
            except Exception:
                pass

        if not summaries:
            json_match = re.search(r"\{[\s\S]*\}", content)
            if json_match:
                try:
                    summaries = json.loads(json_match.group())
                except Exception:
                    pass

        print(f"[DEBUG] parsed {len(summaries)} summaries, keys: {list(summaries.keys())[:10]}")

        result = {}
        for r in repos:
            name = r["name"]
            summary = summaries.get(name, "")
            if not summary:
                short_name = name.split("/")[-1]
                for k in summaries:
                    if k == short_name or k.endswith(f"/{short_name}"):
                        summary = summaries[k]
                        break
            if not summary or not isinstance(summary, str):
                summary = "这个项目本月升幅不错，可以点击名字看看是不是你想要的工具。"
            result[name] = summary
        return result
    except Exception as e:
        print(f"[WARN] AI summary failed: {e}")
        return {r["name"]: "本月热门开源项目，点击名字查看详情。" for r in repos}


def format_message(rows, summaries, month_label):
    """生成高级 HTML 推送排版"""
    formatted_date = f"{month_label[:4]}.{month_label[4:]}"

    cards = []
    for r in rows[:20]:
        intro = summaries.get(r["name"], "暂无介绍")
        intro = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", r"\1", intro)
        intro = intro.replace("\n", " ")
        growth_num = r["growth"].replace(",", "")
        cards.append(
            f'  <div class="card">\n'
            f'    <div class="rank">{r["rank"]}</div>\n'
            f'    <div class="content">\n'
            f'      <a href="{r["url"]}" class="repo-name">{r["name"]}</a>\n'
            f'      <div class="meta">\n'
            f'        <span class="stars">{r["stars"]} stars</span>\n'
            f'        <span class="growth">+{growth_num}</span>\n'
            f'      </div>\n'
            f'      <p class="desc">{intro}</p>\n'
            f'    </div>\n'
            f'  </div>'
        )

    html = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<link href="https://fonts.googleapis.com/css2?family=Geist:wght@400;500;600;700;800&display=swap" rel="stylesheet">
<style>
  body{{margin:0;padding:0;background:#0c0c0e;font-family:'Geist',-apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif;-webkit-font-smoothing:antialiased;}}
  .wrap{{max-width:720px;margin:0 auto;padding:48px 24px;}}
  .hero{{position:relative;background:linear-gradient(160deg,#18181c 0%,#111114 60%,#0d0d0f 100%);border:1px solid rgba(255,255,255,0.06);border-radius:32px;padding:42px 36px;margin-bottom:32px;overflow:hidden;}}
  .hero::before{{content:'';position:absolute;top:0;left:0;right:0;height:1px;background:linear-gradient(90deg,transparent,rgba(255,255,255,0.12),transparent);}}
  .kicker{{font-size:11px;font-weight:700;letter-spacing:0.22em;color:#6b7280;text-transform:uppercase;margin-bottom:16px;}}
  .hero h1{{margin:0;font-size:42px;font-weight:800;color:#fafafa;letter-spacing:-0.04em;line-height:1.05;}}
  .hero p{{margin:14px 0 0 0;font-size:16px;color:#9ca3af;font-weight:500;max-width:480px;}}
  .card{{position:relative;background:#141417;border:1px solid rgba(255,255,255,0.05);border-radius:24px;padding:26px;margin-bottom:16px;display:flex;gap:20px;align-items:flex-start;}}
  .card::after{{content:'';position:absolute;top:0;left:24px;right:24px;height:1px;background:linear-gradient(90deg,transparent,rgba(255,255,255,0.06),transparent);}}
  .rank{{font-size:38px;font-weight:800;color:#10b981;line-height:1;min-width:48px;text-align:left;letter-spacing:-0.05em;}}
  .content{{flex:1;min-width:0;}}
  .repo-name{{font-size:18px;font-weight:700;color:#f3f4f6;margin-bottom:8px;text-decoration:none;display:block;letter-spacing:-0.01em;}}
  .meta{{display:flex;align-items:center;gap:12px;margin-bottom:14px;flex-wrap:wrap;}}
  .stars{{font-size:13px;font-weight:600;color:#6b7280;}}
  .growth{{font-size:12px;font-weight:700;color:#10b981;background:rgba(16,185,129,0.08);padding:5px 11px;border-radius:100px;border:1px solid rgba(16,185,129,0.14);}}
  .desc{{margin:0;font-size:15px;color:#d1d5db;line-height:1.75;}}
  .footer{{text-align:center;padding:32px 0 0 0;}}
  .footer a{{color:#52525b;font-size:13px;text-decoration:none;font-weight:500;letter-spacing:0.01em;}}
</style>
</head>
<body>
<div class="wrap">
  <div class="hero">
    <div class="kicker">GitHub Monthly Rank</div>
    <h1>每月飙升榜 Top20</h1>
    <p>{formatted_date} 期 · 精选本月最值得关注的开源项目</p>
  </div>
{chr(10).join(cards)}
  <div class="footer">
    <a href="https://github.com/OpenGithubs/github-monthly-rank">数据来源: OpenGithubs/github-monthly-rank</a>
  </div>
</div>
</body>
</html>"""
    return html


def push_to_pushplus(token, title, content):
    payload = {
        "token": token,
        "title": title,
        "content": content,
        "template": "html",
    }
    req = urllib.request.Request(
        PUSHPLUS_API,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={
            "Content-Type": "application/json; charset=utf-8",
            "User-Agent": "Mozilla/5.0",
        },
    )
    with urllib.request.urlopen(req, timeout=30) as r:
        resp = r.read().decode("utf-8", errors="ignore")
        print("[INFO] pushplus response:", resp)
        data = json.loads(resp)
        if data.get("code") != 200:
            raise RuntimeError(f"PushPlus 推送失败: {resp}")


def main():
    token = os.environ.get("PUSHPLUS_TOKEN")
    if not token:
        print("Error: 环境变量 PUSHPLUS_TOKEN 未设置")
        return

    github_token = os.environ.get("GITHUB_TOKEN")

    text, month_label = fetch_latest_monthly_file()
    rows = parse_monthly_markdown(text)
    if not rows:
        print("Error: 未解析到任何项目")
        return

    print("[INFO] fetching repo details...")
    repos = []
    for r in rows[:20]:
        detail = fetch_repo_details(r["name"], github_token)
        if detail:
            repos.append(detail)
        else:
            repos.append({
                "name": r["name"],
                "description": r.get("description", ""),
                "topics": "",
                "language": "",
                "readme": "",
            })

    print("[INFO] generating AI summaries...")
    summaries = summarize_with_ai(repos)

    msg = format_message(rows, summaries, month_label)
    title = f"GitHub 每月飙升榜 ({month_label})"
    push_to_pushplus(token, title, msg)
    print("[INFO] 推送完成")


if __name__ == "__main__":
    main()
