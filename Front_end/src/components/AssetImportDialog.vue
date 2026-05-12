<template>
  <el-dialog
    v-model="visible"
    width="80vw"
    :close-on-click-modal="false"
    append-to-body
    class="asset-import-dialog"
    align-center
    @closed="onClosed"
  >
    <el-steps :active="stepIndex" finish-status="success" align-center class="import-steps">
      <el-step title="上传文件" />
      <el-step title="列映射" />
      <el-step title="数据预览" />
      <el-step title="导入结果" />
    </el-steps>

    <!-- ============ Step 1: 上传 ============ -->
    <div v-if="step === 'upload'" class="step-body">
      <el-upload
        class="upload-dropzone"
        drag
        :auto-upload="false"
        :show-file-list="false"
        accept=".xlsx,.csv"
        :on-change="onPickFile"
      >
        <div class="dropzone-inner">
          <div class="dropzone-icon">
            <svg viewBox="0 0 1024 1024" width="56" height="56" aria-hidden="true">
              <path fill="currentColor" d="M512 64a32 32 0 0 1 32 32v517.4l140.7-140.7a32 32 0 1 1 45.3 45.3L534.6 726a32 32 0 0 1-45.2 0L294 530.6a32 32 0 1 1 45.2-45.2L480 626V96a32 32 0 0 1 32-32z m352 768a32 32 0 0 1 0 64H160a32 32 0 0 1 0-64h704z"/>
            </svg>
          </div>
          <div class="dropzone-title">点击或拖拽 Excel / CSV 文件到此处</div>
          <div class="dropzone-sub">
            支持 .xlsx / .csv，单文件不超过 50 MB（旧版 .xls 请先另存为 .xlsx）
          </div>
          <div v-if="parsing" class="parsing-tip">
            <el-icon class="is-loading"><Loading /></el-icon>
            正在解析并请求大模型识别字段映射 …
          </div>
        </div>
      </el-upload>
    </div>

    <!-- ============ Step 2: 列映射 ============ -->
    <div v-else-if="step === 'mapping'" class="step-body mapping-body">
      <!-- 表头行识别信息条 -->
      <div class="header-row-bar">
        <div class="hr-left">
          <span class="hr-label">表头行：</span>
          <span class="hr-row">第 <b>{{ headerRow }}</b> 行</span>
          <el-tag
            :type="parseRes.header_auto_detected ? 'success' : 'info'"
            size="small"
            effect="plain"
            class="hr-tag"
          >
            {{ parseRes.header_auto_detected ? '自动识别' : '手动指定' }}
          </el-tag>
        </div>
        <el-button
          size="small"
          link
          class="hr-switch-btn"
          @click="headerPickerVisible = !headerPickerVisible"
        >
          {{ headerPickerVisible ? '收起' : '识别错了？切换表头行' }}
        </el-button>
      </div>

      <!-- 表头行选择器：展示顶部预览供用户点选 -->
      <div v-if="headerPickerVisible && topRowsPreview.length" class="header-picker">
        <div class="hp-tip">
          下方是文件顶部 {{ topRowsPreview.length }} 行的预览，<b>点击行号</b>把该行设为表头：
        </div>
        <div class="hp-table-wrap">
          <table class="hp-table">
            <tbody>
              <tr
                v-for="(row, idx) in topRowsPreview"
                :key="idx"
                :class="{ 'is-current': idx + 1 === headerRow }"
                @click="onPickHeaderRow(idx + 1)"
              >
                <td class="hp-rownum">
                  第 {{ idx + 1 }} 行
                  <span v-if="idx + 1 === headerRow" class="hp-cur">当前</span>
                </td>
                <td
                  v-for="(cell, j) in row.slice(0, 12)"
                  :key="j"
                  :title="cell || ''"
                  class="hp-cell"
                >{{ cell ?? '' }}</td>
                <td v-if="row.length > 12" class="hp-more">… 还有 {{ row.length - 12 }} 列</td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>

      <div class="step-summary">
        <span>共识别到 <b>{{ headers.length }}</b> 个列</span>
        <el-tag v-if="parseRes.llm_used" type="success" effect="plain" size="small" class="ai-tag">
          AI 智能映射
        </el-tag>
        <el-tag v-else type="warning" effect="plain" size="small" class="ai-tag">
          规则兜底映射
        </el-tag>
        <span class="muted">未匹配的列将被忽略，不会进入数据库</span>
      </div>

      <el-table :data="mappingTable" border size="small" class="mapping-table">
        <el-table-column prop="original" label="Excel 原列名" min-width="200">
          <template #default="{ row }">
            <span class="mono">{{ row.original }}</span>
          </template>
        </el-table-column>
        <el-table-column label="样本数据" min-width="280">
          <template #default="{ row }">
            <span class="sample-text">{{ row.sample || '—' }}</span>
          </template>
        </el-table-column>
        <el-table-column label="映射到系统字段" width="280">
          <template #default="{ row }">
            <el-select
              v-model="mapping[row.original]"
              clearable
              placeholder="不导入此列"
              size="small"
              style="width: 100%"
            >
              <el-option
                v-for="f in fieldDict"
                :key="f.key"
                :label="`${f.label}（${f.key}）`"
                :value="f.key"
              />
            </el-select>
          </template>
        </el-table-column>
      </el-table>
    </div>

    <!-- ============ Step 3: 数据预览 ============ -->
    <div v-else-if="step === 'preview'" class="step-body preview-body">
      <div class="preview-notice">
        <span class="notice-dot" />
        资产编号将由平台按
        <b>「机构 - 大类 - 年份 - 流水」</b>
        规则自动生成，Excel 里的编号会被忽略，无需手工填写
      </div>

      <div class="step-summary preview-summary">
        <span>共 <b>{{ rows.length }}</b> 行</span>
        <span class="ok">可入库 <b>{{ selectableCount }}</b></span>
        <span class="warn">含警告 <b>{{ parseRes.warning_count }}</b></span>
        <span class="err">含错误 <b>{{ parseRes.error_count }}</b></span>
        <span class="selected">已勾选 <b>{{ selectedRows.length }}</b></span>
        <el-button
          type="primary"
          size="small"
          plain
          :icon="MagicStick"
          :loading="aiFilling"
          :disabled="errorRows.length === 0 && warningRows.length === 0"
          class="ai-fill-btn"
          @click="onAiFill"
        >
          AI 一键补全{{ errorRows.length || warningRows.length
            ? `（${errorRows.length || warningRows.length} 行）`
            : '' }}
        </el-button>
        <span class="muted">绿色行可入库，黄色行有警告（可入库），红色行需先修复；点击右侧校验标签可直接修正</span>
      </div>

      <el-table
        :data="rows"
        border
        size="small"
        class="preview-table"
        height="calc(70vh - 240px)"
        :row-class-name="rowClass"
        @selection-change="onSelectionChange"
        ref="previewTableRef"
      >
        <el-table-column type="selection" width="44" :selectable="isRowSelectable" />
        <el-table-column label="#" width="56" align="center">
          <template #default="{ row }">
            <span class="row-index">{{ row.row_index }}</span>
          </template>
        </el-table-column>
        <el-table-column
          v-for="f in previewColumns"
          :key="f.key"
          :label="f.label"
          :min-width="columnWidth(f.key)"
        >
          <template #default="{ row, $index }">
            <el-input
              v-if="editing.idx === $index && editing.field === f.key"
              v-model="editing.value"
              size="small"
              autofocus
              @blur="commitEdit"
              @keyup.enter="commitEdit"
              @keyup.esc="cancelEdit"
            />
            <span
              v-else
              class="cell-display"
              :class="{ 'is-empty': isEmpty(row.data[f.key]) }"
              @dblclick="startEdit($index, f.key, row.data[f.key])"
              :title="formatCell(row.data[f.key])"
            >
              {{ formatCell(row.data[f.key]) || '—' }}
            </span>
          </template>
        </el-table-column>
        <el-table-column label="校验" width="240">
          <template #default="{ row, $index }">
            <div v-if="!row.issues.length" class="issue-ok">通过</div>
            <div v-else class="issue-list">
              <el-tooltip
                v-for="(it, i) in row.issues"
                :key="i"
                :content="`${it.message}（点击修正）`"
                placement="top"
              >
                <el-tag
                  :type="it.level === 'error' ? 'danger' : 'warning'"
                  size="small"
                  effect="light"
                  class="issue-tag clickable"
                  @click="openFixDialog($index, it)"
                >
                  {{ fieldLabel(it.field) || '整行' }}
                </el-tag>
              </el-tooltip>
            </div>
          </template>
        </el-table-column>
      </el-table>
    </div>

    <!-- ============ Step 4: 结果 ============ -->
    <div v-else-if="step === 'result'" class="step-body result-body">
      <div class="result-card">
        <div class="result-num ok-num">{{ commitRes.success }}</div>
        <div class="result-label">成功入库</div>
      </div>
      <div class="result-card">
        <div class="result-num fail-num">{{ commitRes.failed }}</div>
        <div class="result-label">导入失败</div>
      </div>
      <div v-if="commitRes.failures.length" class="failures-block">
        <div class="failures-title">失败明细</div>
        <el-table :data="commitRes.failures" border size="small" max-height="320">
          <el-table-column type="index" label="#" width="50" />
          <el-table-column prop="asset_code" label="资产编号" width="220" />
          <el-table-column prop="error" label="错误信息" />
        </el-table>
      </div>
    </div>

    <template #footer>
      <div class="dialog-footer" v-if="step !== 'upload'">
        <el-button v-if="step !== 'upload' && step !== 'result'" @click="goBack">
          上一步
        </el-button>
        <el-button
          v-if="step === 'mapping'"
          type="primary"
          @click="goPreview"
        >下一步</el-button>
        <el-button
          v-if="step === 'preview'"
          type="primary"
          :loading="committing"
          :disabled="selectedRows.length === 0"
          @click="onCommit"
        >开始导入（{{ selectedRows.length }} 条）</el-button>
        <el-button
          v-if="step === 'result'"
          type="primary"
          @click="visible = false"
        >完成</el-button>
      </div>
    </template>
  </el-dialog>

  <!-- ============ 单字段修复弹窗 ============ -->
  <el-dialog
    v-model="fixDialog.visible"
    width="440px"
    append-to-body
    align-center
    :close-on-click-modal="false"
    class="fix-field-dialog"
  >
    <template #header>
      <div class="fix-header">
        <span class="fix-title">修正字段</span>
        <span class="fix-sub">{{ fieldLabel(fixDialog.field) }}</span>
      </div>
    </template>

    <div v-if="fixDialog.issueMsg" class="fix-issue">
      <span class="fix-issue-tag">问题</span>
      <span>{{ fixDialog.issueMsg }}</span>
    </div>

    <div class="fix-body">
      <!-- 资产大类下拉 -->
      <el-select
        v-if="fixDialog.field === 'asset_class'"
        v-model="fixDialog.value"
        placeholder="请选择资产大类"
        style="width: 100%"
        @keyup.enter="commitFix"
      >
        <el-option
          v-for="c in assetClasses"
          :key="c.code"
          :label="`${c.code} - ${c.name}`"
          :value="c.code"
        />
      </el-select>

      <!-- 状态下拉 -->
      <el-select
        v-else-if="fixDialog.field === 'status'"
        v-model="fixDialog.value"
        placeholder="请选择状态"
        style="width: 100%"
        @keyup.enter="commitFix"
      >
        <el-option
          v-for="s in STATUS_OPTIONS"
          :key="s"
          :label="s"
          :value="s"
        />
      </el-select>

      <!-- 日期选择 -->
      <el-date-picker
        v-else-if="DATE_FIELDS.has(fixDialog.field)"
        v-model="fixDialog.value"
        type="date"
        value-format="YYYY-MM-DD"
        placeholder="选择日期"
        style="width: 100%"
      />

      <!-- 数字输入 -->
      <el-input-number
        v-else-if="NUMBER_FIELDS.has(fixDialog.field)"
        v-model="fixDialog.value"
        :min="0"
        :precision="2"
        :step="100"
        :controls="false"
        style="width: 100%"
        @keyup.enter="commitFix"
      />

      <!-- 兜底：普通文本 -->
      <el-input
        v-else
        v-model="fixDialog.value"
        :placeholder="`请输入${fieldLabel(fixDialog.field)}`"
        autofocus
        @keyup.enter="commitFix"
      />
    </div>

    <template #footer>
      <div class="dialog-footer">
        <el-button @click="fixDialog.visible = false">取消</el-button>
        <el-button type="primary" @click="commitFix">保存</el-button>
      </div>
    </template>
  </el-dialog>
