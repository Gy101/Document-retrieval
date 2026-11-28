<template>
  <div class="agent-page">
    <p class="agent-sub">动态计划 · 工具调用 · 观察重规划 · 人工审批 · 预算与轨迹</p>
    <div class="agent-grid">
      <el-card class="control-card" shadow="never">
        <template #header>
          <div class="card-head">
            <span>发起一次 Agent 校验</span>
            <el-tag :type="health ? 'success' : 'info'" effect="plain" size="small">
              {{ health ? `UP · ${health.llm?.model || health.vectorStore}` : '未连接' }}
            </el-tag>
          </div>
        </template>

        <el-form label-position="top">
          <el-form-item label="模板 ID">
            <el-input-number v-model="templateId" :min="1" :max="999999" controls-position="right" />
          </el-form-item>
          <el-form-item label="待校验文档">
            <FileUploader v-model="file" @change="onFileChange" />
          </el-form-item>
          <el-form-item label="补充要求（可选）">
            <el-input
              v-model="customRules"
              type="textarea"
              :rows="3"
              maxlength="2000"
              show-word-limit
              placeholder="例如：摘要必须有 300-600 字，关键词 3-8 个"
            />
          </el-form-item>
          <el-button class="run-btn" type="primary" :loading="creating" :disabled="!file" @click="createRun">
            <el-icon><Promotion /></el-icon>
            启动 Agent
          </el-button>
        </el-form>

        <div class="hint">
          <p>Java 负责 DOCX 解析、格式策略与 DSH；Python 负责 LangGraph 计划、工具选择、RAG 与审批。</p>
          <el-link type="primary" :underline="false" @click="$router.push('/templates')">先去模板库选择模板 →</el-link>
        </div>
      </el-card>

      <el-card class="run-card" shadow="never">
        <template #header>
          <div class="card-head">
            <span>运行轨迹</span>
            <div class="run-meta" v-if="run">
              <el-tag :type="statusType(run.status)" effect="light">{{ run.status }}</el-tag>
              <span>{{ run.steps?.length || 0 }} 步</span>
              <span>{{ run.token_used || 0 }}/{{ run.token_budget || 0 }} token</span>
            </div>
          </div>
        </template>

        <div v-if="!run" class="empty">
          <el-icon><DataAnalysis /></el-icon>
          <p>还没有运行记录。左侧上传文档后启动 Agent。</p>
        </div>

        <template v-else>
          <div class="run-title">
            <strong>#{{ run.run_id?.slice(0, 10) }}</strong>
            <span>{{ run.file_name }}</span>
          </div>

          <div v-if="run.plan?.rationale" class="plan-box">
            <div class="section-label">
              Planner 计划
              <el-tag size="small" :type="run.plan.source === 'llm' ? 'success' : 'info'" effect="plain">
                {{ run.plan.source || 'rule' }}
              </el-tag>
              <code v-if="run.plan.model" class="model-name">{{ run.plan.model }}</code>
            </div>
            <p>{{ run.plan.rationale }}</p>
            <div class="tool-chips">
              <el-tag v-for="tool in run.plan.tools || []" :key="tool" size="small" effect="plain">{{ tool }}</el-tag>
            </div>
          </div>

          <div v-if="run.decisions?.length" class="decision-box">
            <div class="section-label">LLM 决策轨迹</div>
            <div v-for="(decision, index) in run.decisions" :key="index" class="decision-row">
              <span class="decision-index">{{ index + 1 }}</span>
              <div class="decision-main">
                <div class="decision-top">
                  <strong>{{ decision.phase === 'plan' ? '规划' : '下一步' }}</strong>
                  <el-tag size="small" :type="decision.source?.includes('llm') ? 'success' : 'info'" effect="plain">
                    {{ decision.source }}
                  </el-tag>
                  <span v-if="decision.tool" class="decision-tool">{{ decision.tool }}</span>
                  <span class="decision-tokens">
                    {{ (decision.promptTokens || 0) + (decision.completionTokens || 0) }} tok
                  </span>
                </div>
                <p>{{ decision.reason || '—' }}</p>
              </div>
            </div>
          </div>

          <div class="steps">
            <div v-for="step in run.steps || []" :key="step.seq" class="step">
              <div class="step-dot" :class="{ failed: step.status === 'FAILED' }"></div>
              <div class="step-body">
                <div class="step-top">
                  <strong>{{ step.title }}</strong>
                  <code>{{ step.tool }}</code>
                  <span>{{ step.duration_ms }}ms</span>
                </div>
                <p>{{ step.observation }}</p>
                <div class="step-foot">
                  <span>{{ step.diff_count }} 条差异</span>
                  <span>≈{{ step.estimated_tokens }} tokens</span>
                </div>
              </div>
            </div>
          </div>

          <div v-if="run.status === 'WAITING_APPROVAL'" class="approval">
            <div class="section-label">需要人工确认</div>
            <p>{{ run.approval_reason }}</p>
            <el-input
              v-model="comment"
              type="textarea"
              :rows="2"
              maxlength="500"
              placeholder="审批备注（拒绝时建议填写原因）"
            />
            <div class="approval-actions">
              <el-button :loading="approving" @click="approve(false)">拒绝</el-button>
              <el-button type="primary" :loading="approving" @click="approve(true)">通过并写入结果</el-button>
            </div>
          </div>

          <div v-else-if="run.status === 'COMPLETED' || run.status === 'REJECTED'" class="result-box">
            <div class="result-summary">
              <span>{{ run.summary }}</span>
              <span>高危 {{ run.high_count }} · 中危 {{ run.middle_count }} · 低危 {{ run.low_count }}</span>
            </div>
            <el-tag :type="run.status === 'COMPLETED' ? 'success' : 'danger'" effect="light">
              {{ run.approval_status }}
            </el-tag>
          </div>
          <div v-else-if="run.error" class="error-box">{{ run.error }}</div>

        </template>

        <div class="recent" v-if="recentRuns.length">
          <div class="section-label">最近运行</div>
          <div v-for="item in recentRuns" :key="item.run_id" class="recent-row" @click="selectRun(item.run_id)">
            <span>{{ item.file_name }}</span>
            <el-tag size="small" :type="statusType(item.status)">{{ item.status }}</el-tag>
            <span>{{ item.summary || '—' }}</span>
          </div>
        </div>
      </el-card>
    </div>
  </div>
