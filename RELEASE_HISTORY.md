# Release History (版本发布历史)

本文档记录 **Gaokao-Retracer（学习经验助教，前称 Distillr）** 历次发布版本的包信息、发布说明、校验哈希值与验证状态。

---

## 发布总览表 (Release Index)

| 版本 (Version) | 发布日期 | 类型 (Type) | 归档包文件 (Archive File) | 大小 (Size) | SHA-256 校验和 | 验证状态 (Verification Status) |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **0.2.5** | 2026-12-08 | Windows 公开包 | `Gaokao-Retracer-0.2.5-Windows-x64.zip` | 53,601,366 字节 | `8c2405cfc2c08b0c74886d755343270dd65a8038d9bd6fcf252e06310bc73e25` | 13 项相关测试、原生六页启动及发布包隐私检查通过 |
| **0.2.4** | 2026-11-02 | 正式验证包 | `Gaokao-Retracer-0.2.4-Windows-x64.zip` | 69,335,346 字节 (~66.12 MB) | `8a995ea4aa105ea76dfbe137acbb40748eb4d8d0b8bf447fae6f150173c40c2a` | 218 项通过、4 项因符号链接权限跳过；六页成品启动与临时凭据回环通过；分发检查通过 |
| **0.2.3-1102** | 2026-11-02 | 维护批次调试包 | `Gaokao-Retracer-0.2.3-1102-docs-debug-Windows-x64.zip` | 69,323,156 字节 (~66.11 MB) | `984d70b20bf70ab421ebd7617b02b3a8d8eb406b4da3fd79a906daf4a2b9782b` | 215 项通过、4 项因符号链接权限跳过；两次真实模型联调通过；实际密钥与私有资料扫描通过；五页成品启动自检通过 |
| **0.2.3** | 2026-11-01 | 正式验证包 | `Gaokao-Retracer-0.2.3-Windows-x64.zip` | 52,541,377 字节 (~50.11 MB) | `2618895cde157d397dd34c6a46a4cc884373c80380d131168473d8d101aea5d3` | 181 项全量自动化测试通过；原生 Smoke 自检与虚拟凭据回环通过；通过密钥与私密资料残留扫描 |
| **0.2.2** | 2026-10-30 | 正式验证包 | `Gaokao-Retracer-0.2.2-Windows-x64.zip` | 52,519,793 字节 (~50.08 MB) | `a025be5c4b803ae51822a5d760876c4a47f4b089b034138aec034754d47e94a2` | 140 项全量自动化测试通过；原生 Smoke 自检通过；通过密钥与私密资料残留扫描 |
| **0.2.1** | 2026-10-30 | 调试实测包 | `Gaokao-Retracer-0.2.1-contribute-experience-10turns-debug-Windows-x64.zip` | 52,489,956 字节 (~50.06 MB) | `ff7d4c78ede27c28d88569a6648cb97f772eb77221bd50429130a70705c8aba3` | 115 项自动化测试通过；经 10 轮长程经验整理专项调试验证 |
| **0.2.1** | 2026-10-30 | 调试实测包 | `Gaokao-Retracer-0.2.1-consult-methodology-20rounds-debug-Windows-x64.zip` | 52,306,876 字节 (~49.88 MB) | `2a7a007356a82d06fb97de58440b0504c715d1fb314fd35d5a0eb73e2554a658` | 20 轮学习方法论专项长程咨询调试验证 |
| **0.2.1** | 2026-10-30 | 调试实测包 | `Gaokao-Retracer-0.2.1-consult-p2-15rounds-debug-Windows-x64.zip` | 52,305,401 字节 (~49.88 MB) | `0fad0cc9fac15d413edd4da7ed886c0ae0310daf7b8ebc3265b42e0d3858f7fb` | 15 轮 P2 阶段专项咨询调试验证 |
| **0.2.1** | 2026-10-30 | 调试优化包 | `Gaokao-Retracer-0.2.1-optimizedv1-debug-Windows-x64.zip` | 52,487,231 字节 (~50.05 MB) | `cafc8e8a14cd8b6608ce56b1fb6ca93841fecf4eb27c78a638935f886b813ac6` | 源码与调试环境基准同步优化包 |
| **0.2.0** | 2026-10-30 | 正式验证包 | `Gaokao-Retracer-0.2.0-Windows-x64.zip` | 66,548,482 字节 (~63.47 MB) | `d8a704bb6f9af45aa0b0dd8d22ea2e620ae132a3227f0c67d21d2ce59d85d10d` | 103 项自动化测试通过；单批 20 图与脱敏诊断日志实测通过 |
| **0.1.5** | 2026-10-29 | 正式验证包 | `Gaokao-Retracer-0.1.5-Windows-x64.zip` | 66,494,914 字节 (~63.41 MB) | `96663a63c1629f4c551bd78a4b721d81fae4696152b3d15e0f5a3d4eb2ffdd24` | 90 项离线测试通过；五页原生 Windows 显示验证通过 |
| **0.1.4** | 2026-10-29 | 正式验证包 | `Gaokao-Retracer-0.1.4-Windows-x64.zip` | 66,493,314 字节 (~63.41 MB) | `e395b6b86a9eae1611955d982d3a93d3407d77c92afcf298d09c9764885d7d63` | 89 项自动化测试通过；更名与新增“关于”页验证通过 |
| **0.1.3** | 2026-10-29 | 正式修复包 | `Distillr-0.1.3-Windows-x64.zip` | 66,487,577 字节 (~63.41 MB) | `6ea9116d72888837d2aafe28a4908cbd54991ecc12ab37f3be54c8dbe5517542` | 88 项测试通过；修复便携运行时 TLS 证书资源与网络连接 |
| **0.1.2** | 2026-10-29 | 正式验证包 | `Distillr-0.1.2-Windows-x64.zip` | 66,758,643 字节 (~63.67 MB) | `89cc261ba36a68cfcaddff21cf40bc87e567e19dd7b8cf6fd2ca6cc31fd3bb99` | 82 项自动测试 + 12 项 Qt 界面测试通过；四主页 UI 全面升级 |
| **0.1.1** | 2026-10-29 | 首次闭环包 | `Distillr-0.1.1-Windows-x64.zip` | 66,750,933 字节 (~63.66 MB) | `218571e7199310e4af66ed776a2ce2529058c091fcedd6578e01d962b7e57ba3` | 79 项测试通过；首发最小功能闭环，含 3 次 DeepSeek 真实调用联调 |
| **0.1.0** | 2026-10-29 | 初始原型包 | `Distillr-0.1.0-Windows-x64.zip` | 66,745,797 字节 (~63.65 MB) | `d9c5de39fbec9750dd60cca911967f874a8bba0b98f209151477a25c5bcd5bb6` | 初始原型验证构建 |

