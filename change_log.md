# change_log

## CHG-001
- 变更标题：项目形态由“上下游两个独立项目”调整为“同一目录下的三部分整合项目”。
- 日期：2026-03-25。
- 状态：已确认，待验收。
- 变更前：第一部分“工商业用户明细导出代码”已独立完成并可运行；后续天眼查数据自动采集与入库最初被定义为与第一部分衔接的独立新增项目。
- 变更后：项目调整为同一目录下同时包含第一部分、第二部分、第三部分，且三部分既可分开使用，也可合并使用。
- 变更原因：用户明确要求将三部分放在同一个目录和同一个项目下，并要求支持分开操作与一键运行两种模式。
- 影响范围：项目目录结构、主程序入口、模块边界、运行方式说明、部署文档及交付清单均受影响；其中第一部分与第三部分被明确为优先实现范围。
- 是否已同步主规格：待确认。
- 是否已同步验收：待确认。

## CHG-002
- 变更标题：新增第二部分“天眼查浏览器自动化上传与下载”能力，并保留人工接管边界。
- 日期：2026-03-25。
- 状态：已确认，待验收。
- 变更前：企业名称文件需由人工在天眼查批量页面上传，并在报告导出页面手动下载结果文件。
- 变更后：第二部分被定义为免费优先方案的浏览器自动化流程，支持在天眼查批量查询页面上传文件，并从报告中心下载批量导出的 ZIP 文件或单次导出的 Excel 文件；同时明确接受手动扫码登录及验证码人工处理。
- 变更原因：用户希望尽量不使用付费 API，并接受在自动化过程中保留人工扫码登录、验证码处理等必要的人机协同环节。
- 影响范围：运行前提增加了天眼查账号登录、人机验证处理与网页可访问性依赖；若自动化效果不理想，第二部分允许回退为人工操作，不影响第一部分与第三部分分开执行。
- 是否已同步主规格：待确认。
- 是否已同步验收：待确认。

## CHG-003
- 变更标题：明确第三部分“天眼查报告处理、入库与清洗”的输入来源、数据库目标与数据保留范围。
- 日期：2026-03-25。
- 状态：已确认，待验收。
- 变更前：第三部分仅被概括为“处理下载的 ZIP 并入库”，尚未明确统一的数据来源目录、是否兼容单个 Excel、以及入库表的精确要求。
- 变更后：第三部分被明确为自动扫描 downloads 目录，统一处理其中的 ZIP 文件与 Excel 文件，并将导出报表中的全部列保存到 PostgreSQL 的 industy_diagnosis.company_info 表中。
- 变更原因：用户选择由程序自动扫描指定下载目录，而不是在运行时逐次输入文件路径；同时要求将报表中的全部列完整保存到名为 company_info 的表中，并沿用既有 PostgreSQL 开发环境配置。
- 影响范围：第三部分的文件接收方式、批处理逻辑、数据库建表逻辑、字段映射策略与运行配置均发生变化；对于无法直接核验的“全部列完整入库”要求，需提供建表结果、字段清单、导入日志或样例查询结果作为证明材料。
- 是否已同步主规格：待确认。
- 是否已同步验收：待确认。

## CHG-004
- 变更标题：一键运行模式采用“断点确认”流转，并新增已处理文件备份与保留期配置要求。
- 日期：2026-03-25。
- 状态：已确认，待验收。
- 变更前：三部分虽提出可串联运行，但尚未明确一键模式下各部分之间的流转控制，也未明确成功入库后的源文件处置规则。
- 变更后：一键模式采用用户确认的“选项 B”断点机制，即第一部分结束后可确认是否继续第二部分，第二部分结束后可确认是否继续第三部分；第三部分成功处理后的 ZIP 或 Excel 文件需移动到 downloads/processed_backup/，默认保留 3 个月，且保留期需通过配置文件调整。
- 变更原因：用户要求三部分既能合并执行，也保留人工切换与人工补操作空间，并明确要求对已处理文件进行备份而非直接删除或原地保留。
- 影响范围：主流程控制、交互提示、目录规范、备份清理机制、配置项设计与运维留痕要求均受影响；对于“已成功移动备份”和“按配置保留期清理”的结果，需提供目录快照、处理日志或清理记录作为证明材料。
- 是否已同步主规格：待确认。
- 是否已同步验收：待确认。

## CHG-005
- 变更标题：第三部分入库策略由“可追加导入”细化为“统一社会信用代码优先 Upsert，企业名称兜底更新”。
- 日期：2026-03-25。
- 状态：已确认，待验收。
- 变更前：第三部分仅明确支持增量导入或数据追加，但未明确重复企业记录的更新主键、缺失统一社会信用代码时的处理键、以及企业注销场景的更新方式。
- 变更后：用户确认第三部分采用“选项 A”策略，即以统一社会信用代码作为优先唯一键执行更新；当统一社会信用代码为空、为缺失值或不可用时，按“系统匹配企业名称”作为兜底键更新记录，用于覆盖企业已注销、吊销或不存在等状态变化场景。
- 变更原因：用户明确要求重复企业按统一社会信用代码更新而非跳过或全量重复插入，并在统一社会信用代码缺失场景下认可使用企业名称兜底以避免注销企业形成重复记录。
- 影响范围：数据库唯一性策略、冲突处理逻辑、历史记录更新方式、状态变更追踪与第三部分的重复导入控制均受影响；对于无法直接观察的 Upsert 结果，需提供唯一键约束定义、导入前后对比查询结果、冲突更新日志或抽样记录作为证明材料。
- 是否已同步主规格：待确认。
- 是否已同步验收：待确认。