</template>

<script setup>
import { onBeforeUnmount, onMounted, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { DataAnalysis, Promotion } from '@element-plus/icons-vue'
import FileUploader from '@/components/FileUploader.vue'
import {
  approveAgentRun,
  createAgentRun,
  getAgentHealth,
  getAgentRun,
  listAgentRuns
} from '@/api/agentLab'

const templateId = ref(3)
const file = ref(null)
const customRules = ref('')
const creating = ref(false)
const approving = ref(false)
const comment = ref('')
const run = ref(null)
const recentRuns = ref([])
const health = ref(null)
let timer = null

const statusType = status => {
  if (status === 'COMPLETED') return 'success'
  if (status === 'WAITING_APPROVAL') return 'warning'
  if (status === 'FAILED' || status === 'REJECTED') return 'danger'
  return 'info'
}

const onFileChange = () => {
  run.value = null
}

const stopPolling = () => {
  if (timer) clearInterval(timer)
  timer = null
}

const FINAL_STATUS = ['COMPLETED', 'REJECTED', 'FAILED', 'WAITING_APPROVAL']

const poll = async runId => {
  try {
    run.value = await getAgentRun(runId)
    if (FINAL_STATUS.includes(run.value.status)) {
      stopPolling()
      await loadRecent()
    }
  } catch (error) {
    stopPolling()
    ElMessage.error(error.message)
  }
}

const selectRun = async runId => {
  stopPolling()
  try {
    run.value = await getAgentRun(runId)
    if (['RUNNING', 'QUEUED'].includes(run.value.status)) {
      timer = setInterval(() => poll(runId), 1800)
    }
  } catch (error) {
    ElMessage.error(error.message)
  }
}

const createRun = async () => {
  if (!file.value) return
  creating.value = true
  stopPolling()
  try {
    const form = new FormData()
    form.append('file', file.value)
    form.append('template_id', templateId.value)
    form.append('custom_rules', customRules.value)
    const created = await createAgentRun(form)
    ElMessage.success('Agent 已启动')
    await poll(created.run_id)
    timer = setInterval(() => poll(created.run_id), 1800)
    await loadRecent()
  } catch (error) {
    ElMessage.error(error.message)
  } finally {
    creating.value = false
  }
}

const approve = async approved => {
  if (!run.value) return
  approving.value = true
  try {
    run.value = await approveAgentRun(run.value.run_id, {
      approved,
      comment: comment.value
    })
    comment.value = ''
    ElMessage.success(approved ? '审批通过' : '已拒绝该结果')
    await loadRecent()
  } catch (error) {
    ElMessage.error(error.message)
  } finally {
    approving.value = false
  }
}

const loadRecent = async () => {
  try {
    recentRuns.value = (await listAgentRuns(8)).slice(0, 8)
  } catch {
    recentRuns.value = []
  }
}

onMounted(async () => {
  try {
    health.value = await getAgentHealth()
  } catch {
    health.value = null
  }
  await loadRecent()
})

onBeforeUnmount(stopPolling)
</script>

<style scoped>
.agent-page {
  max-width: 1500px;
  margin: 0 auto;
}
.agent-sub {
  margin: 0 0 14px;
  color: var(--dc-muted);
  font-size: 13px;
}
.page-head {
  display: flex;
  justify-content: space-between;
  align-items: flex-end;
  margin-bottom: 22px;
}
.eyebrow {
  color: var(--dc-primary);
  font-size: 11px;
  letter-spacing: 0.2em;
  font-weight: 700;
  margin-bottom: 6px;
}
.page-head h1 {
  margin: 0;
  font-size: 28px;
}
.page-head p {
  color: var(--dc-muted);
  margin: 6px 0 0;
}
.agent-grid {
  display: grid;
  grid-template-columns: 380px minmax(0, 1fr);
  gap: 18px;
  align-items: start;
}
.card-head {
  display: flex;
  justify-content: space-between;
  align-items: center;
  font-weight: 700;
}
.run-meta {
  display: flex;
  align-items: center;
  gap: 12px;
  color: var(--dc-muted);
  font-size: 12px;
  font-weight: 400;
}
.run-btn {
  width: 100%;
  height: 42px;
}
.hint {
  margin-top: 20px;
  padding-top: 16px;
  border-top: 1px solid var(--dc-border);
  color: var(--dc-muted);
  font-size: 12px;
  line-height: 1.7;
}
.empty {
  padding: 70px 20px;
  text-align: center;
  color: var(--dc-muted);
}
.empty .el-icon {
  font-size: 34px;
  margin-bottom: 12px;
}
.run-title {
  display: flex;
  gap: 12px;
  align-items: center;
  margin-bottom: 16px;
}
.run-title span {
  color: var(--dc-muted);
}
.plan-box,
.approval,
.result-box,
.recent {
  background: #fafaff;
  border: 1px solid #ecebfa;
  border-radius: 12px;
  padding: 14px 16px;
  margin-bottom: 16px;
}
.section-label {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 11px;
  letter-spacing: 0.12em;
  color: var(--dc-primary);
  font-weight: 700;
  margin-bottom: 8px;
  text-transform: uppercase;
}
.plan-box p,
.approval p {
  margin: 0 0 10px;
  color: #4a4a60;
  font-size: 13px;
  line-height: 1.7;
}
.tool-chips {
  display: flex;
  gap: 6px;
  flex-wrap: wrap;
}
.model-name {
  margin-left: 8px;
  font-size: 10px;
  color: #7c3aed;
  font-weight: 500;
  text-transform: none;
  letter-spacing: 0;
}
.decision-box {
  background: #f7fbff;
  border: 1px solid #dbeafe;
  border-radius: 12px;
  padding: 14px 16px;
  margin-bottom: 16px;
}
.decision-row {
  display: flex;
  gap: 9px;
  padding: 8px 0;
  border-top: 1px dashed #dbeafe;
}
.decision-row:first-of-type { border-top: 0; }
.decision-index {
  width: 18px;
  height: 18px;
  border-radius: 50%;
  display: grid;
  place-items: center;
  flex: none;
  background: #2563eb;
  color: #fff;
  font-size: 10px;
}
.decision-main { flex: 1; min-width: 0; }
.decision-top {
  display: flex;
  gap: 7px;
  align-items: center;
  flex-wrap: wrap;
  font-size: 11px;
  color: #334155;
}
.decision-tool {
  font-family: ui-monospace, Consolas, monospace;
  color: #7c3aed;
  background: #f5f3ff;
  padding: 1px 5px;
  border-radius: 4px;
}
.decision-tokens { margin-left: auto; color: #94a3b8; font-size: 10px; }
.decision-main p {
  margin: 4px 0 0;
  color: #64748b;
  font-size: 12px;
  line-height: 1.55;
}
.steps {
  margin-bottom: 16px;
}
.step {
  display: flex;
  gap: 12px;
  padding: 12px 0;
  border-bottom: 1px dashed #ececf4;
}
.step-dot {
  width: 9px;
  height: 9px;
  border-radius: 50%;
  background: #22a06b;
  margin-top: 5px;
  box-shadow: 0 0 0 4px rgba(34, 160, 107, 0.1);
}
.step-dot.failed {
  background: #d14343;
  box-shadow: 0 0 0 4px rgba(209, 67, 67, 0.1);
}
.step-body {
  flex: 1;
  min-width: 0;
}
.step-top {
  display: flex;
  align-items: center;
  gap: 10px;
}
.step-top code {
  font-size: 11px;
  color: #777;
  background: #f3f3fa;
  padding: 2px 6px;
  border-radius: 4px;
}
.step-top span:last-child {
  margin-left: auto;
  color: var(--dc-muted);
  font-size: 11px;
}
.step-body p {
  margin: 6px 0;
  color: #666;
  font-size: 12px;
}
.step-foot {
  display: flex;
  gap: 18px;
  color: #999;
  font-size: 11px;
}
.approval {
  background: #fff9ee;
  border-color: #f5dfb8;
}
.approval-actions {
  display: flex;
  justify-content: flex-end;
  gap: 10px;
  margin-top: 12px;
}
.result-box {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 12px;
}
.result-summary {
  display: flex;
  flex-direction: column;
  gap: 6px;
  font-size: 13px;
}
.error-box {
  padding: 12px 14px;
  background: #fff1f1;
  color: #b42318;
  border-radius: 10px;
  font-size: 13px;
}
.recent {
  margin-top: 18px;
  margin-bottom: 0;
}
.recent-row {
  display: grid;
  grid-template-columns: 1fr auto 1.2fr;
  gap: 10px;
  align-items: center;
  padding: 8px 0;
  border-bottom: 1px solid #f0f0f6;
  cursor: pointer;
  font-size: 12px;
}
.recent-row:last-child {
  border-bottom: 0;
}
.recent-row > span:last-child {
  color: var(--dc-muted);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
@media (max-width: 1000px) {
  .agent-grid {
    grid-template-columns: 1fr;
  }
}
</style>