---

## 详细发布记录与里程碑

### Gaokao-Retracer 0.2.4 (2026-11-02)

- **新增与修复**：独立的无模型经验检索页面；支持关键词与多条件筛选、脱敏详情、来源摘要和跳转；修复选中行标题上的单元格焦点框。
- **正式验证包**：`dist/Gaokao-Retracer-0.2.4-Windows-x64.zip`（69,335,346 字节，SHA-256 `8a995ea4aa105ea76dfbe137acbb40748eb4d8d0b8bf447fae6f150173c40c2a`）。构建目录为 `dist/0.2.4-release-20261102/Gaokao-Retracer/`，清单为 `dist/Gaokao-Retracer-0.2.4-manifest.json`，可执行文件 SHA-256 为 `972988ac076dd51bbc3a9d6ece4d07c1539cc428a01457c8947a0b7409094fe5`。
- **验证范围**：全量自动测试 218 通过、4 跳过（本机符号链接权限）；Windows 原生成品六页启动成功，临时测试凭据写入、读取与删除通过；使用合成经验核对选中状态；打包脚本的测试密钥残留、私有资料排除、TLS 资源与 ZIP 完整性检查通过。未在其他计算机上进行人工验收，也未针对本次离线检索功能调用真实模型。

---

### Gaokao-Retracer 0.2.3-1102 维护批次 (2026-11-02)

- **版本说明**：程序内部版本仍为 `0.2.3`；`0.2.3-1102` 是维护批次提交名。修复范围见 [CHANGELOG.md](CHANGELOG.md)，逐项审查与验证见 [专项记录](docs/review-fixes-20261102.md)。
- **调试产物**：
  - 目录：`dist/0.2.3-1102-docs-debug/Gaokao-Retracer/`
  - 压缩包：`dist/Gaokao-Retracer-0.2.3-1102-docs-debug-Windows-x64.zip`（69,323,156 字节）。
  - 压缩包 SHA-256：`984d70b20bf70ab421ebd7617b02b3a8d8eb406b4da3fd79a906daf4a2b9782b`。
  - 可执行文件 SHA-256：`98e36cb1a5ef48295036868ea234802beba40586a5936d3d4c7030d42f777175`；与本批次此前完成原生检查的成品相同。
  - 清单：`dist/Gaokao-Retracer-0.2.3-1102-docs-debug-manifest.json`（386 个文件）。