## CHG-006
- 变更标题：智能体诊断流水线架构重构（断点续传与防死循环）
- 日期：待确认
- 状态：已完成
- 变更前：采用全量内存批处理模式调用大模型，遇异常中断导致内存进度丢失；且早期测试产生的 `nan`、`None` 或 `0.0` 置信度脏数据被系统重复抓取，陷入无限重试死循环。
- 变更后：将流程解耦为“极速落库 -> 按批次查询 -> 逐条诊断实时Update落库”；通过增强型 SQL WHERE 条件隔离清洗脏数据；引入内存 ID 分发池及处理状态标记（-1.0 为大模型报错重试标识，-2.0 为空数据彻底废弃标识）。
- 变更原因：解决大参数模型跑批耗时过长导致容易丢失进度的问题；彻底修复流水线无限重试同一批脏数据的 Bug。
- 影响范围：`src/db_manager.py`（读写分离与状态机）、`src/tianyancha_processor.py`（流水线机制重构）、`main.py`（增加增量/全量解析菜单）。
- 验收标准：
  1. 前提条件：数据库中存在前期测试遗留的 `suggested_industry_name` 为 `nan`/`None` 或置信度为 `0.0` 的历史脏数据。
  2. 启动 `main.py` 并选择“增量模式”时，终端必须准确打印出待诊断企业的真实剩余数量（应包含提取出的历史脏数据重刷量）。
  3. 在流水线处理过程中人为切断程序（如 Ctrl+C），再次重启并选择“增量模式”，程序必须跳过已诊断的数据，从上一条断点位置继续向下执行。
  4. 遇到“名称、行业、经营范围”三项字段全为空的企业记录时，数据库中该记录的 `match_confidence` 必须被更新为 `-2.0`，且后续重启不可被再次抓取。
- 是否已同步主规格：待确认
- 是否已同步验收：待确认

## CHG-007
- 变更标题：主备双引擎路由机制与 API 限流退避机制引入
- 日期：待确认
- 状态：已完成
- 变更前：系统依赖单一本地 Ollama 模型（冷启动导致 SDK 超时误判中断）或单一云端 Gemini API（无脑高并发触发 `429 Quota Exceeded` 直接将记录标为失败）。
- 变更后：引入 `HybridAgent` 架构实现云端/本地主备降级；在 `.env` 中增加 `LLM_PROVIDER` 配置项；针对 Gemini 接口引入指数级休眠退避策略（遇到 `429` 限流自动休眠并重试指定次数）；禁用本地 Ollama 引擎的 SDK 默认重试以避免假死打断。
- 变更原因：免费云端 API 存在严苛的并发限制与日配额上限（1500次/天），必须通过主备降级（Fallback）结合本地算力兜底，确保数万条数据跑批业务的可持续性。
- 影响范围：`src/agent_llm.py`（AgentFactory与各引擎类）、`.env`、`src/tianyancha_processor.py`（请求间隔微调）。
- 验收标准：
  1. 前提条件：系统配置 `.env` 文件中 `LLM_PROVIDER=hybrid` 且 `max_retries` 配置大于 1，人为耗尽云端 API 限额或触发频控。
  2. 触发 API 限流时，终端必须显式打印 `⚠️ [API 限流] 触发频率限制，休眠 X 秒后重试...`。
  3. 当重试次数耗尽（或设置 max_retries=1 触发零容忍），终端必须打印 `🔄 触发主备切换逻辑！云端额度耗尽，自动降级调用本地模型继续处理...`。
  4. 降级切换后，终端流水线日志必须切换至 `💻 [本地 Qwen 引擎] 正在诊断:`，且程序无缝执行，无崩溃中止现象。
- 是否已同步主规格：待确认
- 是否已同步验收：待确认

## CHG-008
- 变更标题：系统网络请求代理冲突修复与流量分流
- 日期：待确认
- 状态：已完成
- 变更前：开启系统级网络代理时，底层 `httpx` 拦截本地服务通讯，导致触发 `ImportError: Using SOCKS proxy... socksio package is not installed` 报错，或将 `localhost` 流量错误转交代理软件。
- 变更后：依赖清单补充 `httpx[socks]` 模块包；在代码顶层注入环境变量 `os.environ["NO_PROXY"] = "localhost,127.0.0.1"` 实施全局分流控制。
- 变更原因：满足业务侧“访问云端 Gemini 必须走系统代理，但访问本地 Ollama 必须直连”的特异化网络约束。
- 影响范围：`requirements.txt`（依赖项补全）、`src/agent_llm.py`（顶层环境变量注入）。
- 验收标准：
  1. 前提条件：执行 `pip install -r requirements.txt` 完成环境构建，且操作系统处于开启 SOCKS 代理状态。
  2. 运行流水线进程，必须无任何 `socksio` 缺失的异常报错或中断抛出。
  3. 双引擎机制下，Gemini 与本地 Ollama 均能成功连接并生成、返回诊断结果落库，证明分流路由生效。
- 是否已同步主规格：待确认
- 是否已同步验收：待确认

