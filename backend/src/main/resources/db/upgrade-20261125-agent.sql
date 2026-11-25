-- Agent 编排升级脚本（MySQL 8.0）
-- 新库执行 schema.sql 即可；已有库执行本文件。应用启动时 schema.sql 也会幂等建表。
USE doc_format_check;

CREATE TABLE IF NOT EXISTS `agent_run` (
  `id`                   BIGINT       NOT NULL AUTO_INCREMENT COMMENT '主键',
  `task_id`              BIGINT       NOT NULL COMMENT '校验任务 ID',
  `status`               VARCHAR(32)  NOT NULL COMMENT 'RUNNING/WAITING_APPROVAL/COMPLETED/FAILED',
  `plan_json`            LONGTEXT     NULL COMMENT 'Planner 生成的工具计划',
  `state_json`           LONGTEXT     NULL COMMENT '执行中状态：已执行工具、观察、预算',
  `pending_result_json`  LONGTEXT     NULL COMMENT '待审批的完整 CheckOutcome（仅审批期间存在）',
  `step_count`           INT          NOT NULL DEFAULT 0 COMMENT '已执行工具步数',
  `token_budget`         INT          NOT NULL DEFAULT 120000 COMMENT '估算 token 预算',
  `token_used`           INT          NOT NULL DEFAULT 0 COMMENT '已估算 token',
  `approval_status`      VARCHAR(16)  NOT NULL DEFAULT 'NONE' COMMENT 'NONE/PENDING/APPROVED/REJECTED',
  `approval_reason`      VARCHAR(500) NULL COMMENT '触发审批的原因',
  `approval_comment`     VARCHAR(1000) NULL COMMENT '审批人备注',
  `error_message`        VARCHAR(2000) NULL COMMENT '失败原因',
  `started_at`           DATETIME     NULL COMMENT '开始时间',
  `finished_at`          DATETIME     NULL COMMENT '结束时间',
  `created_at`           DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  `updated_at`           DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_agent_run_task` (`task_id`),
  KEY `idx_agent_run_status` (`status`, `updated_at`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='Agent 运行记录';

CREATE TABLE IF NOT EXISTS `agent_step` (
  `id`               BIGINT       NOT NULL AUTO_INCREMENT COMMENT '主键',
  `run_id`           BIGINT       NOT NULL COMMENT 'Agent 运行 ID',
  `task_id`          BIGINT       NOT NULL COMMENT '校验任务 ID',
  `seq`              INT          NOT NULL COMMENT '步骤序号',
  `tool_name`        VARCHAR(64)  NOT NULL COMMENT '工具名',
  `title`            VARCHAR(128) NULL COMMENT '工具标题',
  `status`           VARCHAR(16)  NOT NULL COMMENT 'SUCCESS/FAILED/SKIPPED',
  `input_summary`    VARCHAR(1000) NULL COMMENT '输入摘要',
  `output_summary`   VARCHAR(1500) NULL COMMENT '观察/输出摘要',
  `diff_count`       INT          NOT NULL DEFAULT 0 COMMENT '本步新增差异数',
  `duration_ms`      BIGINT       NOT NULL DEFAULT 0 COMMENT '耗时毫秒',
  `estimated_tokens` INT          NOT NULL DEFAULT 0 COMMENT '估算 token',
  `created_at`       DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  PRIMARY KEY (`id`),
  KEY `idx_agent_step_run` (`run_id`, `seq`),
  KEY `idx_agent_step_task` (`task_id`, `created_at`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='Agent 工具调用轨迹';

ALTER TABLE `check_task`
  MODIFY COLUMN `status` VARCHAR(20) NOT NULL DEFAULT 'QUEUED'
  COMMENT '状态：QUEUED/RUNNING/WAITING_APPROVAL/SUCCESS/FAILED/DEAD';