- **验证范围**：全量测试 215 通过、4 跳过；两次真实模型合成文字提炼与带来源咨询通过；实际 API 密钥残留、私有资料、TLS 资源和 ZIP 完整性检查通过。新版包内使用说明与当前 README 哈希一致，新包在 Windows 原生平台完成五页启动自检，进程退出码 0。没有完成其他电脑或最终用户全流程人工验收，因此标为调试包。

---

### Gaokao-Retracer 0.2.3 (2026-11-01)

- **核心升级**：
  - **经验库拖拽添加与原子隔离落盘**：支持将经验库 JSON 文件直接拖入“经验库”页面，自动校验 Schema 规范并通过快照比对安全移入工作目录的 `libraries/` 文件夹持久化保存，避免路径变动失效与重复加载。
  - **咨询回答超链接与经验条目精准跳转**：咨询生成引用自动包含 `distillr-jump://` 专属链接，助教回答中的引用卡片支持双击或点击跳转到“经验库”对应库与条目并呼出编辑查看窗口。
  - **咨询问答导出 Markdown 与 PDF**：新增学习咨询选择导出对话框，支持自由勾选问答内容并导出为 Markdown 或带格式的 PDF，导出过程自动过滤联系方式、API 密钥与本地路径等隐私信息。
  - **单条经验维护与命令行 CLI**：新增单条经验 `update_experience()` 与 `delete_experience()` API 及配套 `scripts/manage_library.py` CLI 维护工具，严格按规范校验并自动维护版本号与引用清理。
  - **多轮访谈去重更新与删除保护**：多轮访谈提炼增加精确/启发式更新与删除处理，防止重复追加已有做法。
  - **隐私检查线索语义化详情**：`describe_finding()` 针对隐私扫描结果提供具体字段与问题描述，提升审核可读性。
- **发布产物详情**：
  - 目录：`dist/Gaokao-Retracer-0.2.3/Gaokao-Retracer/`
  - 压缩包：`dist/Gaokao-Retracer-0.2.3-Windows-x64.zip`（大小：52,541,377 字节，约 50.11 MB）
  - 压缩包 SHA-256：`2618895cde157d397dd34c6a46a4cc884373c80380d131168473d8d101aea5d3`
  - 可执行文件 SHA-256：`346ce61f01ec8ed05c18f7f9584e6f1e11dc1be9d55b49bcce07c4df9a4b2cb5`
  - 打包清单：`dist/Gaokao-Retracer-0.2.3-manifest.json`（文件总数：340）
- **验证范围**：
  - 全量自动化测试 **181 项全部通过**，退出码 0。
  - 原生 `--smoke-test` 与 `--smoke-credentials` 完成 5 个主页面渲染与虚拟凭据回环自检。
  - 通过 `package_release.py` 的 TLS 运行时校验、开源许可完整性、私密资料排查与密钥残留扫描。

---

### Gaokao-Retracer 0.2.2 (2026-10-30)

- **核心升级**：
  - **存储容量可视化**：在经验库列表与标题中直观显示每个经验库占用的磁盘存储空间（自动转换 `B` / `KB` / `MB`）。
  - **单条经验展开与双向同步编辑**：点击单条经验可展开查看并编辑其在 JSON 中的单独代码片段；提供可视化表单编辑器，实现表单控件与 JSON 原文双向实时同步与校验。
  - **多库合并 (Merge)**：支持语义相同条目深度去重、同名同届贡献者合并、条目间引用拓扑重映射及新库审核状态统一设定。
  - **经验库拆分 (Split)**：支持按勾选条目、按主题标签或按贡献者维度拆分为独立新库，并可选是否从原库同步移除。
  - **问答交互增强**：助手回答支持 Markdown 格式排版；经验库引用转为精简卡片式交互，点击查看来源详情并自动隔断列表环境。
- **发布产物详情**：
  - 目录：`dist/Gaokao-Retracer-0.2.2/Gaokao-Retracer/`
  - 压缩包：`dist/Gaokao-Retracer-0.2.2-Windows-x64.zip`（大小：52,519,793 字节，约 50.08 MB）
  - 压缩包 SHA-256：`a025be5c4b803ae51822a5d760876c4a47f4b089b034138aec034754d47e94a2`
  - 可执行文件 SHA-256：`1a071fb76f39e003a1cf568fe55f7201396af202c589dbed12015f6e001cf576`
  - 打包清单：`dist/Gaokao-Retracer-0.2.2-manifest.json`（文件总数：340）
