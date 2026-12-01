(() => {
  const root = document.getElementById('hallmark-login-preview');
  for (const landing of root.querySelectorAll('.role-landing')) {
    for (const button of landing.querySelectorAll('button[data-role]')) {
      button.addEventListener('click', () => {
        for (const role of landing.querySelectorAll('.role-entry')) {
          const chosen = role.dataset.role === button.dataset.role;
          role.dataset.selected = String(chosen);
          role.querySelector('button').setAttribute('aria-pressed', String(chosen));
        }
        const title = button.closest('.role-entry').querySelector('h3').textContent;
        landing.querySelector('.role-feedback').textContent = `已选择“${title}”的预览状态，未登录或跳转工作台。`;
      });
    }
    const canvas = landing.querySelector('.water-light');
    if (landing.dataset.theme !== 'refract' || !canvas) continue;
    const ctx = canvas.getContext('2d');
    const color = getComputedStyle(canvas).color;
    // Still water caustics in a separate strip below the copy.
    ctx.clearRect(0, 0, canvas.width, canvas.height);
    ctx.fillStyle = color;
    ctx.fillRect(0, 0, canvas.width, canvas.height);
    ctx.strokeStyle = getComputedStyle(landing.querySelector('.role-entry')).backgroundColor;
    ctx.lineWidth = 4;
    for (let row = -1; row < 7; row++) {
      ctx.beginPath();
      for (let x = 0; x <= canvas.width; x += 2) {
        const y = row * 110 + Math.sin(x / 39 + row) * 35 + Math.cos(x / 25 - row) * 18;
        if (x === 0) ctx.moveTo(x, y); else ctx.lineTo(x, y);
      }
      ctx.stroke();
    }
    for (let line = 0; line < 8; line++) {
      ctx.beginPath();
      for (let y = 0; y <= canvas.height; y += 3) {
        const x = line * 65 + Math.sin(y / 65 + line * 1.3) * 23 + Math.sin(y / 31 + line) * 11;
        if (y === 0) ctx.moveTo(x, y); else ctx.lineTo(x, y);
      }
      ctx.stroke();
    }
  }
})();
