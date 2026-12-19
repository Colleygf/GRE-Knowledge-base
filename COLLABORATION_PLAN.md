# 知因 GRE 学习助手：团队与AI协作开发计划

更新于 2026-12-19。发布分支为 `feat/finish-release-gaps`，本轮改动基于 `d836758`。当前验收结论见 [§9.24](#924-本轮测试交接)。已有数据库先检查并备份，再应用缺失迁移至 012。

## 1. 项目目标与当前事实

系统目标是让GRE学习者保存作答思路、确认错因、关联知识、安排复习，再通过后续练习检验掌握。优先完成可追溯的学习闭环，再增加模型能力。

当前可以运行的流程：登录 → TXT资料导入/检索 → TC/SE作答 → 服务端判分 → 理由与信心记录 → 人工确认/修订错因 → 到期后生成题目复习 → 再作答及完成 → 学习统计与历史回看。首次复习按上海确认日加一天到期，当天新确认的错因不会立即产生到期任务。

| 范围 | 当前实际能力 | 尚未完成 |
| --- | --- | --- |
| 工程与账户 M1 | FastAPI、会话、注册登录、退出撤销、服务端角色管理、学习设置/目标/自评、用户隔离 | 多实例登录限流；真实库升级及首次管理员初始化 |
| 资料 M2 | TXT/PDF/DOCX 解析与定位、正文及来源元数据版本、来源许可及两人审核、标签、重复确认、关键词与词面向量检索、索引重建和撤权清理。来源修订与旧引用已回归 | 深层语义嵌入属后续扩展 |
| 知识问答 | 本人私有及已发布公共资料的选定范围、英文检索词扩展、DeepSeek 带引用回答、无依据拒答、固定版本引用下载、幂等和历史撤权隐藏。固定样本复测及人工引用评审见 §9.17–9.18 | 人工评审签名和日期待补录 |
| 词汇 VOC-01/02 | 结构化多义、双向关系、搜索分页、个人收藏/掌握、版本固定、来源撤权、统一额度自评复习、管理端编辑审核、易混词关联本人错题 | 303 个词形的本地草稿待人工审核、入库与发布。批量导入仍待实现 |
| 练习 M4 | TC/SE、题型/难度/知识点/题量筛选、服务端判分、幂等、收藏/标记已复习、理由/信心、审核、固定版本及来源标识 | 50 道本地草稿已备齐，待人工审核、入库与发布。在线演示种子仍为 10 题 |
| 人工错因与知识点 | 主次标签、修订与撤销确认、拒绝 AI 候选、知识点整理和撤权隐藏，相似错因支持日期筛选及辅助文字匹配 | 知识点内容新版编辑流程，新增操作待最终回归 |
| AI 错因候选 | DeepSeek 候选、关联知识片段、逐字引用、缓存、人工采纳、版本模型配置、预算、故障降级和调用记录 | TC-48 错因主标签一致率本轮后置 |
| 题目/词汇/知识点复习 | 上海日期、三类共享额度、结转去重、版本固定、判分与自评、下次日期、重复错题优先、知识点替代题和每日到期提醒去重 | — |
| 学习统计与数据 | 学习报告、二次验证导出和删除、恢复删除重放、反馈及明确授权的资料片段共享 | 目标环境实测清理与恢复时限 |
| Web | 登录、概览、知识库/词汇、练习/历史/复习/问答、学习设置/报告、数据管理、独立管理审核页 | Vue迁移作为独立后续任务，不把当前原生前端写成Vue |
| 质量 | 54 项验收用例中 50 项通过、3 项部分通过、1 项后置。后端、隔离 PostgreSQL、双浏览器和真模型复测见 §9.24 | 发布分支远程 CI 与目标环境验收待确认 |
| 数据库 | 隔离 PostgreSQL 已验证新增迁移 011、012 和已有库升级路径 | 目标库执行前需检查和备份，已有库使用增量迁移 |

AI 候选由学习者决定是否采纳，判分和排程采用服务端规则。本轮验收边界及待补证据见 §9.24。

主要代码入口：

- [路由注册](backend/app/api/v1/router.py)、[身份依赖](backend/app/api/deps.py)、[配置](backend/app/core/config.py)。
- [练习服务](backend/app/services/practice_service.py)、[判分服务](backend/app/services/grading_service.py)。
- [资料服务](backend/app/services/document_service.py)、[Web主页](backend/app/static/home.html)。
- [错因服务](backend/app/services/error_analysis_service.py)、[复习服务](backend/app/services/review_service.py)、[统计服务](backend/app/services/stats_service.py)。
- [增量迁移002](backend/migrations/002_review_allocations.sql)、[复习闭环测试](backend/tests/test_review_flow.py)。
- [数据库定义](01_schema.sql)、[测试目录](backend/tests)、[运行依赖](backend/pyproject.toml)。

## 2. 角色、认领与公共文件

以下是工作角色，不预先绑定真实姓名。负责人或维护者在开始任务前填写认领人；一个人可兼任多个角色，AI按单个任务卡协作。

| 角色 | 负责内容 | 建议主要路径 | 认领人 |
| --- | --- | --- | --- |
| A 集成与数据库 | 接口契约、迁移、合并、计划更新、公共接线 | 公共路由/模型注册、schema、迁移、协作文件 | 待认领 |
| B 错因后端 | 手动标签、分析修订、证据、人工确认 | 新增error/analysis相关model/schema/repository/service/api及测试 | 待认领 |
| C 复习后端 | 今日任务、去重、完成校验、间隔调整 | 新增review相关模块及测试 | 待认领 |
| D Web交互 | 错因页、复习页、报告页 | 新增`analysis.js`、`review.js`、`stats.js`等独立模块 | 待认领 |
| E 验证与内容 | 业务样例、越权/并发测试、冒烟、模型评估 | tests、scripts、原创种子内容 | 待认领 |

公共冲突点：`backend/app/api/v1/router.py`、`backend/app/models/__init__.py`、`backend/app/main.py`、`backend/app/static/home.html`、`home.js`、`style.css`。同一轮每个公共文件只指定一位写入者；模块PR注明需要新增的import/路由/页面区块，由集成人接入。

认领格式：`任务ID / 人或AI协作者 / 分支 / 负责路径 / 预计交付 / 当前阻碍`。开始编码前更新表格或在对应PR中登记；未认领的“待办”不代表多个AI可以重复执行同一任务。

2026-12-11 本轮集成登记：`INT-01、INT-02、STA-01复核及DOC-01局部同步 / Codex / codex/integrate-learning-loop / 接入a8f0b0a已有公共接线、迁移002、本地演示服务及本计划 / 本地集成验收 / 无`。依据用户“检查、核验，并加入新分支功能”的授权执行，当前没有其他任务同时写公共集成文件；不另行实现计划中的未认领功能。

AI-01本轮认领：`AI-01 / Codex / codex/ai-01-deepseek / 新增模型适配器、候选服务与路由、测试；扩展已有错因JSON字段映射和analysis.js，公共router.py由本轮Codex集成 / DeepSeek错因候选可请求、证据可校验、用户手动确认才生效、失败可继续手动 / 用户本地配置密钥后真实调用已通过`。依赖INT-01已通过；本轮不扩展RAG、词汇或判分规则，不新增表结构。

## 3. 里程碑与推荐顺序

2026-12-12 RAG-01认领：`RAG-01 / Codex / codex/rag-01-cited-qa / 新增问答model/schema/repository/service/provider/API、独立qa.js、测试和固定评估集；公共router/models注册/home.html/home.js由本轮Codex集成 / 完成本人选定资料的带引用问答并与KB-01一起合入main / 进行中`。用户已明确授权“进行下一步，并一起合并进去”，包含提交、正常合并和推送，不改写远程历史。KB-01先保存为6dbd412，AI-01基线22a200a；保留.vscode和旧原型等本地内容。RAG本轮采用关键词检索，不宣称已实现向量索引；复用既有qa_record/qa_scope/qa_citation，不新增表结构。验收覆盖用户隔离、版本固定、无依据拒答、逐字引用、幂等、失败降级、删除/撤回后的读权限与并发撤权，并验证真实DeepSeek和页面。

KB-01本轮认领：`KB-01 / Codex / codex/kb-01-document-import / 新增PDF/DOCX解析器、持久任务/Worker、上传版本及重试API、迁移003和测试；扩展资料服务与页面 / 2026-12-11本地交付 / 本地验收通过，见§9.6`。依据用户“按照计划继续实现”的授权，选择M4中依赖已满足的资料扩展。基于22a200a，依赖M2和现有TXT流程；本轮由Codex负责router/models注册、home.html/home.js公共接线，无其他并行写入者。真实用户历史不作演示改写，本轮不扩展RAG或OCR，不自动提交或推送。

| 里程碑 | 可展示结果 | 前置条件 | 通过标准 |
| --- | --- | --- | --- |
| M0 共享基线 | 新成员可启动项目，接口和分工明确 | 当前代码 | ENV-01、CT-01完成，原有44项测试无回归 |
| M1 人工错因闭环 | 答错 → 手动确认主/次错因 → 修正 → 回看历史版本 | M0 | 只保留一版当前确认结果；跨用户不可见；无需模型也可用 |
| M2 间隔复习闭环 | 已确认错因 → 到期任务 → 再作答 → 更新下次到期 | M1接口稳定 | 去重、每日上限、暂停、题目一致性、重复完成及时间边界通过 |
| M3 可解释报告 | 首次正确率、确认错因分布、复习完成记录 | M1、M2数据 | 固定数据手算与接口一致，不把重复刷题混入首次正确率 |
| M4 模型与资料扩展 | 有来源的错因候选、更多资料格式及可验证引用 | M1～M3稳定 | AI只是候选；故障可手动继续；引用、权限、删除链路有测试 |
| M5 完整交付 | 主流程、部署、文档、验收清单一致 | 对照原需求补齐范围 | 没有阻塞/严重缺陷，未实现项明确，不以占位页冒充 |

建议首轮以M0～M2为目标。5个角色可按约6个工作日组织：第1日冻结契约并跑通环境，第2～3日错因后端/页面并行，第3～5日复习后端/页面并行，第6日联调与演示。该安排是讨论用时间盒，不是已确认截止日期；以验收结果推进。

可立即并行：ENV-01、CT-01、QA-01；CT-01完成后ERR-01/02和WEB-01可按契约并行。REV-01可先写纯排程规则与日期测试，REV-02必须等错因确认数据与契约就绪。

## 4. 可认领任务卡

2026-12-14 FIN-01发布收尾认领：用户明确按需求定义书21项必须项全部实现，并授权多AI并行、由Codex统一集成验收。工作分支codex/finish-first-release，保留ERR-03未提交改动及用户原型/编辑器文件。主集成人负责知识点复习、相似错因关联、题目知识点筛选、公共router/models/home/CI及需求证据对齐；management_delivery负责004管理审核/角色/参数审计与配置；privacy_ops负责005个人导出删除及部署备份恢复；settings_reports负责006学习档案和完整学习报告。各任务仅写已分配独立文件，公共集成点由主集成人接入；不擅自迁Vue、不伪造真实人工审核，不自动提交/合并/push。需求定义书24项中21必须/3建议为功能基线，48项RTM属于较早原型细粒度记录；相互矛盾处保留差异记录，不把旧演示说明当产品约束或已实现证据。

状态约定：待认领 → 进行中 → 待评审 → 已验收。只有代码、测试、必要集成与说明全部完成才标“已验收”。下表逐项记录状态。发布收尾后的新增实现和待验收项见 §9.13。

| ID / 优先级 | 负责人角色 | 依赖 | 交付与验收 | 状态 |
| --- | --- | --- | --- | --- |
| ENV-01 / P0 | A、E | 无 | 验证全新检出启动；明确Python/PostgreSQL依赖、配置和初始化步骤；补可公开的无密钥配置样例及最小CI；不能依赖个人绝对路径 | 已验收：本地及GitHub Actions全新安装、数据库初始化、完整测试与HTTP就绪通过，见§9.8 |
| CT-01 / P0 | A，B/C/D参与 | 无 | 将第5节契约细化成请求/响应示例；冻结错误码、时钟注入、复习逾期/每日额度及任务完成事务边界；确认负责公共接线的人 | 已冻结，本轮由 Codex 负责公共接线 |
| QA-01 / P0 | E | 无 | 记录当前44项基线及PostgreSQL冒烟；准备人工错因和日期边界验收数据；测试账户与真实用户数据隔离 | 已完成，见 §9.1 |
| ERR-01 / P0 | B | CT-01 | 映射error_tag/error_analysis/analysis_label；标签列表、手动确认、版本历史；锁定本人attempt生成版本，旧确认版撤销current后再插新current；复合归属校验 | 通过，人工确认及版本历史 |
| ERR-02 / P0 | B、E | ERR-01 | 并发版本号及当前确认版唯一；停用标签不能新选但历史可读；确认需恰一主因；陈旧页面409；本人/他人、无标签、重复标签及撤销候选边界测试 | 通过，PostgreSQL 并发与越权验证 |
| ERR-03 / P1 | Codex | ERR-02、KB-01 | 从本人当前资料片段创建不可变知识点、列表/停用；人工错因修订原子关联最多5个知识点及依据；固定版本历史、来源撤权及越权/并发验证 | 本地已验收，见§9.11；未提交/推送 |
| WEB-01 / P0 | D | CT-01，联调依赖ERR-01 | 作答详情增加“确认错因”，选择主/次标签、填写说明、查看修订历史；不展示虚构AI建议；空/加载/错误/冲突提示与手机布局可用 | 通过，Edge 实测错因表单与冲突提示 |
| INT-01 / P0 | A、E | ERR-02、WEB-01 | 走通答错→确认→修改标签→历史留存；核对待确认与当前确认语义，不覆写当时理由；给出可重复演示步骤 | 通过，错因修订端到端 |
| REV-01 / P0 | C、E | CT-01 | 纯排程函数、Asia/Shanghai日期、成功/失败间隔、daily_limit、paused、逾期排序测试；不依赖AI，不改系统时间 | 通过，固定日期与间隔测试 |
| REV-02 / P0 | C | INT-01、REV-01 | review_plan/task/result模型及今日任务、生成、作答、完成接口；首轮支持题目复习；同日生成去重，重复完成同结果，结果引用同一用户同一版本的新作答 | 通过，PostgreSQL 并发生成和完成 |
| WEB-02 / P0 | D | CT-01，联调依赖REV-02 | 今日复习页、到期原因、跳转题目、完成结果、下次日期；已完成不可重复计数；只有与服务端相同的允许任务才可操作 | 通过，Edge 实测生成、作答与完成 |
| INT-02 / P0 | A、E | REV-02、WEB-02 | 固定日期下端到端：确认→到期→再作答→完成→下次日期；并发生成/完成、过期/暂停/上限和第二用户隔离检查；M2验收 | 通过，隔离 PostgreSQL 端到端 |
| STA-01 / P1 | B或C、E | INT-02 | 统计接口与固定数据核对：每用户每稳定question的最早attempt为首次；只统计current confirmed标签；明确完成率分母及日期快照 | 通过，固定样本核对统计口径 |
| WEB-03 / P1 | D | STA-01 | 主页接真实统计、报告明细与样本量；无数据不显示虚构百分比，重复练习前后口径保持一致 | 通过，Edge 实测首页报告 |
| DOC-01 / P1 | A、E | M1～M3 | 梳理本地需求矩阵实际状态、接口和字段差异；仓库计划更新为已验收；其他项目文档继续只在本地同步 | 部分完成：本计划已同步；需求矩阵及其他设计文档尚待逐项核对 |
| KB-01 / P2 | Codex | M2 | PDF/DOCX解析、持久化Worker、失败重试、页/段定位、成功版本切换；解析器不执行文档指令或访问任意网络 | 已随RAG-01合入main，见§9.6～9.8；OCR未实现 |
| VOC-01 / P2 | Codex | CT-01后独立规划 | 词条/多义项、辨析关系、收藏/掌握；明确词条修订时个人进度继承；再扩展词汇复习，不能用TXT笔记冒充词卡 | 词卡/个人状态切片本地已验收并提交a88e7a5，见§9.9 |
| VOC-02 / P2 | Codex | VOC-01、INT-02 | 词汇进入统一今日额度；固定义项版本，先回忆后显示、自评与间隔，幂等/并发/撤权/逾期及暂停；不改变判分或自动掌握 | 本地已验收并提交460866c，见§9.10～9.11 |
| AI-01 / P2 | Codex | INT-01及受权知识检索 | 可替换模型适配器、结构化错因候选、证据校验、超时降级；候选不得成为当前确认结果，用户确认才生效 | 本轮切片通过，见§9.4：DeepSeek错因候选；证据限本人作答的题干、理由和标准解析，不含知识库RAG |
| RAG-01 / P2 | Codex | KB-01、AI-01 | 按权限检索、引用定位、无依据拒答、删除撤权；冻结评估集并记录质量结果，不只展示几条成功回答 | 本地、真实供应商、浏览器及远程CI通过，见§9.7～9.8；关键词检索切片 |
| OPS-01 / P2 | A、E | M3后 | 部署、健康检查、角色审核、配置、导出/账号删除、备份恢复重放；这些原范围不能因M2可演示就视为完成 | 待认领 |
| UI-01 / P2 | 后续认领 | M2后单独决策 | 评估并执行概要设计中的Vue迁移；迁移前保持现有Web可演示，复用接口而不重写已验收后端 | 待认领 |

## 5. 跨模块契约（CT-01）

2026-12-14 ERR-03认领：Codex / codex/err-03-knowledge-links，基于已按本次用户指令提交的VOC-02 460866c，未push。新增knowledge_point/error_knowledge原SQL映射、知识点repository/service/schema/API、独立页面模块与测试；扩展人工错因schema/service、analysis.js。router.py、models注册、home.html/home.js公共接线由本轮Codex负责，无其他并行写入者。创建仅允许本人private来源的当前ready片段，不提供公共管理审核；知识点不原地改写，停用保留历史。关联随人工确认生成新analysis版本，旧版不可变；只新选active且当前版本、本人可读或公开published来源的知识点，旧版历史可读但来源撤回/删除后内容隐藏。复用原两表，无迁移；本轮不接知识点排程复习。验收覆盖幂等创建、原子关联、版本冲突、用户隔离、来源删除/新版/撤回、并发锁与真实PG、页面状态和390/1440/1920。本轮开发完成后保持本地待检查，不push或自动合并main。

2026-12-14 VOC-02认领：Codex / codex/voc-02-review / 新增vocabulary_review服务、API/schema、独立页面模块及测试，扩展ReviewTask.entry_id和ReviewResult.self_rating已有SQL字段映射；review_service.py、review.js和router.py公共接线由本轮Codex负责，无并行写入者。依赖VOC-01提交a88e7a5及INT-02。复用既有复习表和每日快照；首次任务前按最近实际状态变化的上海日期加1天到期（重复相同PATCH不改时间），只纳入收藏且learning、来源可读的固定义项。pending优先、到期日优先，跨题目/词汇统一上限；同日已有计划不补分配，历史额度不变。取消收藏/标掌握后待办不可执行、不新增；重新收藏恢复可读旧义项的原排程。记得成功按既有间隔，模糊/忘记按失败次日；自评不自动改mastery。已分配任务在全局暂停时仍可完成，沿用旧契约。验收覆盖所有用户/来源权限、先回忆页面、重复冲突、并发、跨日结转、真实PG及390/1440/1920。用户授权先提交VOC-01并继续开发；本轮不push，VOC-02完成后保留本地待检查。

2026-12-14 VOC-01认领：Codex / codex/voc-01-vocabulary。依赖CT-01及现有账户、来源权限；新增vocabulary model/schema/repository/service/API、独立vocabulary.js、原创教学种子与测试，由本轮Codex负责router/models/home公共接线，无并行写入者。验收覆盖多义项和双向关系、搜索/分页/收藏/掌握、用户隔离、来源撤权、修订后不自动继承个人进度、重复/并发写入和真实PG及页面状态布局。复用原三表，无新增迁移；不接词汇复习和管理审核。本次按本地开发执行，不自动提交、合并或推送。

本节是已冻结契约，人工错因、题目复习和基础统计路由已在a8f0b0a实现并接入本地演示；未来扩展以实际路由为准。现有接口前缀仍为`/api/v1`，响应沿用`{code,message,data,request_id}`；user_id来自服务端身份依赖。

### 5.1 人工错因

目标路由：

- `GET /error-tags`：可用标签code/name；默认不供新选停用标签。
- `GET /attempts/{id}/analyses`：本人作答的修订历史与当前确认版。
- `POST /attempts/{id}/analyses/manual`：人工确认或修正，创建新版本。

人工请求示例：

```json
{
  "primary_tag_code": "E04",
  "secondary_tag_codes": ["E11"],
  "comment": "注意到了褒义词，漏看主句的负面评价。",
  "expected_current_id": null,
  "knowledge_links": []
}
```

返回至少包含id、attempt_id、version、status、is_current、primary_tag_code、secondary_tag_codes、comment、confirmed_at、source和knowledge_links。source为`manual`，数据库的model_version/prompt_version按既有约定填`manual`。ERR-03增加knowledge_links可选列表，最多5个唯一的`{knowledge_point_id, reason}`；reason去除首尾空白后1～1000字符。缺省或空列表表示此新修订不带关联，不自动继承旧版；Web回填当前可选关联供本人复核。AI候选的knowledge_links始终为空，不自动关联知识点。历史中每项含knowledge_point_id、reason、content_available和point；来源不可访问时后两项正文信息point/reason均为null，保留ID和历史归属。

提交成功返回 HTTP 201，`data` 为新确认版。读取历史返回 HTTP 200，`data` 包含 `current`（无当前版时为 null）和按版本倒序排列的 `history` 数组。无令牌沿用 `401 UNAUTHENTICATED`，作答不存在或归属其他用户统一返回 `404 ATTEMPT_NOT_FOUND`。标签不可选、重复、正确且信心非低或请求格式错误返回 `422 VALIDATION_ERROR`。当前版本冲突返回 `409 ANALYSIS_VERSION_CONFLICT`。

业务规则：

1. 关联本人作答，默认从错题入口进入；正确但低信心的作答允许用户主动复盘。
2. 主因恰好一个，次因最多两个，不能重复，必须是可用受控标签。标签字典现有E01～E13，E13为“其他”。历史停用标签仍保留显示。
3. 同一attempt按行锁/事务生成递增分析version，最多一个is_current=true的confirmed版本。部分唯一索引只保证“最多一个”，服务还要保证确认时“恰一主因”。
4. 首次expected_current_id为null；修订必须携带当前确认版ID。不匹配返回409，前端刷新后由用户重试，避免覆盖其他窗口的新确认。该机制阻止并发重复确认，不宣称已具备独立幂等请求键。
5. 已有标签和原始作答理由不被覆盖；旧分析只切换is_current，保留时间、标签及说明。人工修正后的当前结果供后续排程/统计读取。
6. 自动候选生成由AI-01实现，M1不伪造pending候选。ERR-03已接入实际knowledge_point与error_knowledge，仅本人明确选择后随人工修订生效，不视为AI自动确认。

### 5.2 题目复习

首轮只做题目复习，词汇/知识点任务在对应数据模块完成后接入。目标路由：

- `POST /review/plans/generate`：生成或返回今日计划，不能从客户端接收任意生产日期。
- `GET /review/today`：本人今日可执行到期任务、推荐原因、额度及完成信息。
- `POST /review/tasks/{id}/attempts`：对该任务指定的固定题目版本作答，复用判分而非复用“只准最新版本”的题库查询。
- `POST /review/tasks/{id}/complete`：提交attempt_id；服务端判定成功与下次日期，不信任客户端success或next_due。

排程规则起点：

1. 使用服务端Asia/Shanghai自然日，时钟可在测试中注入。首次到期建议为当前确认日+1天；之后依据该对象最近review_result.next_due。
2. 优先已有逾期pending，再考虑到期且已确认的候选；不复制已有pending任务。CT-01需用固定例子冻结每日分配/完成分母、跨日旧任务和daily_limit快照的处理，然后再实现REV-02。
3. 暂停时不新增任务；已有任务仍保留。是否允许继续完成由CT-01明确，前后端与测试必须使用相同规则。
4. 同日同对象唯一，dedup_key采用`日期:question:稳定题目UUID`并满足长度限制；日期表示分配日，不能只用对象ID导致永远不能再次复习。
5. 每个任务的三种目标外键恰填一项，本轮只填question_version_id。analysis_id与reason保留生成时的确认版和推荐依据，不被后续标签修改静默改写。
6. 复习题版本可与最新题库版本不同；必须校验任务归属与固定版本。若内容下架/撤权，返回明确不可用状态，不能绕过来源权限或用另一题的答案完成任务。
7. 完成时校验attempt属于本人、对应同一question_version、不是任务创建前的旧作答；同一attempt不能用于多个任务完成。任务状态、review_result和下次日期在一个事务内写入。
8. review_result.task_id唯一；重复完成返回原结果。并发完成不能重复计数，过期页面不能伪造另一条结果。
9. 间隔表为[1,3,7,14,30]天。任务中的success_streak是本次前的连续成功数：成功后加1并取相应间隔，失败归零并取1天；到30天后保持30天。首个成功复习（原streak=0）后间隔3天。词汇/知识点的模糊/忘记如何映射，由后续扩展卡明确。

复习接口采用以下分配、执行和统计约定：

- 每次请求或事务起点读取一次可注入的带时区 UTC 时钟，再换算上海业务日期。`GET /review/today` 只读，只有生成接口创建当日分配。
- 逾期任务优先占用当日额度，沿用原任务 ID。日上限按当日首次生成时的档案快照，档案修改从次日计划开始生效。需要持久记录**任务在哪天进入可执行清单**，以便跨日完成后仍能重建历史分母。复用任务之前需要确定该分配记录的增量迁移。
- 例：12 月 12 日上限为 1，已有一条 11 日的逾期任务，同时有一条新到期候选。当天只分配那条逾期任务，重复生成返回相同分配。暂停时保留并允许完成已分配的任务，停止新增分配。
- 生成与当日读取返回 HTTP 200，`data` 示例为 `{"date":"2026-12-12","daily_limit":1,"paused":false,"assigned_count":0,"completed_count":0,"tasks":[]}`。无计划时上限显示档案当前值，计数为零；有计划时上限使用快照。任务项包含 `id`、`question_version_id`、`analysis_id`、`due_date`、`reason`、`status`，以及完成后的结果和下次日期。作答接口沿用练习提交字段和判分响应，题目版本与任务不一致时返回 422。只有进入当天清单且尚未完成的任务可新作答；已完成任务允许安全重读原完成结果。
- 完成接口请求示例为 `{"attempt_id":"00000000-0000-0000-0000-000000000001"}`。首次和重复完成均返回 200，`data` 至少包括 `task_id`、`attempt_id`、`success`、`next_due`。任务不存在或归属其他用户统一返回 `404 REVIEW_TASK_NOT_FOUND`，题目不可用返回 `409 REVIEW_CONTENT_UNAVAILABLE`，作答与任务不匹配返回 `422 VALIDATION_ERROR`。锁定任务后检查已有结果，尚无结果时才校验新作答，在同一事务中更新任务并写入结果。
- 同一用户的生成事务锁定用户行，先读取当日计划，再决定是否分配，避免两次生成竞争额度。统计按分配日计数：每个任务在进入清单的每个业务日各贡献一个分母，仅在完成当天的分配贡献一个分子。逾期任务次日完成时，原分配日保持未完成，完成日记录一次完成。

### 5.3 报告

目标`GET /stats/overview`：返回日期范围、首次答题样本数、首次正确率、当前确认错因分布、复习分配/完成数及各自口径。

- “首次”按每用户每稳定question_id的最早attempt判定，题目更新版本不重置首次；相同时间用稳定ID打破并列。
- 重复练习单独统计；不能把10道种子题数量当成用户练习数。
- 错因统计仅使用当前confirmed分析；未确认候选不计入。
- 日期参数为 `start_date` 和 `end_date`，包含首尾两天，缺省取上海自然日最近 30 天。开始日在结束日之后返回 `422 VALIDATION_ERROR`。首次正确率先找每题最早作答，再按首次作答日期筛选。错因按作答日期筛选当前确认结果。复习完成率按分配日口径计算，分母为零时返回 null。
- 空样本响应的 `data` 示例为 `{"start_date":"2026-12-12","end_date":"2026-12-12","first_attempt_count":0,"first_correct_count":0,"first_accuracy":null,"repeat_attempt_count":0,"error_tags":[],"review_assigned_count":0,"review_completed_count":0,"review_completion_rate":null}`。比率为 0 至 1，标签项包含 `code`、`name` 和 `count`，主因与次因分别返回计数 `primary_count` 和 `secondary_count`。

### 5.4 AI错因候选（AI-01本轮切片）

- `POST /attempts/{attempt_id}/analyses/ai`，请求为`{"expected_current_id":null}`，已有当前人工确认版时传其ID，陈旧版本返回409。必须已登录、拥有作答，并且答错或低信心答对；不能通过请求提交user_id、正确答案或判分结果。
- 返回 200，沿用统一响应。历史包含 `candidate_labels`、`evidence_refs`、`model_version` 和 `prompt_version`。首个标签为主因，最多两个次因。提示版本 `gre-error-v2` 支持固定作答的题干、理由、标准解析，以及最多三条当前可访问的关联知识片段。逐字引用包含原文与字符偏移，知识片段引用还保留知识点、资料版本和定位信息。
- 候选写入既有error_analysis，`status=pending`、`is_current=false`、无confirmed_at；不写analysis_label，不计入错因统计或复习。用户可填入人工表单并修改，最终通过既有manual接口创建确认版，model_version/prompt_version仍为manual，原AI版本保留。
- PostgreSQL 锁定本人作答以串行处理请求。提示版本、关联知识片段及候选标签仍有效时，复用待确认候选。输入上限 32000 字符，默认输出最多 1000 token，总超时默认 20 秒。关联资料失去访问权后，受影响的候选内容在历史和个人导出中隐藏。
- 密钥缺失返回503 AI_NOT_CONFIGURED；供应商鉴权、限流或连接失败返回503 AI_UNAVAILABLE；总超时返回504 AI_TIMEOUT；JSON、标签、引用或截断校验失败返回502 AI_INVALID_RESPONSE，均不生成伪候选，可继续手动流程。
- 候选标签及证据沿用原有 JSONB 列。拒绝理由使用迁移 010 新增的 `error_analysis.disposition_reason`，保留原候选说明。

### 5.5 PDF/DOCX导入（KB-01）

- 既有`POST /documents`仍接收title/source_ref/file：TXT同步解析返回201，PDF/DOCX校验格式和大小后保存原件、版本及持久任务，返回202。只信任内容签名及DOCX结构，不依赖客户端MIME；限制20MB、提取正文200000字符、PDF100页，扫描件不做OCR。
- 新增`POST /documents/{id}/versions`，上传file生成递增版本；锁定归属资料确保并发不重号。新版本未成功时，读取与检索仍使用最高ready版本，不改变历史片段ID。TXT正文编辑继续另存TXT版本。
- 新增`POST /documents/{id}/versions/{version_id}/retry`：本人failed版本重新排队；pending/running重复请求不重置次数；ready版本不可重跑，返回422。任务归属不符返回404。
- 详情返回latest_version_id/latest_parse_status和当前format；versions中增加format/error_message/attempts。PDF片段locator包含page/paragraph/start/end/order，DOCX包含正文paragraph及表格table/row/cell定位，均使用提取文字的字符偏移，Word不伪造页码。下载接口新增可选version_id，按格式返回原文件；历史文件仍校验资料归属。
- 独立Worker用`FOR UPDATE SKIP LOCKED`领取任务，先提交running状态再在子进程解析。默认总超时30秒、租约60秒；中断后可再领取，新的lease_token阻止旧Worker迟到提交。瞬时失败最多尝试3次，文件损坏、加密或无文字直接failed，允许本人显式重试。任务存于数据库，不使用内存BackgroundTasks代替持久队列。
- 完成时按资料→任务锁顺序检查归属、删除状态和租约，再原子写入片段并设ready。删除优先撤销读权限、清空片段；已删除资料不会被运行中的Worker恢复发布。提取器不调用模型、执行宏或访问文档中的URL。PDF使用[pypdf文本提取](https://pypdf.readthedocs.io/en/latest/user/extract-text.html)，DOCX使用[python-docx正文遍历](https://python-docx.readthedocs.io/en/latest/api/document.html)。

### 5.6 本人及已发布公共资料问答（RAG-01）

- `POST /qa` 接收 `question`（非空，最多 1000 字符）、`document_ids`（1 至 10 份、不重复）及 `request_key`（UUID）。仅允许本人可读私有资料或已发布公共资料，并选取每份资料的最高 ready 版本。召回使用最多 12 个中英文关键词，从至多 100 个匹配候选中选取 6 个片段。
- 成功受理返回200统一响应，data.status区分completed/insufficient/failed。无匹配或模型明确拒答保存insufficient；供应商错误/超时或引用校验失败保存failed及安全提示，也返回问答记录，客户端必须检查status，不能把HTTP200当作AI回答成功。鉴权/范围/参数不合法沿用401/404/422；相同request_key复用于不同问题或范围返回409。
- 服务端用用户身份和 `request_key` 生成唯一的 `qa_record.request_id`。锁定用户行串行处理同用户请求，相同问题、范围及编号复用原记录。迁移 010 给 `qa_scope` 增加来源标题与出处快照，便于按提问时的元数据回看。
- 模型仅接收问题、S1～S6来源编号和片段正文，不接收账号/密钥/其他资料或工具。JSON输出要求每条结论有引用，原文必须逐字存在于提供片段，编号由后端生成。qa_scope固定当时版本，qa_citation记录chunk_id、顺序和含quote/quote_start/quote_end的locator；quote偏移相对于该片段正文。历史问答不随新版静默重写，可下载所引旧版原件。
- `GET /qa?page=1&size=20`读取本人历史，`GET /qa/{id}`读取本人详情。他人/不存在统一404。每次序列化及幂等重读均重新检查所有范围的归属、资料状态、版本与引用文字；删除、撤回或失去归属后保留历史status，但content_available=false，answer=null、citations/scopes=[]，不返回已撤权内容。生成期间发生撤权时，提交前再次检查并丢弃模型回答。
- 公共资料可用范围以管理端发布状态为准。引用是否支持结论由人工质量评估判定，标准见 §9.14。

## 6. 新协作者启动与验证

### 已有项目机器

```powershell
# 在项目根目录启动数据库、导入演示题并启动页面
powershell -ExecutionPolicy Bypass -File backend/scripts/run_demo.ps1 -SeedPractice

# 在另一个终端，进入backend运行测试
cd backend
../.conda/gre-kb/python.exe -m pytest
../.conda/gre-kb/python.exe scripts/smoke_practice.py
```

打开`http://127.0.0.1:8000/login`，接口调试在`/docs`。本地默认PostgreSQL端口55433；脚本依赖项目.conda环境及本机数据目录，不是跨机器部署脚本。

KB-01新增依赖pypdf和python-docx，先在所用虚拟环境安装`pip install -e ./backend`。已有库应先备份并验证恢复，再依次补齐尚未执行的002/003；本机本轮已执行003，不要重复执行。run_demo.ps1会检查003和解析依赖，启动独立Worker，并在API终止时停止本轮Worker；日志在被忽略的`backend/.data/document-worker.*.log`。单独启动Worker：在backend执行`python scripts/run_document_worker.py`，`--once`处理最多一个任务，`--check`仅检查依赖和迁移。只运行uvicorn不会自动启动Worker。

AI启用：在本地`backend/.env`填写DEEPSEEK_API_KEY，模型默认DEEPSEEK_MODEL=deepseek-flash。DEEPSEEK_TIMEOUT_SECONDS默认20，DEEPSEEK_MAX_TOKENS默认1000。配置变更或新增路由后，在原运行终端Ctrl+C，再执行启动脚本；浏览器Ctrl+F5更新页面模块。真实密钥只放本地.env，不进入示例、日志或提交。官方模型和计费可核对[DeepSeek价格](https://api-docs.deepseek.com/quick_start/pricing/)及[JSON输出](https://api-docs.deepseek.com/guides/json_mode/)。

### 新机器

从干净检出开始，安装 Python 3.12+、PostgreSQL 16 和 PostgreSQL 命令行工具。以下 PowerShell 命令从仓库根目录执行。若 `psql` 未加入 PATH，请用实际安装目录中的 `psql.exe`。

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ./backend
psql -h 127.0.0.1 -p 5432 -U postgres -d postgres
```

在管理员的 `psql` 会话中逐条执行以下命令。`\password` 会提示输入项目角色密码。

```sql
CREATE ROLE gre_app LOGIN;
\password gre_app
CREATE DATABASE gre OWNER gre_app ENCODING 'UTF8' TEMPLATE template0;
\q
```

在 PowerShell 中，以数据库所有者初始化空库。已有数据库用增量迁移。

```powershell
$env:PGCLIENTENCODING = 'UTF8'
psql -h 127.0.0.1 -p 5432 -U gre_app -d gre -v ON_ERROR_STOP=1 -f ./01_schema.sql
psql -h 127.0.0.1 -p 5432 -U gre_app -d gre -v ON_ERROR_STOP=1 -f ./backend/migrations/002_review_allocations.sql
psql -h 127.0.0.1 -p 5432 -U gre_app -d gre -v ON_ERROR_STOP=1 -f ./backend/migrations/003_document_parse_jobs.sql
Copy-Item ./backend/.env.example ./backend/.env
```

编辑 `backend/.env`，替换 `DATABASE_URL` 中的密码及实际连接参数。密码中的 URL 特殊字符需要百分号编码。CI 和本文示例使用 5432，旧版演示脚本使用 55433。

```powershell
cd backend
..\.venv\Scripts\python.exe scripts/seed_practice.py
..\.venv\Scripts\python.exe -m pytest
..\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

浏览器访问 `http://127.0.0.1:8000/login`，并检查 `http://127.0.0.1:8000/api/v1/ready` 返回 `database: up`。GitHub Actions 的 Backend 工作流在全新检出中安装依赖、初始化 PostgreSQL 16、导入演示题、运行测试并检查 HTTP 启动。

ENV-01 本地验收使用 Windows 上的独立检出、新建 Python 3.13.5 虚拟环境和隔离的 PostgreSQL 16.16 空库。依赖安装和 SQL 初始化成功，导入 10 道演示题，`python -m pytest` 通过 44 项，HTTP 登录页返回 200，就绪接口返回 `database: up`。远程工作流的 Python 3.12 验证待首次运行。

SQLite用于快速测试；涉及部分索引、锁、JSONB、并发、外键约束时必须有实际PostgreSQL证据。验证脚本只清理自己创建的记录，不清空项目数据库。

已有数据库升级时，以库所有者先完成备份，再单独执行 `002_review_allocations.sql`。迁移保留既有任务 ID 并回填原始分配。若发现已有多条复习结果引用同一次作答，唯一索引会使整个迁移回滚，需按原始记录核对后再重试。如需在已有业务数据的库上撤回升级，使用升级前备份恢复到独立库，并按数据保留要求处理迁移后新增的分配记录。

## 7. 分支、提交与合并流程

```powershell
git switch main
git pull --ff-only
git switch -c feat/ERR-01-manual-analysis
# 完成认领任务、相关测试与本地文档同步
git status
git add -- <本任务的明确文件路径>
git diff --cached --stat
git commit -m "feat(ERR-01): add manual error analysis"
git push -u origin feat/ERR-01-manual-analysis
```

不要直接复制尖括号占位符执行；替换为本任务的实际文件路径。一个PR只交付一个任务或紧密相关切片，标题含任务ID。集成人协调公共文件并检查依赖，正常合并不用force push。

每个PR/AI交接必须包含：

- 任务ID、原问题、实现结果与范围。
- 接口、状态或数据库变化；没有变化也明确说明。
- 已执行测试命令和实际结果；PostgreSQL/浏览器是否验证。
- 已知限制、依赖与公共接线需求。
- 对应任务状态更新和可复现演示步骤。

允许公开的协作文档仅为本计划和AGENTS.md。需求书、概要设计书、数据库Excel/ER图、本地README及演示导入文档默认不上传；需要新增公开文档时先核对本次用户授权。代码检查必须排除.env、数据库、上传内容和缓存。

## 8. 可直接给AI的任务说明模板

```text
请先读取AGENTS.md和COLLABORATION_PLAN.md。
本次认领任务：ERR-01（替换为真实任务ID）。
当前分支：feat/ERR-01-manual-analysis。
本次允许修改：列出该卡实际负责的文件或新文件。
前置条件：CT-01已冻结；接口与示例见计划第5节。
完成要求：实现本卡功能、边界与归属校验，完成相应测试并报告结果。
公共文件接线：列出交给集成人处理的路由、模型注册或导航修改。
请保留现有用户改动；未授权不要扩展到其他模块、改数据库结构或推送远程。
交接时报告完成项、测试证据、未完成项和下一步依赖，并更新任务状态。
```

## 9. 下一次代码检查的统一演示脚本

M1：登录A → 做错一题并写理由 → 手动确认主/次错因 → 修改标签 → 查看原版和当前版 → 用B验证不可读A的分析。

M2：在隔离测试数据中设置明确到期状态 → 生成今日计划 → 再次生成不重复 → 进入任务指定题目 → 再作答 → 重复完成不重复计数 → 展示下次日期。不得通过修改系统时间或真实用户历史来制造演示。

M3：固定样本先手算首次正确率、错因分布与完成率，再与报告接口逐项对照。测试数量、页面数量、数据库表数均不能代替上述业务结果。

### 9.1 QA-01 基线和后续验收输入

在隔离检出和专用 PostgreSQL 16.16 数据库中执行，下列命令从 `backend` 运行。`python` 指向该检出的 Python 3.13.5 虚拟环境。数据库执行过 `01_schema.sql` 和 `python scripts/seed_practice.py`。

| 命令 | 实测结果 |
| --- | --- |
| `python -m pytest --tb=short` | 44 项通过，1 条 SQLAlchemy `noload` 弃用警告 |
| `python scripts/smoke_auth.py` | 注册 201，登录、读取及更新档案 200，退出 204，退出后的旧令牌返回 401 |
| `python scripts/smoke_documents.py` | 上传、切段、搜索、版本切换、删除和撤销访问通过 |
| `python scripts/smoke_practice.py` | 并发重试、TC/SE 判分、作答历史和收藏隔离、作答前隐藏答案通过 |

测试库仅包含种子题和测试创建的账号及业务数据。下列输入留给后续模块验收：

| 场景 | 固定输入 | 验收观察 |
| --- | --- | --- |
| 错因修订与越权 | 测试账号 A 在 TC01 提交错误选项 `[1]`，原理由为“忽略转折”；账号 B 独立登录。A 首次确认主因 E04、次因 E11，再以首版 ID 修订为主因 E11、次因 E04。 | 原理由和首版标签可读，只有第二版为当前确认。以首版 ID 再提交返回 409。B 查询或修改 A 的作答分析返回 404。 |
| 确认跨上海午夜 | 对同一测试结构分别注入 UTC `2026-12-10T15:59:59Z` 与 `2026-12-10T16:00:00Z` 确认。 | 上海确认日分别为 12 月 10 日和 11 日，按确认日加一天分别于 11 日和 12 日首次到期。 |
| 逾期与新增相遇 | 固定上海日期为 2026-12-12，日上限 1，准备一道 11 日到期的 pending 题和一道 12 日首次到期且未分配的题。 | 检查优先级、当日可执行数量以及同日重复生成。额度、暂停与历史统计的最终断言以 CT-01 为准。 |

### 9.2 错因、复习和报告验收

- `python -m pytest --tb=short` 最终通过 61 项，仍有一条既有 SQLAlchemy `noload` 弃用警告。
- 在已导入演示题的隔离 PostgreSQL 16.16 数据库上运行 `python scripts/smoke_error_analysis.py`，并发首次确认及并发修订各得到一次 201、一次 409。旧确认版与已有候选状态保留。
- 对另一空库执行初始化和增量迁移，设置 `GRE_REVIEW_TEST_DATABASE_URL` 后运行 `python -m pytest tests/test_review_flow.py --tb=short`。用服务端注入的业务时钟验证并发生成、跨日复用任务、暂停后完成、并发完成、原版本复习、下架限制和用户隔离。报告手算样本为首次正确率 0/1、重复作答 1 次、复习完成率 1/2。
- Edge 连接实际后端走通错因表单保存、陈旧页面冲突、刷新后修订、生成复习计划、复做、完成和首页报告。错因页面在 390、1440、1920 像素下检查了横向溢出。复现流程从作答记录打开一条错题，保存主次标签后在另一窗口修改，再从原页面提交。复习联调使用隔离库和注入的未来日期，让该题到期后从「今日复习」生成计划。

### 9.3 2026-12-11 本地集成复核（INT-01、INT-02、STA-01）

本轮将 `origin/chore/env-01-bootstrap` 的 `a8f0b0a` 快进接入本地 `codex/integrate-learning-loop`，保留原有配置样例内容和未跟踪原型目录，未推送远程。没有新增业务API，采用该分支已有接口及迁移002。

| 验证 | 本轮实际结果 |
| --- | --- |
| 全量后端测试 | pytest运行全部tests，`--tb=short`，61项通过。使用本机可写的Python 3.12运行时加载项目依赖；临时目录位于被忽略的`.matrix-work`。 |
| PostgreSQL复习 | 独立空库执行初始化及002，再设置`GRE_REVIEW_TEST_DATABASE_URL`运行`python -m pytest tests/test_review_flow.py --tb=short`，1项通过，含并发生成/完成、结转、暂停、历史题版本、用户隔离与报告手算。 |
| PostgreSQL错因 | 另一干净库导入演示题后执行`python scripts/smoke_error_analysis.py`，并发确认和修订均一次201、一次409，仅一版当前结果且保留历史。复习测试会创建题目V2，故两个测试使用不同库，不能串用其残留状态。 |
| Edge真实流程 | 登录守卫、未登录API 401、新用户空统计/空复习、模拟503后的错误提示、TC答错、人工标签确认、陈旧页面409、刷新后修订、3版历史及原理由保留、到期任务生成与去重、复做和完成、统计、退出清会话通过；未出现页面脚本异常。 |
| 页面布局 | 错因、复习和首页报告在390、1440、1920宽度无页面横向溢出，并留存截图；人工抽查390错因及1440复习截图。 |
| 本地数据库升级 | 先暂停本轮演示服务，使用pg_dump备份，恢复至独立库并逐表核对，再应用002；原29张表行数和内容摘要全部一致，升级后30表。未重跑现有库初始化、未改既有用户历史。 |
| 重启检查 | 本地8000登录页及`/api/v1/ready`均200；OpenAPI已注册人工错因、复习和统计接口。 |

浏览器验收只使用独立验证库及新建测试账号；为触发到期，仅调整该账号测试夹具的确认日期，未修改系统时钟和演示库用户数据。临时脚本、截图、备份及数据摘要仅保留于本地`.matrix-work`，不进入Git。备份文件为`.matrix-work/backups/gre-pre002-20261211.sql`，恢复验证库已保留，撤回迁移时应先恢复到独立库核验，不直接覆盖当前库。

该次集成后访问`http://127.0.0.1:8000/login`登录；在作答结果或作答详情展开「确认错因与查看修订」，从导航进入「今日复习」，在「学习概览」查看报告。当天确认的错因翌日才首次到期，暂无到期任务属于正常状态。该次集成时AI尚未实现，后续AI-01进展见§9.4；词汇、更多文件格式和完整运维验收仍未完成，DOC-01中的本地需求矩阵尚未全面同步。

### 9.4 AI-01 DeepSeek接入验收

- 分支`codex/ai-01-deepseek`，新增`app/ai/deepseek.py`供应商适配器、`ai_analysis_service.py`、独立API/schema和`ai-analysis.js`，复用现有错因确认入口。公共router.py由本轮集成者接线。
- 本轮全量pytest结果为86通过、1跳过（默认跳过需外置PG空库的专项）；随后在新建并初始化的独立PostgreSQL库中设置`GRE_AI_TEST_DATABASE_URL`，单独执行`python -m pytest tests/test_ai_postgres.py --tb=short`，1通过。验证JSONB落库、并发候选请求仅一次适配器调用、手动修订并发201/409及唯一当前确认版。
- 25项AI测试涵盖归属/未登录、请求字段限制、低信心正确作答、当前版冲突、标签及原文引用校验、重复请求缓存、候选不进入统计/复习、缺密钥、鉴权/限流/网络失败、空或截断回复、超时后手动确认等。适配器单测使用httpx MockTransport，不发送外部请求。
- Edge在隔离服务中使用测试模型适配器，验证超时后仍可手动、AI候选卡片与引用、缓存、填表不自动确认、用户明确确认后保存manual版本、刷新后候选与确认历史可读。390/1440/1920宽度均无页面横向溢出，并人工抽查1440截图。此项浏览器测试不是供应商质量验证。
- 用户本地配置密钥后，在隔离库通过真实DeepSeek适配器完成一次外部调用。实际返回模型deepseek-flash，候选E04/E02、3条逐字引用通过校验，约1.08秒；候选未自动确认，重试复用同ID，显式人工确认后另存manual版，保留原候选。没有输出密钥、令牌或账号凭据；该单样本不代表总体分析准确率。
- `.github/workflows/backend.yml`已增加独立空库AI并发验证，不需要DeepSeek密钥；远程CI尚未在本轮执行。已有前台8000服务不由本轮强行终止，使用者须在原终端Ctrl+C后重新运行run_demo.ps1加载AI路由，浏览器Ctrl+F5更新模块。
- 本轮没有新增表/列或迁移，没有改判分、复习日期与授权规则，没有上传、提交或推送。原有本地配置及原型目录保留；`.env`、验证脚本、截图和测试库均不进入Git。RAG问答和知识库引用不在此次交付范围。

### 9.5 AI-01发布交接

2026-12-11用户明确授权推送后，提交并发布`codex/ai-01-deepseek`功能分支；不直接合并main，不改写远程历史。发布范围包含AI适配器、候选API/schema/service、已有JSONB字段ORM映射、页面交互、测试、CI及本计划。配置样例使用数据库密码占位符和空API Key；真实.env、编辑器配置、旧原型目录、其他本地文档与临时文件均排除。

验收沿用§9.4的86项回归、独立PG专项、Edge及真实DeepSeek调用结果；发布准备未修改业务逻辑。已检查当前服务ready返回200、OpenAPI存在AI路由。后续集成人检查远程CI结果，再将本分支合入main；本轮推送授权不包含合并。AI-01没有新增迁移，首次采用a8f0b0a的既有数据库仍需按§6应用002；不要重跑初始化。

### 9.6 KB-01资料解析验收

- 新增迁移003，仅增加document_parse_job（version_id主键外键、attempts、available_at、lease_until和lease_token）。既有TXT及其片段ID不改。当前本地库升级前pg_dump备份已在独立库完整恢复并逐表核对；升级后31表，原30表的行数/内容摘要全部一致。备份与恢复验证记录位于本地`.matrix-work/backups/gre-pre003-20261211.sql`及`kb-upgrade-verification-20261211.json`，不进入Git。撤回时先停所有Worker，恢复备份至独立库核验，不直接覆盖在用数据库或删除在用任务表。
- `python -m pytest tests/test_document_import.py tests/test_documents.py --tb=short`：25通过；完整tests：96通过、2跳过。跳过项是需要外置PG空库的AI/资料专项，不表示失败；本轮KB独立PG专项另行执行并通过。主测试运行时为本机可写的Python3.12及项目依赖，临时文件在`.matrix-work`。
- 在新建空库执行01_schema.sql、002、003后，设置GRE_DOCUMENT_TEST_DATABASE_URL并执行`python -m pytest tests/test_document_postgres.py --tb=short`，1通过。覆盖两个Worker同时领取不同任务、同资料并发上传形成V2/V3、删除与完成竞争后不可读/无正文复活。未对演示库执行该破坏性测试。
- 单元/流程验证含真实PDF和DOCX提取、页/段/表格定位、后台子进程、UTF-8 TXT原流程、原文下载、历史片段保留、仅ready新版参与搜索、失败重试幂等、瞬时失败最多3次、租约过期重领、旧租约不能提交、用户隔离和删除阻止发布。当前未实现OCR、版式还原、Word页眉页脚/批注提取或向量索引。
- Edge连接独立验证库及真实Worker，走通PDF排队→项目Python Worker处理→刷新状态→页码检索/原文件下载→上传DOCX新版→旧版继续可读→成功切换与表格定位→坏PDF失败→手动重试→删除。检查390/1440/1920页面无横向溢出并人工抽查1440截图。补测新版本上传/切换后清理旧搜索结果。测试原文件和截图仅保留本地。
- 项目Python已安装声明的解析依赖，`python scripts/run_document_worker.py --check`验证实际演示库的003及组件就绪。API+Worker合用的run_demo.ps1已接线，当前用户原终端中的旧服务需Ctrl+C后再启动，浏览器Ctrl+F5加载页面。开发工具直接调用原conda Python写本地文件出现权限问题，故隔离浏览器API使用可写测试运行时，Worker使用实际项目Python。随后另外向用户已启动的8000服务创建临时自检账号，验证真实TXT文件上传/下载/删除通过，并只清理该账号刚创建的数据，未修改其他用户记录；该写入限制与工具执行上下文有关。
- KB-01交付时只同步协作计划和本地README，完整需求矩阵与设计文档对照仍属DOC-01待办。其后在2026-12-12获用户合并授权，KB-01已保存为6dbd412，与RAG-01一起集成，见§9.7。

### 9.7 2026-12-12 RAG-01与KB-01集成验收

- RAG复用原qa_record/qa_scope/qa_citation三表，ORM补齐既有字段；数据库仍为31表，不新增迁移。新增问答适配器/API/schema/repository/service及qa.js，侧栏提供知识问答、范围选择、历史、引用和原版本下载。AI错因适配器抽出共享JSON调用并保留原行为，增加真实token_usage读取。
- `python -m pytest tests/test_qa.py --tb=short`：24通过；`python -m pytest --tb=short`：120通过、3跳过（需专用PG库的AI/资料/问答专项）。包括范围越权、请求校验、版本固定、幂等与冲突、引用伪造、无依据拒答、失败缓存、删除/撤回/归属变化后的内容隐藏。现有AI、练习、复习、资料测试无回归。
- 固定评估集`backend/tests/fixtures/rag_cases.json`包含项目原创的5段来源和7个问题：5个相关问题的首位命中5/5，2个无关问题拒答2/2。此结果是固定样本上的检索/流程评估，模型替身用于自动测试，不代表真实模型推理准确率或大型语料效果。
- 专用空PG库执行01+002+003后，设置GRE_QA_TEST_DATABASE_URL，运行`python -m pytest tests/test_qa_postgres.py --tb=short`，1通过；并发重复请求同记录且适配器只调用一次，生成期间另一请求删除来源后不返回回答/引用。测试未对其他用户资料或历史做改写。
- Edge连接实际隔离后端、项目Python Worker和真实DeepSeek，完成PDF入库→选范围→提问→逐字引用/页码→下载固定版本→重复请求缓存→无关问题拒答→网络错误提示→删除来源→历史回答隐藏。模型deepseek-flash，该次实际用量prompt262/completion46/total308 token；390/1440/1920布局通过，并人工查看390截图。密钥未输出或写入代码。
- 远程既有AI/环境分支CI失败均停在`pip install -e ./backend`。本地已复现`Multiple top-level packages discovered: app, migrations`，明确setuptools构建与app包发现、打包static资源后，wheel构建/隔离安装/API和qa.js资源验证通过，未打包.env、migrations或tests；SQL仍由检出仓库显式应用。当前分支CI已加入独立问答PG专项，远程结果在发布时核对。
- 合并授权覆盖KB-01与RAG-01以及已有AI/错因/复习提交；只进行正常提交、合并和推送。真实.env、原型、编辑器设置、其他本地文档、上传资料、备份、构建产物和临时验证文件不进入Git。完整需求矩阵、结构化词汇、管理/运维及Vue迁移仍未完成。

### 9.8 主分支集成交接

2026-12-12功能分支3c64ea9的[GitHub Actions验收](https://github.com/Colleygf/GRE-Knowledge-base/actions/runs/48946467257)结果success：Python3.12全新安装、PostgreSQL16初始化及002/003迁移、全部pytest、错因并发冒烟、复习/AI/资料/问答四个独立PG专项、HTTP启动和数据库就绪均通过。该结果不是仅凭本地测试推断。

按用户授权将已验收KB-01与RAG-01及其依赖一并快进集成main，发布时再次核对远程HEAD。集成只增加当前验证记录，不改变已验收业务代码；主分支最新运行状态可在仓库Actions查看。运行前安装backend声明依赖，已有库只补尚未执行的增量迁移；本机003已执行，不要重复应用或重跑初始化。run_demo.ps1同时启动API和独立解析Worker。进入「知识问答」，选择已解析成功的本人资料再提问；无资料或依据不足时不会编造回答。

剩余范围仍包括结构化词汇、完整需求矩阵/设计对齐、角色审核与运维交付、Vue迁移评估及更大模型质量评估；关键词检索不会替代后续语义检索规划。

### 9.9 VOC-01词卡与个人状态切片（2026-12-14）

- 分支codex/voc-01-vocabulary，基于main的4f50e47；只在本地实现，未执行git add、commit、merge或push，未覆盖.vscode和gre-prototype。公共接线由本轮Codex独占负责。本地README同步运行与字段说明，不进入发布范围；未改写已有需求矩阵或宣称全套设计文档已逐项对齐。
- 新增独立词汇model/schema/repository/service/API、vocabulary.js、教学数据、导入脚本和测试。映射原vocabulary_entry/vocabulary_relation/user_vocabulary，数据库不变、无新增迁移，已有库保持31表；禁止重跑01_schema.sql。
- 已实现GET /api/v1/vocabulary（q、bookmarked、mastery、page、size），GET /api/v1/vocabulary/{entry_id}，PATCH /api/v1/vocabulary/{entry_id}/state。PATCH接受bookmarked严格布尔和/或mastery的learning/mastered；空、null、未知字段及user_id均422。身份由服务端依赖获取，用户状态隔离；未知/不可读义项404。相同PATCH幂等，未指定字段保持原值；同字段并发按取得用户行锁的顺序保存。
- 目录只含公开published来源、ready版本和approved义项。一般目录按每份来源最新ready版完整替换；收藏或掌握筛选额外保留本人有状态记录的旧义项，未在新版重建的义项不会继续出现在一般目录。详细页提示historical，同词义项限同一固定来源版本，关系双向、去重并校验目标可读。撤回、删除或转私有后，收藏和关系也不能绕过访问限制；历史个人状态保留但不泄露内容。
- 修订契约：创建新的来源版本及新的entry_id，重新学习，不自动复制旧收藏或掌握。sense_key仅为同源义项键，不作为进度继承授权。旧版可读时仍能查看及取消收藏或改个人状态，不原地修改旧释义；本轮没有内容编辑API。词汇标记不改变题目复习排程、成绩及统计，不调用AI。
- 9个项目组原创释义/例句义项、3条关系，含light和sanction多义、brief/concise近义、light/heavy反义、stationary/stationery易混。固定ID导入可重复执行，不覆盖已有内容/审核状态或用户进度。程序化演示审核不代表真实管理审核。导入CLI已在隔离PG库实际执行，重跑新增0。现有真实演示库未被本轮测试或导入修改。
- 在backend运行python -m pytest --tb=short：134通过、4跳过，含新增词汇流程14项。跳过项为外置PG的AI/资料/问答/词汇专项；本轮词汇专项另建gre_voc_verify_20261214，应用01+002+003后设置GRE_VOCABULARY_TEST_DATABASE_URL，运行python -m pytest tests/test_vocabulary_postgres.py --tb=short：1通过，验证并发首次PATCH仅一条个人记录、不同字段不丢失、真实唯一和mastery约束、来源撤回中等待的PATCH返回404。本机通过可写Python3.12加载项目依赖执行；没有在用户真实库做破坏性验证。既有其他PG专项沿用前次主分支CI结果，未宣称本轮重新执行全部PG专项。
- Edge连接真实隔离API和PostgreSQL，验证未登录跳转、9义项目录、搜索、多义项切换、关系跳转、收藏/掌握及组合筛选、空/加载/错误/重试状态，390/1440/1920无横向溢出，并人工查看390和1440截图，无页面脚本错误。截图与脚本在被忽略的.matrix-work；临时8001服务验收后关闭，不占用用户8000端口。
- run_demo.ps1新增可选-SeedVocabulary，停止旧API后从根目录执行powershell -ExecutionPolicy Bypass -File .\backend\scripts\run_demo.ps1 -SeedVocabulary，登录后进入词汇学习。PowerShell语法解析及git diff --check通过；CI新增原创词汇导入和独立PG专项步骤，尚未推送，不能宣称远程CI通过。
- 待接线：词汇排程复习、真实管理编辑/审核及批量词汇导入为后续范围；TXT笔记不会自动变成词卡。OPS-01、DOC-01其他设计文档及Vue迁移仍未完成。

### 9.10 VOC-01提交及VOC-02词汇复习验收（2026-12-14）

- 用户要求“提交，并开发下一步”后，检查暂存范围、真实本地API Key未混入、仅COLLABORATION_PLAN.md等获准内容，提交VOC-01为a88e7a5（feat(VOC-01): add structured vocabulary and personal learning state）。原18个明确路径进入提交，.vscode、gre-prototype、真实.env、本地README、上传资料和临时验收文件未进入提交。未push或合并main。随后从该提交创建codex/voc-02-review，以下VOC-02改动保留本地未提交。
- 新增vocabulary_review_service.py、vocabulary_review.py API、vocabulary-review.js及流程/PG测试；扩展review_service.py统一候选队列、review.js分发词汇卡、home文案和router接线，完善vocabulary_service.py相同PATCH不更新updated_at。本轮Codex负责公共集成点，无其他并行修改者；原未跟踪内容保留。
- 原review_task.entry_id及review_result.self_rating已在01_schema.sql定义，本轮仅补ORM映射，无新增表、字段或迁移；本机业务库仍31表，不重跑初始化，也未为了演示更改真实用户进度、成绩或确认日期。
- 今日GET /review/today保留旧字段，新增task.kind（question/vocabulary）、entry_id、vocabulary简要信息（词形/词性/来源标题/版本/available），不提前下发释义、例句或其他义项。显式GET /review/tasks/{task_id}/vocabulary后显示本次固定义项；POST /review/tasks/{task_id}/vocabulary/complete只接受self_rating remember/vague/forgot。未登录401、跨用户或错类型404、非今日待办422、来源失效/取消收藏/已掌握409；额外user_id/success等字段422。完成相同自评重试返回原结果；改自评409，不改历史或重复计数。已完成重试不需要仍保留收藏，返回的是无正文的本人原结果。
- 只对公开published来源、ready固定版本、approved、本人收藏且learning的义项排程。首次无任务/结果时，以最近实际状态变化的上海日期+1天到期；重复相同状态不更新updated_at，避免网络重试推迟首次。已有pending任务优先结转，已有结果取next_due；恢复收藏保留原排程，新版entry_id不继承旧版状态。词汇与题目统一按pending优先、到期日、类别及ID稳定排序，共用daily_limit快照；类别仅在前两项相同时以question在前。已有计划不追加、不替换已失效任务，保留历史分配口径；暂停时不新建计划，已分配任务可完成。
- 记得按原规则连续成功3/7/14/30天递增，模糊/忘记重置并次日到期；这是本人回忆自评，不是客观判分，不调用AI或自动改mastery。词汇结果attempt_id为空，self_rating留存，不进入题目首次正确率或重复作答数；总体复习完成率仍按每日题目/词汇分配及当日完成记录计算，不追改旧日期或旧成绩。
- targeted：在backend运行python -m pytest tests/test_vocabulary_review.py tests/test_review_flow.py tests/test_vocabulary.py --tb=short，30通过；完整python -m pytest --tb=short为149通过、5跳过。新增词汇复习流程15项，覆盖上海午夜、新收藏首轮、相同状态不延迟、逾期结转、暂停、间隔/重置、撤权/取消收藏/掌握、混合额度快照、固定版本、越权、无效输入、幂等和冲突。5个默认跳过是外置PG专项，不代表已全部重跑。
- 另建三个专用PG空库并应用01+002+003后，分别设置GRE_VOCABULARY_REVIEW_TEST_DATABASE_URL、GRE_REVIEW_TEST_DATABASE_URL、GRE_VOCABULARY_TEST_DATABASE_URL，运行tests/test_vocabulary_review_postgres.py、tests/test_review_flow.py、tests/test_vocabulary_postgres.py，各1通过。新专项验证并发生成同一3任务计划、并发相同完成只有一条结果、改自评409、多个NULL attempt_id的词汇结果、真实SQL恰一目标约束、来源撤回中等待的完成409；原题目复习并发及词汇收藏字段并发/撤权回归通过。本轮未重跑AI/资料/问答PG专项，沿用原主分支CI证据。
- 页面使用Chrome连接真实隔离API和PG，完成2词汇+1题目的统一3额度、先回忆后显示、记得/模糊、已提交但丢响应后相同自评重试只记一次、旧题目提交回归、已完成回看、未登录/空/加载/错误与重试、390/1440/1920无横向溢出，无页面脚本错误，并人工查看390截图。Edge本次启动即退出，因此明确以Chrome作为本轮页面验收浏览器，不把旧Edge结果算作新流程验收。截图/脚本仅保留.matrix-work；8001临时服务验收后关闭，不占用用户8000。
- CI新增独立词汇复习PG步骤；本轮未push，因此不宣称远程CI通过。本地README已同步接口、时钟、间隔、统计和运行说明，不进入Git；其他需求/设计矩阵仍待DOC-01逐项核对，不能据此标记全部文档已对齐。git diff --check通过。
- 运行：按既有run_demo.ps1重启API及Worker，首次需要词卡时加-SeedVocabulary。进入词汇学习收藏并保持learning；新收藏从次日起在今日复习生成，按固定计划不在当天追加。现场回忆演示应提前准备自己的词汇，不改系统时间或真实历史日期；本轮通过独立库和测试时钟验证跨日。后续范围是知识点复习、真正管理审核/编辑及批量词汇导入、OPS-01、DOC-01和Vue迁移；本轮未替换这些任务。

### 9.11 VOC-02提交及ERR-03知识点关联验收（2026-12-14）

- 按用户“提交，并下一步”，先核对当前分支和工作区、保留.vscode及gre-prototype，明确暂存13个已验收VOC-02文件；出版范围和本地真实密钥对比检查通过，提交460866c（feat(VOC-02): add vocabulary recall to shared daily review）。未push或合并main。随后基于460866c创建codex/err-03-knowledge-links，以下新改动保留本地未提交。
- ERR-03依赖ERR-02和KB-01，新增knowledge model/repository/schema/service/API、knowledge-points.js、knowledge-links.js及测试，扩展人工错因schema/service和analysis.js，由本轮Codex独占负责router.py、models注册、home.html/home.js公共接线。映射原knowledge_point和error_knowledge，无新增表、字段或迁移；现有业务库仍31表。本轮不接知识点复习、公共审核或内容版本编辑。
- GET /api/v1/knowledge-points支持q/document_id/page/size，默认只列active且来源当前ready版；POST同路径接收request_key UUID、chunk_id、name 1～150、description 1～3000（去首尾空白），只允许本人private且draft/published的当前ready资料片段。基于服务端user_id和request_key派生点ID，用户行锁保证并发相同创建仅一条，重试返回原点且不复活旧版/停用记录；同编号改内容409。GET /knowledge-points/{id}保留可读旧版/停用点并标selectable；POST /{id}/retire仅来源本人可停用，幂等204，不修改点名、理解或旧引用。未知/越权404，无令牌401，非法/额外字段422。源片段、资料标题、V版本、locator和逐字quote返回，前端用textContent展示，不执行资料内指令或HTML。
- 个人知识点读权限随来源，public仅published才可读，private仅本人且draft/published可读；版本必须ready且chunk未清理。没有由学习者创建/审核公共点的入口，也不把教学程序或资料表存在视为管理审核。没有文档原地编辑知识点API；需要改理解时另建并停用旧点，资料V2不把V1点自动迁移。
- 人工确认新增可选knowledge_links，最多5个唯一knowledge_point_id及reason（1～1000），随新ErrorAnalysis和标签同事务插入ErrorKnowledge。缺省/[]明确表示新修订无关联，不自动继承；Web先回填当前关联供本人确认。每个新关联必须active、来源当前ready且可读；不信任请求体user_id，跨用户私有点422，不因已拥有自己的attempt获得他人资料权限。expected_current_id继续保护并发修订409，验证失败不会撤销当前版或留下半条关联；manual的模型/提示版本仍填manual，AI候选knowledge_links为空，不自动关联。
- 写路径先共享锁定来源，等待后再查询可读性/当前版本，随后锁知识点，避免撤回或停用竞争。历史按固定point/chunk/文档版本读取，不改旧ErrorKnowledge或成绩；来源新版或点停用后旧关联仍可读但不可用于新修订，删除、撤回、失去归属或非ready后，point与reason均隐藏，仅保留历史ID及content_available=false。资料删除保留行ID、清理chunk原文，因此不破坏既有外键或借关联绕过删除。
- 页面在知识库资料片段增加“从此片段整理知识点”，知识点目录支持搜索/分页、展开原文及停用；错因表单增加搜索、核对来源、最多5个选择及关联依据，修订历史可展开查看固定来源。无可选点、加载、错误/重试和失效旧关联有提示，失效旧关联需明确移除后保存新修订，旧历史不删。本轮只关联知识点，今日任务和判分/统计规则未改。
- 在backend运行python -m pytest tests/test_error_analysis.py tests/test_ai_analysis.py --tb=short：33通过；python -m pytest tests/test_knowledge_points.py --tb=short：18通过；完整python -m pytest --tb=short：167通过、6外置PG专项默认跳过。补充跨用户私有点关联拒绝断言后单独重跑对应test_knowledge_create_idempotency_permissions_search_and_retire，1通过。业务覆盖幂等、严格输入、私有归属/public发布条件、旧版/停用、原子修订、确认冲突、来源更新/删除/撤回、历史隐藏和原作答不改；未把SQLite作为PG约束证据。
- 新建gre_knowledge_verify_20261214空库应用01+002+003，设置GRE_KNOWLEDGE_TEST_DATABASE_URL，运行python -m pytest tests/test_knowledge_postgres.py --tb=short：1通过。验证并发相同首次创建同一条、同预期版本并发确认仅201/409各一、真正error_knowledge复合归属外键、来源撤回中等待的确认422、点停用中等待的确认422，以及失败后当前版/关联数量不变。此专项仅使用隔离库；原AI/题目/词汇/资料/问答PG专项未在本轮全部重跑，既有证据保留，不冒充本轮结果。
- Chrome连接真实隔离API/PG：TXT导入→片段整理→已提交但创建响应丢失后重试仍一条→目录搜索/空/错误恢复→低信心作答→人工关联→历史原文→修订移除关联但旧版保留→停用→资料V2后仍显示V1引用→删除后历史内容/依据隐藏。未登录跳转、390/1440/1920无横向溢出和页面无脚本错误通过，并人工查看390截图。首次浏览器脚本误匹配旧保存提示已修正，最终完整流程通过；没有将脚本超时误判成接口故障。未调用DeepSeek。截图、测试资料和日志只在.matrix-work，临时8001服务验收后关闭，不占用用户8000。
- CI新增独立知识点PG验证步骤，但未push故未验证远程CI。本地README及本计划同步真实接口/限制；其他需求矩阵、设计书仍由DOC-01继续核对，不宣称已逐项全部对齐。既有业务库无需迁移，重启run_demo.ps1并刷新浏览器即可使用；本轮不替换、提交其他本地文档或演示资料。git diff --check通过后交接。
- 后续依赖：有了实际知识点及人工关联后，再单独认领知识点复习，明确与题目/词汇混合额度、固定关联版本及失效策略；OPS-01、DOC-01、管理审核和Vue迁移仍未完成。本次授权已完成VOC-02本地提交和ERR-03开发，不额外push、合并或扩展后续任务。
- 收尾补充：知识点目录默认折叠原文，搜索框Enter仅执行查找，不误提交错因表单。最终Chrome实测Enter关联流程及知识库整理页、错因表单两处390/1440/1920布局均通过，并查看390整理页截图；临时服务先等待ready再跑浏览器，验收后自动关闭。全部临时脚本和截图继续保留本地，不进入Git。

## 9.12 FIN-01阶段交接（2026-12-14，未发布）

用户先授权按原21项必须需求并行补齐，随后要求“差不多到一个节点就可以结束总结”。本轮据此冻结新范围，收在管理审核、数据治理、设置报告与核心集成可交接节点；以下状态覆盖细则差距，不以模块数量或测试数量代替验收。

### 任务、接口与数据变化

- ADM-01：服务端learner/reviewer/admin角色；公共来源、词汇与题目草稿→提交→异人审核→发布/撤回；送审/发布历史不可原地改写；来源许可登记、模型安全参数与个人/全局预算、标签启停和脱敏审计。入口[管理页](backend/app/static/admin.html)、[管理API](backend/app/api/v1/management.py)、[运行策略](backend/app/services/runtime_policy_service.py)。GET/PATCH `/api/v1/admin/*`、POST相应工作流动作；仅GET /admin/me不代表其他管理接口授权。
- DATA-01 / OPS-01：再次验证密码后导出本人JSON；15分钟本人下载；删除立即撤会话并清理在线数据；持久签名删除清单随旧备份恢复重放；备份、恢复、维护及增量升级工具。入口[数据API](backend/app/api/v1/data_governance.py)、[治理服务](backend/app/services/data_governance_service.py)、[增量升级](backend/scripts/upgrade_database.py)、[备份](backend/scripts/backup_data.py)、[恢复](backend/scripts/restore_data.py)、[维护](backend/scripts/run_maintenance.py)。GET/POST `/data/*`，不接受请求体user_id。
- WEB-04 / STA-02：GET/PATCH `/learning-settings`；GET `/reports`支持7天/30天/自选范围及复习明细分页，首答/全部口径区分、零分母与真实趋势；设置保存即时更新概览。本人资料与已发布公共资料通过GET `/qa/sources`进入问答范围；GET `/qa/{qa_id}/citations/{ordinal}/download`按本人记录及当前来源权限下载固定版本。
- ERR-03 / KREV-01 / FR-M5-03：知识点固定原片段及版本，人工关联与修订原子保存；词汇/题目/知识点共用每日额度与分配快照；GET `/review/tasks/{id}/knowledge`及POST同路径`/complete`完成知识回忆自评。GET `/error-analyses/{id}/similar`仅关联本人当前确认、共享人工标签记录，明确依据且不自动确认同因。
- M2/M4补齐：GET `/questions`支持题型、难度1～5、知识点、收藏及题量；旧难度NULL不回填。GET/PATCH `/documents/{id}/labels`维护资料/片段标签；重复文件导入默认409，明确确认后另存。GET `/knowledge/retrieval?mode=keyword|vector|hybrid`及POST `/documents/{id}/index/rebuild`实现授权后的关键词/词面hash向量检索与索引重建，最多20份来源并显式提示截断；这不是深层语义嵌入，问答仍使用关键词召回。
- 安全回归：学习写入先锁定并重新读取active用户，再锁子记录，防止已认证但等待中的请求在注销后复活数据。资料DELETE仅取来源锁并清除数据，避免被模型等待期间的用户排他锁阻塞；问答生成后再次验证来源权限。内部错误日志仅记请求编号与异常类别，不记原始异常/SQL私有参数；请求编号限制格式和长度。

迁移[004](backend/migrations/004_management_delivery.sql)增加content_workflow/runtime_quota_reservation并允许原config_version.actor_id匿名化；[005](backend/migrations/005_data_governance.sql)为原治理表加索引；[006](backend/migrations/006_learning_preferences.sql)增加learner_preferences；[007](backend/migrations/007_review_policy_snapshot.sql)增加任务间隔快照；[008](backend/migrations/008_question_difficulty.sql)增加可空难度；[009](backend/migrations/009_document_labels.sql)增加私有标签。完整隔离库35表，真实gre仍31表，未升级。原audit_event/config_version/data_job/deletion_ledger/question_knowledge均复用。

### 21项必须需求逐项核对

| 原需求 | 本节点结果 | 未完成细则/验收边界 |
| --- | --- | --- |
| FR-M1-01 注册登录 | 主要流程与测试已覆盖 | 多实例登录限流仍为后续部署问题 |
| FR-M1-02 角色与隔离 | 已接角色管理与注销竞争保护 | 真实库管理员尚需运维初始化 |
| FR-M1-03 学习档案 | 设置、目标、自评、暂停、额度与清日期已验 | 不承诺成绩提升 |
| FR-M2-01 导入解析 | 三格式、失败重试、重复确认、版本切换已验 | 扫描OCR不在首期范围 |
| FR-M2-02 来源与范围 | 私有/公共隔离、许可登记及审核已接 | 私有来源名称/出处变更尚无元数据版本快照；旧引用可能显示当前标题 |
| FR-M2-03 条目与索引 | 正文版本、标签、词面向量、重建和删除已接 | 未实现深层语义嵌入；不把正文版本等同来源元数据版本 |
| FR-M3-01 词卡关系 | 多义、语义关系、收藏及掌握状态已验 | 仅7个词形/9个义项，未达300～500内容规模 |
| FR-M3-02 带出处问答 | 公共/本人范围、引用、拒答、下载、撤权已验 | 50可回答+20无依据的人工质量评估未完成 |
| FR-M4-01 题目管理筛选 | 审核、题型/难度/知识点/题量已验 | 题目来源标识尚未在练习列表返回/展示；10题未达50～100规模 |
| FR-M4-02 作答记录 | 版本、理由/信心/耗时、幂等与判分已验 | 不把记忆自评当客观判分 |
| FR-M4-03 收藏历史 | 收藏和历史已验 | reviewed_at虽已有列，尚无已复习标记API/UI |
| FR-M5-01 AI候选 | 候选、原文证据、人工采纳、配额与降级已验 | 尚未融合关联知识片段；50条双人标注及80%质量门槛未验 |
| FR-M5-02 确认与修订 | 确认、原子修订和历史已验 | 撤销当前确认/明确拒绝AI候选入口尚未实现 |
| FR-M5-03 重复相似关联 | 本人标签/知识点、说明、分页与撤权已验 | 尚无日期范围；人工说明仅完全相同辅助，不是文本相似召回 |
| FR-M6-01 复习生成 | 三类统一额度、到期/结转、去重及知识回顾已验 | 尚无按重复错误次数优先、按知识点匹配其他已审核练习 |
| FR-M6-02 完成与间隔 | 上海自然日、幂等、自评/判分、失败重置和参数快照已验 | 新配置不改写旧任务及结果 |
| FR-M7-01 学习报告 | 首次/全部、样本量、趋势、明细与错误状态已验 | 真实试用评估尚无证据 |
| FR-M7-02 导出删除 | 本人限时下载、撤权清理、旧备份删除重放已验 | 部署后维护服务及独立删除清单/密钥备份须持续落实 |
| FR-M8-01 公共审核 | 双角色工作流、版本保护、上下架已验 | 程序化教学fixture不等于真实人工审核内容 |
| FR-M8-02 模型治理 | 版本模型参数/个人全局预算/超时/降级/连通测试已接 | 固定模型100次时延及模型质量验收未完成 |
| FR-M8-03 参数审计 | 字典启停、配置版本、任务快照及脱敏审计已接 | 远程CI、部署运维验收未完成 |

### 本地验证与实质限制

本轮最终常规测试命令：在backend执行 `../.conda/gre-kb/python.exe -m pytest -o addopts= -q --tb=short`。最终249通过、13项专用PG测试默认跳过（52.96秒），不是把跳过项算通过；关键PG场景已另行实跑如下。当前工具环境使用可写bundled Python加载同一项目site-packages与独立basetemp执行。各PostgreSQL专项需要专用环境变量及新空数据库，不能让多项测试复用同一有数据数据库。21个前端JS模块语法检查通过，交接新增16个本地文件链接均存在。

- root统一在13个新隔离库验证题目/词汇复习、AI、解析Worker、私有/公共QA、词卡、知识关联/回顾、管理/预算、词面索引、数据治理恢复和增量升级；重复导入新增确认后同步了Worker测试的“有意导入副本”请求。新增注销竞争专项另用隔离库验证四类过期认证请求403且不复活数据。
- 统一active锁改动后重跑AI、解析、题目/知识复习、私有/公共QA、治理恢复专项；发现并修复资料DELETE被模型用户锁阻塞的回归后，私有QA生成中删除/撤权专项重新通过。
- Chrome/Edge真实API流程检查390/1440/1920：设置保存及昵称更新/清日期、报告空与有数据/503恢复、知识点回忆后报告口径、公共/私有来源目录、练习筛选、管理双人审批/发布/撤回/草稿编辑/难度保存、个人导出下载/错误密码/网络错误/删除退出；root另验资料/片段标签、索引重建/三模式搜索/失败提示及重复导入取消，并查看390截图。
- 运维恢复使用原始SQL备份恢复到全新数据库，在对外开放前重放当前独立签名删除清单，验证旧备份不会复活删除账号、会话、私有标签、原文与文件。升级测试对比每张旧表所有原有列，行值完全保持；未对真实gre执行迁移。
- 性能工具[benchmark_api.py](backend/scripts/benchmark_api.py)已准备100账户、10000片段、10000作答的隔离样本。5秒工具冒烟1099请求/P95 156ms/0错误；600秒正式测试按用户节点要求在60～90秒间中止，最后进度60秒13842请求/0错误，没有最终P95报告，**不构成20并发持续10分钟性能验收**，亦不能替代100次真实模型时延测试。
- Docker CLI本机不可用，compose/Dockerfile仅静态校验；新增GitHub Actions步骤尚未推送运行。当前仍原生HTML/CSS/ES modules，Vue迁移为独立后续任务。70问答人工支持率/拒答率、50条错因双人仲裁及5～10人试用未验收。
- 额外“每小时淘汰备份”修改曾被自动审批拒绝，理由是可能不可逆删除恢复材料且目录范围未明确；该修改未落地、未重试。保留原每日备份时按manifest淘汰7日到期包，恢复工具拒绝过期包；维护服务中断需运维监测，不能承诺中断期间自动淘汰仍准时完成。

### 下次开发顺序与运行交接

本阶段遗留的功能缺口及验收归属见 §9.13。已有 13 个错因标签，词汇和练习题内容规模分别计算。

运行新代码前在仓库根目录使用项目环境；以下升级命令在backend目录执行：

```powershell
../.conda/gre-kb/python.exe scripts/upgrade_database.py --check
# 停止旧API与Worker，配置backend/.env的持久DELETION_LEDGER_KEY。
# 此目录为运维明确选择的私有备份目录，切勿指向资料目录。
../.conda/gre-kb/python.exe scripts/upgrade_database.py --apply --backup-dir .data/upgrade-backups
../.conda/gre-kb/python.exe scripts/check_schema.py
../.conda/gre-kb/python.exe -m app.cli.bootstrap_admin
```

首次管理员工具在终端getpass输入，不把密码发聊天或放命令行；真实key只保存在本地.env，删除清单与该key须独立于数据库备份持久保存且不可随意轮换。已存在非连续/部分迁移时升级工具拒绝，不重跑初始化；失败保留备份，使用restore_data.py恢复到新库并重放当前删除清单，核验后由运维切换。返回仓库根目录运行 `powershell -ExecutionPolicy Bypass -File .\backend\scripts\run_demo.ps1`；脚本先做只读schema检查，缺迁移不会误启动新功能。

本节点未git add、commit、merge或push；保留用户.vscode/gre-prototype和此前ERR-03未提交改动。本地需求书、表格、PDF、导入资料、截图、测试DB、.matrix-work、.env和数据目录不进入Git。发布时仍仅允许AGENTS.md/COLLABORATION_PLAN.md两份协作文档，逐文件检查清单，不使用git add .。

本轮隔离UI服务8001/8014及性能服务8013已收尾停止；未停止用户8000服务或PostgreSQL。真实gre尚未迁移，本地仅补充了持久删除清单key配置且未回显，既有模型key和其他配置保持。隔离测试库及证据保留，不清理用户目录。

## 9.13 发布收尾功能与验收状态

本轮从 `origin/codex/finish-first-release` 的 `2d2d5df` 建立本地功能分支，并对照《GRE需求说明书-原版重修》。当前阶段按功能入口、行为、数据记录和材料是否交付确认实现状态。功能代码已接入，测试、试用和部署验证均安排在下一阶段。

| 需求 | 功能完成情况 | 下一阶段的验收判定 |
| --- | --- | --- |
| FR-M2-02 / AC-05 | 编辑私有资料标题或出处时保留独立元数据修订。问答保存提问时的标题、出处和正文版本，引用仍受当前权限控制。 | 只修改出处不增加正文版本。旧问答显示原出处，新问答显示新出处。撤回或删除后历史和个人导出不再提供已撤权的材料内容。 |
| FR-M4-01 / AC-10 | 练习列表返回并展示已发布题目的来源标识。 | 发布、撤回、筛选及答前不泄露答案。 |
| FR-M4-03 / AC-12 | `PUT /questions/{id}/bookmark/reviewed` 为本人收藏记录首次复习时间，重复请求保持原时间。 | 未收藏或他人收藏不能标记。取消收藏后重新收藏从未标记开始。历次理由、结果和题目版本可回看。 |
| FR-M5-01 / AC-13 | DeepSeek 输入可包含最多三条当前有权访问的关联知识片段。引用逐字校验并保留定位。失去来源访问权后隐藏受影响候选的内容。 | 资料权限、有限输入、编造引用及来源撤回。真实模型质量和时延按下表处理。 |
| FR-M5-02 / AC-14 | `POST /attempts/{id}/analyses/{analysis_id}/revoke` 撤销本人当前确认并保留历史，暂停由该版派生的尚未完成任务。对应的 `/reject` 仅拒绝待确认 AI 候选，可保存拒绝理由。 | 历史不会被覆盖。旧页面返回 409，跨用户访问为 404。统计和新任务只采用当前有效确认，既有完成记录保留。 |
| FR-M5-03 / AC-15 | 相似错因支持上海自然日的作答日期筛选。按确认标签、共同知识点和人工说明文字相似度排序。 | 日期首尾和上海午夜边界，词面相似本身不会生成匹配，跨用户数据不会出现。 |
| FR-M6-01 / AC-16 | 同种类、同到期日的题目复习按本人错题次数排序。有关联时可选同知识点的另一道已审核题，并固定实际题目版本。无替代题时沿用原可用题；知识回顾仍走同一额度。 | 每日上限、去重、逾期优先、归属、原错因排程连续性及下架限制。 |

补充部署准备项包括 PDF 100 页边界、Python 依赖约束和 `.venv` 启动路径。Docker、CI 和升级检查均接入 `010_qa_source_metadata.sql`。使用已有库时按升级工具先检查、备份，再应用缺失迁移。迁移前没有记录的历史出处只能按迁移时可见值回填。Windows 的系统 PostgreSQL 用户启动 `.venv` 路径前应先确认服务已启动。新版依赖从根目录用 `python -m pip install -c backend/constraints.txt -e ./backend` 安装。

**历史验证记录。** 暂停测试前，中间版本的后端回归为 251 项通过、13 项 PostgreSQL 专项默认跳过。压测在 540 秒进度记录后停止，累计 62719 个请求、21 个错误，没有完整 600 秒结果或最终 P95。Docker Compose 仅做过静态配置检查。这些记录仅对应当时版本。之后的材料准备阶段只生成并核对文件清单与数量，未执行测试或启动验收流程。

| 待验收或未完成项目 | 完成标准与责任 |
| --- | --- |
| 内容规模及人工发布 | 首批 303 个词形和 50 道练习题草稿已备齐，见 §9.14。人工审核、许可确认和发布待完成，演示数据不计入。 |
| 模型质量和时延 | 固定材料和记录表已备齐，见 §9.14。真实调用及人工判断安排在验收阶段。 |
| 试用、压力和部署 | 试用由小组组织 5–10 位学习者。恢复测试后完成 20 并发、完整 10 分钟压测、Chrome/Edge 390/1366/1920 验证、空环境启动、正式环境恢复演练和远程 CI。 |
| 需求和交付文档 | 本轮核对了需求书与发布差距。原型、数据库、接口、测试、部署及数据来源交付件仍需按需求编号统筹签核。首期未迁 Vue，深层语义嵌入仍待后续方案。 |

## 9.14 内容与下一阶段验收材料

本地内容目录为 `outputs/release-content`。词卡包含 **303 个不同词形、306 个义项和 33 组语义或易混关系**，每个义项有中文释义和自编英文例句。练习包含 **32 道 TC 和 18 道 SE**，含多空 TC、选项、零起始答案索引、解析和草拟难度。两套材料有稳定条目编号、版本和来源说明，独立于旧演示种子。来源登记模板中的许可留空，由小组确认用权和署名后填写。审核人按照 `review-queue.json` 逐项记录结论，练习应先独立解题再对照答案。通过后以真实审核账号走现有管理流程，来源、词卡与练习分别审核。公开来源说明仅登记批次和出处，不放题目答案或评估材料。

本地验收材料目录为 `outputs/acceptance-prep`。固定用例由 `manifest.json` 记录数量及数据文件摘要。评估资料为原创虚构语料，和公开练习题库分开保存。进入验收阶段再将评估资料导入隔离环境。

| 验收项 | 已备材料 | 判定标准 |
| --- | --- | --- |
| AC-08 / NFR-M-03 问答质量 | `qa-cases.json` 含 10 份资料、50 道可回答题和 20 道无依据题，附参考原文、段落及实际结果栏。 | 可回答集引用可定位率 100%，人工判断引用支持率至少 90%。无依据题至少 18 道正确提示证据不足。 |
| AC-13 / NFR-M-03 错因质量 | `error-cases.json` 含独立于练习题库的 50 条模拟错答及理由。A、B 标注表分别保存。 | 两名小组成员独立选择主标签并记录证据，分歧再仲裁。模型主标签与仲裁结果一致率至少 80%，保留依据不足和分歧记录。 |
| NFR-P-02 模型时延 | `model-latency-plan.json` 固定顺序列出 50 次问答及 50 次错因请求，附模型、状态、端到端耗时和用量记录栏。 | 固定模型和环境，100 次请求 P95 不超过 20 秒，单次超时边界为 30 秒。记录失败，区别模型请求、配额拦截和缓存命中。 |
| 学习者试用 | `learner-pilot.json` 含注册、资料检索、错因修订、复习、报告及数据操作任务和观察字段。 | 招募 5–10 位准备或考虑参加 GRE 的学习者，记录任务完成、是否需协助和具体问题。试用账号及到期任务使用隔离数据。 |

本阶段仅编写内容、用例和记录模板。人工审核、公开发布、真实模型调用和学习者试用均留给下一阶段。两份材料目录按仓库约定留在本地。

## 9.15 测试成绩书执行记录（2026-12-15，d836758）

本轮在 Windows 11、Python 3.13.5 和隔离的 PostgreSQL 16.16 上执行。成绩书与证据包位于本地 `outputs/test-scorebook`，共登记 54 条验收用例，42 条通过、4 条部分通过、1 条未通过、4 条阻塞、3 条首期后置。

| 范围 | 结果及证据 |
| --- | --- |
| 常规回归及 PostgreSQL 专项 | 常规回归 253 项通过、1 项失败、13 项跳过。随后 14 组专项命令通过，共 15 项，其中 1 项为同文件的 SQLite 替代题用例。见证据包 `regression.xml`、`postgres/`。 |
| QA-01 报告测试日期 | 词汇混合计划回归固定报表日期 12 月 14 日，作答实写 12 月 15 日，原断言稳定重现。对齐日期后首次正确率 0/1、复习完成率 1/2，独立的 PostgreSQL 主流程也得到相同结果。保留原失败，并在 `supplement.xml` 记录对齐结果。 |
| 功能补测 | 仅改出处时旧引用与正文版本保留。验证了空库启动、旧库迁移、PDF/DOCX 解析、学习者审核拒绝、下架后历史、计划上限跨日生效、模型故障时人工复习、加盐密码与会话哈希。10 项补测通过。 |
| 浏览器 | Edge 159.0.4402.55 走通登录、作答、错因和复习。以 390、1366、1920 像素分别检查并留下 12 张截图。Chrome 实机待补。 |
| QA-02 普通查询性能 | 初测 602.896 秒、20 并发，413 个请求中 400 个传输错误，P95 30.414 秒。为压测进程显式设置本机地址绕过代理后，30 秒诊断 3807 次请求、0 错误，P95 0.483 秒。完整复测 600.136 秒、20 并发，77470 次请求、0 错误，P95 0.476 秒，达到本机验收门槛。初测、诊断和完整复测均保留。 |
| QA-03 模型监测 | 问答已有耗时、状态及用量记录。错因候选的成功和失败缺少用于汇总的同类监测记录，NFR-M-02 未达到。真实调用补测见 §9.16。 |
| 其余验证 | 指定部署环境的清理时限及恢复 RPO/RTO、公开内容许可和审核、交付签核与 5–10 名学习者试用待确认。 |

## 9.16 DeepSeek 真实调用补测（2026-12-15，d836758）

使用隔离 PostgreSQL 和合成材料，经项目问答及错因建议入口调用 `deepseek-flash`。补测进程按验收计划将超时设为 30 秒。保留冻结用例及其摘要，详情位于本地测试证据包 `live-model-rows.json` 和 `live-model-summary.json`。

| 用例 | 实测 |
| --- | --- |
| TC-16 / QA-04 可回答集 | 50 题中 5 题返回回答且有可定位引用，45 题在查询阶段未检索到片段，未调用模型。冻结集里的部分中文问题缺少可匹配英文原文的检索词。可回答集未通过，回答与引文的人工核验待做。 |
| TC-17 无依据集 | 19/20 题正确拒答，达到至少 18/20 的门槛。4 题实际调用模型，16 题在本地返回。QA-N13 把棉质遮阳布误判为种植棉花，保留实际回答和引用。 |
| TC-45 固定序列及超时 | 100 条固定 API 请求中 55 条触发真实调用，这 55 条端到端 P95 为 4.737 秒。给未触发的 45 条补上虚构资料标题后单独复测，合计 100 次真实调用的端到端 P95 为 4.593 秒，上游 0 次失败。补测结果只用于时延。受控的上游超时在 30.005 秒触发，问答接口返回 HTTP 200 和业务失败状态。因原固定序列只触发 55 次，成绩书登记部分通过。 |
| TC-48 错因候选 | 50/50 产生模型候选。两位标注者需分别完成独立标注，仲裁后才能计算与模型的一致率。 |
| TC-53 模型监测 | 真调用核对了问答持久化耗时及用量。错因建议的临时测试记录可读取模型耗时和用量，应用层仍未持久化同类记录。 |

## 9.17 验收问题修复（2026-12-15）

| 问题 | 复现及变更 |
| --- | --- |
| QA-04 / TC-16 中英文检索 | 私有英文资料含 “Advance bookings close at 17:20 on the preceding day.”，输入「最迟什么时候预约？」在原版返回依据不足。原版正则提词后只做子串匹配，50 道可回答题中 45 道未触发模型。修复后，如果中文问题首轮未命中且已选资料含英文文本，问答服务只提交问题做一次英文检索词扩展。扩展词继续在原授权版本内检索，最终回答使用原问题及命中的原文片段。转换有独立时限，转换和回答共享总等待上限。 |
| TC-17 引文支持结论 | QA-N13 的引文提到棉质遮阳布，原版却回答种植了棉花。问答提示词升级到 `gre-qa-v2`，要求引文直接支持所问对象及属性。保留逐字校验和引用定位。 |
| QA-03 / TC-53 调用监测 | 迁移 011 扩展现有模型额度记录，分别记录查询扩展、问答与错因建议的应用请求编号、请求及返回模型、状态、时长、脱敏错误码及可用用量。PostgreSQL 使用独立事务，因此上游失败和业务回滚后仍可追溯。现有删除流程会清理相应账号的调用记录。一次问答如果经过扩展和回答，会分别占用两次问答额度。缓存命中复用结果。迁移前的记录字段留空。 |
| QA-01 报告回归 | 词汇混合计划的测试作答时间与其注入的报表日期已对齐。首次正确率和复习完成率断言现在与运行日期无关。 |

**部署。** 空库的 Compose 和 CI 初始化流程已纳入 [迁移 011](backend/migrations/011_model_call_metadata.sql)。已有库从 `backend` 运行 `python scripts/upgrade_database.py --check` 检查，再停止 API/Worker，以 `python scripts/upgrade_database.py --apply --backup-dir <备份目录>` 先备份再升级。若需恢复，按升级工具说明恢复到新数据库并重放当前删除清单。

**运维查询。** 按 `gre.runtime_quota_reservation.usage_date`、`feature` 和 `call_metadata->>'stage'` 汇总调用次数、状态、时延和 `call_metadata->'token_usage'->>'total_tokens'`。有用量的记录可按对应模型和计价版本计算费用。

**真实回归。** 首轮修复在隔离 PostgreSQL 重跑 70 道问答和 50 条错答，可回答集 49/50 返回可定位引用，无依据集 20/20 正确拒答，50/50 产生错因候选。原固定时延序列 100/100 触达模型，共调用上游 144 次。端到端 P95 为 3.720 秒，含查询扩展。首轮唯一失败 QA-S31 的检索词校验随后增加了标点归一化，独立重跑通过。QA-S02 再次引用到预约截止段落，QA-N13 再次正确拒答。人工引用支持率和错因标签一致率仍需审核。

**自动化回归。** 常规套件 256 项通过、13 项隔离库专项跳过。最终问答、错因、词汇复习和配额相关回归 71 项通过。14 组 PostgreSQL 专项共 15 项通过，含迁移 011、失败调用持久化和备份恢复时删除重放。Windows 恢复测试首次因临时路径过长失败，缩短路径后通过。Compose 配置静态检查通过。原验收证据单独保留，修复后证据见本地 `outputs/test-scorebook` 的修复复测证据包。

## 9.18 人工评审回收

- TC-16。50 道问答均填写了评审理由，50/50 引用可定位，50/50 回答得到完整支持，达到门槛。评审表姓名及实际评审日期待补签。
- TC-48。两份独立评审各含 50 个标签和理由。两人一致 27 条，分歧 23 条已录入组长仲裁表。27 条共识中 16 条和模型相同。采用这 27 条共识时，即使 23 条分歧全部与模型相符，最高也是 39/50（78%）。正式一致率以逐条仲裁为准。
- TC-54。交付清单 6 项均填写通过。公开来源的两批许可和署名字段、词卡、词义关系及题目的审核分表仍为空，待补记录。

## 9.19 错因与交付技术复核

- TC-48。按题干、实际选项和理由复核全部 50 条，技术判断与原模型主标签一致 28/50。EA-15 所选选项与理由相矛盾，EA-49 的题干搭配待复核。逐项建议见本地 `outputs/manual-review/TC48_模型主标签复核.md`，供正式人工仲裁参考。
- TC-54。已为交付清单 6 项补录可核实材料及缺项，校验 306 条词卡义项的编号、字段和义项键，33 条词义关系的端点，以及 50 道题的选项、答案索引和解析字段。两批公开许可及署名、内容人工审核和独立原型凭证仍待组内提供。成绩书标记部分通过。

- TC-48 分歧复判。将原模型与技术建议主标签不同的 22 条交给 DeepSeek，提供原始错答及两套解释，隐藏来源，交替排列候选。结果选技术建议 12 条、原模型 10 条，其中 2 条为低把握。逐条理由收录在本地 `outputs/manual-review/TC48_DeepSeek分歧复判.md`。TC-48 正式验收仍采用人工仲裁记录。

## 9.20 第二轮补测前的验收范围与待办

按用户决定，TC-48 错因主标签一致率验收本轮后置。产品提供错因候选，由用户确认、修改或拒绝。保留原双人标注、技术复核和模型复判，后续恢复一致率验收时仍采用人工仲裁与 80% 门槛。

| 编号 | 本轮待补 | 判定依据 |
| --- | --- | --- |
| TC-37 | 目标环境数据清理计时 | 隔离测试中即时撤权和清理流程已验证。目标环境记录撤权时间与正文、附件、索引清理完成时间，核对 24 小时上限。 |
| TC-49 | Chrome 响应式验证 | Edge 截图已归档。Chrome 补测 390、1366、1920 像素下的登录、作答、错因和复习。 |
| TC-51 | 目标环境备份恢复演练 | 已验证隔离库恢复后删除重放。目标环境补记备份点、恢复起止时间并核对 RPO≤24 小时、RTO≤2 小时。 |
| TC-54 | 补交交付验收材料 | 已完成结构校验和交付证据核查。补齐公开许可、署名、人工内容审核及独立原型凭证。 |

TC-18、TC-34、TC-38 维持首期后置。学习者试用见 §9.14，属于独立人工验收活动。

## 9.21 运维补测记录

| 用例 | 2026-12-15 隔离环境实测 | 当前状态 |
| --- | --- | --- |
| TC-37 | Windows 11、PostgreSQL 16.16。已构建测试资料的词面向量索引。自提交删除起，0.197 秒收到清理完成响应，0.201 秒核对旧令牌返回 401，0.203 秒确认正文、附件和索引均已清理。磁盘异常后的撤权和重放回归也通过。 | 部分通过。目标部署环境的 24 小时清理时限待核对。 |
| TC-51 | 实际备份并恢复到新隔离库，重放独立签名删除清单。已删除账号及资料未复活，对照账号与附件正常恢复。模拟故障时的备份年龄上界 1.451 秒，从开始恢复到完成校验 1.832 秒。七天留存规则回归通过。 | 部分通过。目标环境的实际 RPO/RTO 待实测。 |
| TC-54 | 回收目录未见新增许可、署名、内容审核或原型凭证。 | 部分通过，待补材料。 |

隔离 PostgreSQL 实测 1 项通过，配套回归 4 项通过。XML 和计时原件见本地 `outputs/test-scorebook/ops-drill-evidence.zip`。TC-49 按本轮安排暂缓。

## 9.22 原首期后置项补测

使用隔离测试库和合成账号执行三项检查。三条验证脚本均运行成功，功能结论按原验收标准记录。

| 用例 | 实测结果 | 结论 |
| --- | --- | --- |
| TC-18 易混词与个人错题关联 | 两账号均可读取 stationary / stationery 易混关系。本人模拟错答后词卡依然未返回关联错题，另一账号访问作答返回 404。 | 部分通过 |
| TC-34 到期提醒去重 | 同日重复生成保留一项分配，多次读取今日计划不增加分配，暂停和恢复保留原任务。当前缺独立提醒功能。 | 部分通过 |
| TC-38 反馈附件共享 | OpenAPI 无反馈工单入口。无附件、提交有明确共享范围请求两条探测均返回 404。原表结构无法满足接口验收。 | 未通过 |

JUnit 记录见本地 `outputs/test-scorebook/first-release-deferred-checks.xml`。TC-48 属于本轮后置，延续 §9.20 的范围决定。

## 9.23 建议项实现与双浏览器复测

| 用例 | 实现与结果 |
| --- | --- |
| TC-18 / AC-09 | 易混词详情按完整英文词面匹配本人的错答，匹配范围为题干、所选答案和作答理由。最多返回最近 5 条，指向本人作答详情。无匹配和他人错答不出现。隔离 PostgreSQL 和浏览器通过。 |
| TC-34 / AC-18 | `POST /review/reminders/claim` 复用排程候选及每日额度，按用户和上海自然日领取一次。领取不生成计划。暂停时不领取，恢复时已领取的提醒不会重复。隔离 PostgreSQL 并发领取和浏览器刷新通过。 |
| TC-38 / AC-21 | 学习设置支持提交纯文本反馈，或预览并同意共享一个选定片段。后端核对片段所有权和字符范围，仅存共享文本快照。本人查自己的反馈，管理后台仅管理员可读工单。越权、未明确同意和超范围请求被拒绝。PostgreSQL 与浏览器通过。 |
| TC-49 | 官方独立 Chrome for Testing 159.0.8154.59 与 Edge 159.0.4402.55 均在 390、1366、1920 px 实测登录、作答、错因修订、复习、词卡关联与反馈，6 组通过。 |

后端回归 259 项通过、13 项隔离专项默认跳过。独立 PostgreSQL 的词卡匹配、并发提醒、反馈授权、已有库升级共 4 项通过。运行证据和 36 张截图在本地 `outputs/test-scorebook/suggested-features-evidence.zip`。浏览器用独立测试配置和隔离服务启动。

[迁移 012](backend/migrations/012_review_reminder.sql) 增加按账号和上海业务日去重的提醒表。反馈复用原 schema 的 `feedback_ticket` 表。已有库按 §9.17 先检查并备份，再应用缺失迁移。升级失败按同一节恢复到新库并重放当前删除清单。以上验收基于隔离数据库。

## 9.24 本轮测试交接

54 项验收用例中，**50 项通过、3 项部分通过、1 项后置**。§9.15–9.22 记录历次测试过程。TC-18、TC-34、TC-38、TC-49 以 §9.23 通过的复测结果为准。

| 验证 | 本轮结果 | 证据 |
| --- | --- | --- |
| 后端自动化 | 259 项通过，13 项隔离库专项在常规运行中默认跳过 | 本地 `suggested-features-evidence.zip` 中的 `regression.xml` |
| 隔离 PostgreSQL | 易混词错题、提醒并发去重、反馈片段授权、已有库迁移 4 项通过 | [建议项测试](backend/tests/test_suggested_features.py)、[升级测试](backend/tests/test_upgrade_postgres.py)及本地 JUnit |
| 浏览器 | Chrome for Testing 与 Edge 各验证 390、1366、1920 px，6 组流程通过 | 本地 `suggested-features-evidence.zip` 中的运行日志和 36 张截图 |
| 真模型与人工核验 | 固定时延序列 100 条均触达模型，端到端 P95 3.720 秒。TC-16 人工核验 50/50 可定位、50/50 获得完整支持 | §9.17–9.18 |

TC-37 与 TC-51 已完成隔离库的清理和恢复演练，目标环境的清理时限与 RPO/RTO 待实测。TC-54 已核查交付材料与内容结构，公开许可、署名、人工内容审核及独立原型凭证待补。TC-48 保留评审记录，本轮主标签一致率验收后置。

在 `backend` 目录运行以下命令可复跑本地后端测试。迁移检查与备份流程使用 [升级工具](backend/scripts/upgrade_database.py)，步骤见 §9.17。

```powershell
..\.venv\Scripts\python.exe -m pytest -q
```

成绩书、JUnit、截图和人工评审原件归档在本地 `outputs/`。Git 中保留协作计划、代码、迁移、自动化测试与对应的运行配置。
