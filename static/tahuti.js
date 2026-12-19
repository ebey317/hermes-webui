/* Tahuti panel: orb + browser mic + same answers as the voice bridge.
   New file only; renders server strings with textContent, never markup. */
(function(){
  'use strict';
  var VALID={idle:1,listening:1,thinking:1,speaking:1};
  var state='idle', goalId='', answer='', recorder=null, chunks=[], audioEl=null, muted=false;

  function el(id){return document.getElementById(id);}
  function say(text){var c=el('tahutiCaption');if(c)c.textContent=String(text||'');}
  function label(){var l=el('tahutiStateLabel');if(l)l.textContent='Tahuti: '+state;}

  function setState(next){
    var value=String(next||'idle').toLowerCase();
    state=VALID[value]?value:'idle';
    var orb=el('tahutiOrb'); if(orb)orb.dataset.state=state;
    label();
    var btn=el('tahutiTalk'); if(btn)btn.classList.toggle('hot',state==='listening');
  }

  // Same-origin proxy in the web app: the bridge key stays server-side.
  function bridgeBase(){return '/api/tahuti';}
  function bridgeUrl(path){return bridgeBase()+path;}

  function remember(text){
    var list=el('tahutiHistory'); if(!list)return;
    var item=document.createElement('li');
    item.textContent=String(text||'');
    list.insertBefore(item,list.firstChild);
    while(list.children.length>20)list.removeChild(list.lastChild);
  }

  function playAnswer(id){
    if(!id)return;
    goalId=id;
    var url=bridgeUrl('/audio/'+encodeURIComponent(id));
    if(!audioEl){audioEl=new Audio();audioEl.muted=muted;}
    audioEl.src=url;
    setState('speaking');
    audioEl.play().catch(function(){say('Answer ready — press play to hear it.');});
  }

  function applyEvent(data){
    if(!data||typeof data!=='object')return;
    var next=data.state||data.status;
    if(next)setState(next);
    if(data.caption)say(data.caption);
    if(data.answer){answer=String(data.answer);say(answer);remember(answer);}
    if(data.goal_id&&data.answer)playAnswer(data.goal_id);
  }

  function connectEvents(){
    try{
      var stream=new EventSource(bridgeUrl('/events'));
      stream.addEventListener('tahuti_state',function(ev){
        var data={};try{data=JSON.parse(ev.data||'{}');}catch(_e){return;}
        applyEvent(data);
      });
      stream.addEventListener('hello',function(){setState('idle');});
      stream.onerror=function(){say('Tahuti bridge is offline.');};
    }catch(_e){say('Tahuti events unavailable.');}
  }

  function upload(blob){
    setState('thinking');say('Listening…');
    var form=new FormData();
    form.append('audio',blob,'take.webm');
    var init={method:'POST',body:form};
    fetch(bridgeUrl('/listen'),init)
      .then(function(r){return r.ok?r.json():Promise.reject(new Error('listen failed'));})
      .then(function(body){
        say(body.transcript||'Heard you.');
        remember(body.transcript||'');
        if(body.goal_id)goalId=body.goal_id;
      })
      .catch(function(){setState('idle');say('Could not reach the voice bridge.');});
  }

  function startMic(){
    if(recorder&&recorder.state==='recording')return;
    var media=navigator.mediaDevices&&navigator.mediaDevices.getUserMedia;
    if(!media){say('Microphone needs a secure browser context.');return;}
    media({audio:true}).then(function(stream){
      chunks=[];
      try{recorder=new MediaRecorder(stream);}catch(_e){say('Recorder unavailable.');return;}
      recorder.ondataavailable=function(e){if(e&&e.data&&e.data.size)chunks.push(e.data);};
      recorder.onstop=function(){upload(new Blob(chunks,{type:'audio/webm'}));};
      recorder.start();
      setState('listening');say('Listening…');
    }).catch(function(){say('Microphone permission was refused.');});
  }
  function stopMic(){
    if(recorder&&recorder.state==='recording')recorder.stop();
  }

  function toggleMute(){
    muted=!muted;
    if(audioEl)audioEl.muted=muted;
    var b=el('tahutiMute');if(b)b.setAttribute('aria-pressed',String(muted));
    say(muted?'Muted.':'Unmuted.');
  }
  function stopAll(){
    if(audioEl){audioEl.pause();audioEl.currentTime=0;}
    stopMic();setState('idle');say('Stopped.');
  }

  function init(){
    setState('idle');
    say('Hold to talk, or press Space.');
    var talk=el('tahutiTalk');
    if(talk){
      talk.addEventListener('pointerdown',startMic);
      talk.addEventListener('pointerup',stopMic);
      talk.addEventListener('pointerleave',stopMic);
    }
    var mute=el('tahutiMute');if(mute)mute.addEventListener('click',toggleMute);
    var stop=el('tahutiStop');if(stop)stop.addEventListener('click',stopAll);
    var picker=el('tahutiVoice');
    if(picker){
      try{picker.value=localStorage.getItem('tahuti_voice')||picker.value;}catch(_e){}
      picker.addEventListener('change',function(){
        try{localStorage.setItem('tahuti_voice',picker.value);}catch(_e){}
      });
    }
    document.addEventListener('keydown',function(e){
      if(e.code!=='Space'||e.repeat)return;
      var tag=(e.target&&e.target.tagName||'').toLowerCase();
      if(tag==='input'||tag==='select'||tag==='textarea')return;
      if(!recorder||recorder.state!=='recording'){e.preventDefault();startMic();}
    });
    document.addEventListener('keyup',function(e){
      if(e.code==='Space'&&recorder&&recorder.state==='recording')stopMic();
    });
    connectEvents();
  }

  window.TahutiPanel={state:function(){return state;},setState:setState,
    applyEvent:applyEvent,bridgeUrl:bridgeUrl,startMic:startMic,stopMic:stopMic,
    toggleMute:toggleMute,stopAll:stopAll};
  if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',init);
  else init();
})();