</template>

<script setup>
import { computed, nextTick, reactive, ref, watch } from 'vue'
import { Loading, MagicStick } from '@element-plus/icons-vue'
import { toast } from '../utils/toast'
import {
  parseImportExcel,
  commitImport,
  aiFillImport,
  listAssetClasses,
} from '../api/assets'

// 系统字段中文标签（issue 弹窗里给用户看的）
const FIELD_LABELS = {
  asset_code: '资产编号',
  asset_class: '资产大类',
  category: '资产分类',
  brand: '品牌',
  model: '型号',
  serial_number: '序列号 / SN',
  specification: '规格配置',
  purchase_date: '购置日期',
  supplier: '供应商',
  price: '采购金额',
  warranty_until: '保修到期日期',
  location: '存放位置',
  owner: '使用人 / 责任人',
  department: '所属部门',
  status: '状态',
  remark: '备注',
}
const STATUS_OPTIONS = ['在用', '闲置', '维修', '报废']
const DATE_FIELDS = new Set(['purchase_date', 'warranty_until'])
const NUMBER_FIELDS = new Set(['price'])

const props = defineProps({
  modelValue: { type: Boolean, default: false },
})
const emit = defineEmits(['update:modelValue', 'imported'])

const visible = ref(props.modelValue)
watch(
  () => props.modelValue,
  (v) => {
    visible.value = v
    if (v) resetAll()
  },
)
watch(visible, (v) => emit('update:modelValue', v))

