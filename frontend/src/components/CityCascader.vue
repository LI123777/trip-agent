<template>
  <div ref="rootRef" class="cascader" @keydown.esc="closeMenu">
    <button
      ref="triggerRef"
      type="button"
      class="cascader-trigger"
      :class="{ 'cascader-trigger--open': open, 'cascader-trigger--empty': !modelValue }"
      aria-haspopup="listbox"
      :aria-expanded="open"
      @click="toggleMenu"
    >
      <span class="cascader-trigger__text">
        <template v-if="modelValue">
          <template v-if="selectedProvince && selectedProvince !== modelValue">
            <span class="cascader-trigger__prov">{{ selectedProvince }}</span>
            <span class="cascader-trigger__sep">/</span>
          </template>
          <span>{{ modelValue }}</span>
        </template>
        <template v-else>{{ emptyLabel }}</template>
      </span>

      <span class="cascader-trigger__icons">
        <span
          v-if="modelValue"
          role="button"
          tabindex="0"
          class="cascader-clear"
          title="清除选择"
          aria-label="清除出发城市"
          @click.stop="selectCity('')"
          @keydown.enter.stop.prevent="selectCity('')"
        >
          ✕
        </span>
        <svg
          class="cascader-arrow"
          :class="{ 'cascader-arrow--open': open }"
          width="14"
          height="14"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          stroke-width="2"
          stroke-linecap="round"
          stroke-linejoin="round"
          aria-hidden="true"
        >
          <polyline points="6 9 12 15 18 9" />
        </svg>
      </span>
    </button>

    <div v-if="open" class="cascader-panel" role="dialog" aria-label="选择省市">
      <div class="cascader-head">
        <button
          type="button"
          class="cascader-empty-btn"
          :class="{ 'cascader-empty-btn--active': !modelValue }"
          @click="selectCity('')"
        >
          <span>{{ emptyLabel }}</span>
          <span v-if="!modelValue" class="cascader-check" aria-hidden="true">✓</span>
        </button>
      </div>

      <div class="cascader-columns">
        <!-- 一级菜单：省份 / 直辖市 -->
        <div class="cascader-col cascader-col--prov" role="listbox" aria-label="省份列表">
          <div class="cascader-col__title">省份 / 直辖市</div>
          <div class="cascader-list">
            <button
              v-for="prov in provinceNames"
              :key="prov"
              type="button"
              role="option"
              :aria-selected="activeProvince === prov"
              class="cascader-item"
              :class="{
                'cascader-item--active': activeProvince === prov,
                'cascader-item--selected': selectedProvince === prov,
              }"
              @mouseenter="activeProvince = prov"
              @click="onProvinceClick(prov)"
            >
              <span class="cascader-item__label">{{ prov }}</span>
              <span class="cascader-item__right">
                <span v-if="selectedProvince === prov" class="cascader-dot" aria-hidden="true"></span>
                <span class="cascader-chevron" aria-hidden="true">›</span>
              </span>
            </button>
          </div>
        </div>

        <!-- 二级菜单：对应省份下的城市 -->
        <div class="cascader-col" role="listbox" aria-label="城市列表">
          <div class="cascader-col__title">{{ activeProvince || '城市' }}</div>
          <div class="cascader-list">
            <button
              v-for="cityItem in activeCities"
              :key="cityItem"
              type="button"
              role="option"
              :aria-selected="modelValue === cityItem"
              class="cascader-item"
              :class="{ 'cascader-item--active': modelValue === cityItem }"
              @click="selectCity(cityItem)"
            >
              <span class="cascader-item__label">{{ cityItem }}</span>
              <span v-if="modelValue === cityItem" class="cascader-check" aria-hidden="true">✓</span>
            </button>
            <div v-if="!activeCities.length" class="cascader-empty-col">请选择左侧省份</div>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'

const props = withDefaults(
  defineProps<{
    modelValue: string
    provinces: Record<string, string[]>
    emptyLabel?: string
  }>(),
  {
    emptyLabel: '不计算路费',
  },
)

const emit = defineEmits<{ 'update:modelValue': [value: string] }>()

const rootRef = ref<HTMLElement | null>(null)
const triggerRef = ref<HTMLButtonElement | null>(null)
const open = ref(false)
const activeProvince = ref('')

const provinceNames = computed(() => Object.keys(props.provinces))

/** 根据当前已选城市反查所属省份，用于回显“省 / 市”及打开菜单时自动定位。 */
const selectedProvince = computed(() => {
  if (!props.modelValue) return ''
  return provinceNames.value.find((prov) => (props.provinces[prov] ?? []).includes(props.modelValue)) ?? ''
})

const activeCities = computed(() => (activeProvince.value ? props.provinces[activeProvince.value] ?? [] : []))

/** 切换二级联动面板显隐，打开时自动定位到已选省份或首个省份。 */
function toggleMenu() {
  if (open.value) {
    open.value = false
    return
  }
  activeProvince.value = selectedProvince.value || provinceNames.value[0] || ''
  open.value = true
}

function closeMenu() {
  if (!open.value) return
  open.value = false
  triggerRef.value?.focus()
}

/** 点击省份时激活右侧二级城市列表；直辖市/特区（仅含同名单一城市）也保留二级列表清晰展示。 */
function onProvinceClick(prov: string) {
  activeProvince.value = prov
}

/** 选定城市（或清空）后回传父组件并收起下拉面板。 */
function selectCity(value: string) {
  emit('update:modelValue', value)
  open.value = false
}

