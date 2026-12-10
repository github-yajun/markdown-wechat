# markdown-wechat

把微信聊天记录整理成结构化 Markdown 纪要的 [CodeBuddy](https://www.codebuddy.ai) Skill。

粘一段群聊记录进去，得到一份能直接归档、转发的纪要：结论在前、时间线在后，工单号与数量逐字保留，模糊信息集中到"待确认"。

## 功能

- **结构化解析**：自动识别发言人、时间、正文、`@提及`、Tab 分隔的工单行与图片附件
- **八节纪要模板**：结论速览 / 时间线 / 决策与变更 / 生产计划 / 待办 / 待确认 / 附件 / 原始记录
- **不臆造**：图片只登记文件名与时间，冲突信息并列写入"待确认"，取消的工单显式标注
- **零外部依赖**：解析脚本仅用 Python 标准库

## 安装

### 方式一：下载安装包（推荐）

从 [Releases](../../releases) 下载 `create-markdown.zip`，解压到 skills 目录：

```bash
# 用户级：所有项目可用
unzip create-markdown.zip -d ~/.codebuddy/skills/

# 项目级：仅当前仓库可用
unzip create-markdown.zip -d <项目根目录>/.codebuddy/skills/
```

解压后目录结构应为 `~/.codebuddy/skills/create-markdown/SKILL.md`。

### 方式二：从源码复制

```bash
git clone https://github.com/github-yajun/markdown-wechat.git
cp -r markdown-wechat/.codebuddy/skills/create-markdown ~/.codebuddy/skills/
```

## 使用

对 CodeBuddy 说：

> 用 create-markdown 把下面的聊天记录整理成纪要：<粘贴聊天记录>

或直接提供导出的 `.txt` 文件路径。Skill 会依次完成：原文落盘 → 脚本解析 → 按模板撰写 → 保存 `notes/<日期>-<时间>-<主题>.md` → 回复摘要。

### 输入格式

支持三种常见导出格式：

```text
# 块格式（最常用）
昵称
2026年11月16日 09:12
消息正文

# 仅时间
昵称
09:12
消息正文

# 单行
[2026-11-16 09:12] 昵称: 消息正文
```

示例见 [`examples/sample-chat.txt`](examples/sample-chat.txt)。

### 产出结构

```markdown
# <主题：这次沟通定了什么>
> 来源 / 时间范围 / 参与人 / 生成时间

## 一、结论速览
## 二、时间线
## 三、决策与变更
## 四、生产 / 工单计划
## 五、待办事项
## 六、待确认问题
## 七、附件
## 八、原始记录
```

完整字段规范见 [`.codebuddy/skills/create-markdown/references/output-template.md`](.codebuddy/skills/create-markdown/references/output-template.md)。

## 目录结构

```
.
├── .codebuddy/skills/create-markdown/
│   ├── SKILL.md                       # 技能指令：触发条件、流程、规则、自检
│   ├── scripts/parse_wechat.py        # 聊天记录 → 结构化 JSON
│   └── references/output-template.md  # 纪要骨架与字段规范
├── examples/sample-chat.txt           # 脱敏示例输入
├── raw/                               # 运行时：原始记录（不跟踪）
└── notes/                             # 运行时：生成的纪要（不跟踪）
```

## 手动解析

不加载 Skill 也可以直接跑解析脚本：

```bash
python3 .codebuddy/skills/create-markdown/scripts/parse_wechat.py examples/sample-chat.txt --out parsed.json
```

输出字段：`date_range`、`participants`、`messages[]`（`speaker`/`datetime`/`text`/`mentions`/`tables`/`attachments`）、`tables`、`work_orders`、`attachments`、`stats`。

## 适用边界

适合沉淀排产、异常处理、需求确认等口头沟通；不用于替代正式审批文档，也不会补全记录中没有的事实。

## AI 参与声明

本项目的 Skill 文本、解析脚本与文档，部分由 AI 编程助手协助完成。所有提交均经人工审阅后提交，
代码与文档的技术责任、许可证合规责任由维护者承担。

AI 实质参与的提交，在提交信息末尾包含 `Assisted-by:` 尾注，例如：

```
Assisted-by: WorkBuddy:deepseek-v4.1
```

列出所有 AI 参与的提交：

```bash
git log --grep='Assisted-by:'
```

使用范围与责任边界详见 [AI_USAGE.md](.github/AI_USAGE.md)。

## License

[MIT](LICENSE)
