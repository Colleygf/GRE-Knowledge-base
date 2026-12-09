-- GRE数据库设计 V1.0；xiaochong li；2026-11-17
-- 在空数据库执行；不包含DROP和生产账号密码。
BEGIN;
CREATE SCHEMA gre;
SET search_path=gre,public;
CREATE TABLE user_profile (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  username varchar(64) NOT NULL UNIQUE,
  password_hash text NOT NULL,
  display_name varchar(50) NOT NULL,
  role varchar(16) NOT NULL DEFAULT 'learner',
  status varchar(16) NOT NULL DEFAULT 'active',
  daily_limit integer NOT NULL DEFAULT 20,
  target_date date,
  paused boolean NOT NULL DEFAULT false,
  updated_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
  created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
  CHECK(daily_limit BETWEEN 1 AND 100),
  CHECK(role IN ('learner','reviewer','admin')),
  CHECK(status IN ('active','disabled','deleted'))
);
COMMENT ON TABLE user_profile IS '账户与学习档案';
COMMENT ON COLUMN user_profile.id IS '用户标识';
COMMENT ON COLUMN user_profile.username IS '登录名';
COMMENT ON COLUMN user_profile.password_hash IS '加盐密码哈希，禁止导出';
COMMENT ON COLUMN user_profile.display_name IS '显示名称';
COMMENT ON COLUMN user_profile.role IS '角色：learner/reviewer/admin';
COMMENT ON COLUMN user_profile.status IS 'active/disabled/deleted';
COMMENT ON COLUMN user_profile.daily_limit IS '每日上限，1至100';
COMMENT ON COLUMN user_profile.target_date IS '备考目标日期';
COMMENT ON COLUMN user_profile.paused IS '暂停生成新复习任务';
COMMENT ON COLUMN user_profile.updated_at IS '最近修改时间';
COMMENT ON COLUMN user_profile.created_at IS '创建时间';
CREATE TABLE auth_session (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id uuid NOT NULL REFERENCES gre.user_profile(id),
  token_hash text NOT NULL UNIQUE,
  expires_at timestamptz NOT NULL,
  revoked_at timestamptz,
  created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP
);
COMMENT ON TABLE auth_session IS '登录会话与撤销';
COMMENT ON COLUMN auth_session.id IS '会话标识';
COMMENT ON COLUMN auth_session.user_id IS '归属用户';
COMMENT ON COLUMN auth_session.token_hash IS '令牌哈希，不保存原令牌';
COMMENT ON COLUMN auth_session.expires_at IS '会话过期时间';
COMMENT ON COLUMN auth_session.revoked_at IS '退出或撤销时间';
COMMENT ON COLUMN auth_session.created_at IS '创建时间';
CREATE INDEX ON auth_session (user_id);
CREATE TABLE source_document (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  owner_id uuid REFERENCES gre.user_profile(id),
  title varchar(200) NOT NULL,
  source_ref text NOT NULL,
  license_note text,
  visibility varchar(16) NOT NULL DEFAULT 'private',
  status varchar(16) NOT NULL DEFAULT 'draft',
  updated_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
  created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
  CHECK(visibility IN ('private','public')),
  CHECK(status IN ('draft','published','withdrawn','deleted')),
  CHECK(visibility <> 'private' OR owner_id IS NOT NULL),
  CHECK(status <> 'published' OR visibility <> 'public' OR length(trim(license_note))>0 AND license_note IS NOT NULL)
);
COMMENT ON TABLE source_document IS '资料与来源登记';
COMMENT ON COLUMN source_document.id IS '资料标识';
COMMENT ON COLUMN source_document.owner_id IS '私有资料归属，公共资料可为空';
COMMENT ON COLUMN source_document.title IS '资料标题';
COMMENT ON COLUMN source_document.source_ref IS '来源URL或说明';
COMMENT ON COLUMN source_document.license_note IS '公共发布的使用依据';
COMMENT ON COLUMN source_document.visibility IS 'private/public';
COMMENT ON COLUMN source_document.status IS 'draft/published/withdrawn/deleted';
COMMENT ON COLUMN source_document.updated_at IS '最近修改时间';
COMMENT ON COLUMN source_document.created_at IS '创建时间';
CREATE INDEX ON source_document (owner_id);
CREATE TABLE document_version (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  document_id uuid NOT NULL REFERENCES gre.source_document(id),
  version integer NOT NULL,
  file_hash text NOT NULL,
  storage_key text NOT NULL,
  format varchar(12) NOT NULL,
  parse_status varchar(16) NOT NULL DEFAULT 'pending',
  error_message text,
  created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
  UNIQUE(document_id,version),
  CHECK(version>0),
  CHECK(format IN ('pdf','docx','txt')),
  CHECK(parse_status IN ('pending','running','ready','failed','deleted'))
);
COMMENT ON TABLE document_version IS '来源资料版本与解析任务';
COMMENT ON COLUMN document_version.id IS '资料版本标识';
COMMENT ON COLUMN document_version.document_id IS '对应稳定资料';
COMMENT ON COLUMN document_version.version IS '正整数版本号';
COMMENT ON COLUMN document_version.file_hash IS '文件或文本SHA256';
COMMENT ON COLUMN document_version.storage_key IS '私有文件存储键，非公开URL';
COMMENT ON COLUMN document_version.format IS 'pdf/docx/txt';
COMMENT ON COLUMN document_version.parse_status IS 'pending/running/ready/failed/deleted';
COMMENT ON COLUMN document_version.error_message IS '解析失败说明';
COMMENT ON COLUMN document_version.created_at IS '创建时间';
CREATE INDEX ON document_version (document_id);
CREATE TABLE knowledge_chunk (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  document_version_id uuid NOT NULL REFERENCES gre.document_version(id),
  content text NOT NULL,
  locator jsonb NOT NULL,
  index_status varchar(16) NOT NULL DEFAULT 'pending',
  embedding_version text,
  vector_key text,
  created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
  CHECK(jsonb_typeof(locator)='object'),
  CHECK(index_status IN ('pending','ready','failed','deleted')),
  CHECK(index_status <> 'ready' OR embedding_version IS NOT NULL)
);
COMMENT ON TABLE knowledge_chunk IS '可检索片段与出处';
COMMENT ON COLUMN knowledge_chunk.id IS '片段标识';
COMMENT ON COLUMN knowledge_chunk.document_version_id IS '固定资料版本';
COMMENT ON COLUMN knowledge_chunk.content IS '原文；删除流程先撤销访问再清理';
COMMENT ON COLUMN knowledge_chunk.locator IS '页码或段落定位，例如page/paragraph';
COMMENT ON COLUMN knowledge_chunk.index_status IS 'pending/ready/failed/deleted';
COMMENT ON COLUMN knowledge_chunk.embedding_version IS '嵌入模型与维度版本';
COMMENT ON COLUMN knowledge_chunk.vector_key IS '外部向量组件记录键';
COMMENT ON COLUMN knowledge_chunk.created_at IS '创建时间';
CREATE INDEX ON knowledge_chunk (document_version_id);
CREATE TABLE knowledge_point (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  chunk_id uuid NOT NULL REFERENCES gre.knowledge_chunk(id),
  name varchar(150) NOT NULL,
  description text NOT NULL,
  active boolean NOT NULL DEFAULT true,
  created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP
);
COMMENT ON TABLE knowledge_point IS '可复习知识点';
COMMENT ON COLUMN knowledge_point.id IS '知识点标识';
COMMENT ON COLUMN knowledge_point.chunk_id IS '知识依据片段';
COMMENT ON COLUMN knowledge_point.name IS '如转折推断、特定义项辨析';
COMMENT ON COLUMN knowledge_point.description IS '回顾内容';
COMMENT ON COLUMN knowledge_point.active IS '是否可用于新任务';
COMMENT ON COLUMN knowledge_point.created_at IS '创建时间';
CREATE INDEX ON knowledge_point (chunk_id);
CREATE TABLE vocabulary_entry (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  document_version_id uuid NOT NULL REFERENCES gre.document_version(id),
  lemma varchar(100) NOT NULL,
  part_of_speech varchar(30) NOT NULL,
  sense_key varchar(100) NOT NULL,
  definition text NOT NULL,
  explanation text,
  example text,
  review_status varchar(16) NOT NULL DEFAULT 'draft',
  reviewer_id uuid REFERENCES gre.user_profile(id),
  reviewed_at timestamptz,
  created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
  UNIQUE(document_version_id,sense_key),
  CHECK(review_status IN ('draft','approved','withdrawn')),
  CHECK(review_status <> 'approved' OR reviewer_id IS NOT NULL AND reviewed_at IS NOT NULL)
);
COMMENT ON TABLE vocabulary_entry IS '词汇义项';
COMMENT ON COLUMN vocabulary_entry.id IS '义项标识';
COMMENT ON COLUMN vocabulary_entry.document_version_id IS '固定来源版本';
COMMENT ON COLUMN vocabulary_entry.lemma IS '词形';
COMMENT ON COLUMN vocabulary_entry.part_of_speech IS '词性';
COMMENT ON COLUMN vocabulary_entry.sense_key IS '同源义项键';
COMMENT ON COLUMN vocabulary_entry.definition IS '义项释义';
COMMENT ON COLUMN vocabulary_entry.explanation IS '中文辨析';
COMMENT ON COLUMN vocabulary_entry.example IS '例句';
COMMENT ON COLUMN vocabulary_entry.review_status IS 'draft/approved/withdrawn';
COMMENT ON COLUMN vocabulary_entry.reviewer_id IS '审核者';
COMMENT ON COLUMN vocabulary_entry.reviewed_at IS '审核时间';
COMMENT ON COLUMN vocabulary_entry.created_at IS '创建时间';
CREATE INDEX ON vocabulary_entry (document_version_id);
CREATE INDEX ON vocabulary_entry (reviewer_id);
CREATE TABLE vocabulary_relation (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  from_entry_id uuid NOT NULL REFERENCES gre.vocabulary_entry(id),
  to_entry_id uuid NOT NULL REFERENCES gre.vocabulary_entry(id),
  relation_type varchar(20) NOT NULL,
  created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
  UNIQUE(from_entry_id,to_entry_id,relation_type),
  CHECK(from_entry_id<>to_entry_id),
  CHECK(relation_type IN ('synonym','antonym','confusable'))
);
COMMENT ON TABLE vocabulary_relation IS '义项之间的语义关系';
COMMENT ON COLUMN vocabulary_relation.id IS '关系标识';
COMMENT ON COLUMN vocabulary_relation.from_entry_id IS '起始义项';
COMMENT ON COLUMN vocabulary_relation.to_entry_id IS '关联义项';
COMMENT ON COLUMN vocabulary_relation.relation_type IS 'synonym/antonym/confusable';
COMMENT ON COLUMN vocabulary_relation.created_at IS '创建时间';
CREATE INDEX ON vocabulary_relation (from_entry_id);
CREATE INDEX ON vocabulary_relation (to_entry_id);
CREATE TABLE user_vocabulary (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id uuid NOT NULL REFERENCES gre.user_profile(id),
  entry_id uuid NOT NULL REFERENCES gre.vocabulary_entry(id),
  bookmarked boolean NOT NULL DEFAULT true,
  mastery varchar(16) NOT NULL DEFAULT 'learning',
  updated_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
  created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
  UNIQUE(user_id,entry_id),
  CHECK(mastery IN ('learning','mastered'))
);
COMMENT ON TABLE user_vocabulary IS '个人收藏和掌握状态';
COMMENT ON COLUMN user_vocabulary.id IS '个人义项关系标识';
COMMENT ON COLUMN user_vocabulary.user_id IS '归属用户';
COMMENT ON COLUMN user_vocabulary.entry_id IS '词汇义项';
COMMENT ON COLUMN user_vocabulary.bookmarked IS '是否收藏';
COMMENT ON COLUMN user_vocabulary.mastery IS 'learning/mastered';
COMMENT ON COLUMN user_vocabulary.updated_at IS '最近修改时间';
COMMENT ON COLUMN user_vocabulary.created_at IS '创建时间';
CREATE INDEX ON user_vocabulary (user_id);
CREATE INDEX ON user_vocabulary (entry_id);
CREATE TABLE question (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  title varchar(200) NOT NULL,
  active boolean NOT NULL DEFAULT true,
  created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP
);
COMMENT ON TABLE question IS '题目稳定标识';
COMMENT ON COLUMN question.id IS '题目标识';
COMMENT ON COLUMN question.title IS '题目名称';
COMMENT ON COLUMN question.active IS '是否允许新练习使用';
COMMENT ON COLUMN question.created_at IS '创建时间';
CREATE TABLE question_version (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  question_id uuid NOT NULL REFERENCES gre.question(id),
  version integer NOT NULL,
  document_version_id uuid NOT NULL REFERENCES gre.document_version(id),
  type varchar(2) NOT NULL,
  stem text NOT NULL,
  options jsonb NOT NULL,
  answer_key jsonb NOT NULL,
  explanation text NOT NULL,
  review_status varchar(16) NOT NULL DEFAULT 'draft',
  reviewer_id uuid REFERENCES gre.user_profile(id),
  reviewed_at timestamptz,
  created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
  UNIQUE(question_id,version),
  CHECK(version>0),
  CHECK(type IN ('TC','SE')),
  CHECK(jsonb_typeof(options)='array' AND jsonb_typeof(answer_key)='array'),
  CHECK(review_status IN ('draft','approved','withdrawn')),
  CHECK(review_status <> 'approved' OR reviewer_id IS NOT NULL AND reviewed_at IS NOT NULL)
);
COMMENT ON TABLE question_version IS '题目内容与审核版本';
COMMENT ON COLUMN question_version.id IS '固定题目版本标识';
COMMENT ON COLUMN question_version.question_id IS '稳定题目';
COMMENT ON COLUMN question_version.version IS '版本号';
COMMENT ON COLUMN question_version.document_version_id IS '来源版本';
COMMENT ON COLUMN question_version.type IS 'TC/SE';
COMMENT ON COLUMN question_version.stem IS '英文题干';
COMMENT ON COLUMN question_version.options IS '分组选项，TC每空一组，SE一组';
COMMENT ON COLUMN question_version.answer_key IS '零基选项序号数组；只由后端读取';
COMMENT ON COLUMN question_version.explanation IS '标准解析';
COMMENT ON COLUMN question_version.review_status IS 'draft/approved/withdrawn';
COMMENT ON COLUMN question_version.reviewer_id IS '审核人';
COMMENT ON COLUMN question_version.reviewed_at IS '审核时间';
COMMENT ON COLUMN question_version.created_at IS '创建时间';
CREATE INDEX ON question_version (question_id);
CREATE INDEX ON question_version (document_version_id);
CREATE INDEX ON question_version (reviewer_id);
CREATE TABLE question_knowledge (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  question_version_id uuid NOT NULL REFERENCES gre.question_version(id),
  knowledge_point_id uuid NOT NULL REFERENCES gre.knowledge_point(id),
  created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
  UNIQUE(question_version_id,knowledge_point_id)
);
COMMENT ON TABLE question_knowledge IS '题目版本与知识点关联';
COMMENT ON COLUMN question_knowledge.id IS '关联标识';
COMMENT ON COLUMN question_knowledge.question_version_id IS '固定题目版本';
COMMENT ON COLUMN question_knowledge.knowledge_point_id IS '知识点';
COMMENT ON COLUMN question_knowledge.created_at IS '创建时间';
CREATE INDEX ON question_knowledge (question_version_id);
CREATE INDEX ON question_knowledge (knowledge_point_id);
CREATE TABLE attempt_record (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id uuid NOT NULL REFERENCES gre.user_profile(id),
  question_version_id uuid NOT NULL REFERENCES gre.question_version(id),
  selected_answers jsonb NOT NULL,
  reasoning text,
  confidence varchar(8) NOT NULL DEFAULT 'medium',
  is_correct boolean NOT NULL DEFAULT false,
  elapsed_ms integer NOT NULL DEFAULT 0,
  submission_key varchar(100) NOT NULL,
  created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
  UNIQUE(user_id,submission_key),
  UNIQUE(id,user_id),
  CHECK(elapsed_ms>=0),
  CHECK(confidence IN ('high','medium','low'))
);
COMMENT ON TABLE attempt_record IS '作答历史与判分';
COMMENT ON COLUMN attempt_record.id IS '作答标识';
COMMENT ON COLUMN attempt_record.user_id IS '归属用户';
COMMENT ON COLUMN attempt_record.question_version_id IS '固定题目版本';
COMMENT ON COLUMN attempt_record.selected_answers IS '选中选项零基序号数组';
COMMENT ON COLUMN attempt_record.reasoning IS '作答理由，允许不填';
COMMENT ON COLUMN attempt_record.confidence IS 'high/medium/low';
COMMENT ON COLUMN attempt_record.is_correct IS '服务端规则判分，由触发器写入';
COMMENT ON COLUMN attempt_record.elapsed_ms IS '作答耗时毫秒';
COMMENT ON COLUMN attempt_record.submission_key IS '用户内提交幂等键';
COMMENT ON COLUMN attempt_record.created_at IS '创建时间';
CREATE INDEX ON attempt_record (user_id);
CREATE INDEX ON attempt_record (question_version_id);
CREATE TABLE question_bookmark (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id uuid NOT NULL REFERENCES gre.user_profile(id),
  question_id uuid NOT NULL REFERENCES gre.question(id),
  reviewed_at timestamptz,
  created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
  UNIQUE(user_id,question_id)
);
COMMENT ON TABLE question_bookmark IS '用户题目收藏';
COMMENT ON COLUMN question_bookmark.id IS '收藏标识';
COMMENT ON COLUMN question_bookmark.user_id IS '归属用户';
COMMENT ON COLUMN question_bookmark.question_id IS '稳定题目';
COMMENT ON COLUMN question_bookmark.reviewed_at IS '最近标记复习时间';
COMMENT ON COLUMN question_bookmark.created_at IS '创建时间';
CREATE INDEX ON question_bookmark (user_id);
CREATE INDEX ON question_bookmark (question_id);
CREATE TABLE error_tag (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  code varchar(40) NOT NULL UNIQUE,
  name varchar(60) NOT NULL UNIQUE,
  active boolean NOT NULL DEFAULT true,
  created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP
);
COMMENT ON TABLE error_tag IS '受控错因字典';
COMMENT ON COLUMN error_tag.id IS '标签标识';
COMMENT ON COLUMN error_tag.code IS '标签编码';
COMMENT ON COLUMN error_tag.name IS '标签名称';
COMMENT ON COLUMN error_tag.active IS '停用后保留历史解释';
COMMENT ON COLUMN error_tag.created_at IS '创建时间';
CREATE TABLE error_analysis (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id uuid NOT NULL REFERENCES gre.user_profile(id),
  attempt_id uuid NOT NULL REFERENCES gre.attempt_record(id),
  version integer NOT NULL,
  candidate_labels jsonb NOT NULL DEFAULT '[]'::jsonb,
  evidence_refs jsonb NOT NULL DEFAULT '[]'::jsonb,
  status varchar(16) NOT NULL DEFAULT 'pending',
  is_current boolean NOT NULL DEFAULT false,
  model_version text NOT NULL,
  prompt_version text NOT NULL,
  confirmed_at timestamptz,
  comment text,
  created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
  UNIQUE(attempt_id,version),
  UNIQUE(id,user_id),
  FOREIGN KEY(attempt_id,user_id) REFERENCES gre.attempt_record(id,user_id),
  CHECK(version>0),
  CHECK(status IN ('pending','confirmed','rejected')),
  CHECK(NOT is_current OR status='confirmed'),
  CHECK(status<>'confirmed' OR confirmed_at IS NOT NULL)
);
COMMENT ON TABLE error_analysis IS '候选与人工确认的历次版本';
COMMENT ON COLUMN error_analysis.id IS '分析修订标识';
COMMENT ON COLUMN error_analysis.user_id IS '归属用户';
COMMENT ON COLUMN error_analysis.attempt_id IS '对应作答';
COMMENT ON COLUMN error_analysis.version IS '同一次作答的分析版本';
COMMENT ON COLUMN error_analysis.candidate_labels IS '标签编码数组';
COMMENT ON COLUMN error_analysis.evidence_refs IS '题干/理由/解析/片段的证据定位';
COMMENT ON COLUMN error_analysis.status IS 'pending/confirmed/rejected';
COMMENT ON COLUMN error_analysis.is_current IS '当前有效确认版';
COMMENT ON COLUMN error_analysis.model_version IS '模型版本，人工标注填manual';
COMMENT ON COLUMN error_analysis.prompt_version IS '提示版本，人工填manual';
COMMENT ON COLUMN error_analysis.confirmed_at IS '人工确认时间';
COMMENT ON COLUMN error_analysis.comment IS '修订说明';
COMMENT ON COLUMN error_analysis.created_at IS '创建时间';
CREATE INDEX ON error_analysis (user_id);
CREATE INDEX ON error_analysis (attempt_id);
CREATE TABLE analysis_label (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id uuid NOT NULL REFERENCES gre.user_profile(id),
  analysis_id uuid NOT NULL REFERENCES gre.error_analysis(id),
  tag_id uuid NOT NULL REFERENCES gre.error_tag(id),
  is_primary boolean NOT NULL DEFAULT false,
  created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
  UNIQUE(analysis_id,tag_id),
  FOREIGN KEY(analysis_id,user_id) REFERENCES gre.error_analysis(id,user_id)
);
COMMENT ON TABLE analysis_label IS '已确认错因主次标签';
COMMENT ON COLUMN analysis_label.id IS '确认标签关联标识';
COMMENT ON COLUMN analysis_label.user_id IS '归属用户';
COMMENT ON COLUMN analysis_label.analysis_id IS '分析修订版本';
COMMENT ON COLUMN analysis_label.tag_id IS '受控标签';
COMMENT ON COLUMN analysis_label.is_primary IS '是否主因';
COMMENT ON COLUMN analysis_label.created_at IS '创建时间';
CREATE INDEX ON analysis_label (user_id);
CREATE INDEX ON analysis_label (analysis_id);
CREATE INDEX ON analysis_label (tag_id);
CREATE TABLE error_knowledge (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id uuid NOT NULL REFERENCES gre.user_profile(id),
  analysis_id uuid NOT NULL REFERENCES gre.error_analysis(id),
  knowledge_point_id uuid NOT NULL REFERENCES gre.knowledge_point(id),
  reason text NOT NULL,
  created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
  UNIQUE(analysis_id,knowledge_point_id),
  FOREIGN KEY(analysis_id,user_id) REFERENCES gre.error_analysis(id,user_id)
);
COMMENT ON TABLE error_knowledge IS '本次确认错因关联具体知识点';
COMMENT ON COLUMN error_knowledge.id IS '关联标识';
COMMENT ON COLUMN error_knowledge.user_id IS '归属用户';
COMMENT ON COLUMN error_knowledge.analysis_id IS '人工确认分析版本';
COMMENT ON COLUMN error_knowledge.knowledge_point_id IS '具体知识点';
COMMENT ON COLUMN error_knowledge.reason IS '关联依据';
COMMENT ON COLUMN error_knowledge.created_at IS '创建时间';
CREATE INDEX ON error_knowledge (user_id);
CREATE INDEX ON error_knowledge (analysis_id);
CREATE INDEX ON error_knowledge (knowledge_point_id);
CREATE TABLE review_plan (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id uuid NOT NULL REFERENCES gre.user_profile(id),
  plan_date date NOT NULL,
  daily_limit integer NOT NULL,
  created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
  UNIQUE(user_id,plan_date),
  UNIQUE(id,user_id),
  CHECK(daily_limit BETWEEN 1 AND 100)
);
COMMENT ON TABLE review_plan IS '每日计划与任务上限快照';
COMMENT ON COLUMN review_plan.id IS '计划标识';
COMMENT ON COLUMN review_plan.user_id IS '归属用户';
COMMENT ON COLUMN review_plan.plan_date IS '上海自然日';
COMMENT ON COLUMN review_plan.daily_limit IS '本计划任务上限快照';
COMMENT ON COLUMN review_plan.created_at IS '创建时间';
CREATE INDEX ON review_plan (user_id);
CREATE TABLE review_task (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id uuid NOT NULL REFERENCES gre.user_profile(id),
  plan_id uuid NOT NULL REFERENCES gre.review_plan(id),
  entry_id uuid REFERENCES gre.vocabulary_entry(id),
  knowledge_point_id uuid REFERENCES gre.knowledge_point(id),
  question_version_id uuid REFERENCES gre.question_version(id),
  analysis_id uuid REFERENCES gre.error_analysis(id),
  reason text NOT NULL,
  due_date date NOT NULL,
  status varchar(16) NOT NULL DEFAULT 'pending',
  success_streak integer NOT NULL DEFAULT 0,
  dedup_key varchar(160) NOT NULL,
  created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
  UNIQUE(user_id,dedup_key),
  UNIQUE(id,user_id),
  FOREIGN KEY(plan_id,user_id) REFERENCES gre.review_plan(id,user_id),
  FOREIGN KEY(analysis_id,user_id) REFERENCES gre.error_analysis(id,user_id),
  CHECK(num_nonnulls(entry_id,knowledge_point_id,question_version_id)=1),
  CHECK(status IN ('pending','completed','paused')),
  CHECK(success_streak>=0)
);
COMMENT ON TABLE review_task IS '词汇、知识点或练习任务';
COMMENT ON COLUMN review_task.id IS '任务标识';
COMMENT ON COLUMN review_task.user_id IS '归属用户';
COMMENT ON COLUMN review_task.plan_id IS '每日计划';
COMMENT ON COLUMN review_task.entry_id IS '词汇义项，三种目标恰选一项';
COMMENT ON COLUMN review_task.knowledge_point_id IS '知识回顾对象';
COMMENT ON COLUMN review_task.question_version_id IS '练习的固定版本';
COMMENT ON COLUMN review_task.analysis_id IS '生成时使用的确认错因版本';
COMMENT ON COLUMN review_task.reason IS '推荐原因快照，不随错因修订改写';
COMMENT ON COLUMN review_task.due_date IS '到期自然日';
COMMENT ON COLUMN review_task.status IS 'pending/completed/paused';
COMMENT ON COLUMN review_task.success_streak IS '执行本任务前连续成功次数';
COMMENT ON COLUMN review_task.dedup_key IS '分配日期加对象的用户内唯一键';
COMMENT ON COLUMN review_task.created_at IS '创建时间';
CREATE INDEX ON review_task (user_id);
CREATE INDEX ON review_task (plan_id);
CREATE INDEX ON review_task (entry_id);
CREATE INDEX ON review_task (knowledge_point_id);
CREATE INDEX ON review_task (question_version_id);
CREATE INDEX ON review_task (analysis_id);
CREATE TABLE review_result (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id uuid NOT NULL REFERENCES gre.user_profile(id),
  task_id uuid NOT NULL UNIQUE REFERENCES gre.review_task(id),
  attempt_id uuid REFERENCES gre.attempt_record(id),
  self_rating varchar(16),
  success boolean NOT NULL,
  completed_date date NOT NULL,
  next_due date NOT NULL,
  created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
  FOREIGN KEY(task_id,user_id) REFERENCES gre.review_task(id,user_id),
  FOREIGN KEY(attempt_id,user_id) REFERENCES gre.attempt_record(id,user_id),
  CHECK(self_rating IS NULL OR self_rating IN ('remember','vague','forgot')),
  CHECK(next_due>completed_date)
);
COMMENT ON TABLE review_result IS '任务完成结果与下次到期日';
COMMENT ON COLUMN review_result.id IS '完成结果标识';
COMMENT ON COLUMN review_result.user_id IS '归属用户';
COMMENT ON COLUMN review_result.task_id IS '一个任务只允许一次完成';
COMMENT ON COLUMN review_result.attempt_id IS '题目复习对应作答';
COMMENT ON COLUMN review_result.self_rating IS '记得remember/模糊vague/忘记forgot；题目可空';
COMMENT ON COLUMN review_result.success IS '成功与否';
COMMENT ON COLUMN review_result.completed_date IS '上海自然日';
COMMENT ON COLUMN review_result.next_due IS '下次到期日';
COMMENT ON COLUMN review_result.created_at IS '创建时间';
CREATE INDEX ON review_result (user_id);
CREATE INDEX ON review_result (task_id);
CREATE INDEX ON review_result (attempt_id);
CREATE TABLE qa_record (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id uuid NOT NULL REFERENCES gre.user_profile(id),
  question text NOT NULL,
  answer text,
  status varchar(16) NOT NULL DEFAULT 'pending',
  model_version text,
  prompt_version text,
  latency_ms integer,
  token_usage jsonb,
  request_id varchar(100) NOT NULL UNIQUE,
  created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
  UNIQUE(id,user_id),
  CHECK(status IN ('pending','completed','insufficient','failed')),
  CHECK(latency_ms>=0),
  CHECK(status<>'completed' OR answer IS NOT NULL AND model_version IS NOT NULL AND prompt_version IS NOT NULL)
);
COMMENT ON TABLE qa_record IS '知识问答历史';
COMMENT ON COLUMN qa_record.id IS '问答标识';
COMMENT ON COLUMN qa_record.user_id IS '归属用户';
COMMENT ON COLUMN qa_record.question IS '自然语言问题';
COMMENT ON COLUMN qa_record.answer IS '生成回答';
COMMENT ON COLUMN qa_record.status IS 'pending/completed/insufficient/failed';
COMMENT ON COLUMN qa_record.model_version IS '模型版本';
COMMENT ON COLUMN qa_record.prompt_version IS '提示版本';
COMMENT ON COLUMN qa_record.latency_ms IS '请求耗时';
COMMENT ON COLUMN qa_record.token_usage IS '输入输出token计数';
COMMENT ON COLUMN qa_record.request_id IS '请求追踪标识';
COMMENT ON COLUMN qa_record.created_at IS '创建时间';
CREATE INDEX ON qa_record (user_id);
CREATE TABLE qa_scope (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id uuid NOT NULL REFERENCES gre.user_profile(id),
  qa_id uuid NOT NULL REFERENCES gre.qa_record(id),
  document_version_id uuid NOT NULL REFERENCES gre.document_version(id),
  created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
  UNIQUE(qa_id,document_version_id),
  FOREIGN KEY(qa_id,user_id) REFERENCES gre.qa_record(id,user_id)
);
COMMENT ON TABLE qa_scope IS '问答所选资料范围';
COMMENT ON COLUMN qa_scope.id IS '范围关联标识';
COMMENT ON COLUMN qa_scope.user_id IS '归属用户';
COMMENT ON COLUMN qa_scope.qa_id IS '问答记录';
COMMENT ON COLUMN qa_scope.document_version_id IS '用户有权访问的资料版本';
COMMENT ON COLUMN qa_scope.created_at IS '创建时间';
CREATE INDEX ON qa_scope (user_id);
CREATE INDEX ON qa_scope (qa_id);
CREATE INDEX ON qa_scope (document_version_id);
CREATE TABLE qa_citation (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id uuid NOT NULL REFERENCES gre.user_profile(id),
  qa_id uuid NOT NULL REFERENCES gre.qa_record(id),
  chunk_id uuid NOT NULL REFERENCES gre.knowledge_chunk(id),
  locator jsonb NOT NULL,
  ordinal integer NOT NULL,
  created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
  UNIQUE(qa_id,ordinal),
  FOREIGN KEY(qa_id,user_id) REFERENCES gre.qa_record(id,user_id),
  CHECK(ordinal>0)
);
COMMENT ON TABLE qa_citation IS '回答引用与定位';
COMMENT ON COLUMN qa_citation.id IS '引用标识';
COMMENT ON COLUMN qa_citation.user_id IS '归属用户';
COMMENT ON COLUMN qa_citation.qa_id IS '问答记录';
COMMENT ON COLUMN qa_citation.chunk_id IS '固定来源片段';
COMMENT ON COLUMN qa_citation.locator IS '引用页码或段落';
COMMENT ON COLUMN qa_citation.ordinal IS '引用序号';
COMMENT ON COLUMN qa_citation.created_at IS '创建时间';
CREATE INDEX ON qa_citation (user_id);
CREATE INDEX ON qa_citation (qa_id);
CREATE INDEX ON qa_citation (chunk_id);
CREATE TABLE config_version (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  config_key varchar(80) NOT NULL,
  version integer NOT NULL,
  settings jsonb NOT NULL,
  secret_ref text,
  actor_id uuid NOT NULL REFERENCES gre.user_profile(id),
  created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
  UNIQUE(config_key,version),
  CHECK(version>0)
);
COMMENT ON TABLE config_version IS '模型和排程参数版本';
COMMENT ON COLUMN config_version.id IS '配置版本标识';
COMMENT ON COLUMN config_version.config_key IS '配置名称';
COMMENT ON COLUMN config_version.version IS '配置版本号';
COMMENT ON COLUMN config_version.settings IS '不含密钥的参数；间隔为[1,3,7,14,30]';
COMMENT ON COLUMN config_version.secret_ref IS '密钥管理器引用，禁止存密钥原文';
COMMENT ON COLUMN config_version.actor_id IS '修改者';
COMMENT ON COLUMN config_version.created_at IS '创建时间';
CREATE INDEX ON config_version (actor_id);
CREATE TABLE feedback_ticket (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id uuid NOT NULL REFERENCES gre.user_profile(id),
  content text NOT NULL,
  shared_excerpt text,
  consented_at timestamptz,
  status varchar(16) NOT NULL DEFAULT 'open',
  created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
  CHECK(shared_excerpt IS NULL OR consented_at IS NOT NULL),
  CHECK(status IN ('open','closed'))
);
COMMENT ON TABLE feedback_ticket IS '反馈工单与授权范围';
COMMENT ON COLUMN feedback_ticket.id IS '工单标识';
COMMENT ON COLUMN feedback_ticket.user_id IS '归属用户';
COMMENT ON COLUMN feedback_ticket.content IS '用户主动填写的反馈';
COMMENT ON COLUMN feedback_ticket.shared_excerpt IS '用户明确授权的片段；默认不附私有正文';
COMMENT ON COLUMN feedback_ticket.consented_at IS '片段共享同意时间';
COMMENT ON COLUMN feedback_ticket.status IS 'open/closed';
COMMENT ON COLUMN feedback_ticket.created_at IS '创建时间';
CREATE INDEX ON feedback_ticket (user_id);
CREATE TABLE data_job (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id uuid NOT NULL REFERENCES gre.user_profile(id),
  kind varchar(12) NOT NULL,
  status varchar(16) NOT NULL DEFAULT 'pending',
  download_token_hash text,
  storage_key text,
  expires_at timestamptz,
  completed_at timestamptz,
  created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
  CHECK(kind IN ('export','delete')),
  CHECK(status IN ('pending','running','completed','failed'))
);
COMMENT ON TABLE data_job IS '导出与删除任务';
COMMENT ON COLUMN data_job.id IS '异步任务标识';
COMMENT ON COLUMN data_job.user_id IS '归属用户';
COMMENT ON COLUMN data_job.kind IS 'export/delete';
COMMENT ON COLUMN data_job.status IS 'pending/running/completed/failed';
COMMENT ON COLUMN data_job.download_token_hash IS '下载令牌哈希';
COMMENT ON COLUMN data_job.storage_key IS '导出包私有存储键';
COMMENT ON COLUMN data_job.expires_at IS '导出链接15分钟失效';
COMMENT ON COLUMN data_job.completed_at IS '完成时间';
COMMENT ON COLUMN data_job.created_at IS '创建时间';
CREATE INDEX ON data_job (user_id);
CREATE TABLE deletion_ledger (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  subject_hash text NOT NULL,
  scope_ref jsonb NOT NULL,
  access_revoked_at timestamptz NOT NULL,
  purge_deadline timestamptz NOT NULL,
  purged_at timestamptz,
  created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
  CHECK(purge_deadline<=access_revoked_at+interval '24 hours')
);
COMMENT ON TABLE deletion_ledger IS '恢复备份时重放的删除清单';
COMMENT ON COLUMN deletion_ledger.id IS '删除请求标识';
COMMENT ON COLUMN deletion_ledger.subject_hash IS '用户ID的带密钥摘要，无用户外键，删除用户后保留';
COMMENT ON COLUMN deletion_ledger.scope_ref IS '最小化删除范围与对象标识摘要';
COMMENT ON COLUMN deletion_ledger.access_revoked_at IS '立即撤销访问的时间';
COMMENT ON COLUMN deletion_ledger.purge_deadline IS '在线清理截止时间，不晚于24小时';
COMMENT ON COLUMN deletion_ledger.purged_at IS '清理完成时间';
COMMENT ON COLUMN deletion_ledger.created_at IS '创建时间';
CREATE TABLE audit_event (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  actor_id uuid REFERENCES gre.user_profile(id),
  event_type varchar(80) NOT NULL,
  object_ref jsonb NOT NULL,
  result varchar(16) NOT NULL,
  before_after_summary jsonb NOT NULL,
  request_id varchar(100) NOT NULL,
  retention_until timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP+interval '90 days',
  created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
  CHECK(result IN ('success','failure'))
);
COMMENT ON TABLE audit_event IS '去敏审计，默认保留90天';
COMMENT ON COLUMN audit_event.id IS '事件标识';
COMMENT ON COLUMN audit_event.actor_id IS '操作者，用户删除时应用置空';
COMMENT ON COLUMN audit_event.event_type IS '审核/发布/配置/导出/删除';
COMMENT ON COLUMN audit_event.object_ref IS '去敏对象引用';
COMMENT ON COLUMN audit_event.result IS 'success/failure';
COMMENT ON COLUMN audit_event.before_after_summary IS '只含去敏变更，不保存私人正文';
COMMENT ON COLUMN audit_event.request_id IS '请求标识';
COMMENT ON COLUMN audit_event.retention_until IS '日志到期时间';
COMMENT ON COLUMN audit_event.created_at IS '创建时间';
CREATE INDEX ON audit_event (actor_id);
CREATE UNIQUE INDEX one_current_analysis ON error_analysis(attempt_id) WHERE is_current;
CREATE UNIQUE INDEX one_primary_label ON analysis_label(analysis_id) WHERE is_primary;
CREATE INDEX due_task ON review_task(user_id,due_date) WHERE status='pending';
CREATE INDEX chunk_fts ON knowledge_chunk USING gin(to_tsvector('simple',content));
INSERT INTO error_tag(code,name) VALUES ('E01','词义不熟'),('E02','近义词混淆'),('E03','词性或搭配误判'),('E04','转折关系漏读'),('E05','让步关系误读'),('E06','因果关系误判'),('E07','否定范围误读'),('E08','比较关系误读'),('E09','长句结构误解'),('E10','指代关系误解'),('E11','语境证据不足'),('E12','选项配对失误'),('E13','其他');
COMMIT;