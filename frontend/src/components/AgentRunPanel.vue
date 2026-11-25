<template>
  <div class="agent-panel" v-loading="loading">
    <template v-if="run">
      <div class="agent-head">
        <div class="agent-title">
          <span class="agent-orb"><el-icon><Cpu /></el-icon></span>
          <div>
            <b>Agent 执行轨迹</b>
            <p>动态计划 · 工具调用 · 观察重规划</p>
          </div>
        </div>
        <div class="agent-stats">
          <span class="agent-chip" :class="statusClass(run.status)">{{ statusLabel(run.status) }}</span>
          <span class="agent-metric"><b>{{ run.stepCount || 0 }}</b> 步</span>
          <span class="agent-metric"><b>{{ tokenText }}</b> 预算</span>
        </div>
      </div>

      <div v-if="plan" class="agent-plan">
        <div class="plan-label"><el-icon><MagicStick /></el-icon> Planner 计划</div>
        <p>{{ plan.rationale || '按模板特征选择校验工具。' }}</p>
        <div class="plan-tools">
          <span v-for="(tool, idx) in plan.tools || []" :key="tool" class="plan-tool">
            <i>{{ idx + 1 }}</i>{{ tool }}
          </span>
        </div>
      </div>

      <div class="agent-timeline">
        <div v-for="step in run.steps || []" :key="step.seq" class="agent-step">
          <div class="step-rail">
            <span class="step-dot" :class="step.status?.toLowerCase()">
              <el-icon v-if="step.status === 'SUCCESS'"><Check /></el-icon>
              <el-icon v-else><Close /></el-icon>
            </span>
            <span class="step-line"></span>
          </div>
          <div class="step-body">
            <div class="step-head">
              <b>{{ step.title || step.toolName }}</b>
              <span class="step-tool">{{ step.toolName }}</span>
              <span class="step-time">{{ formatMs(step.durationMs) }}</span>
            </div>
            <p>{{ step.outputSummary || step.inputSummary || '已执行' }}</p>
            <div class="step-meta">
              <span>{{ step.diffCount || 0 }} 条差异</span>
              <span>~{{ step.estimatedTokens || 0 }} tokens</span>
            </div>
          </div>
        </div>
        <div v-if="!(run.steps || []).length" class="agent-empty">暂无工具调用记录</div>
      </div>

      <div v-if="approvalMode" class="approval-box">
        <div class="approval-head">
          <el-icon><WarningFilled /></el-icon>
          <div>
            <b>需要人工确认</b>
            <p>{{ run.approvalReason || '本次结果达到审批阈值，差异暂未写入正式结果。' }}</p>
          </div>
        </div>
        <el-input
          v-model="comment"
          type="textarea"
          :rows="2"
          maxlength="500"
          show-word-limit
          placeholder="审批备注（拒绝时建议填写原因）"
        />
        <div class="approval-actions">
          <el-button :loading="submitting === 'reject'" @click="submit(false)">拒绝并终止</el-button>
          <el-button type="primary" :loading="submitting === 'approve'" @click="submit(true)">
            通过并写入结果
          </el-button>
        </div>
      </div>

      <div v-else-if="run.approvalStatus === 'APPROVED'" class="approval-done approved">
        <el-icon><CircleCheckFilled /></el-icon>
        已由人工审批通过{{ run.approvalComment ? `：${run.approvalComment}` : '' }}
      </div>
      <div v-else-if="run.approvalStatus === 'REJECTED'" class="approval-done rejected">
        <el-icon><CircleCloseFilled /></el-icon>
        人工审批未通过{{ run.approvalComment ? `：${run.approvalComment}` : '' }}
      </div>
    </template>
    <div v-else class="agent-empty">暂无 Agent 运行记录</div>
  </div>
</template>

<script setup>
import { computed, ref } from 'vue'

const props = defineProps({
  run: { type: Object, default: null },
  loading: { type: Boolean, default: false },
  approvalMode: { type: Boolean, default: false }
})
const emit = defineEmits(['approve'])

const comment = ref('')
const submitting = ref('')

const plan = computed(() => props.run?.plan || null)
const tokenText = computed(() => {
  const used = props.run?.tokenUsed || 0
  const budget = props.run?.tokenBudget || 0
  return budget ? `${used}/${budget}` : `${used}`
})

function statusLabel(status) {
  return ({ RUNNING: '运行中', WAITING_APPROVAL: '待审批', COMPLETED: '已完成', FAILED: '已失败' })[status] || status || '未知'
}
function statusClass(status) {
  return String(status || '').toLowerCase()
}
function formatMs(value) {
  if (!value) return '—'
  return value < 1000 ? `${value}ms` : `${(value / 1000).toFixed(1)}s`
}
function submit(approved) {
  if (props.approvalMode) {
    submitting.value = approved ? 'approve' : 'reject'
    emit('approve', { approved, comment: comment.value })
  }
}
function resetSubmitting() {
  submitting.value = ''
}
defineExpose({ resetSubmitting })
</script>

