/* CV 에이전트 — 시스템 화면 오른쪽의 «AI 어시스턴트» 패널.
   대화 화면(/__agent/chat)을 패널 안에 띄우고, 지금 보고 있는 화면이 무엇인지 알려 준다.
   패널 왼쪽 끝을 끌어 너비를 바꾼다 (기억해 둔다).
   AI 가 시스템을 고치면 «새로고침» 을 띄운다 (사람이 고치던 칸을 날리지 않게 자동으로는 안 한다).
   예약 작업 결과처럼 안 읽은 대화가 있으면 단추에 숫자를 띄운다. */
(function () {
  if (window.top !== window || document.getElementById('cvagent-panel')) return;
  const 최소 = 320, 최대 = 900;
  const 저장 = { get(k) { try { return localStorage.getItem(k); } catch (e) { return null; } },
                 set(k, v) { try { localStorage.setItem(k, v); } catch (e) {} } };
  const 폭맞춤 = (w) => Math.max(최소, Math.min(최대, Math.min(w, window.innerWidth - 360)));
  let 폭 = 폭맞춤(parseInt(저장.get('cvagent-width') || '440', 10) || 440);
  const 뿌리 = document.documentElement;
  뿌리.style.setProperty('--cvagent-w', 폭 + 'px');
  const css = document.createElement('style');
  css.textContent = `
    #cvagent-btn{position:fixed;right:18px;bottom:18px;z-index:2147483000;border:0;border-radius:999px;
      padding:13px 22px;background:#000;color:#fff;font:700 14px/1 "BrandText","Pretendard Variable","Pretendard","맑은 고딕",sans-serif;
      box-shadow:0 6px 20px rgba(0,0,0,.22);cursor:pointer;transition:transform .15s}
    #cvagent-btn:hover{transform:translateY(-2px)}
    .cvagent-badge{display:inline-block;min-width:18px;margin-left:6px;padding:0 5px;border-radius:999px;background:#2189ff;
      color:#fff;font:600 11px/18px sans-serif;text-align:center}
    .cvagent-badge:empty{display:none}
    #cvagent-panel{position:fixed;top:0;right:0;width:var(--cvagent-w);max-width:100vw;height:100vh;z-index:2147483001;
      background:#fff;border-left:1px solid #e5e5e5;box-shadow:-8px 0 24px rgba(0,0,0,.08);display:none;flex-direction:column}
    #cvagent-panel.open{display:flex}
    #cvagent-grip{position:absolute;left:-4px;top:0;width:8px;height:100%;cursor:ew-resize;z-index:2}
    #cvagent-grip:hover,#cvagent-grip.on{background:rgba(0,0,0,.18)}
    #cvagent-top{display:flex;align-items:center;gap:8px;padding:12px 14px;border-bottom:1px solid #ebebeb;
      font:700 15px "BrandText","Pretendard Variable","Pretendard","맑은 고딕",sans-serif;color:#000;background:#fff}
    #cvagent-top button{border:1px solid #000;background:#fff;color:#000;border-radius:20px;padding:4px 12px;cursor:pointer;font-family:inherit;font-weight:700;font-size:12px}
    #cvagent-top button:hover{background:#000;color:#fff}
    #cvagent-reload button{color:#000;background:#fff;border:1px solid #000;border-radius:20px;padding:3px 12px;font-weight:700}
    #cvagent-reload{display:none;margin:0;padding:9px 14px;background:#eaf3ff;color:#000;font:13px "Pretendard Variable","Pretendard",sans-serif;
      border-bottom:1px solid #d3e6ff}
    #cvagent-reload button{margin-left:6px}
    #cvagent-panel iframe{flex:1;border:0;width:100%}
    html.cvagent-drag #cvagent-panel iframe{pointer-events:none}
    html.cvagent-drag{cursor:ew-resize;user-select:none}
    html.cvagent-open body{margin-right:var(--cvagent-w) !important}
    @media (max-width:900px){html.cvagent-open body{margin-right:0 !important}}
    @media (prefers-color-scheme:dark){#cvagent-panel{background:#1c1c1c;border-color:#2e2e2e}
      #cvagent-top{background:#1c1c1c;color:#f2f2f2;border-color:#2e2e2e}}`;
  document.head.appendChild(css);

  const 단추 = document.createElement('button');
  단추.id = 'cvagent-btn'; 단추.type = 'button';
  단추.innerHTML = 'AI 어시스턴트<span class="cvagent-badge" title="안 읽은 대화 (예약 결과 등)"></span>';
  const 패널 = document.createElement('div');
  패널.id = 'cvagent-panel';
  패널.innerHTML = '<div id="cvagent-grip" title="끌어서 너비 바꾸기 (두 번 누르면 처음 너비)"></div>'
    + '<div id="cvagent-top">AI 어시스턴트<span class="cvagent-badge"></span><span style="flex:1"></span>'
    + '<button type="button" id="cvagent-close" title="닫기">닫기</button></div>'
    + '<div id="cvagent-reload">AI 어시스턴트가 내용을 변경했습니다.<button type="button">화면 새로고침</button></div>';
  const 틀 = document.createElement('iframe');
  틀.title = 'AI 어시스턴트 대화';
  패널.appendChild(틀);
  document.body.appendChild(단추);
  document.body.appendChild(패널);

  // -- 너비 바꾸기 ---------------------------------------------------------------------
  const 손잡이 = 패널.querySelector('#cvagent-grip');
  function 폭정하기(w, 기억) {
    폭 = 폭맞춤(w);
    뿌리.style.setProperty('--cvagent-w', 폭 + 'px');
    if (기억) 저장.set('cvagent-width', String(폭));
  }
  손잡이.addEventListener('pointerdown', (e) => {
    e.preventDefault();
    손잡이.setPointerCapture(e.pointerId);
    손잡이.classList.add('on'); 뿌리.classList.add('cvagent-drag');
    const 움직임 = (m) => 폭정하기(window.innerWidth - m.clientX, false);
    const 끝 = () => {
      손잡이.classList.remove('on'); 뿌리.classList.remove('cvagent-drag');
      손잡이.removeEventListener('pointermove', 움직임);
      손잡이.removeEventListener('pointerup', 끝);
      손잡이.removeEventListener('pointercancel', 끝);
      폭정하기(폭, true);
    };
    손잡이.addEventListener('pointermove', 움직임);
    손잡이.addEventListener('pointerup', 끝);
    손잡이.addEventListener('pointercancel', 끝);
  });
  손잡이.addEventListener('dblclick', () => 폭정하기(440, true));
  window.addEventListener('resize', () => 폭정하기(폭, false));

  // -- 화면 맥락 · 열고 닫기 ---------------------------------------------------------------
  function 맥락() {
    const h1 = document.querySelector('h1');
    return { path: location.pathname + location.search, title: document.title,
             heading: h1 ? h1.innerText.trim().slice(0, 120) : '' };
  }
  function 알리기() { if (틀.contentWindow) 틀.contentWindow.postMessage({ type: 'cvagent-context', context: 맥락() }, location.origin); }
  function 열기(열림) {
    if (열림 && !틀.src) 틀.src = '/__agent/chat?embed=1';
    패널.classList.toggle('open', 열림);
    뿌리.classList.toggle('cvagent-open', 열림);
    단추.style.display = 열림 ? 'none' : '';
    저장.set('cvagent-open', 열림 ? '1' : '0');
    if (열림) 알리기();
  }
  function 숫자(n) { document.querySelectorAll('.cvagent-badge').forEach((b) => { b.textContent = n ? String(n) : ''; }); }
  async function 안읽음() {
    try {
      const r = await fetch('/__agent/api/unread', { headers: { 'X-CVAgent': '1' }, credentials: 'same-origin' });
      if (r.ok) 숫자((await r.json()).n || 0);
    } catch (e) { /* 에이전트가 꺼졌으면 조용히 */ }
  }
  단추.onclick = () => 열기(true);
  패널.querySelector('#cvagent-close').onclick = () => 열기(false);
  패널.querySelector('#cvagent-reload button').onclick = () => location.reload();
  틀.addEventListener('load', 알리기);
  window.addEventListener('message', (e) => {
    if (e.origin !== location.origin || !e.data) return;
    if (e.data.type === 'cvagent-changed') 패널.querySelector('#cvagent-reload').style.display = 'block';
    if (e.data.type === 'cvagent-ready') 알리기();
    if (e.data.type === 'cvagent-unread') 숫자(e.data.n);
  });
  열기(location.pathname === '/ai' || 저장.get('cvagent-open') === '1');
  안읽음(); setInterval(안읽음, 60000);
})();
