# 春考星球

[试卷管理与选卷使用说明](docs/paper-guide.md) · 支持整份 PDF 导入、本地 RapidOCR 试卷数字化、后台原图对照人工校对、学生端数字化在线作答（桌面端与手机端自适应）及原卷 PDF 模式切换。

山东春考学生端学习平台，Vue 3 + Spring Boot 3.5，白底暖橙。公开展示三个 B 站合集（121 节），七科永久免费样题与整卷试卷库均需登录使用。

## OCR 数字化环境（可选，仅管理员触发识别时需要）

本地 OCR 依赖 Python 3.12 及 `scripts/ocr/requirements.txt`（RapidOCR ONNX Runtime、PyMuPDF、NumPy）：

```sh
pip install -r scripts/ocr/requirements.txt
```

后端默认优先查找 `.tools/py/python.exe` 或系统 `PATH` 中的 `python`，也可通过环境变量/参数 `--planet.ocr.python=/path/to/python` 指定。OCR 页面缓存与数据库保存在本地 `data/` 目录，不会提交至 Git。

## 本地运行

需 JDK 21、Maven 3.9、Node.js 22.12+，从仓库根目录执行。

```sh
npm ci --prefix web
npm run build --prefix web
mvn package
java -jar target/planet-0.1.0.jar --server.port=18080
```

访问 http://127.0.0.1:18080 ，首次使用请自行注册。用户名区分大小写，邮箱不区分大小写。未接入邮件服务，不验证邮箱归属，不支持找回密码。请勿使用真实敏感信息或复用重要密码。

本机也可用 PowerShell 执行 `./start.ps1`。运行中不要再启动第二个实例访问同一份数据。按 Ctrl+C 停止。重启后账号和已提交的作答保存于 data/，未提交的选择不保留。

开发时运行 `mvn spring-boot:run`（默认 8080）和 `npm run dev --prefix web`。测试用 `mvn test`。浏览器测试需本机 Edge、java 在 PATH 中、已打包 JAR 和 `npm install --prefix .tools playwright`，然后执行 `node scripts/smoke.cjs`。测试使用独立内存库，端口 18081。

## 内容和上线边界

- 公开课清单见 [CSV](docs/bilibili-courses.csv)，视频在 B 站播放。不要把未获授权的付费素材放进开源仓库。
- [题目](src/main/resources/bank.txt) 每行格式为 ID、科目、知识点、题干、四个选项、正确选项下标（从 0 开始）、解析、可选 BV 号，各列用竖线分隔。原有 ID 不能复用。修改题量后同步调整 App.vue 中的样题提示并重新构建。
- 本版为本地试用。公开部署前需要处理 HTTPS、安全 Cookie、注册登录限流、邮箱归属验证、隐私告知和数据库备份。使用反向代理时保留后端对本机的绑定。不要直接对外提供开发服务器。
- 尚未发布开源仓库或选定许可证。商用内容、账号数据和凭据应与可公开源码分离。
- 规格与验收记录见 [student-pilot](openspec/changes/student-pilot/)。
