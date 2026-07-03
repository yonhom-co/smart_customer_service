// 电商 AI 中台前端交互（流式版）
// /chat 与 /decide/stream 都是 SSE：step → token → pending/done

const messagesEl = document.getElementById('messages');
const inputEl = document.getElementById('input');
const sendBtn = document.getElementById('send');
const roleEl = document.getElementById('role');
let sessionId = null;   // 多轮对话复用同一会话

const traceBtn = document.getElementById('trace-btn');

function setSession(id) {
  sessionId = id;
  if (traceBtn) traceBtn.disabled = false;   // 拿到 session_id 后激活审计按钮
}

function openTrace() {
  if (!sessionId) { alert('请先发送一条消息生成会话'); return; }
  window.open('/trace/' + sessionId, '_blank');
}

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

function addBubble(cls, html) {
  const div = document.createElement('div');
  div.className = `msg ${cls}`;
  div.innerHTML = html;
  messagesEl.appendChild(div);
  scrollDown();
  return div;
}

function renderSteps(stepsHtml, audit) {
  const steps = (audit || []).filter(a => STEP_ICON[a.event]);
  if (!steps.length) return stepsHtml || '';
  let s = '<div class="steps">' + steps.map(a => {
    let detail = '';
    if (a.event === 'skill_selected') detail = `${a.skill||''} ${a.domain?'('+a.domain+')':''}`;
    else if (a.event === 'tool_executed') detail = a.tool;
    else if (a.event === 'risk_gate') detail = `${a.tool} → ${a.decision} (${a.level})`;
    else if (a.event === 'human_confirm') detail = `${a.tool} → ${a.decision}`;
    return `<div class="step"><span class="icon">${STEP_ICON[a.event]}</span><span>${EVENT_LABEL[a.event]||a.event}: ${detail}</span></div>`;
  }).join('') + '</div>';
  return s;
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
  card.querySelector('.btn-approve').onclick = () => decideStream(sessionId, 'approved', card);
  card.querySelector('.btn-reject').onclick = () => decideStream(sessionId, 'rejected', card);
  return card;
}

// 解析 SSE 流（按 SSE 规范：事件以空行分隔，data 行可多行拼接）
async function consumeSSE(response, onEvent) {
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = '';
  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    // 按空行切分事件（\n\n 分隔）
    let idx;
    while ((idx = buffer.indexOf('\n\n')) !== -1) {
      const raw = buffer.slice(0, idx);
      buffer = buffer.slice(idx + 2);
      const ev = parseSSEBlock(raw);
      if (ev) onEvent(ev.event, ev.data);
    }
  }
  // 处理尾部残留
  if (buffer.trim()) {
    const ev = parseSSEBlock(buffer);
    if (ev) onEvent(ev.event, ev.data);
  }
}

function parseSSEBlock(raw) {
  let event = 'message';
  let dataStr = '';
  for (const line of raw.split('\n')) {
    if (line.startsWith('event:')) event = line.slice(6).trim();
    else if (line.startsWith('data:')) dataStr += line.slice(5).trim();
  }
  if (!dataStr) return null;
  try { return { event, data: JSON.parse(dataStr) }; }
  catch (e) { return { event, data: { _raw: dataStr } }; }  // 非 JSON 数据兜底
}

// 发送消息
async function send() {
  const text = inputEl.value.trim();
  if (!text) return;
  inputEl.value = '';
  sendBtn.disabled = true;
  addBubble('user', escapeHtml(text));
  const aiDiv = addBubble('ai', '<span class="typing"></span>');

  let replyText = '';
  let stepsHtml = '';

  try {
    const resp = await fetch('/chat', {
      method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({ message: text, role: roleEl.value, session_id: sessionId }),
    });
    await consumeSSE(resp, (ev, data) => {
      if (data.session_id) setSession(data.session_id);
      if (ev === 'step') { stepsHtml = renderSteps(stepsHtml, [data]); aiDiv.innerHTML = (replyText ? escapeHtml(replyText) : '<span class="typing"></span>') + stepsHtml; }
      else if (ev === 'token') { replyText += data.text; aiDiv.innerHTML = escapeHtml(replyText) + '<span class="typing"></span>'; }
      else if (ev === 'pending') { aiDiv.innerHTML = '⏸️ 已暂停，等待人工确认' + stepsHtml; aiDiv.appendChild(renderHitlCard(data.session_id, data.pending)); }
      else if (ev === 'done') { if (data.status === 'awaiting_confirmation') { /* pending 卡片已占位，done 仅作流结束信号，不覆盖气泡 */ } else { if (data.reply) replyText = data.reply; aiDiv.innerHTML = escapeHtml(replyText) + stepsHtml; } }
      else if (ev === 'error') { aiDiv.innerHTML = '<span style="color:#dc2626">出错: ' + escapeHtml(data.message) + '</span>'; }
      scrollDown();
    });
  } catch (e) {
    aiDiv.innerHTML = '<span style="color:#dc2626">请求失败: ' + escapeHtml(e.message) + '</span>';
  } finally {
    sendBtn.disabled = false;
    scrollDown();
  }
}

// 流式恢复 decide
async function decideStream(sessionId, decision, card) {
  card.innerHTML = '<div class="desc">处理中...</div>';
  const aiDiv = addBubble('ai', '<span class="typing"></span>');
  let replyText = '';
  let stepsHtml = '';
  try {
    const resp = await fetch(`/pending/${sessionId}/decide/stream`, {
      method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({ decision }),
    });
    card.remove();
    await consumeSSE(resp, (ev, data) => {
      if (ev === 'step') { stepsHtml = renderSteps(stepsHtml, [data]); aiDiv.innerHTML = (replyText ? escapeHtml(replyText) : '<span class="typing"></span>') + stepsHtml; }
      else if (ev === 'token') { replyText += data.text; aiDiv.innerHTML = escapeHtml(replyText) + '<span class="typing"></span>'; }
      else if (ev === 'pending') { aiDiv.innerHTML = '⏸️ 仍需确认' + stepsHtml; aiDiv.appendChild(renderHitlCard(data.session_id, data.pending)); }
      else if (ev === 'done') { if (data.status === 'awaiting_confirmation') { /* pending 卡片已占位，done 仅作流结束信号，不覆盖气泡 */ } else { if (data.reply) replyText = data.reply; aiDiv.innerHTML = escapeHtml(replyText) + stepsHtml; } }
      else if (ev === 'error') { aiDiv.innerHTML = '<span style="color:#dc2626">出错: ' + escapeHtml(data.message) + '</span>'; }
      scrollDown();
    });
  } catch (e) {
    aiDiv.innerHTML = '<span style="color:#dc2626">请求失败: ' + escapeHtml(e.message) + '</span>';
  }
}

inputEl.addEventListener('keydown', e => { if (e.key === 'Enter' && !sendBtn.disabled) send(); });
loadSkills();