- **验证范围**：
  - 全量自动化测试 **140 项全部通过**，退出码 0。
  - 原生 `--smoke-test` 与 `--smoke-credentials` 完成 5 个主页面渲染与虚拟凭据回环自检。
  - 通过 `package_release.py` 的 TLS 运行时校验、开源许可完整性、私密资料排查与密钥残留扫描。

---

### Gaokao-Retracer 0.2.1 调试实测系列 (2026-10-30)

- **核心升级**：
  - **异常草稿挽救**：模型输出不符 Schema 时自动存入私有工作区（`sessions/<id>-pending.json`），保护付费成果。
  - **推理配置升级**：默认启用 `high` 思考强度（支持 `low` / `high` / `max` 切换），默认输出 Token 上限扩充至 8192。
  - **长截图分批整理**：新增“选择下一批（最多 20 个）”智能勾选动作。
  - **归属与提炼保护**：截图身份待确认时保留原图并优先追问线索；补全旧经验时空描述自动保留原值。
- **发布产物详情**：
  - 10 轮经验贡献实测包：`Gaokao-Retracer-0.2.1-contribute-experience-10turns-debug-Windows-x64.zip`（SHA-256: `ff7d4c78ede27c28d88569a6648cb97f772eb77221bd50429130a70705c8aba3`）
  - 20 轮方法论咨询实测包：`Gaokao-Retracer-0.2.1-consult-methodology-20rounds-debug-Windows-x64.zip`（SHA-256: `2a7a007356a82d06fb97de58440b0504c715d1fb314fd35d5a0eb73e2554a658`）
  - 15 轮专项咨询实测包：`Gaokao-Retracer-0.2.1-consult-p2-15rounds-debug-Windows-x64.zip`（SHA-256: `0fad0cc9fac15d413edd4da7ed886c0ae0310daf7b8ebc3265b42e0d3858f7fb`）
  - 优化调试包：`Gaokao-Retracer-0.2.1-optimizedv1-debug-Windows-x64.zip`（SHA-256: `cafc8e8a14cd8b6608ce56b1fb6ca93841fecf4eb27c78a638935f886b813ac6`）
- **验证范围**：
  - 115 项自动化测试通过；因针对特定长程对话进行调优与专项实测，统一标明为调试包。

---

### Gaokao-Retracer 0.2.0 (2026-10-30)

- **核心升级**：
  - **经验库与贡献者管理**：支持自定义库名；贡献者化名支持随时修改并持久化保存。
  - **受控访谈与六大主题**：覆盖学习方法、规划、时间管理、心态、选科、志愿经历；单主题至多两轮细节追问，设置 12 轮上限与主动跳过/结束机制。
  - **批量图片处理**：单批最多 20 切片；支持批量等比裁切（如统一切除左侧头像）与统一矩形遮挡并另存副本。
  - **脱敏诊断日志**：在“关于”页提供受控元数据日志查看、刷新与导出（不含正文、私密或密钥）。
  - **容错提升**：自动忽略模型意外附带的无效归属标志，保留有效提炼内容。
- **发布产物详情**：
  - 压缩包：`dist/Gaokao-Retracer-0.2.0-Windows-x64.zip`（大小：66,548,482 字节，约 63.47 MB）
  - SHA-256：`d8a704bb6f9af45aa0b0dd8d22ea2e620ae132a3227f0c67d21d2ce59d85d10d`
- **验证范围**：
  - 103 项自动化测试通过，本地 HTTP 模拟通过，原生多分辨率窗口截图与凭据回环通过。

---

### Gaokao-Retracer 0.1.5 (2026-10-29)

- **核心升级**：
  - 贡献经验页面按材料形式拆分为“聊天记录 / 截图”、“本人文字分享”、“回答助教提问”。
  - 聊天记录默认自动分析发言者；访谈模式仅提供回答所需极简输入控件。
  - 隐藏或未勾选图片严禁随文字外发。
- **发布产物详情**：
  - 压缩包：`dist/Gaokao-Retracer-0.1.5-Windows-x64.zip`（大小：66,494,914 字节，约 63.41 MB）
  - SHA-256：`96663a63c1629f4c551bd78a4b721d81fae4696152b3d15e0f5a3d4eb2ffdd24`
- **验证范围**：
  - 90 项离线测试通过，成品五主页原生 Windows 渲染检查通过。

---

### Gaokao-Retracer 0.1.4 (2026-10-29)

- **核心升级**：
  - 项目正式更名为 **Gaokao-Retracer**。
  - 增加第 5 个主页面——“关于”页，集中统一说明产品定位、使用边界、隐私规范与版本信息。
  - 移除冗余防御性文字，保持本地数据和凭据存储完全兼容。