## CHG-009
- 变更标题：行业标签三层匹配逻辑图纸级对齐（含前置数据补全）
- 日期：待确认
- 状态：已完成
- 变更前：第一层比对未遍历匹配四级国标；第二层未落实设计图的字符串相似度算法；第三层 LLM 诊断因缺失原始“国网行业代码”与详细“国标四级全称”导致“无靶点评估”，且未输出要求的布尔判决依据；全流程缺乏落库前的控制台结果输出。
- 变更后：
  1. `db_manager.py` 加入 `LEFT JOIN commercial_users` 以联合查询提取原“国网行业名称”及“国网行业代码”。
  2. 第一层逻辑调整为遍历比对门/大/中/小四个层级名称是否完全相等。
  3. 第二层集成 `rapidfuzz` 算法，应用 `token_sort_ratio` 与 `partial_ratio` 最大值，且针对 85 分以上记录运用指定的 `0.7~0.99` 置信度线性映射公式。
  4. 第三层（Gemini与Qwen双引擎）提示词（Prompt）严格对齐三大评判维度（大方向、上下级、跨度），输出 JSON 强制包含 `is_correct` 字段。
  5. 流水线循环加入诊断结论直出的 `logger.info` 节点。
- 变更原因：代码原有的各级粗粒度过滤策略与实际产品设计规格图纸脱节，导致模型由于数据喂入不足而最终无法输出置信评分（得分为0）。
- 影响范围：`src/db_manager.py`（SQL查询修改）、`src/industry_matcher.py`（三层过滤逻辑重组）、`src/tianyancha_processor.py`（字典组装传递及日志输出）、`src/agent_llm.py`（双引擎提示词重构）。
- 验收标准：
  1. 前提条件：`commercial_users` 原始库中包含对应的有效“国网行业名称”和“代码”。
  2. 【第一层验收】：针对名称完全吻合的企业，控制台必须打印 `--> 命中第一层: 精确匹配命中【XX级】`，且置信度标记应为 `1.0`。
  3. 【第二层验收】：针对名称非完全等同但相似度 > 85 的企业，必须调用 `rapidfuzz`，控制台打印其相似度得分及 `高度相似` 标识，并阻断其进入第三层。
  4. 【第三层验收】：观察终端，程序必须直出终端反馈格式日志，示例需符合：`└── 🎯 诊断结论: [建议名称] (得分:X.XX) | 原因: YYYYY`。
  5. 若大模型输出判断失败（置信度 <= 0.01），诊断说明文案前缀必须带有 `[无法判断]` 标记，且建议名称列为 `需人工复核`。
- 是否已同步主规格：待确认
- 是否已同步验收：待确认

## CHG-010
- 变更标题：第二层匹配由关键字规则调整为 RapidFuzz 多层级对多层级相似度匹配。
- 日期：2026-04-10。
- 状态：已完成，待验收。
- 变更前：第二层实际实现为基于经营范围特征词的关键字规则匹配，且未真正使用 `rapidfuzz`；诊断链路中原“国网行业名称/代码”未完整传入第二层。
- 变更后：第二层调整为对“国网行业多层级候选”与“天眼查国标门类/大类/中类/小类”执行交叉相似度计算，采用 `token_sort_ratio` 与 `partial_ratio` 的较高值进行判定；同时从 `commercial_users` 聚合带出国网行业名称与代码候选，并在诊断流水线中传入匹配器。
- 变更原因：用户明确要求第二层必须真正使用 `rapidfuzz`，且比较时需同时考虑国网行业标准与天眼查国标的多层级分类，不能只比较单一层级名称。
- 影响范围：`03_code/app/src/industry_matcher.py`、`03_code/app/src/db_manager.py`、`03_code/app/src/tianyancha_processor.py`、`03_code/tests/test_industry_matcher.py`。
- 验收标准：
  1. 前提条件：`company_info` 中存在有效的天眼查国标门/大/中/小类字段，且 `commercial_users` 中存在对应企业的国网行业名称或行业代码。
  2. 对存在多层级行业信息的企业，第二层比较对象必须同时包含国网侧多层级候选与天眼查侧多层级候选，而非只使用单一层级名称；证明材料为第二层日志或调试输出。
  3. 当第二层最高相似度达到阈值时，程序必须直接返回第二层匹配结果，不进入第三层大模型诊断；证明材料为运行日志或抽样诊断记录。
  4. 最小自动化验证需覆盖“高分命中第二层”和“低分回退第三层”两条路径；证明材料为 `python -m unittest 03_code/tests/test_industry_matcher.py` 的执行结果。
- 是否已同步主规格：待确认。
- 是否已同步验收：待确认。

## CHG-011
- 变更标题：第二层 RapidFuzz 阈值改为可配置，并补充输入摘要、候选排序与命中结果日志。
- 日期：2026-04-10。
- 状态：已完成，待验收。
- 变更前：第二层阈值固定为硬编码值，且日志不足以观察输入候选、阈值命中边界及候选排序结果；部分模块未统一接入项目 logger。
- 变更后：第二层阈值改为从 `config/database.py` 中 `FUZZY_THRESHOLD` 读取，并支持构造参数覆写；日志新增企业输入摘要、第二层跳过原因、未命中时 top 候选、命中时赢家候选及分数明细；`industry_matcher` 与 `agent_llm` 统一接入项目 logger，并关闭重复日志传播。
- 变更原因：用户要求“给第二层加可配置阈值和更清晰的日志输出”。
- 影响范围：`03_code/app/src/industry_matcher.py`、`03_code/app/src/agent_llm.py`、`03_code/app/utils/logger.py`、`03_code/tests/test_industry_matcher.py`。
- 验收标准：
  1. 前提条件：`03_code/app/config/database.py` 中存在 `FUZZY_THRESHOLD` 配置项，或调用方显式传入阈值参数。
  2. 当阈值从 `70` 调整为 `80` 时，同一组测试样本的第二层命中结果必须发生变化：`70` 可命中，`80` 回退第三层；证明材料为测试输出。
  3. 第二层运行日志中必须可观察到阈值值、候选数量、赢家候选及 `token` / `partial` 分数；证明材料为日志文件或终端输出。
  4. 语法校验必须通过；证明材料为 `python -m compileall 03_code/app/src 03_code/app/utils` 的执行结果。
