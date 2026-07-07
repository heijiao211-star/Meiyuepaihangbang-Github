# GitHub Monthly Rank Push

自动爬取 [OpenGithubs/github-monthly-rank](https://github.com/OpenGithubs/github-monthly-rank) 的每月飙升榜，通过 AI 生成通俗中文介绍，再通过 [PushPlus](https://www.pushplus.plus) 推送到微信。

## 定时规则

- 每月 2 号上午 9:00（北京时间）自动运行
- 也可以在 Actions 页面手动触发

## GitHub Secrets 配置

| Secret | 说明 |
|---|---|
| `PUSHPLUS_TOKEN` | PushPlus 的 token |
| `AI_API_KEY` | DeepSeek 等 AI 平台的 API key |
| `AI_BASE_URL` | 可选，默认 `https://api.deepseek.com` |
| `AI_MODEL` | 可选，默认 `deepseek-chat` |

## 数据来源

- [开源榜南 / OpenGithubs / github-monthly-rank](https://github.com/OpenGithubs/github-monthly-rank)
