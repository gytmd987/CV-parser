/* CV 에이전트 — 시스템 화면 오른쪽의 «AI 도우미» 패널.
   대화 화면(/__agent/chat)을 패널 안에 띄우고, 지금 보고 있는 화면이 무엇인지 알려 준다.
   AI 가 시스템을 고치면 «새로고침» 을 띄운다 (사람이 고치던 칸을 날리지 않게 자동으로는 안 한다). */
(function () {
  if (window.top !== window || document.getElementById('cvagent-panel')) return;
  const 폭 = 440;
  const 저장 = { get(k) { try { return localStorage.getItem(k); } catch (e) { return null; } },
                 set(k, v) { try { localStorage.setItem(k, v); } catch (e) {} } };
  const css = document.createElement('style');
  css.textContent = `
    #cvagent-btn{position:fixed;right:18px;bottom:18px;z-index:2147483000;border:0;border-radius:999px;
      padding:11px 16px;background:#2f6fec;color:#fff;font:600 14px/1 "Pretendard","맑은 고딕",sans-serif;
      box-shadow:0 4px 14px rgba(0,0,0,.25);cursor:pointer}
    #cvagent-panel{position:fixed;top:0;right:0;width:${폭}px;max-width:100vw;height:100vh;z-index:2147483001;
      background:#fff;border-left:1px solid #d9dde3;box-shadow:-6px 0 18px rgba(0,0,0,.12);display:none;flex-direction:column}
    #cvagent-panel.open{display:flex}
    #cvagent-top{display:flex;align-items:center;gap:8px;padding:8px 10px;border-bottom:1px solid #e3e6eb;
      font:600 14px "Pretendard","맑은 고딕",sans-serif;color:#1d2330;background:#f6f7f9}
    #cvagent-top button{border:1px solid #d9dde3;background:#fff;color:#1d2330;border-radius:6px;padding:3px 8px;cursor:pointer;font-size:12px}
    #cvagent-reload button{color:#1d2330;background:#fff;border:1px solid #d9dde3;border-radius:6px;padding:2px 8px}
    #cvagent-reload{display:none;margin:0;padding:8px 10px;background:#fff6db;color:#7a5200;font:13px sans-serif;
      border-bottom:1px solid #f0d58a}
    #cvagent-reload button{margin-left:6px}
    #cvagent-panel iframe{flex:1;border:0;width:100%}
    html.cvagent-open body{margin-right:${폭}px !important}
    @media (max-width:900px){html.cvagent-open body{margin-right:0 !important}}
    @media (prefers-color-scheme:dark){#cvagent-panel{background:#1b2029;border-color:#2b3240}
      #cvagent-top{background:#12151b;color:#e6e9ef;border-color:#2b3240}}`;
  document.head.appendChild(css);

  const 단추 = document.createElement('button');
  단추.id = 'cvagent-btn'; 단추.type = 'button'; 단추.textContent = 'AI 도우미';
  const 패널 = document.createElement('div');
  패널.id = 'cvagent-panel';
  패널.innerHTML = '<div id="cvagent-top">AI 도우미<span style="flex:1"></span>'
    + '<button type="button" id="cvagent-close" title="닫기">닫기</button></div>'
    + '<div id="cvagent-reload">AI 가 시스템을 바꿨습니다.<button type="button">화면 새로고침</button></div>';
  const 틀 = document.createElement('iframe');
  틀.title = 'AI 도우미 대화';
  패널.appendChild(틀);
  document.body.appendChild(단추);
  document.body.appendChild(패널);

  function 맥락() {
    const h1 = document.querySelector('h1');
    return { path: location.pathname + location.search, title: document.title,
             heading: h1 ? h1.innerText.trim().slice(0, 120) : '' };
  }
  function 알리기() { if (틀.contentWindow) 틀.contentWindow.postMessage({ type: 'cvagent-context', context: 맥락() }, location.origin); }
  function 열기(열림) {
    if (열림 && !틀.src) 틀.src = '/__agent/chat?embed=1';
    패널.classList.toggle('open', 열림);
    document.documentElement.classList.toggle('cvagent-open', 열림);
    단추.style.display = 열림 ? 'none' : '';
    저장.set('cvagent-open', 열림 ? '1' : '0');
    if (열림) 알리기();
  }
  단추.onclick = () => 열기(true);
  패널.querySelector('#cvagent-close').onclick = () => 열기(false);
  패널.querySelector('#cvagent-reload button').onclick = () => location.reload();
  틀.addEventListener('load', 알리기);
  window.addEventListener('message', (e) => {
    if (e.origin !== location.origin || !e.data) return;
    if (e.data.type === 'cvagent-changed') 패널.querySelector('#cvagent-reload').style.display = 'block';
    if (e.data.type === 'cvagent-ready') 알리기();
  });
  열기(location.pathname === '/ai' || 저장.get('cvagent-open') === '1');
})();