const step = ref('upload')
const stepIndex = computed(() => {
  return { upload: 0, mapping: 1, preview: 2, result: 3 }[step.value] ?? 0
})

const parsing = ref(false)
const committing = ref(false)
const parseRes = reactive({
  llm_used: false,
  warning_count: 0,
  error_count: 0,
  header_auto_detected: true,
})
const headers = ref([])
const mapping = ref({})
const originalMapping = ref({})
const rows = ref([])
const fieldDict = ref([])
const commitRes = reactive({ success: 0, failed: 0, failures: [] })
const currentFile = ref(null)
const headerRow = ref(1)
const topRowsPreview = ref([])
const headerPickerVisible = ref(false)

const previewTableRef = ref()
const selectedRows = ref([])

// AI 一键补全状态
const aiFilling = ref(false)
const assetClasses = ref([])

// 单字段修复弹窗
const fixDialog = reactive({
  visible: false,
  rowIdx: -1,
  field: '',
  value: null,
  issueMsg: '',
})

const mappingTable = computed(() => {
  if (!headers.value.length) return []
  const firstRow = rows.value[0]
  return headers.value.map((h) => ({
    original: h,
    sample: firstRow ? formatCell(pickRaw(firstRow, h)) : '',
  }))
})

const previewColumns = computed(() => {
  const used = new Set(Object.values(mapping.value).filter(Boolean))
  // asset_code 一律由平台自动生成，预览时不显示也不允许编辑
  return fieldDict.value.filter(
    (f) => used.has(f.key) && f.key !== 'asset_code',
  )
})

