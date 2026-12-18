/* Tahuti voice chip — read-only view of Tahuti's /events stream.
   The chip never sends a command. It only mirrors the voice state that the
   voice agent publishes: listening / thinking / speaking / idle. */
(function(){
  'use strict';
  var VALID={idle:1,listening:1,thinking:1,speaking:1,offline:1};
  var chip=document.getElementById('tahutiVoiceChip');
  var label=document.getElementById('tahutiVoiceState');
  if(!chip||!label) return;

  var state='idle', lastEvent=0;

  function setState(next){
    var value=String(next||'idle').toLowerCase().trim();
    if(!VALID[value]) value='idle';
    state=value;
    lastEvent=Date.now();
    label.textContent=value;          // text only
    chip.dataset.state=value;
    chip.hidden=false;
  }

  function eventUrl(){
    try{
      var override=localStorage.getItem('tahuti_events_url');
      if(override) return override;
    }catch(_e){}
    // Same host as the web app, Tahuti's own stream port. Same hostname means
    // stt_server's origin-aware CORS echoes it back.
    return location.protocol+'//'+location.hostname+':8080/events';
  }

  function applyPayload(raw){
    var data;
    try{data=JSON.parse(raw||'{}');}catch(_e){return;}
    var next=data&&(data.state||data.status||data.voice_state);
    if(next) setState(next);
  }

  setState('idle');
  try{
    var stream=new EventSource(eventUrl());
    stream.addEventListener('voice_state',function(ev){applyPayload(ev.data);});
    stream.addEventListener('status',function(ev){applyPayload(ev.data);});
    stream.addEventListener('speech_start',function(){setState('speaking');});
    stream.addEventListener('speech_end',function(){setState('idle');});
    stream.addEventListener('hello',function(){setState('idle');});
    stream.addEventListener('heartbeat',function(){
      if(Date.now()-lastEvent>30000) setState('idle');  // stale guard
    });
    stream.onerror=function(){
      setState('offline');
      chip.title='Tahuti events unavailable';
    };
  }catch(_e){
    setState('offline');
    chip.title='Tahuti events unavailable';
  }

  window.TahutiVoiceChip={
    state:function(){return state;},
    setState:setState,
    url:eventUrl
  };
})();
