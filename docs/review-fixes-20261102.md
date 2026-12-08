# 2026-11-02 审查问题修复与验证

本轮核对的 14 项问题均有成立的代码路径，已完成修复。保留了开始工作前 `workflows.py`、`workspace.py` 及对应测试中的未提交修改；本调试包包含当前工作区的这些修改。未提交或推送 Git。

## 逐项评估与处理

| 问题 | 评估与修复 | 主要位置 |
| --- | --- | --- |
| P1 遮挡后重放原图 | 成立。批量处理同时替换资料清单、`pending_material.images` 和历史来源中的图片路径，防止恢复逻辑再次找回旧图。保留原始图片文件。 | `distillr/ui_v2/contribute_page.py` |
| P1 本批发送许可复用 | 成立。文字、图片勾选、发言者、资料模式、输入类型变化均撤销许可；新建或恢复会话也撤销许可。 | 同上 |
| P2 编辑覆盖外部修改 | 成立。嵌入式和弹出式编辑器均捕获打开时的库路径及指纹；保存时检测变化，并继续使用原指纹执行冲突检查。 | `distillr/ui_v2/library_page.py` |
| P2 分离覆盖外部修改 | 成立。打开对话框前读取实际源库和指纹；对话框关闭后检测源库变化，保存时使用原指纹。 | 同上 |
| P2 检查与替换并发窗口 | 成立。增加跨进程协作锁，将检查指纹及文件替换置于同一临界区；指纹改为流式计算。写入期间发现冲突时保留临时内容并报告位置。 | `distillr/fileio.py`、`distillr/library.py` |
| P2 对比漏掉后选贡献者 | 成立。按轮次交错各贡献者候选，再限制总数；最多 12 位。无匹配或字符预算不足以覆盖全部来源时，在模型调用前提示。 | `distillr/workflows.py` |
| P2 去重合并丢失关系 | 成立。保留原始候选 ID 和关系，映射后取去重并集；无关系的后续重复项不会清空已有关系。 | `distillr/library.py` |
| P2 空提炼递增修订号 | 成立。无新增经验或证据时不递增；实际更新已有经验时仍会递增库修订号。 | `distillr/library.py`、`distillr/workflows.py` |
| P2 图片超限后才检查 | 成立。读取前预检单图和整批编码大小；读取本身有界，并重新核对实际字节数。请求 JSON 逐段编码并限制总量。 | `distillr/api.py`、`distillr/fileio.py` |
| P2 库文件超限后才检查 | 成立。打开文件后先检查大小，再最多读取上限加一字节；同时覆盖普通 JSON 和经验库快照读取。 | `distillr/library.py`、`distillr/fileio.py` |
| P2 完成审计约定过时 | 成立。更新为五页及 `Gaokao-Retracer/Gaokao-Retracer.exe`，允许指定独立构建目录与清单；提取成品检查函数供独立验收调用。 | `scripts/audit_completion.py` |
| P2 重复打包覆盖旧包 | 成立。默认包名使用唯一后缀；显式同名拒绝覆盖。先在临时文件完成压缩与校验，再以不覆盖方式发布；清单也拒绝覆盖。 | `scripts/package_release.py` |
| P2 切换访谈丢失进度 | 成立。新建或恢复另一场访谈前保存当前会话及未发送文字，保存失败即终止切换。恢复同一进度仍读取已保存版本。 | `distillr/ui_v2/contribute_page.py` |
| P2 错误状态类型丢失回复 | 成立。`material_status` 在集合判断前进行类型检查；列表或对象进入受控错误处理，已收到的响应保存在私有恢复文件中。 | `distillr/workflows.py` |

协作锁约束所有通过本项目 `atomic_json()` 写入的进程，不能将不遵守锁的外部编辑器纳入原子事务。外部编辑仍依靠保存前的指纹检查，无法承诺彻底消除这类非协作写入的极小竞争窗口。`.lock` 文件保留，避免锁文件删除重建后出现不同锁对象。

## 验证

- 全量测试：**215 passed、4 skipped**。4 项跳过均因当前 Windows 环境没有创建符号链接的权限。证据：`.codex-work/review-fixes/tests-final.xml`。
- 新增审查回归共 17 个用例，覆盖原图重放、许可撤销、会话切换、编辑及分离冲突、两个独立进程竞争写入、关系并集、无变更修订号、大小预检、状态异常恢复、对比席位及容量、归档不覆盖、审计新旧约定。
- 真实本机 HTTP 离线流程：8 项通过、外部调用 0；响应为模拟资料，不能视为真实模型质量评估。证据：`.codex-work/review-fixes/http/report.json`。最初受环境权限限制；获准访问本机端口后验证通过。
- 成品原生 Windows 检查：启动、五页截图、40 页合成 PDF 导入、独立临时虚拟凭据写入/读回/删除、退出码 0。证据：`.codex-work/review-fixes/package-final/native-verified.json` 及 `native-verified-process.json`。初次受限凭据探测失败记录仍保留。
- 使用修复后的 `audit_package()` 对实际成品完成 6 项审计：原生检查、虚拟凭据、成品与清单哈希、压缩包哈希与扫描结果、包内可执行文件哈希、skill 与 schema 路径。证据：`.codex-work/review-fixes/current-audit/artifact-audit.json`。未将历史完成审计中固定的旧测试证据和真实 API 调用预算重新认证为本轮证据。
- 压缩包完整性、TLS 资源和私有目录排除检查通过。密钥残留扫描使用随机临时测试值，**未完成真实 API 密钥残留扫描**；未进行真实模型联调或人工完整验收。

## 调试包

- 程序版本：**0.2.3**；范围：**review-fixes-debug-20261102**，不是正式发布。
- 程序目录：`dist/0.2.3-review-fixes-debug-20261102/Gaokao-Retracer/`。
- 压缩包：`dist/Gaokao-Retracer-0.2.3-review-fixes-debug-20261102-Windows-x64.zip`。
- 清单：`dist/Gaokao-Retracer-0.2.3-review-fixes-debug-20261102-manifest.json`。
- 包大小：69,323,065 字节。
- ZIP SHA-256：`16972cf86f132687327e7342267b8d826c074ac4dcb5a90f6e2a95d4551b5c9a`。
- EXE SHA-256：`98e36cb1a5ef48295036868ea234802beba40586a5936d3d4c7030d42f777175`。

## 2026-11-02 后续真实联调与密钥扫描

- 使用被忽略的本地密钥文件和合成学习资料，对当前 0.2.3 源码进行了两次独立真实模型联调；每次均完成文字提炼与带有效经验来源的咨询建议，各发出 2 次生成请求。私有证据分别在 `.codex-work/0.2.3-1102/live-2-approved/` 和 `live-3-approved/`。
- 在此之前的一次尝试中，提炼成功，但咨询结果未被工作流采纳；该次咨询输出上限为 1000 tokens，错误详情未记录，因此不能确认具体原因。将上限设为 1800 tokens 后的两次完整联调通过。首次记录保留于 `.codex-work/0.2.3-1102/live-1-approved/report.json`。
- 使用实际 API 密钥对当前源码和已有调试成品扫描，结果通过；同时生成独立调试压缩包 `dist/Gaokao-Retracer-0.2.3-1102-verified-debug-Windows-x64.zip`，清单为 `dist/Gaokao-Retracer-0.2.3-1102-verified-debug-manifest.json`，EXE SHA-256 与前述原生验收成品一致。扫描及打包未输出密钥。
- 当前工作区再次运行全量测试：**215 passed、4 skipped**；4 项仍因 Windows 符号链接权限不足而跳过。