const errorRows = computed(() =>
  rows.value.filter((r) => r.issues?.some((i) => i.level === 'error')),
)
const warningRows = computed(() =>
  rows.value.filter(
    (r) =>
      !r.issues?.some((i) => i.level === 'error') &&
      r.issues?.some((i) => i.level === 'warning'),
  ),
)

const selectableCount = computed(() =>
  rows.value.filter(isRowSelectable).length,
)

function pickRaw(row, originalCol) {
  // 预览时我们只保留映射后的 data，原列样本只在 mapping 阶段有用，
  // 这里仅用于映射阶段显示样本，找到对应已映射的字段值即可。
  const target = mapping.value[originalCol]
  if (target) return row.data[target]
  return undefined
}

function resetAll() {
  step.value = 'upload'
  parsing.value = false
  committing.value = false
  aiFilling.value = false
  headers.value = []
  mapping.value = {}
  originalMapping.value = {}
  rows.value = []
  fieldDict.value = []
  selectedRows.value = []
  currentFile.value = null
  headerRow.value = 1
  topRowsPreview.value = []
  headerPickerVisible.value = false
  Object.assign(parseRes, {
    llm_used: false,
    warning_count: 0,
    error_count: 0,
    header_auto_detected: true,
  })
  Object.assign(commitRes, { success: 0, failed: 0, failures: [] })
  editing.idx = -1
  editing.field = ''
  editing.value = ''
  Object.assign(fixDialog, {
    visible: false,
    rowIdx: -1,
    field: '',
    value: null,
    issueMsg: '',
  })
}

async function onPickFile(uploadFile) {
  const raw = uploadFile.raw
  if (!raw) return
  parsing.value = true
  currentFile.value = raw
  try {
    const res = await parseImportExcel(raw)
    applyParseResult(res)
    if (!rows.value.length) {
      toast.warning('没有解析到任何数据行')
      return
    }
    toast.success(
      res.llm_used
        ? `已用百炼模型识别 ${headers.value.length} 列`
        : `已用规则映射识别 ${headers.value.length} 列`,
    )
    // 顺手把资产大类字典拉下来，留给修复弹窗用
    if (!assetClasses.value.length) {
      try {
        assetClasses.value = await listAssetClasses()
      } catch (e) {
        // 拉不到也不致命，下拉退化为空
      }
    }
    step.value = 'mapping'
  } catch (e) {
    // request.js 内已有错误提示
  } finally {
    parsing.value = false
  }
}

function applyParseResult(res) {
  headers.value = res.headers || []
  mapping.value = { ...(res.mapping || {}) }
  originalMapping.value = { ...(res.mapping || {}) }
  rows.value = (res.rows || []).map((r) => ({
    ...r,
    data: { ...(r.data || {}) },
  }))
  fieldDict.value = res.field_dict || []
  parseRes.llm_used = !!res.llm_used
  parseRes.warning_count = res.warning_count || 0
  parseRes.error_count = res.error_count || 0
  parseRes.header_auto_detected = res.header_auto_detected !== false
  headerRow.value = res.header_row || 1
  topRowsPreview.value = Array.isArray(res.top_rows_preview)
    ? res.top_rows_preview
    : []
}

async function onPickHeaderRow(rowIdx) {
  if (!currentFile.value) return
  if (rowIdx === headerRow.value) {
    headerPickerVisible.value = false
    return
  }
  parsing.value = true
  try {
    // 切换表头后映射重新走 LLM/规则识别，不带 mapping
    const res = await parseImportExcel(currentFile.value, null, rowIdx)
    applyParseResult(res)
    toast.success(`已将第 ${rowIdx} 行设为表头并重新识别`)
    headerPickerVisible.value = false
  } finally {
    parsing.value = false
  }
}

function mappingChanged() {
  const a = mapping.value
  const b = originalMapping.value
  const keys = new Set([...Object.keys(a), ...Object.keys(b)])
  for (const k of keys) {
    if ((a[k] || null) !== (b[k] || null)) return true
  }
  return false
}