- 是否已同步主规格：待确认。
- 是否已同步验收：待确认。

## CHG-012
- 变更标题：新增国网内部行业分类整理产物，统一输出节点主表、直属关系表与 Excel 整理版。
- 日期：2026-04-10。
- 状态：已完成，待验收。
- 变更前：`国网营销档案行业关系表.xlsx` 与 `行业上下级关系对应表.xlsx` 分别保存国网内部行业节点与上下级关系，尚未整理为可直接复用的统一国网行业分类表。
- 变更后：新增整理产物 `00_raw/国网内部行业分类表.csv`、`00_raw/国网内部行业直属关系表.csv` 与 `00_raw/国网内部行业分类整理版.xlsx`；主表包含行业编码、名称、直属父级、全量上级、直属子级、是否根节点、是否叶子节点、环路标记与缺边标记。
- 变更原因：用户要求先将“行业上下级关系对应表.xlsx”与“国网营销档案行业关系表.xlsx”整理成国网内部自己的行业分类表。
- 影响范围：`00_raw/国网内部行业分类表.csv`、`00_raw/国网内部行业直属关系表.csv`、`00_raw/国网内部行业分类整理版.xlsx`。
- 验收标准：
  1. 交付物必须存在上述 3 个文件，且能够在仓库中直接打开查看。
  2. `国网内部行业分类表.csv` 中必须包含直属父级、全量上级、直属子级、`source_cycle_flag`、`source_edge_missing_flag` 等字段。
  3. 整理结果必须保留多父级关系，不得强行压缩为单父节点树；证明材料为存在 `direct_parent_count > 1` 的记录样本。
  4. 若存在无法直接确认正确性的层级异常，必须通过标记字段显式暴露；目前已识别到环路节点与缺少边关系节点，证明材料为主表中的对应标记字段。
- 是否已同步主规格：待确认。
- 是否已同步验收：待确认。

## CHG-013
- 变更标题：新增中文仓库协作规范文件 AGENTS.md，并补充 WSL2 / Python / PostgreSQL / 首次响应约束。
- 日期：2026-04-10。
- 状态：已完成，待验收。
- 变更前：仓库根目录不存在统一的贡献与协作说明文件，且缺少针对当前 WSL2 环境、Python 工作方式、数据库高影响变更与首次响应行为的明确约束。
- 变更后：根目录新增 `AGENTS.md`，标题为 `Repository Guidelines`，内容改为中文，并明确项目背景、工作方式、仓库规则、Python 规则、数据库规则、测试与验证、输出风格、安全约束及首次响应行为。
- 变更原因：用户要求生成贡献指南文件，并进一步要求将其改为中文且补充指定的环境与协作规则。
- 影响范围：`AGENTS.md`。
- 验收标准：
  1. 根目录必须存在 `AGENTS.md` 文件。
  2. 文件标题必须为 `Repository Guidelines`。
  3. 文件内容必须包含以下章节信息：项目背景、工作方式、仓库规则、Python 与数据库规则、测试与验证、输出风格、安全约束、首次响应行为。
  4. 相关说明中应优先使用 Linux 路径和 Linux 命令；证明材料为 `AGENTS.md` 文件内容。
- 是否已同步主规格：待确认。
- 是否已同步验收：待确认。

## CHG-014
- 变更标题：将带 `rapidfuzz` 第二层匹配实现的 `feature` 版本同步到 `develop` 分支。
- 日期：2026-04-12。
- 状态：已完成，待验收。
- 变更前：`develop` 分支从 Git 历史上已包含过 `feature` 的合并提交，但当前文件内容仍表现为旧版第二层关键字规则，未实际包含 `rapidfuzz` 多层级相似度匹配实现。
- 变更后：在 `03_code/app` 仓库的 `develop` 分支上新增提交 `a51d274 Sync RapidFuzz matcher from feature`，将 `feature` 分支中的 `rapidfuzz` 相关实现同步到 `develop`。
- 变更原因：用户明确要求“把这份改好的有 rapidfuzz 版本的合进 develop 分支里”。
- 影响范围：`03_code/app/src/agent_llm.py`、`03_code/app/src/db_manager.py`、`03_code/app/src/industry_matcher.py`、`03_code/app/src/tianyancha_processor.py`。
- 验收标准：
  1. 前提条件：检查对象为 `03_code/app` 仓库的本地 `develop` 分支。
  2. `git log --oneline -n 1` 必须可观察到提交 `a51d274 Sync RapidFuzz matcher from feature`，或可观察到等效后续提交包含同一批文件变更。
  3. `src/industry_matcher.py` 中必须可观察到 `from rapidfuzz import fuzz`、`token_sort_ratio` 与 `partial_ratio`。
  4. `src/db_manager.py` 中必须可观察到查询字段 `国网行业名称候选` 与 `国网行业代码候选`。
  5. `src/tianyancha_processor.py` 中必须可观察到 `current_sg_name` 与 `current_sg_code` 被传入匹配器。
  6. 远端 `origin/develop` 是否已同步该提交：待确认；需要提供 `git push origin develop` 的成功输出或 `git log origin/develop --oneline -n 1` 的证明材料。