function onDocumentClick(event: MouseEvent) {
  if (!open.value || !rootRef.value) return
  if (!rootRef.value.contains(event.target as Node)) {
    open.value = false
  }
}

watch(
  () => [props.modelValue, provinceNames.value.length] as const,
  () => {
    if (selectedProvince.value) {
      activeProvince.value = selectedProvince.value
    } else if (!activeProvince.value && provinceNames.value.length) {
      activeProvince.value = provinceNames.value[0]
    }
  },
)

onMounted(() => {
  document.addEventListener('mousedown', onDocumentClick)
})

onBeforeUnmount(() => {
  document.removeEventListener('mousedown', onDocumentClick)
})
</script>

<style scoped>
.cascader {
  position: relative;
  width: 100%;
}

.cascader-trigger {
  width: 100%;
  height: 42px;
  padding: 0 12px 0 14px;
  border: 1px solid var(--border-default);
  border-radius: var(--radius-md);
  background: var(--bg-input);
  color: var(--text-primary);
  font-size: var(--text-body);
  font-family: inherit;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  text-align: left;
  cursor: pointer;
  outline: none;
  transition: border-color 0.16s ease, box-shadow 0.16s ease, background-color 0.16s ease;
}

.cascader-trigger:hover {
  border-color: var(--border-strong);
}

.cascader-trigger:focus-visible,
.cascader-trigger--open {
  border-color: var(--color-accent);
  box-shadow: var(--focus-ring);
}

.cascader-trigger--empty {
  color: var(--text-secondary);
}

.cascader-trigger__text {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.cascader-trigger__prov {
  color: var(--text-secondary);
}

.cascader-trigger__sep {
  color: var(--text-muted);
  font-size: 12px;
}

.cascader-trigger__icons {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  flex-shrink: 0;
  color: var(--text-muted);
}

.cascader-clear {
  width: 18px;
  height: 18px;
  border-radius: 50%;
  display: grid;
  place-items: center;
  font-size: 10px;
  color: var(--text-muted);
  background: var(--bg-subtle);
  transition: background-color 0.14s ease, color 0.14s ease;
}

.cascader-clear:hover {
  background: var(--border-default);
  color: var(--text-primary);
}

.cascader-arrow {
  transition: transform 0.16s ease;
}

.cascader-arrow--open {
  transform: rotate(180deg);
}

.cascader-panel {
  position: absolute;
  top: calc(100% + 6px);
  left: 0;
  z-index: 60;
  width: 344px;
  max-width: calc(100vw - 48px);
  background: var(--bg-surface);
  border: 1px solid var(--border-default);
  border-radius: 14px;
  box-shadow: var(--shadow-elevated);
  overflow: hidden;
}

.cascader-head {
  padding: 8px;
  border-bottom: 1px solid var(--border-subtle);
  background: var(--bg-subtle);
}

.cascader-empty-btn {
  width: 100%;
  padding: 7px 10px;
  border: 1px solid transparent;
  border-radius: var(--radius-sm);
  background: transparent;
  color: var(--text-secondary);
  font-size: 13px;
  font-family: inherit;
  display: flex;
  align-items: center;
  justify-content: space-between;
  cursor: pointer;
  transition: background-color 0.14s ease, color 0.14s ease;
}

.cascader-empty-btn:hover {
  background: var(--bg-surface-hover);
  color: var(--text-primary);
}

.cascader-empty-btn--active {
  background: var(--color-accent-soft);
  border-color: var(--color-accent-border);
  color: var(--color-accent);
  font-weight: 600;
}

.cascader-columns {
  display: grid;
  grid-template-columns: 1fr 1fr;
  height: 268px;
}

.cascader-col {
  display: flex;
  flex-direction: column;
  min-width: 0;
  min-height: 0;
}

.cascader-col--prov {
  border-right: 1px solid var(--border-subtle);
  background: var(--bg-subtle);
}

.cascader-col__title {
  padding: 8px 12px 6px;
  font-size: 11px;
  font-weight: 600;
  color: var(--text-muted);
  border-bottom: 1px solid var(--border-subtle);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.cascader-list {
  flex: 1;
  overflow-y: auto;
  padding: 6px;
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.cascader-item {
  width: 100%;
  padding: 7px 10px;
  border: none;
  border-radius: var(--radius-sm);
  background: transparent;
  color: var(--text-secondary);
  font-size: 13px;
  font-family: inherit;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 6px;
  text-align: left;
  cursor: pointer;
  transition: background-color 0.14s ease, color 0.14s ease;
}

.cascader-item:hover {
  background: var(--bg-surface-hover);
  color: var(--text-primary);
}

.cascader-item--selected {
  color: var(--text-primary);
  font-weight: 500;
}

.cascader-item--active {
  background: var(--color-accent-soft);
  color: var(--color-accent);
  font-weight: 600;
}

.cascader-item__label {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.cascader-item__right {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  flex-shrink: 0;
}

.cascader-dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: var(--color-accent);
}

.cascader-chevron {
  font-size: 14px;
  line-height: 1;
  color: var(--text-muted);
}

.cascader-item--active .cascader-chevron {
  color: var(--color-accent);
}

.cascader-check {
  font-size: 12px;
  font-weight: 700;
  color: var(--color-accent);
  flex-shrink: 0;
}

.cascader-empty-col {
  padding: 24px 10px;
  text-align: center;
  font-size: 12px;
  color: var(--text-muted);
}
</style>
