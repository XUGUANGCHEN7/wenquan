<script setup>
defineProps({
  profile: { type: Object, default: null },
})

const emit = defineEmits(["action"])
</script>

<template>
  <view class="member-guide">
    <view class="guide-copy">
      <text class="guide-title sn-serif">注册享丰富会员权益</text>
      <text class="guide-subtitle">立即加入，享受专属温泉礼遇</text>
    </view>

    <button class="guide-button" hover-class="guide-button--pressed" @tap="emit('action')">
      {{ profile ? '会员中心' : '成为会员' }}
    </button>
  </view>
</template>

<style scoped>
.member-guide {
  margin-bottom: 24rpx;
  padding: 23rpx 25rpx;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16rpx;
  overflow: hidden;
  border: 1px solid #e8dcc4;
  border-radius: 25rpx;
  background: linear-gradient(115deg, #fffaf0, #f3e9d5);
  box-shadow: none;
}

.guide-copy {
  min-width: 0;
}

.guide-title,
.guide-subtitle {
  display: block;
}

.guide-title {
  color: var(--sn-ink);
  font-size: 31rpx;
  font-weight: 600;
  line-height: 1.35;
}

.guide-subtitle {
  margin-top: 7rpx;
  color: var(--sn-muted);
  font-size: 20rpx;
  line-height: 1.5;
}

.guide-button {
  flex: none;
  display: flex;
  align-items: center;
  min-height: 60rpx;
  margin: 0;
  padding: 0 23rpx;
  border-radius: 30rpx;
  color: #fff;
  background: var(--sn-green);
  font-size: 23rpx;
  font-weight: 600;
}

.guide-button--pressed {
  background: var(--sn-green-deep);
}
</style>