- 是否已同步主规格：待确认。
- 是否已同步验收：待确认。

## CHG-015
- 变更标题：补充行业标签 Excel 诊断报告导出功能，并新增独立报告生成入口。
- 日期：2026-04-15。
- 状态：已完成，待验收。
- 变更前：项目已具备行业诊断结果落库字段和诊断流水线，但缺少 `00_raw/国网行业标签诊断功能 - 全流程设计方案 - outline.docx` 中“五、Excel 诊断报告设计”对应的报告导出代码；`main.py` 菜单中也没有“仅生成 Excel 诊断报告”的独立入口。
- 变更后：
  1. 新增 `03_code/app/src/diagnosis_exporter.py`，用于生成行业标签 Excel 诊断报告。
  2. 将报告输出目录配置从 `reports` 调整为 `data/reports`。
  3. 在 `main.py` 中新增菜单项 `6. 仅生成 Excel 诊断报告`，并保持模式 `5` 不自动导出 Excel 诊断报告。
  4. 在 `src/__init__.py` 中导出 `DiagnosisExporter`。
  5. 新增 `03_code/tests/test_diagnosis_exporter.py`，覆盖报告 Sheet、汇总计数和疑似错误排序的最小验证。
- 变更原因：用户明确指出当前主要缺失“五、Excel 诊断报告”，并确认报告路径应为 `data/reports`，同时要求新增单独的“仅生成 Excel 诊断报告”菜单项，不放入模式 `5` 的诊断流水线。
- 影响范围：
  1. `03_code/app/src/diagnosis_exporter.py`
  2. `03_code/app/config/database.py`
  3. `03_code/app/main.py`
  4. `03_code/app/src/__init__.py`
  5. `03_code/tests/test_diagnosis_exporter.py`
- 验收标准：
  1. 前提条件：检查对象为本次变更后的本地工作区文件。
  2. `03_code/app/config/database.py` 中必须可观察到 `REPORT_DIR = "data/reports"`。
  3. `03_code/app/main.py` 的运行菜单中必须可观察到 `6. 仅生成 Excel 诊断报告`。
  4. `03_code/app/main.py` 中模式 `5` 的处理流程不得直接调用 `DiagnosisExporter().export_from_db(...)`；模式 `6` 必须调用 `DiagnosisExporter().export_from_db(...)`。
  5. `03_code/app/src/diagnosis_exporter.py` 必须可观察到生成文件名格式 `行业标签诊断报告_YYYYMMDD_HHMMSS.xlsx` 对应的代码。
  6. `03_code/app/src/diagnosis_exporter.py` 必须可观察到三个 Sheet 名称：`诊断汇总`、`疑似错误明细`、`全量诊断结果`。
  7. `03_code/app/src/diagnosis_exporter.py` 必须可观察到 `疑似错误` 排序优先于 `需人工复核`、`无法匹配`、`正确` 的状态顺序配置。
  8. `03_code/app/src/diagnosis_exporter.py` 必须可观察到疑似错误行使用填充色标注的逻辑。
  9. `03_code/tests/test_diagnosis_exporter.py` 必须可观察到测试断言生成的工作簿 Sheet 名称为 `["诊断汇总", "疑似错误明细", "全量诊断结果"]`。
  10. `03_code/tests/test_diagnosis_exporter.py` 必须可观察到测试断言汇总数量为总数 `4`、正确 `1`、疑似错误 `1`、无法匹配 `1`、需人工复核 `1`。
  11. 定向测试 `python -m unittest 03_code/tests/test_diagnosis_exporter.py` 已在本次对话中执行通过；如需复验，需要提供该命令输出 `OK` 的证明材料。
  12. 回归测试 `python -m unittest 03_code/tests/test_industry_matcher.py` 已在本次对话中执行通过；如需复验，需要提供该命令输出 `OK` 的证明材料。
  13. 语法检查 `python -m py_compile 03_code/app/src/diagnosis_exporter.py 03_code/app/main.py` 已在本次对话中执行通过；如需复验，需要提供命令无错误退出的证明材料。
  14. 在真实 PostgreSQL 数据库数据上通过菜单 `6` 生成 `data/reports/行业标签诊断报告_*.xlsx`：待确认；需要提供运行 `python main.py` 并选择 `6` 后的终端输出，以及 `data/reports` 下生成文件的证明材料。
  15. 生成报告内容与真实业务数据的一致性：待确认；需要提供样例数据库记录与导出的 Excel 对应行进行核对的证明材料。
- 是否已同步主规格：待确认。
- 是否已同步验收：待确认。

## CHG-016
- 变更标题：修正 LLM 纠偏结果必须推荐国网最末级行业。
- 日期：2026-05-13。
- 状态：已完成，待验收。
- 变更前：场景2等 LLM 纠偏流程会向模型传入国标小类建议，并在模型未返回建议时回填国标小类名称和代码。
- 变更后：
  1. LLM 上下文改为提供国网最末级行业候选。
  2. LLM 提示词明确要求建议行业名称和代码必须为国网最末级行业。
  3. LLM 返回建议后校验是否存在于国网最末级行业字典，非末级建议会被清空并进入复核说明。
