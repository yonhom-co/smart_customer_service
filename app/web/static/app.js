// 能良电商 AI 中台前端交互
// 调 /chat SSE 端点，渲染对话/步骤时间线/HITL 确认卡片

const messagesEl = document.getElementById('messages');
const inputEl = document.getElementById('input');
const sendBtn = document.getElementById('send');
const roleEl = document.getElementById('role');

// HITL 待确认状态：用户点批准/拒绝后，带 human_decisions 重发
let pendingHitl = null;

// 事件图标
const STEP_ICON = {
  skill_selected: '🎯', tool_executed: '🔧', risk_gate: '🛡️',
  human_confirm: '⚠️', guardrail: '🚧',
};
const EVENT_LABEL = {
  skill_selected: '选择技能', tool_executed: '执行工具', risk_gate: '风险校验',
  human_confirm: '人工确认', guardrail: '护栏拦截',
};

// 加载 skills 列表到侧栏
async function loadSkills() {
  try {
    const r = await fetch('/skills');
    const skills = await r.json();
    const html = skills.map(s => `
      <div class="skill-item">
        <span class="badge badge-${s.domain}">${s.domain}</span>
        <span class="name">${s.name}</span>
        <div class="desc">${s.description}</div>
      </div>`).join('');
    document.getElementById('skills').innerHTML = html;
  } catch (e) { console.error('load skills failed', e); }
}

function fill(text) { inputEl.value = text; inputEl.focus(); }

// 滚动到底
function scrollDown() { messagesEl.scrollTop = messagesEl.scrollHeight; }

// 添加 AI 消息气泡（可流式追加）
function addAiBubble() {
  const div = document.createElement('div');
  div.className = 'msg ai';
  div.innerHTML = '<span class="typing"></span>';
  messagesEl.appendChild(div);
  scrollDown();
  return div;
}

// 渲染步骤时间线
function renderSteps(steps) {
  if (!steps.length) return '';
  return '<div class="steps">' + steps.map(s => {
    const ev = s.event;
    const icon = STEP_ICON[ev] || '•';
    const label = EVENT_LABEL[ev] || ev;
    let detail = '';
    if (ev === 'skill_selected') detail = `${s.skill || ''}${s.domain ? ' (' + s.domain + ')' : ''}`;
    else if (ev === 'tool_executed') detail = `${s.tool}`;
    else if (ev === 'risk_gate') detail = `${s.tool} → ${s.decision} (${s.level})`;
    else if (ev === 'human_confirm') detail = `${s.tool} → ${s.decision}`;
    else if (ev === 'guardrail') detail = `${s.decision}`;
    return `<div class="step"><span class="icon">${icon}</span><span>${label}: ${detail}</span></div>`;
  }).join('') + '</div>';
}

// 渲染 HITL 确认卡片
function renderHitlCard(tool, args) {
  return `
    <div class="hitl-card">
      <div class="title">⚠️ 高风险操作待确认</div>
      <div class="desc">工具：<b>${tool}</b><br>参数：<code>${JSON.stringify(args)}</code></div>
      <div class="btns">
        <button class="btn-approve" onclick="confirmHitl(true)">批准执行</button>
        <button class="btn-reject" onclick="confirmHitl(false)">拒绝</button>
      </div>
    </div>`;
}

// 发送消息
async function send() {
  const text = inputEl.value.trim();
  if (!text) return;
  inputEl.value = '';
  sendBtn.disabled = true;

  // 用户气泡
  const userDiv = document.createElement('div');
  userDiv.className = 'msg user';
  userDiv.textContent = text;
  messagesEl.appendChild(userDiv);

  // AI 气泡占位
  const aiDiv = addAiBubble();
  let replyText = '';
  let steps = [];

  try {
    // 用 fetch + ReadableStream 解析 SSE（EventSource 不支持 POST）
    const resp = await fetch('/chat', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        message: text,
        role: roleEl.value,
        human_decisions: pendingHitl ? [pendingHitl] : null,
      }),
    });

    const reader = resp.body.getReader();
    const decoder = new TextDecoder();
    let buffer = '';

    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      // 按空行分割 SSE 事件
      const parts = buffer.split('\n\n');
      buffer = parts.pop();
      for (const part of parts) {
        if (!part.trim()) continue;
        const evMatch = part.match(/^event: (.+)$/m);
        const dataMatch = part.match(/^data: (.+)$/m);
        if (!evMatch || !dataMatch) continue;
        const ev = evMatch[1];
        const data = JSON.parse(dataMatch[1]);
        if (ev === 'step') { steps.push(data); }
        else if (ev === 'token') { replyText += data.text; aiDiv.innerHTML = escapeHtml(replyText) + '<span class="typing"></span>'; }
        else if (ev === 'done') {
          replyText = data.reply || replyText;
          aiDiv.innerHTML = escapeHtml(replyText) + renderSteps(steps);
        } else if (ev === 'error') {
          aiDiv.innerHTML = '<span style="color:#dc2626">出错: ' + escapeHtml(data.message) + '</span>';
        }
        scrollDown();
      }
    }
    // 流结束后若没 done 事件，兜底渲染步骤
    if (replyText && !aiDiv.querySelector('.steps') && steps.length) {
      aiDiv.innerHTML = escapeHtml(replyText) + renderSteps(steps);
    }
  } catch (e) {
    aiDiv.innerHTML = '<span style="color:#dc2626">请求失败: ' + escapeHtml(e.message) + '</span>';
  } finally {
    sendBtn.disabled = false;
    pendingHitl = null;
    scrollDown();
  }
}

function escapeHtml(s) {
  return String(s).replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
}

// 回车发送
inputEl.addEventListener('keydown', e => { if (e.key === 'Enter' && !sendBtn.disabled) send(); });

// 初始化
loadSkills();
