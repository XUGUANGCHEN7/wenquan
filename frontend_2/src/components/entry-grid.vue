<script setup>
defineProps({
  items: { type: Array, default: () => [] },
  columns: { type: Number, default: 4 },
})
const emit = defineEmits(["select"])
</script>

<template>
  <view class="entry-grid" :style="{ gridTemplateColumns: `repeat(${columns}, minmax(0, 1fr))` }">
    <button
      v-for="item in items"
      :key="item.key"
      class="entry-item"
      hover-class="entry-item-pressed"
      @tap="emit('select', item.key)"
    >
      <view class="entry-icon" :class="'entry-icon--' + item.icon">
        <wd-icon :name="item.icon" size="42rpx" />
      </view>
      <text>{{ item.label }}</text>
    </button>
  </view>
</template>

<style scoped>
.entry-grid { display: grid; gap: 8rpx; margin-top: 26rpx; }
.entry-item {
  min-width: 0;
  margin: 0;
  padding: 8rpx 0;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 14rpx;
  border-radius: 16rpx;
  background: transparent;
  color: var(--sn-ink);
  font-size: 21rpx;
  line-height: 1.5;
}
.entry-item::after { border: 0; }
.entry-icon {
  display: flex;
  justify-content: center;
  align-items: center;
  width: 70rpx;
  height: 70rpx;
  border-radius: 22rpx;
  color: var(--sn-green);
  background: var(--sn-green-mist);
}
.entry-icon--plus-circle,
.entry-icon--rotate-left {
  color: #246b61;
  background: #f0f3eb;
}
.entry-item-pressed { background: #f2f4ec; }
</style>
