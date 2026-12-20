# AI SDR Agent

把销售通话整理为可复核的销售线索（Sales Qualified Lead，SQL）。上传录音或粘贴转写文本后，工作台会显示企业抬头、客户需求、意向等级和待核问题。审核人可以回听关键片段、核对企业登记信息、批量订正，最后导出包含 15 个字段的 JSON。

[快速启动](#快速启动) · [系统设计](docs/00_AI_SDR_Agent_系统设计文档.md) · [三页流程讲解](docs/AI_SDR_Agent_核心流程.html) · [示例输入](examples/personal.txt) · [实际导出](examples/personal-result.json) · [下载发布包](https://github.com/qkycir/ai-sdr-agent/releases/latest)

![用虚构的个人试用咨询演示通话原文、需求、意向及证据定位](docs/figures/workbench.png)

## 快速启动

准备 Python 3.12 和 Git。在 macOS 或 Linux 终端运行以下命令。也可以下载发布包，解压后进入含有 `run.sh` 的目录，直接执行最后一行。

```sh
git clone https://github.com/qkycir/ai-sdr-agent.git
cd ai-sdr-agent
sh run.sh
```

首次运行会创建虚拟环境并安装依赖。脚本优先使用 `uv`，没有安装时使用 `python3 -m venv` 和 pip。看到 Uvicorn 启动提示后，打开 [本地工作台](http://127.0.0.1:8765)。终端按 Ctrl+C 停止服务。端口被占用时可运行 `SDR_PORT=8769 sh run.sh`。

**没有密钥也能先看效果。** 在本地浏览器打开 [三页流程讲解](docs/AI_SDR_Agent_核心流程.html)，用方向键翻页、F 切换全屏。也可以直接对照上面的截图、示例输入和 JSON，或运行文末的离线测试。新通话的模型分析需要自己的服务凭据。

## 在网页里配置服务

点击右上角 **服务设置**，填写本次需要的 API Key，再点 **保存设置**。三项可以分别配置。服务端也可读取同名环境变量。

| 要体验的功能 | 需要准备什么 | 环境变量 |
| --- | --- | --- |
| 粘贴文本、识别角色、提取需求和意向 | [DeepSeek 官方 API](https://platform.deepseek.com/)，使用 `deepseek-flash` | `DEEPSEEK_API_KEY` |
| 上传录音、转写、区分说话人和定位时间 | 额外安装 [FFmpeg](https://ffmpeg.org/download.html)，配置[阿里云百炼](https://bailian.console.aliyun.com/)北京地域的 `paraformer-8k-v2` | `DASHSCOPE_API_KEY` |
| 检索网页、核实企业全称及归属 | 安装 [DeepSeek Harness](https://github.com/deepseek-ai/deepseek-harness)（DSH），配置[企查查智能体数据平台](https://agent.qcc.com/)企业查询和登记信息权限 | `QCC_API_KEY` |

- 完整录音流程使用三项服务。仅试用下面的个人文本示例时，填 DeepSeek 一项即可。企业检索还会用到同一个 DeepSeek Key。
- FFmpeg 和 DSH 应能从终端调用。可通过 `ffmpeg -version` 与 `dsh --help` 检查，DSH 需支持 `headless` 和 `--patch`。不在 PATH 时，在启动前将 `FFMPEG_BIN`、`DSH_BIN` 设为可执行文件的绝对路径。macOS 也会查找已安装的 DeepSeek Harness 桌面应用。
- 网页设置只保存在服务端内存中，按浏览器会话隔离，最长 8 小时。可勾选“清除会话密钥”再保存，恢复服务端默认配置。页面显示已设置只表示收到了配置，实际调用还需要对应服务的额度与权限。

## 试用工作台

### 1. 体验自动通过

在 **导入通话 → 粘贴文本** 中粘贴以下虚构对话，点击 **开始分析**。

```text
销售：您好，您这次是准备给公司开通，还是自己使用？
客户：我自己接设计单，以个人名义购买，没有注册公司。
销售：您现在主要想解决什么问题？
客户：大场景渲染太慢，给客户交图经常要等到晚上。
销售：您想先了解哪些功能？
客户：我想下周先试用一个账号，麻烦把试用流程发给我。
```

打开结果，点击“意向依据”中的原话，左侧会定位相应发言。客户以个人名义申请，企业抬头不适用。客户提出具体试用计划，示例运行得到高意向并自动通过。到 **SQL 线索** 查看全部字段，返回列表点击 **导出线索**，可对照 [本次实际导出的 JSON](examples/personal-result.json)。实时模型提取的信号与措辞可能有变化。

### 2. 体验人工审核

选择 **导入通话 → 粘贴文本 → 填入题面示例**。客户提到品牌、城市和试用计划。品牌和城市可能对应多家门店，即使购买意向明确，也要核实本次申请属于哪家公司。

- 在 **待我审核** 打开记录，查看待核原因和核验依据。能确认时修正抬头或意向，写明原因后保存。缺少营业执照全称等证据时可暂存。
- 在列表勾选多条记录进行 **批量订正**，填写各条修改说明、预览后提交。批量改企业前要确认属于同一经营主体。已有变更可从 **修改记录** 撤销。
- 导出时优先使用勾选项，否则使用筛选结果。只有通过审核的销售线索会进入 JSON 数组。待审核、处理异常、纯售后及已归档记录不会导出。

### 3. 用自己的录音验证完整流程

上传有权处理的 MP3、WAV、M4A 等音频，单通最多 45 MB、30 分钟。点击客户原话或时间戳回听，使用“前后 10 秒”查看相邻问答。企业客户提供全称或品牌时，可在“核验依据”中检查网页及企查查的实际调用情况。绿色标记表示外部补全，橙色提示需要人工确认。

相同内容默认复用已有结果。要验证新密钥，勾选 **重新调用服务**。记录有未撤销的人工操作时，系统会保护人工结果，可以换一条新输入做测试。

## 工作流与判定规则

![从语音转写、公司核验、意向评分到审核和导出](docs/figures/AI_SDR_Agent_核心流程.png)

Python Workflow 负责转写、抽取、评分、分流和导出。企业核验交给 DSH Agent，按线索选择工具。

| 模块 | 实现 |
| --- | --- |
| [录音与模型请求](sdr/providers.py) | FFmpeg 统一音频格式，百炼转写并保留发言时间，DeepSeek 输出结构化结果。 |
| [通话分析](sdr/pipeline.py) | 核对发言编号、角色和原话。结构或引文错误时给出错误位置，允许模型纠正一次。 |
| [企业识别 Skill](skills/company-identification/SKILL.md) | 用本地 SQLite 原词和拼音索引召回候选，结合网页、企查查 MCP 核实登记全称和客户归属。证据不足保留候选。 |
| [意向评分](sdr/intent.py) | 行动 55、需求 20、时间 10、预算 10、规模 5。同一维度取最高分，明确拒绝本次机会记 0 分。证据不足或矛盾未解时转人工。 |
| [审核与导出](sdr/reviewing.py) | 适用的企业和意向证据分取最低值。正式导出要求整体证据分至少 0.8，且没有未解决的问题。 |
| [后端](sdr/app.py) 和 [前端](sdr/web/) | FastAPI、SQLite 和原生 HTML/JavaScript，支持异步处理、录音回放、事务提交和批次撤销。 |

## 测试与排查

安装依赖后，在项目根目录执行以下命令，无需 API Key。

```sh
.venv/bin/python -B -m unittest discover -s tests -v
.venv/bin/python skills/company-identification/scripts/lexicon.py 木里木歪 --industry 全屋定制
```

第二条命令通过拼音检索返回“木里木外”候选。随附的 [SQLite 词库](data/industry.sqlite3) 仅包含公开词表的名称和行业索引。原始词表来自 [companynameparser](https://github.com/shibing624/companynameparser/tree/7cd57757d0cbd8e74323177b906697cd6a617465/companynameparser/data)，保留[上游许可](data/LICENSE-companynameparser.txt)。若本地缺少索引，运行 `.venv/bin/python skills/company-identification/scripts/lexicon.py --build` 联网重建。

| 现象 | 检查方法 |
| --- | --- |
| 网页能打开，分析时报错 | 查看“服务设置”和列表错误提示，确认密钥、地域、账户权限和额度，修正后点“重试”。 |
| 上传失败，粘贴文本正常 | 检查 FFmpeg 路径、录音格式、时长和百炼录音识别权限。 |
| 已有客户意向，企业抬头仍为空 | 查看“核验依据”。运行或格式异常时检查 DSH 和企查查权限，在人工订正前可点“重新分析”。只有品牌线索时补问门店地址或营业执照全称。 |
| 导出条数少于列表记录 | 检查所选记录、筛选条件、待审核原因以及是否属于纯售后。 |

## 运行边界

工作台默认仅监听本机。不同会话共用同一工作区的通话记录，未实现账号鉴权或多租户隔离。请勿将服务直接暴露到公网。录音、分析缓存及修改记录存放在 `.local/workbench/`，可用 `SDR_DATA` 指定独立目录。导出的数据可能保留完整电话号码。当前交付到 JSON 导出，未接入真实 CRM。

录音会发送至百炼进行识别，经过联系方式处理的转写内容会发送至 DeepSeek，企业线索按需用于网页检索和企查查核验。调用可能产生费用。请只使用已获授权的数据，勿提交凭据、录音、工作数据库或个人导出文件。仓库只提供演示文本、示例结果与公开词库。