function goBack() {
  if (step.value === 'mapping') step.value = 'upload'
  else if (step.value === 'preview') step.value = 'mapping'
}

async function goPreview() {
  // 如果用户改过映射，重新调一次后端按新映射规范化数据
  if (mappingChanged() && currentFile.value) {
    parsing.value = true
    try {
      const res = await parseImportExcel(
        currentFile.value,
        mapping.value,
        headerRow.value,
      )
      applyParseResult(res)
      toast.success('已按新映射重新规范化数据')
    } catch (e) {
      // request.js 内已有错误提示
      parsing.value = false
      return
    } finally {
      parsing.value = false
    }
  }
  step.value = 'preview'
  nextTick(() => {
    if (previewTableRef.value) {
      rows.value.forEach((row) => {
        if (isRowSelectable(row)) {
          previewTableRef.value.toggleRowSelection(row, true)
        }
      })
    }
  })
}

function isRowSelectable(row) {
  return !row.issues.some((i) => i.level === 'error')
}

function rowClass({ row }) {
  if (row.issues.some((i) => i.level === 'error')) return 'row-error'
  if (row.issues.some((i) => i.level === 'warning')) return 'row-warning'
  return 'row-ok'
}

function onSelectionChange(rows) {
  selectedRows.value = rows
}

function isEmpty(v) {
  return v === null || v === undefined || v === ''
}

function formatCell(v) {
  if (v === null || v === undefined) return ''
  if (typeof v === 'number') {
    // 价格可能是浮点数，保留 2 位；其他原样
    if (!Number.isInteger(v)) return v.toFixed(2)
    return String(v)
  }
  if (typeof v === 'string' && v.includes('T')) {
    // ISO datetime → 截到日期
    const m = v.match(/^(\d{4}-\d{2}-\d{2})/)
    if (m) return m[1]
  }
  return String(v)
}

function columnWidth(key) {
  const widths = {
    asset_code: 200,
    asset_class: 80,
    category: 120,
    brand: 100,
    model: 160,
    serial_number: 140,
    specification: 200,
    purchase_date: 130,
    supplier: 140,
    price: 110,
    warranty_until: 130,
    location: 120,
    owner: 100,
    department: 120,
    status: 90,
    remark: 200,
  }
  return widths[key] || 140
}

// ============ 单元格双击编辑 ============
const editing = reactive({ idx: -1, field: '', value: '' })

function startEdit(idx, field, val) {
  editing.idx = idx
  editing.field = field
  editing.value = val == null ? '' : String(val)
}

function commitEdit() {
  if (editing.idx < 0) return
  const row = rows.value[editing.idx]
  if (!row) return
  let val = editing.value
  // 简单类型转换
  if (editing.field === 'price') {
    const n = parseFloat(val)
    val = Number.isFinite(n) ? n : null
  } else if (val === '') {
    val = null
  }
  row.data[editing.field] = val
  // 清掉对应字段的 error/warning（用户已经手工改过了）
  row.issues = row.issues.filter((i) => i.field !== editing.field)
  cancelEdit()
}

function cancelEdit() {
  editing.idx = -1
  editing.field = ''
  editing.value = ''
}

// ============ 单字段修复弹窗 ============
function fieldLabel(key) {
  return FIELD_LABELS[key] || key
}

function openFixDialog(rowIdx, issue) {
  const row = rows.value[rowIdx]
  if (!row || !issue?.field) return
  fixDialog.rowIdx = rowIdx
  fixDialog.field = issue.field
  fixDialog.issueMsg = issue.message || ''
  const cur = row.data[issue.field]
  if (cur === null || cur === undefined) {
    fixDialog.value = ''
  } else if (NUMBER_FIELDS.has(issue.field)) {
    fixDialog.value = Number(cur)
  } else if (DATE_FIELDS.has(issue.field) && typeof cur === 'string') {
    const m = cur.match(/^(\d{4}-\d{2}-\d{2})/)
    fixDialog.value = m ? m[1] : cur
  } else {
    fixDialog.value = String(cur)
  }
  fixDialog.visible = true
}

function commitFix() {
  const row = rows.value[fixDialog.rowIdx]
  if (!row) {
    fixDialog.visible = false
    return
  }
  const field = fixDialog.field
  let val = fixDialog.value

  if (val === '' || val == null) {
    val = null
  } else if (NUMBER_FIELDS.has(field)) {
    const n = parseFloat(val)
    val = Number.isFinite(n) ? n : null
  } else if (DATE_FIELDS.has(field)) {
    // el-date-picker 给的是 'YYYY-MM-DD'，统一拼成 ISO
    if (typeof val === 'string' && /^\d{4}-\d{2}-\d{2}$/.test(val)) {
      val = `${val}T00:00:00`
    }
  } else if (typeof val === 'string') {
    val = val.trim() || null
  }

  row.data[field] = val
  // 把对应字段的所有 issue 都清掉
  row.issues = row.issues.filter((i) => i.field !== field)
  fixDialog.visible = false

  if (val !== null) {
    toast.success(`已修正「${fieldLabel(field)}」`)
  }
}

