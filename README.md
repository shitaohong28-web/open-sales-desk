# Open Sales Desk

一套可在自己电脑上运行的中文销售工作台。把网站留言、客户邮件、产品资料和跟进任务放在一起。第一次启动时自己命名工作区，登记管理员，导入自己的产品和客户。初始工作区为空。

**[下载含网页的安装包](https://github.com/shitaohong28-web/open-sales-desk/releases/latest)** · [渠道接入与数据备份](docs/guide.md) · [使用许可](LICENSE)

## 第一次打开

1. 准备 Python 3.11 或 3.12。把安装包解压到当前用户可读写的私有目录。首次安装需要联网下载 Python 依赖。
2. Windows 双击 `Start-Windows.cmd`。macOS 或 Linux 在项目根目录运行 `python3 start.py`。使用源代码包或 git clone 时还需 Node.js 20+ 和 npm，启动程序会根据锁文件安装和构建网页。
3. 浏览器打开 [本机工作台](http://127.0.0.1:5190/)。填写自己的工作区名称、邮箱、用户名和密码。保留启动窗口以运行服务。退出时按 Ctrl+C，下次仍从相同目录启动。
4. 在 **产品目录** 和 **客户** 中手工新增或下载模板。支持 CSV、XLSX。确认预览后才写入。每批最多 1,000 行、2 MB。
5. 在 **渠道接入** 选择“连接邮箱”，用自己的业务邮箱只读收信。也可导入 .eml 来信，或用服务端接口接入网站。
6. 如需外部模型，管理员可打开 **AI 与用量**。Windows 下点击“连接自己的 OpenAI 项目”，先加密保存，再单独确认启用。其他环境参阅[配置指南](docs/guide.md#本地处理与可选模型)。邮箱和模型可以分别使用。

> 每次安装管理一个工作区。默认只监听 127.0.0.1。本机其他用户也可能访问登录页，共用电脑请在首次运行前启用 [初始化保护](docs/guide.md#首次设置)。不要将本机端口直接公开到互联网。

## 用第一条询盘走一遍

| 在哪里 | 做什么 |
| --- | --- |
| 产品目录 | 新增一款自己的产品，录入完整型号、分类和已确认的说明 |
| 客户 | 登记客户及联系邮箱，打开客户卡片录入询盘 |
| 询盘收件箱 | 按官网、邮件或手工来源查看，分析需求，匹配型号并安排下一次跟进 |
| 知识中心 | 上传资料，核对后启用。查看回答引用，停用失效的资料 |
| 营销工作室 | 使用选中的产品生成六种中英文内容，检查依据，交给其他有权限的同事复核 |
| 渠道接入 | 在“待核对”处理来源可疑、信息不全或需要合并的来信 |

产品示例表头为 `product_name,model_number,category,description`，客户示例表头为 `company_name,contact_name,email,country`。页面模板提供完整字段。

## 数据边界

- 默认使用本地规则、产品匹配和本地知识检索，无需模型密钥。外部模型可用于分析询盘与起草回复。启用后，工作区成员使用这两项功能时可能把客户文本、产品信息和知识片段发送给 OpenAI，使用你的项目额度。请先取得数据处理授权并确认收费。
- 邮件接入只用于读取。回复和营销内容保存为草稿，工作台不会自动发信或发布。
- 在同一台电脑上安装多套时，请分开目录、数据目录和端口。默认数据位于 `data/`。先备份再更新，勿将业务库、客户表、邮件、上传目录或本机配置提交到仓库。
- 个人和企业均可下载、自用及内部部署。转售和外部再分发未获本许可授权。详见 [LICENSE](LICENSE)。

## 运行与检查

```sh
python start.py --check
python start.py --no-browser --port 5195
```

第一条命令准备依赖并核对网页，不创建业务库。第二条启动指定端口。Linux 或 macOS 可用 `python3`。运行测试前先完成安装检查，使用项目自己的解释器。

```sh
# macOS / Linux
.venv/bin/python -m pytest -q backend/tests
# Windows PowerShell
.\.venv\Scripts\python.exe -m pytest -q backend/tests
```

前端使用 React、TypeScript 和 Vite，后端使用 FastAPI、SQLAlchemy 与 SQLite。开发时在 `frontend` 目录运行 `npm ci` 和 `npm run build`，再从项目根目录用虚拟环境执行 `run.py`。测试使用临时数据库和模拟邮箱。

## English

Open Sales Desk is a local sales workspace with a Chinese interface. Each installation starts empty. Set a workspace name, import products and customers, receive website inquiries and read-only email, track follow-ups, search approved documents and prepare reviewable sales and marketing drafts.

Download the [release ZIP](https://github.com/shitaohong28-web/open-sales-desk/releases/latest), extract it into a private folder, install Python 3.11 or 3.12 and run `python start.py`. A source checkout also needs Node.js 20+ and npm. Open http://127.0.0.1:5190 in your browser. Local mode requires no API key. Keep your database, uploads, inbox and credentials private. See the [internal use license](LICENSE).
