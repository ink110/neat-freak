'use strict';
const $ = (s) => document.querySelector(s);
const modal = $('dialog'), video = $('video');
$('#play').onclick = e => {
  if (!modal.showModal) return;
  e.preventDefault();
  modal.showModal();
  video.play().catch(() => video.focus());
};
$('.close').onclick = () => modal.close();
modal.addEventListener('click', e => { if (e.target === modal) modal.close() });
modal.onclose = () => video.pause();
$('#copy').onclick = async () => {
  const prompt = $('#prompt');
  try {
    await navigator.clipboard.writeText(prompt.innerText);
    $('#feedback').textContent = '已复制，粘贴到助手对话框就可以了。';
  } catch {
    const range = document.createRange();
    range.selectNodeContents(prompt);
    const selection = getSelection();
    selection.removeAllRanges();
    selection.addRange(range);
    $('#feedback').textContent = '指令已选中，按 ⌘ C 复制。';
  }
};
const motion = $('#motion'), film = $('#movie'), reduced = matchMedia('(prefers-reduced-motion: reduce)');
function animate(running) {
  film.src = 'media/organize.' + (running ? 'gif' : 'png');
  motion.textContent = running ? '停止动图' : '播放动图';
  motion.setAttribute('aria-pressed', String(running));
}
motion.hidden = false;
motion.onclick = () => animate(motion.getAttribute('aria-pressed') !== 'true');
reduced.onchange = () => animate(!reduced.matches);
animate(!reduced.matches);