- 变更原因：用户确认流程图中场景2要求依据企业经营范围与国标小类进行纠偏，但最终输出应为新的国网末级行业建议代码。
- 影响范围：
  1. `03_code/app/src/industry_matcher.py`
  2. `03_code/app/src/agent_llm.py`
- 验收标准：
  1. 前提条件：检查对象为提交 `f2764ad` 后的 `03_code/app` 工作区。
  2. `03_code/app/src/industry_matcher.py` 中不得再向 LLM 上下文传入 `gb_small_suggestion`。
  3. `03_code/app/src/industry_matcher.py` 中必须可观察到 `state_grid_leaf_candidates` 被传入 LLM 上下文。
  4. `03_code/app/src/industry_matcher.py` 中必须可观察到 LLM 建议结果会通过国网末级行业字典校验。
  5. `03_code/app/src/agent_llm.py` 中必须可观察到提示词要求 `suggested_industry_name` 和 `suggested_industry_code` 为国网最末级行业。
  6. 定向测试 `python -m unittest tests/test_industry_matcher.py` 已在 `industry_diagnosis` conda 环境中执行通过；如需复验，需要提供该命令输出 `OK` 的证明材料。
  7. 语法检查 `python -m compileall src` 已在 `industry_diagnosis` conda 环境中执行通过；如需复验，需要提供命令无错误退出的证明材料。
  8. 真实数据库重跑后疑似错误记录的建议代码均为国网末级行业代码：待确认；需要提供重跑输出和抽样记录证明材料。
- 是否已同步主规格：待确认。
- 是否已同步验收：待确认。

## CHG-017
- 变更标题：补充行业诊断全流程 skills 拆分设计。
- 日期：2026-05-13。
- 状态：已完成，待验收。
- 变更前：项目菜单已有 `2/3/4/5/6/7/8/9` 等流程入口，但缺少面向 Codex skills 的流程边界、路径选择和验收口径说明。
- 变更后：
  1. 明确标准流程按 API 路径、手工路径、全量重跑路径和断点续跑路径选择执行。
  2. 明确 `3/5` 为手工企业信息获取路径，`4` 为 API 企业信息获取路径，二者不作为固定连续步骤。
  3. 明确建议拆分为导入准备、导入导出、API 获取、手工获取、行业诊断、报告导出和总控流程七类 skills。
  4. 明确后续代码结构优化分阶段进行，第一阶段不改变现有运行入口。
- 变更原因：用户要求将项目全流程拆成多个 skill，并确认需要在现有流程边界基础上优化执行路径。
- 影响范围：Codex skills 拆分设计、菜单流程理解和后续执行路径选择。
- 验收标准：
  1. 前提条件：检查对象为提交 `2ea2c41` 后的设计文档。
  2. 设计文档必须可观察到 API 路径为 `9 -> 2 -> 4 -> 7 -> 8`。
  3. 设计文档必须可观察到手工路径为 `9 -> 2 -> 3 -> 5 -> 8`。
  4. 设计文档必须明确 `9` 仅在原始导入文件不是标准 CSV 时需要执行。
  5. 设计文档必须明确模式 `6` 会清空旧诊断结果字段，并要求用户确认。
  6. 设计文档必须明确模式 `7` 不清空旧诊断结果。
  7. 设计文档必须列出七类建议 skills 及其前置条件、主要命令、交付物和验证方式。
  8. 设计文档必须明确现有命令 `python main.py 2/3/4/5/6/7/8/9` 和 `menu.sh` 仍可使用。
  9. 设计文档内容自检未发现 `TBD`、`TODO`、`待确认` 或 `待定` 占位符；如需复验，需要提供对应检索命令无结果的证明材料。
- 是否已同步主规格：待确认。
- 是否已同步验收：待确认。

## CHG-018
- 变更标题：补充标准导入文件转换入口并增强 LLM 诊断容错。
- 日期：2026-05-15。
- 状态：已完成，待验收。
- 变更前：导入流程默认读取固定 Excel 文件，缺少将非标准表格转换为标准 CSV 的菜单入口；LLM 诊断对截断 JSON、模型重载、通道异常、上下文超限等本地模型异常缺少统一重试和临时兜底。
- 变更后：
  1. 新增非标准导入文件转换为标准 CSV 的能力，并在菜单中提供独立模式 `9`。
  2. 导入流程支持从命令行或交互输入指定 CSV/Excel 文件，并统一读取标准 CSV 或 Excel。
  3. 手工下载报告解析流程不再自动启动行业诊断，诊断改由模式 `6` 或 `7` 独立执行。
  4. LLM 提示词增加 `/no_think`、紧凑 JSON、候选约束和说明长度约束。
  5. LLM 调用增加输出 token 上限配置、截断 JSON 解析兼容、非合法 JSON 重试、临时模型异常重试和上下文超限临时 Mock 兜底。
  6. 补充行业诊断执行、导入准备、企业信息获取和报告导出的 Codex skills 操作说明。