// ============ AI 一键补全 ============
async function onAiFill() {
  // 优先补错误行；没有错误时再尝试警告行；都没有就跳过
  let targets = errorRows.value
  if (!targets.length) targets = warningRows.value
  if (!targets.length) {
    toast.info('当前没有需要补全的行')
    return
  }
  aiFilling.value = true
  try {
    const payload = targets.map((r) => ({
      row_index: r.row_index,
      data: { ...r.data },
    }))
    const res = await aiFillImport(payload, true)
    const updated = res?.rows || []
    if (!updated.length) {
      toast.warning('AI 没有返回任何补全结果')
      return
    }
    // 用 row_index 回填到 rows
    const byIdx = new Map(updated.map((u) => [u.row_index, u]))
    rows.value = rows.value.map((r) => {
      const u = byIdx.get(r.row_index)
      if (!u) return r
      return { ...r, data: { ...(u.data || {}) }, issues: u.issues || [] }
    })
    parseRes.error_count = res.error_count ?? parseRes.error_count
    parseRes.warning_count = res.warning_count ?? parseRes.warning_count

    // 重新勾选可入库行
    await nextTick()
    if (previewTableRef.value) {
      previewTableRef.value.clearSelection()
      rows.value.forEach((row) => {
        if (isRowSelectable(row)) {
          previewTableRef.value.toggleRowSelection(row, true)
        }
      })
    }
    toast.success(
      `AI 补全完成：参考 ${res.used_samples || 0} 条前置资产，` +
        `处理 ${updated.length} 行`,
    )
  } catch (e) {
    // request.js 已有错误提示
  } finally {
    aiFilling.value = false
  }
}

// ============ 提交 ============
async function onCommit() {
  if (!selectedRows.value.length) {
    toast.warning('请至少勾选一行')
    return
  }
  committing.value = true
  try {
    const payloadRows = selectedRows.value.map((r) => {
      const d = { ...r.data }
      // asset_code 一律由后端按平台规则生成，前端不带过去（即使 Excel 里有也忽略）
      delete d.asset_code
      Object.keys(d).forEach((k) => {
        if (d[k] === '') d[k] = null
      })
      return d
    })
    const res = await commitImport(payloadRows)
    commitRes.success = res.success
    commitRes.failed = res.failed
    commitRes.failures = res.failures || []
    step.value = 'result'
    if (res.success > 0) emit('imported')
    if (res.failed === 0) {
      toast.success(`已成功导入 ${res.success} 条`)
    } else if (res.success === 0) {
      toast.error(`全部 ${res.failed} 条均导入失败`)
    } else {
      toast.warning(`成功 ${res.success} 条，失败 ${res.failed} 条`)
    }
  } finally {
    committing.value = false
  }
}

function onClosed() {
  resetAll()
}
</script>

<style scoped>
.import-header {
  display: flex;
  align-items: baseline;
  gap: 12px;
}
.import-title {
  font-size: 18px;
  font-weight: 700;
  color: #5a4730;
  letter-spacing: 1px;
}
.import-sub {
  font-size: 12px;
  color: #b9a78a;
}

.asset-import-dialog :deep(.el-dialog) {
  border-radius: 14px;
  overflow: hidden;
  min-width: 1000px;
  max-width: 1500px;
  max-height: 92vh;
  display: flex;
  flex-direction: column;
}
.asset-import-dialog :deep(.el-dialog__body) {
  padding: 8px 28px 12px;
  flex: 1;
  min-height: 0;
  overflow-y: auto;
}

.import-steps {
  margin: 12px 0 18px;
}

.step-body {
  padding: 4px 0 16px;
  min-height: 320px;
}

/* ===== Step 1 ===== */
.upload-dropzone :deep(.el-upload-dragger) {
  height: 240px;
  border: 1.5px dashed #d4b89a;
  border-radius: 12px;
  background: #fffdf8;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 0;
}
.upload-dropzone :deep(.el-upload-dragger:hover) {
  border-color: #8a7355;
  background: #fff9ec;
}
.dropzone-inner {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 10px;
  padding: 24px;
}

