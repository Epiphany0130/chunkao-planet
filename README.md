# 春考星球

[试卷管理与选卷使用说明](docs/paper-guide.md) · 支持整份 PDF 导入、按年选卷、客观题判分及答卷回顾。

山东春考学生端试用版，Vue 3 + Spring Boot 3.5，白底暖橙。公开展示三个 B 站合集，七科永久免费样题需要登录。支持逐题判分、错题重练和模拟小测。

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
