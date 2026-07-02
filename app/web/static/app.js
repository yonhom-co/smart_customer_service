// 能良电商 AI 中台前端交互（异步 HITL 版）
// 调 /chat (JSON) → 遇 awaiting_confirmation 弹卡片 → /decide 恢复

const messagesEl = document.getElementById('messages');
const inputEl = document.getElementById('input');
const sendBtn = document.getElementById('send');
const roleEl = document.getElementById('role');

const STEP_ICON = {
  skill_selected: '🎯', tool_executed: '🔧', risk_gate: '🛡️',
  human_confirm: '⚠️', guardrail: '🚧',
};
const EVENT_LABEL = {
  skill_selected: '选择技能', tool_executed: '执行工具', risk_gate: '风险校验',
  human_confirm: '人工确认', guardrail: '护栏拦截',
};

async function loadSkills() {
  try {
    const r = await fetch('/skills');
    const skills = await r.json();
    document.getElementById('skills').innerHTML = skills.map(s => `
      <div class="skill-item">
        <span class="badge badge-${s.domain}">${s.domain}</span>
        <span class="name">${s.name}</span>
        <div class="desc">${s.description}</div>
      </div>`).join('');
  } catch (e) { console.error(e); }
}

function fill(text) { inputEl.value = text; inputEl.focus(); }
function scrollDown() { messagesEl.scrollTop = messagesEl.scrollHeight; }
function escapeHtml(s) {
  return String(s).replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
}

function addBubble(cls, text) {
  const div = document.createElement('div');
  div.className = `msg ${cls}`;
  div.innerHTML = text;
  messagesEl.appendChild(div);
  scrollDown();
  return div;
}

function renderSteps(audit) {
  const steps = (audit || []).filter(a => STEP_ICON[a.event]);
  if (!steps.length) return '';
  return '<div class="steps">' + steps.map(s => {
    let detail = '';
    if (s.event === 'skill_selected') detail = `${s.skill||''} ${s.domain?'('+s.domain+')':''}`;
    else if (s.event === 'tool_executed') detail = s.tool;
    else if (s.event === 'risk_gate') detail = `${s.tool} → ${s.decision} (${s.level})`;
    else if (s.event === 'human_confirm') detail = `${s.tool} → ${s.decision}`;
    return `<div class="step"><span class="icon">${STEP_ICON[s.event]}</span><span>${EVENT_LABEL[s.event]||s.event}: ${detail}</span></div>`;
  }).join('') + '</div>';
}

function renderHitlCard(sessionId, pending) {
  const card = document.createElement('div');
  card.className = 'hitl-card';
  card.innerHTML = `
    <div class="title">⚠️ 高风险操作待确认</div>
    <div class="desc">工具：<b>${pending.tool}</b><br>参数：<code>${escapeHtml(JSON.stringify(pending.args))}</code><br>风险级别：${pending.risk_level}</div>
    <div class="btns">
      <button class="btn-approve">批准执行</button>
      <button class="btn-reject">拒绝</button>
    </div>`;
  card.querySelector('.btn-approve').onclick = () => decide(sessionId, 'approved', card);
  card.querySelector('.btn-reject').onclick = () => decide(sessionId, 'rejected', card);
  return card;
}

// 发送消息
async function send() {
  const text = inputEl.value.trim();
  if (!text) return;
  inputEl.value = '';
  sendBtn.disabled = true;
  addBubble('user', escapeHtml(text));
  const aiDiv = addBubble('ai', '<span class="typing"></span>');

  try {
    const r = await fetch('/chat', {
      method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({ message: text, role: roleEl.value }),
    });
    const data = await r.json();
    renderResult(aiDiv, data);
  } catch (e) {
    aiDiv.innerHTML = '<span style="color:#dc2626">请求失败: ' + escapeHtml(e.message) + '</span>';
  } finally {
    sendBtn.disabled = false;
    scrollDown();
  }
}

function renderResult(aiDiv, data) {
  if (data.status === 'completed') {
    aiDiv.innerHTML = escapeHtml(data.reply || '(无回复)') + renderSteps(data.audit);
  } else if (data.status === 'awaiting_confirmation') {
    aiDiv.innerHTML = '<span>⏸️ 已暂停，等待人工确认</span>' + renderSteps(data.audit);
    aiDiv.appendChild(renderHitlCard(data.session_id, data.pending));
  } else if (data.status === 'failed') {
    aiDiv.innerHTML = '<span style="color:#dc2626">' + escapeHtml(data.reply || '失败') + '</span>';
  }
  scrollDown();
}

// 异步 HITL 决定
async function decide(sessionId, decision, card) {
  card.innerHTML = '<div class="desc">处理中...</div>';
  try {
    const r = await fetch(`/pending/${sessionId}/decide`, {
      method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({ decision }),
    });
    const data = await r.json();
    // 在新气泡显示恢复结果
    const aiDiv = addBubble('ai', '<span class="typing"></span>');
    renderResult(aiDiv, data);
    // 移除确认卡片
    card.remove();
  } catch (e) {
    card.innerHTML = '<div class="desc" style="color:#dc2626">出错: ' + escapeHtml(e.message) + '</div>';
  }
}

inputEl.addEventListener('keydown', e => { if (e.key === 'Enter' && !sendBtn.disabled) send(); });
loadSkills();