/* ===== 上传图标：呼吸 + hover 跳动 + 点击按下 ===== */
.dropzone-icon {
  color: #c5a47e;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 80px;
  height: 80px;
  border-radius: 50%;
  background: radial-gradient(
    circle at 50% 50%,
    rgba(197, 164, 126, 0.18) 0%,
    rgba(197, 164, 126, 0.02) 70%
  );
  transition:
    transform 0.32s cubic-bezier(0.22, 1, 0.36, 1),
    color 0.32s ease,
    background 0.32s ease,
    box-shadow 0.32s ease;
  animation: dropzone-icon-breath 3.4s ease-in-out infinite;
  will-change: transform;
}
.dropzone-icon svg {
  transition:
    transform 0.32s cubic-bezier(0.22, 1, 0.36, 1),
    filter 0.32s ease;
}
.upload-dropzone:hover .dropzone-icon,
.upload-dropzone :deep(.el-upload-dragger):hover .dropzone-icon {
  color: #8a7355;
  background: radial-gradient(
    circle at 50% 50%,
    rgba(197, 164, 126, 0.28) 0%,
    rgba(197, 164, 126, 0.04) 70%
  );
  box-shadow: 0 8px 22px rgba(138, 115, 85, 0.18);
  transform: translateY(-2px);
  animation: none;
}
.upload-dropzone:hover .dropzone-icon svg,
.upload-dropzone :deep(.el-upload-dragger):hover .dropzone-icon svg {
  transform: scale(1.12);
  filter: drop-shadow(0 4px 8px rgba(138, 115, 85, 0.25));
}
.upload-dropzone:active .dropzone-icon,
.upload-dropzone :deep(.el-upload-dragger):active .dropzone-icon {
  transform: translateY(0) scale(0.94);
  transition-duration: 0.1s;
  animation: none;
}
.upload-dropzone:active .dropzone-icon svg,
.upload-dropzone :deep(.el-upload-dragger):active .dropzone-icon svg {
  transform: scale(0.92);
  transition-duration: 0.1s;
}

/* 拖拽悬停态：el-upload 在拖入时会加 .is-drag-over（不同版本可能是 .el-upload-dragger.is-dragover），双保险都写 */
.upload-dropzone :deep(.el-upload-dragger.is-dragover) .dropzone-icon,
.upload-dropzone :deep(.is-dragover) .dropzone-icon {
  color: #8a7355;
  transform: scale(1.06);
  animation: none;
}

@keyframes dropzone-icon-breath {
  0%, 100% {
    transform: translateY(0);
  }
  50% {
    transform: translateY(-3px);
  }
}

.dropzone-title {
  font-size: 16px;
  font-weight: 600;
  color: #5a4730;
}
.dropzone-sub {
  font-size: 12.5px;
  color: #a89c84;
}
.parsing-tip {
  margin-top: 14px;
  color: #8a7355;
  display: inline-flex;
  align-items: center;
  gap: 8px;
  font-size: 13px;
}
.tip-box {
  margin-top: 18px;
  padding: 14px 18px;
  background: #faf4e9;
  border: 1px solid #ecdfc9;
  border-radius: 10px;
  color: #6e5a40;
  font-size: 13px;
}
.tip-title {
  font-weight: 700;
  margin-bottom: 6px;
  color: #5a4730;
}
.tip-box ul {
  margin: 0;
  padding-left: 18px;
  line-height: 1.8;
}
.tip-box em {
  font-style: normal;
  color: #8a7355;
  font-weight: 600;
}

/* ===== Step 2: 表头行识别 ===== */
.header-row-bar {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 12px;
  padding: 10px 14px;
  background: #faf4e9;
  border: 1px solid #ecdfc9;
  border-radius: 8px;
}
.hr-left {
  display: inline-flex;
  align-items: center;
  gap: 10px;
  font-size: 13.5px;
  color: #6e5a40;
}
.hr-label {
  color: #8a7355;
}
.hr-row b {
  color: #5a4730;
  margin: 0 2px;
}
.hr-tag {
  font-weight: 600;
}
.hr-switch-btn {
  color: #8a7355 !important;
  font-weight: 600;
}
.hr-switch-btn:hover {
  color: #5a4730 !important;
}
.header-picker {
  margin-bottom: 12px;
  padding: 12px 14px;
  background: #fffdf8;
  border: 1px dashed #d4b89a;
  border-radius: 8px;
}
.hp-tip {
  margin-bottom: 8px;
  color: #6e5a40;
  font-size: 13px;
}
.hp-tip b {
  color: #5a4730;
}
.hp-table-wrap {
  max-height: 240px;
  overflow: auto;
}
.hp-table {
  width: 100%;
  border-collapse: collapse;
  font-size: 12.5px;
}
.hp-table tr {
  cursor: pointer;
  transition: background 0.12s ease;
}
.hp-table tr:hover {
  background: #fff4dc;
}
.hp-table tr.is-current {
  background: #fff4dc;
}
.hp-table tr.is-current .hp-rownum {
  color: #5a4730;
  font-weight: 700;
}
.hp-table td {
  padding: 6px 8px;
  border-bottom: 1px solid #f3ece0;
  color: #1a1a1a;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  max-width: 180px;
}
.hp-rownum {
  width: 90px;
  color: #8a7355;
  font-weight: 600;
  white-space: nowrap;
}
.hp-cur {
  margin-left: 6px;
  font-size: 11px;
  padding: 1px 6px;
  border-radius: 8px;
  background: #c5a47e;
  color: #fff;
}
.hp-cell {
  color: #4a4a4a;
}
.hp-more {
  color: #b9a78a;
  font-style: italic;
  white-space: nowrap;
}