<style scoped>
.agent-panel { padding: 4px 2px; }
.agent-head { display: flex; align-items: flex-start; justify-content: space-between; gap: 14px; }
.agent-title { display: flex; gap: 10px; align-items: center; }
.agent-orb { width: 38px; height: 38px; border-radius: 12px; display: grid; place-items: center; color: #fff; background: linear-gradient(135deg, #5b5bd6, #8b5cf6); box-shadow: 0 8px 20px rgba(91, 91, 214, .28); }
.agent-title b { font-size: 15px; color: var(--dc-ink); }
.agent-title p { margin: 3px 0 0; color: var(--dc-muted); font-size: 12px; }
.agent-stats { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; justify-content: flex-end; }
.agent-chip { font-size: 11px; padding: 4px 9px; border-radius: 999px; background: #eef2ff; color: #4338ca; }
.agent-chip.completed { background: #ecfdf5; color: #0f766e; }
.agent-chip.failed { background: #fef2f2; color: #b91c1c; }
.agent-chip.waiting_approval { background: #fffbeb; color: #b45309; }
.agent-metric { font-size: 11px; color: var(--dc-muted); }
.agent-metric b { color: var(--dc-ink); font-size: 12px; }
.agent-plan { margin-top: 16px; padding: 13px 14px; border-radius: 12px; background: linear-gradient(135deg, #f7f7ff, #fbfaff); border: 1px solid #e9e7ff; }
.plan-label { display: flex; align-items: center; gap: 6px; font-size: 12px; font-weight: 700; color: #5b5bd6; }
.agent-plan p { margin: 7px 0 10px; font-size: 12px; line-height: 1.7; color: #4b5563; }
.plan-tools { display: flex; flex-wrap: wrap; gap: 6px; }
.plan-tool { display: inline-flex; align-items: center; gap: 5px; font-size: 11px; color: #4b5563; background: #fff; border: 1px solid #e5e7f5; border-radius: 7px; padding: 3px 7px; }
.plan-tool i { font-style: normal; width: 15px; height: 15px; border-radius: 50%; display: grid; place-items: center; font-size: 9px; color: #fff; background: #a5a6f6; }
.agent-timeline { margin-top: 18px; }
.agent-step { display: flex; gap: 10px; }
.step-rail { width: 20px; display: flex; flex-direction: column; align-items: center; flex: none; }
.step-dot { width: 18px; height: 18px; border-radius: 50%; display: grid; place-items: center; font-size: 10px; color: #fff; background: #94a3b8; }
.step-dot.success { background: #0f9f8f; }
.step-dot.failed { background: #dc2626; }
.step-line { width: 1px; flex: 1; min-height: 18px; background: #e5e7eb; }
.step-body { padding: 0 0 14px; flex: 1; min-width: 0; }
.step-head { display: flex; align-items: center; gap: 7px; flex-wrap: wrap; }
.step-head b { font-size: 12px; color: var(--dc-ink); }
.step-tool { font-family: ui-monospace, SFMono-Regular, Consolas, monospace; font-size: 10px; color: #7c3aed; background: #f5f3ff; border-radius: 4px; padding: 1px 5px; }
.step-time { margin-left: auto; font-size: 10px; color: var(--dc-muted); }
.step-body p { margin: 3px 0 4px; font-size: 12px; line-height: 1.6; color: #64748b; }
.step-meta { display: flex; gap: 10px; font-size: 10px; color: #94a3b8; }
.agent-empty { padding: 20px; text-align: center; color: var(--dc-muted); font-size: 12px; }
.approval-box { margin-top: 18px; padding: 15px; border: 1px solid #fde68a; border-radius: 12px; background: #fffbeb; }
.approval-head { display: flex; gap: 8px; align-items: flex-start; color: #b45309; }
.approval-head b { font-size: 13px; }
.approval-head p { margin: 3px 0 10px; font-size: 12px; line-height: 1.6; color: #92400e; }
.approval-actions { display: flex; justify-content: flex-end; gap: 8px; margin-top: 10px; }
.approval-done { margin-top: 16px; padding: 11px 13px; border-radius: 10px; font-size: 12px; display: flex; gap: 7px; align-items: center; }
.approval-done.approved { background: #ecfdf5; color: #0f766e; }
.approval-done.rejected { background: #fef2f2; color: #b91c1c; }
</style>