- **发布产物详情**：
  - 压缩包：`dist/Gaokao-Retracer-0.1.4-Windows-x64.zip`（大小：66,493,314 字节，约 63.41 MB）
  - SHA-256：`e395b6b86a9eae1611955d982d3a93d3407d77c92afcf298d09c9764885d7d63`
- **验证范围**：
  - 89 项自动化测试通过；完成五页本地截图与窗口布局检查。

---

### Distillr 0.1.3 (2026-10-29)

- **核心升级**：
  - 解决 Windows 便携包运行时因缺失 TLS 证书资源导致网络连接失败的问题。
  - 固化 Python 环境对应的 OpenSSL 依赖库（`libcrypto-3-x64.dll`, `libssl-3-x64.dll`）与证书文件（`codex-rejected-cas.pem`）。
  - 精准区分证书、DNS、代理与连接超时异常。
- **发布产物详情**：
  - 压缩包：`dist/Distillr-0.1.3-Windows-x64.zip`（大小：66,487,577 字节，约 63.41 MB）
  - SHA-256：`6ea9116d72888837d2aafe28a4908cbd54991ecc12ab37f3be54c8dbe5517542`
- **验证范围**：
  - 88 项测试通过，完成 1 次真实 DeepSeek 调用联调（650 tokens）。

---

### Distillr 0.1.2 (2026-10-29)

- **核心升级**：
  - 界面全面重构：咨询与来源左右分栏、快捷提问填入草稿、列表空状态指引、优化材料审核流程。
- **发布产物详情**：
  - 压缩包：`dist/Distillr-0.1.2-Windows-x64.zip`（大小：66,758,643 字节，约 63.67 MB）
  - SHA-256：`89cc261ba36a68cfcaddff21cf40bc87e567e19dd7b8cf6fd2ca6cc31fd3bb99`
- **验证范围**：
  - 82 项自动化测试与 12 项 Qt 界面测试通过，多分辨率截图检查通过。

---

### Distillr 0.1.1 (2026-10-29)

- **核心升级**：
  - 首次功能闭环：JSON Schema 规范校验、并发写入锁保护、经验检索与来源引用、经验贡献访谈与草稿暂停恢复、长图/长 PDF 自动切分、Windows 凭据存储对接。
- **发布产物详情**：
  - 压缩包：`dist/Distillr-0.1.1-Windows-x64.zip`（大小：66,750,933 字节，约 63.66 MB）
  - SHA-256：`218571e7199310e4af66ed776a2ce2529058c091fcedd6578e01d962b7e57ba3`
- **验证范围**：
  - 79 项测试全部通过；执行 3 次真实 DeepSeek 联调（共计消耗 3,332 tokens）。

---

### Distillr 0.1.0 (2026-10-29)

- **核心升级**：
  - 初始原型版本发布，建立基础工程架构与数据交互流。
- **发布产物详情**：
  - 压缩包：`dist/Distillr-0.1.0-Windows-x64.zip`（大小：66,745,797 字节，约 63.65 MB）
  - SHA-256：`d9c5de39fbec9750dd60cca911967f874a8bba0b98f209151477a25c5bcd5bb6`

---

## 交付与分发质量规范 (Quality Gates)

依照项目工程交付规范，所有便携分发包均须遵循以下准入检查：

1. **构建隔离性**：每个版本使用独立的构建输出目录（如 `dist/Gaokao-Retracer-<版本号>/`），绝对不覆盖历史已有发布包和测试产物。
2. **严苛分发扫描 (`scripts/package_release.py`)**：
   - **TLS 运行时验证**：核验 `libcrypto-3-x64.dll`、`libssl-3-x64.dll` 与 `codex-rejected-cas.pem` 哈希一致性。
   - **开源许可归档**：提取全部第三方依赖许可文本至 `third-party-licenses/`，并生成版本清单 `versions.json`。
   - **密钥残留零容忍扫描**：对打包目录及源码树按 UTF-8、UTF-16-LE、UTF-16-BE 进行内存滑动窗口扫描，防止任何私钥泄露。
   - **私密资料隔离**：严禁包含任何测试 PDF、原始聊天截图、未脱敏会话或私有备份。
   - **压缩包完整性**：执行 `ZipFile.testzip()` 校验并输出 `release-manifest.json`。
3. **兼容性保障**：
   - 本地数据目录 `%LOCALAPPDATA%\Distillr` 跨版本平滑升级。
   - 经验库采用版本化规范（`library.schema.json`），保持历史版本导出库向后完全兼容。