- 变更原因：当前流程需要支持任意格式源文件先标准化后导入，并提高本地 LLM 诊断在模型不稳定或输出异常时的可恢复性。
- 影响范围：导入准备流程、主菜单流程、数据库导入读取逻辑、LLM 诊断调用逻辑、Codex skills 操作说明。
- 验收标准：
  1. 前提条件：检查对象为提交 `fea4949` 后的 `03_code/app` 工作区。
  2. `python main.py` 菜单中必须可观察到 `9. 自动转换导入文件格式`。
  3. `python main.py 9` 在输入文件存在且字段可识别时，应生成 `transformed_<源文件名>.csv`；如需复验，需要提供终端输出和生成文件证明材料。
  4. `python main.py 2 <文件名>` 必须支持读取 `data/` 下指定 CSV 或 Excel 文件。
  5. 模式 `5` 完成手工下载报告解析后不得自动运行行业诊断。
  6. LLM 调用必须可观察到 `LLM_MAX_TOKENS` 配置会传入 `max_tokens`。
  7. LLM 对模型重载、通道异常、元数据解析失败、非合法 JSON 和上下文超限必须有重试或临时 Mock 兜底路径。
  8. 定向测试 `python -m unittest tests/test_agent_llm_local.py tests/test_data_transformer.py` 已在本次对话中执行通过；如需复验，需要提供该命令输出 `OK` 的证明材料。
  9. 语法检查 `python -m compileall src` 已在本次对话中执行通过；如需复验，需要提供命令无错误退出的证明材料。
  10. 使用真实业务文件转换、导入并生成上传批次：待确认；需要提供运行 `python main.py 9` 和 `python main.py 2 <转换后文件>` 的终端输出及 `data/export` 生成文件证明材料。
  11. 真实 LLM 后端在异常场景下是否按预期续跑：待确认；需要提供对应日志或抽样诊断记录证明材料。
- 是否已同步主规格：待确认。
- 是否已同步验收：待确认。

## CHG-019
- 变更标题：增强数据库连接韧性与自动重连机制。
- 日期：2026-05-15。
- 状态：已完成，待验收。
- 变更前：`DatabaseManager` 缺少自动重连逻辑，在执行长时间行业诊断任务时，若 SSL 连接因超时或网络波动断开（`SSL connection has been closed unexpectedly`），会导致流水线直接崩溃。且 `rollback()` 在连接已关闭时会抛出二次异常 `InterfaceError`。
- 变更后：
  1. 在 `03_code/app/src/db_manager.py` 中新增 `with_reconnect` 装饰器，在执行 DB 方法前自动检查连接，并在发生 `OperationalError` 或 `InterfaceError` 时尝试重连并重试一次。
  2. 新增 `ensure_connection()` 方法，通过 `SELECT 1` 心跳检测及 `closed` 状态判断连接可用性，支持强制重连。
  3. 新增 `_safe_rollback()` 方法，防止回滚时因连接已断开而崩溃。
  4. 新增 `execute_query()` 通用查询方法，支持自动重连并统一返回字典列表/单字典。
  5. 对 `DatabaseManager` 中所有对外 DB 方法应用 `@with_reconnect` 装饰器，并将所有 `rollback()` 替换为 `_safe_rollback()`。
  6. 重构 `src/diagnosis_exporter.py` 和 `src/tianyancha_processor.py`，消除直接访问 `db.cursor` 的行为，改用 `db.execute_query()`。
- 变更原因：解决流水线因数据库连接意外关闭导致的崩溃问题，提高长时间运行任务的健壮性。
- 影响范围：数据库管理模块、行业诊断处理器、诊断报告导出模块、主流水线稳定性。
- 验收标准：
  1. 前提条件：检查对象为本次变更后的 `03_code/app` 工作区。
  2. `03_code/app/src/db_manager.py` 必须可观察到 `with_reconnect` 装饰器定义。
  3. `03_code/app/src/db_manager.py` 中 `update_single_diagnosis`、`get_pending_diagnosis_companies` 等核心方法必须已应用 `@with_reconnect`。
  4. `03_code/app/src/db_manager.py` 必须可观察到 `execute_query` 方法实现。
  5. `03_code/app/src/diagnosis_exporter.py` 和 `03_code/app/src/tianyancha_processor.py` 必须不再包含直接调用 `db.cursor.execute` 的代码。
  6. 在本地手动关闭连接模拟异常，`with_reconnect` 必须能自动触发重连并使业务继续：已在 `verify_fix.py` 中测试通过；证明材料为测试脚本输出 `数据库连接已关闭或需要强制重连，正在重新连接...` 且重试成功。
  7. 语法检查 `python -m compileall 03_code/app/src` 已在本次对话中执行通过；如需复验，需要提供命令无错误退出的证明材料。
- 是否已同步主规格：待确认。
- 是否已同步验收：待确认。

## CHG-020
- 变更标题：行业诊断项目重构接入共享库并清理历史薄封装债务
- 日期：2026-05-23
- 状态：已完成，待提交
- 变更前：
  1. 天眼查的 API 客户端、分批导出、报告解析逻辑直接存留在本地的 `src/api_client.py`、`src/data_exporter.py` 和 `src/tianyancha_processor.py` 中，与项目高度耦合，且缺乏鲁棒的 Zip Slip 防御。
  2. 主流程模式 6/7 的行业诊断处理逻辑（如大模型调用、数据库状态流转）与天眼查文件解析混合在 `TianyanchaProcessor` 一个上帝类中。
  3. 本地 `requirements.txt` 未包含通用数据处理库 `data_value_common` 的可选企业特性依赖。