/* ===== Step 2: 列映射表 ===== */
.mapping-body .step-summary,
.preview-summary {
  display: flex;
  align-items: center;
  gap: 18px;
  margin-bottom: 12px;
  color: #6e5a40;
  font-size: 13.5px;
}
.muted {
  color: #b9a78a;
  font-size: 12.5px;
}
.ai-tag {
  font-weight: 600;
}
.mapping-table {
  border-radius: 8px;
  overflow: hidden;
}
.mapping-table :deep(thead th) {
  background-color: #faf4e9 !important;
  color: #8a7355 !important;
}
.mono {
  font-family: 'Consolas', 'Menlo', 'Courier New', monospace;
  color: #1a1a1a;
}
.sample-text {
  color: #6e5a40;
}

/* ===== Step 3 ===== */
.preview-body {
  display: flex;
  flex-direction: column;
}
.preview-summary .ok b { color: #34c77b; }
.preview-summary .warn b { color: #f4a340; }
.preview-summary .err b { color: #ef665b; }
.preview-summary .selected b { color: #8a7355; }
.preview-table {
  border-radius: 8px;
}
.preview-table :deep(thead th) {
  background-color: #faf4e9 !important;
  color: #8a7355 !important;
}
.preview-table :deep(.row-error) {
  background: #fdebec !important;
}
.preview-table :deep(.row-warning) {
  background: #fff7e6 !important;
}
.preview-table :deep(.row-ok) {
  background: #ffffff;
}
.row-index {
  color: #b9a78a;
  font-size: 12px;
}
.cell-display {
  display: inline-block;
  width: 100%;
  cursor: text;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.cell-display.is-empty {
  color: #c9bba0;
}
.issue-ok {
  color: #34c77b;
  font-size: 12px;
}
.issue-list {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
}
.issue-tag {
  cursor: help;
}
.issue-tag.clickable {
  cursor: pointer;
  transition: transform 0.12s ease, box-shadow 0.12s ease;
}
.issue-tag.clickable:hover {
  transform: translateY(-1px);
  box-shadow: 0 2px 6px rgba(0, 0, 0, 0.08);
}

/* 预览顶部提示条 */
.preview-notice {
  margin-bottom: 10px;
  padding: 9px 14px;
  border-radius: 8px;
  background: #fff4dc;
  border: 1px solid #f0d99a;
  color: #6e5a40;
  font-size: 13px;
  display: flex;
  align-items: center;
  gap: 10px;
}
.preview-notice b {
  color: #5a4730;
  margin: 0 2px;
}
.notice-dot {
  display: inline-block;
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: #c5a47e;
  flex: 0 0 8px;
}

/* AI 一键补全按钮 */
.ai-fill-btn {
  margin-left: auto;
}
.ai-fill-btn :deep(.el-icon) {
  color: #c5a47e;
}

/* ===== Step 4 ===== */
.result-body {
  display: flex;
  flex-wrap: wrap;
  gap: 20px;
  padding: 24px 0;
}
.result-card {
  flex: 0 0 200px;
  padding: 22px;
  border-radius: 12px;
  background: #faf4e9;
  border: 1px solid #ecdfc9;
  text-align: center;
}
.result-num {
  font-size: 40px;
  font-weight: 700;
  line-height: 1.1;
  color: #5a4730;
}
.result-num.ok-num { color: #34c77b; }
.result-num.fail-num { color: #ef665b; }
.result-label {
  margin-top: 6px;
  color: #8a7355;
  font-size: 13.5px;
}
.failures-block {
  flex: 1 1 100%;
  margin-top: 8px;
}
.failures-title {
  font-weight: 700;
  color: #5a4730;
  margin-bottom: 8px;
}

.dialog-footer {
  display: flex;
  justify-content: flex-end;
  gap: 10px;
}

/* ===== 单字段修复弹窗 ===== */
.fix-field-dialog :deep(.el-dialog) {
  border-radius: 12px;
}
.fix-header {
  display: flex;
  align-items: baseline;
  gap: 10px;
}
.fix-title {
  font-size: 16px;
  font-weight: 700;
  color: #5a4730;
}
.fix-sub {
  font-size: 13px;
  color: #c5a47e;
}
.fix-issue {
  display: flex;
  align-items: flex-start;
  gap: 8px;
  margin-bottom: 14px;
  padding: 8px 10px;
  background: #fff7e6;
  border: 1px solid #f0d99a;
  border-radius: 6px;
  color: #6e5a40;
  font-size: 12.5px;
  line-height: 1.5;
}
.fix-issue-tag {
  flex: 0 0 auto;
  background: #c5a47e;
  color: #fff;
  font-size: 11px;
  padding: 1px 6px;
  border-radius: 4px;
  font-weight: 600;
}
.fix-body {
  padding: 4px 0;
}
</style>