- 变更后：
  1. 修改 `requirements.txt`，以可编辑开发模式 `-e` 引入并挂载通用公共库 `data_value_common[enterprise]`。
  2. 重构 `main.py`，将模式 2 的导出替换为 `TianyanchaBatchExporter`（设置 `archive_old=True` 以完全对齐原有旧文件的归档行为），模式 5 替换为 `TianyanchaReportProcessor`。
  3. 创建全新的纯粹业务领域模型 `DiagnosisPipeline`（在新文件 `src/diagnosis_pipeline.py` 中），将诊断标签生成与主流水线控制完全抽离，彻底与天眼查数据处理逻辑解耦。
  4. 彻底清空过渡性的薄封装文件 `src/api_client.py`、`src/data_exporter.py` 和 `src/tianyancha_processor.py`（废弃声明注释），并更新 `src/__init__.py` 移除对它们的引用暴露。
- 变更原因：将通用的企业处理数据沉淀至共享包以供全公司各模块调用，同时让行业诊断应用本身轻量化，剥离业务逻辑并彻底消除历史冗余技术债务。
- 影响范围：
  - 行业诊断主流程入口（`main.py`）、诊断处理流水线控制（`src/diagnosis_pipeline.py`）、包依赖关系（`requirements.txt`）、API 客户端与数据导出架构。
- 验收标准：
  1. `requirements.txt` 必须包含 `-e ../../data_value_common[enterprise]` 依赖配置。
  2. `main.py` 必须引入 `data_value_common.scenarios.enterprise.tianyancha` 旗下的客户端与导出处理器，不再直接或间接从本地 `src/tianyancha_processor.py` 等文件中进行导入。
  3. 原有 thin wrapper 文件 `src/api_client.py`、`src/data_exporter.py`、`src/tianyancha_processor.py` 全部被清空（仅剩废弃声明注释），等待后续物理执行 `git rm` 删除。
  4. 运行业务功能如 `python main.py 7` 必须可以成功启动 `DiagnosisPipeline`，顺利输出进度面板。
  5. 运行已有的 13 项 `unittest` 测试，通过率必须达到 100% 成功。
- 是否已同步主规格：待确认。
- 是否已同步验收：待确认。

## CHG-021
- 变更标题：全方位代码审查修复、废弃文件删除、架构重构与共享工具提炼。
- 日期：2026-06-14。
- 状态：已完成，待验收。
- 变更前：
  1. `main.py` 头部存在重复的代码拼接。
  2. `import_data_to_db` 事务回滚处理不当，失败会导致已成功行也被回滚，且存在多列重命名为同名的潜在风险。
  3. `upsert_company_info` 每行提交一次事务，在处理数千行时性能极差。
  4. 存在已废弃的 `api_client.py`、`data_exporter.py`、`tianyancha_processor.py` 等空壳文件和 `check_xlsx.py` 残留调试脚本。
  5. `DatabaseManager` 类臃肿，集成了连接、建表、数据导入、诊断 CRUD 等所有职责。
  6. 存在大量重复的字符串清洗与分词逻辑散布在 `industry_matcher.py`、`diagnosis_exporter.py`、`reporting_statistics.py` 中，且 `reporting_statistics.py` 使用 `importlib` 动态导入。
  7. 项目中部分文件行尾符为 CRLF 与 LF 混用。
- 变更后：
  1. 清理了 `main.py` 头部重复的冗余代码。
  2. 重构了 `import_data_to_db`，单行操作成功即 commit，异常单行回退事务，并限定 rename 只作用于匹配的第一列。
  3. 重构了 `upsert_company_info`，使用每 200 条记录进行一次批量提交的性能优化。
  4. 彻底物理删除 `api_client.py`、`data_exporter.py`、`tianyancha_processor.py` 等废弃文件。
  5. 拆分 `DatabaseManager`，创建了 `db_connection.py`、`db_schema.py`、`db_importer.py`、`db_diagnosis.py`，并将 `DatabaseManager` 精简为仅包含继承 Mixin 的 Facade 类。
  6. 创建 `utils/text.py` 共享工具包，提取 `clean_value`、`split_candidates`、`normalize_name` 等共有清洗逻辑，并更新各个模块为标准显式导入该工具包。
  7. 添加 `.gitattributes`，并将项目中所有代码文件强制统一规范为 LF 行尾。
  8. 运行 28 个单元测试全部成功通过，导入完全无错。
- 变更原因：全面审查并修复项目代码漏洞与设计缺陷，拆分大类、提炼共有函数、删除历史冗余技术债务，提升系统健壮性、维护性与数据库事务执行效率。
- 影响范围：主程序入口、数据库交互底层模块、相似度匹配器、报告导出器、统计统计模块、文件属性及行尾。
- 验收标准：
  1. 前提条件：检查对象为 `03_code/app` 工作区。
  2. `src/api_client.py` 等废弃文件在工作区中不可见（物理删除）。
  3. `src/db_connection.py` 等 Mixin 类文件存在且 `DatabaseManager` 正常继承。
  4. `utils/text.py` 文件存在且包含 `clean_value` 等提取的函数。
  5. 执行 `python3 verify_imports.py` 输出为 `ALL IMPORTS OK`。
  6. 执行 `python3 -m unittest discover -s tests` 输出无报错且 28 个测试全部通过。
  7. 使用 `file` 命令查看 Python 代码文件应均显示为 `LF` 行尾，不应有 `CRLF` 行尾。
- 是否已同步主规格：待确认。
- 是否已同步验收：待确认。